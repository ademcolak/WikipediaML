#!/usr/bin/env python3
"""
Wikipedia SQL Dump Parser and Cleaner
Parses Wikipedia SQL dumps and extracts clean page and link data.
Filters out non-article pages (Talk, Category, etc.) and redlinks.
"""

import argparse
import gzip
import re
import json
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Set, Tuple
from tqdm import tqdm
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))

from scripts.download_wikipedia_dumps import DEFAULT_WIKI, dump_filenames

# Wikipedia namespace IDs
# 0 = Main/Article namespace (what we want)
# Other namespaces: 1=Talk, 2=User, 3=User talk, 4=Wikipedia, etc.
MAIN_NAMESPACE = 0

# One SQL value: a quoted string (backslash escapes; may contain , ( ) ;) or a bare token (number, NULL)
_VALUE = r"'(?:[^'\\]|\\.)*'|[^,()']*"


def sql_str(value: str) -> str:
    """Decode a quoted SQL string value as written by mysqldump."""
    if not (len(value) >= 2 and value[0] == value[-1] == "'"):
        raise ValueError(f"Expected a quoted SQL string, got: {value[:50]!r}")
    # shortcut: \n, \r, \0, \Z are not decoded (page titles cannot contain them); only \' \" \\ matter
    return re.sub(r"\\(.)", r"\1", value[1:-1]) if "\\" in value else value[1:-1]


def dump_columns(filepath: Path, table: str) -> List[str]:
    """Column names of a table, in order, from the dump's own CREATE TABLE statement."""
    columns: List[str] = []
    in_create = False
    with gzip.open(filepath, 'rt', encoding='utf-8', errors='ignore') as f:
        for line in f:
            if not in_create:
                if line.startswith(f"CREATE TABLE `{table}`"):
                    in_create = True
                elif line.startswith("INSERT INTO"):
                    break
            elif line.startswith(")"):
                return columns
            else:
                match = re.match(r"\s*`(\w+)`", line)  # KEY / PRIMARY KEY lines do not start with a backtick
                if match:
                    columns.append(match.group(1))
    raise ValueError(f"No CREATE TABLE `{table}` found in {filepath}; cannot tell the column order")


def iter_dump_rows(filepath: Path, table: str, wanted: Sequence[str],
                   desc: Optional[str] = None) -> Iterator[Tuple[str, ...]]:
    """
    Yield the raw values of the `wanted` columns for every row of `table`.

    Columns are located by name via CREATE TABLE, never by assumed position. Rows must
    cover each INSERT statement without gaps, otherwise ValueError: a row we cannot
    read is an error, not something to skip.
    """
    columns = dump_columns(filepath, table)
    missing = [c for c in wanted if c not in columns]
    if missing:
        raise ValueError(f"{filepath.name}: table `{table}` has no column(s) {missing}; found {columns}")
    row_re = re.compile(
        r"\(" + ",".join(f"({_VALUE})" if c in wanted else f"(?:{_VALUE})" for c in columns) + r"\)"
    )
    order = [sorted(wanted, key=columns.index).index(c) for c in wanted]
    prefix = f"INSERT INTO `{table}` VALUES "

    with gzip.open(filepath, 'rt', encoding='utf-8', errors='ignore') as f:
        lines = tqdm(f, desc=desc, unit=" lines") if desc else f
        for line in lines:
            if not line.startswith(prefix):
                continue
            pos = len(prefix)
            for match in row_re.finditer(line, pos):
                if match.start() != pos:
                    break
                pos = match.end() + 1  # skip the , or ; after the row
                groups = match.groups()
                yield tuple(groups[i] for i in order)
            if line[pos - 1:].strip() != ";":
                raise ValueError(
                    f"{filepath.name}: cannot read a `{table}` row with {len(columns)} columns "
                    f"near: {line[pos - 1:pos + 80]!r}"
                )


def pagelinks_schema(columns: Sequence[str]) -> str:
    """
    'legacy' (target title in pagelinks) or 'linktarget' (MediaWiki 1.43+: target is an
    lt_id resolved through the linktarget table). Unknown layouts raise.
    """
    if "pl_from" in columns and {"pl_namespace", "pl_title"} <= set(columns):
        return "legacy"  # also during the migration, when pl_target_id existed but could be unfilled
    if "pl_from" in columns and "pl_target_id" in columns:
        return "linktarget"
    raise ValueError(
        f"Unrecognised pagelinks columns {list(columns)}: expected pl_from with either "
        f"pl_target_id or pl_namespace + pl_title"
    )


class WikipediaParser:
    """Parser for Wikipedia SQL dumps."""
    
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.pages: Dict[int, str] = {}  # page_id -> title
        self.valid_page_ids: Set[int] = set()
        self.links: Dict[int, Set[int]] = {}  # from_id -> set of to_ids
        
    def parse_page_dump(self, filepath: Path) -> None:
        """
        Parse the page SQL dump to extract valid article pages.
        
        Args:
            filepath: Path to <wiki>-latest-page.sql.gz
        """
        print(f"\n{'='*80}")
        print("Parsing page dump...")
        print(f"{'='*80}")
        
        total_pages = 0
        rows = iter_dump_rows(filepath, "page", ("page_id", "page_namespace", "page_title"),
                              desc="Reading page dump")
        for page_id, namespace, title in rows:
            total_pages += 1
            # Only keep main namespace (articles)
            if int(namespace) == MAIN_NAMESPACE:
                # Decode title (replace underscores with spaces)
                self.pages[int(page_id)] = sql_str(title).replace('_', ' ')
        self.valid_page_ids = set(self.pages)
        valid_pages = len(self.pages)
        
        print(f"\n✓ Parsed {total_pages:,} total pages")
        print(f"✓ Kept {valid_pages:,} article pages (namespace 0)")
        print(f"✗ Filtered {total_pages - valid_pages:,} non-article pages")

    def parse_linktarget_dump(self, filepath: Path) -> Dict[int, int]:
        """
        Map lt_id -> page_id for link targets that are existing articles.

        Only namespace-0 targets whose title is a known page are kept, so the map
        stays far smaller than the linktarget table.
        """
        print(f"\n{'='*80}")
        print("Parsing linktarget dump...")
        print(f"{'='*80}")

        title_to_id = {title: pid for pid, title in self.pages.items()}
        target_to_page: Dict[int, int] = {}
        total = 0
        rows = iter_dump_rows(filepath, "linktarget", ("lt_id", "lt_namespace", "lt_title"),
                              desc="Reading linktarget dump")
        for lt_id, namespace, title in rows:
            total += 1
            if int(namespace) != MAIN_NAMESPACE:
                continue
            page_id = title_to_id.get(sql_str(title).replace('_', ' '))
            if page_id is not None:
                target_to_page[int(lt_id)] = page_id

        print(f"\n✓ Parsed {total:,} link targets")
        print(f"✓ Kept {len(target_to_page):,} that are existing articles")
        return target_to_page
    
    def parse_pagelinks_dump(self, filepath: Path, linktarget_dump: Optional[Path] = None) -> None:
        """
        Parse the pagelinks SQL dump to extract valid links.
        
        Args:
            filepath: Path to <wiki>-latest-pagelinks.sql.gz
            linktarget_dump: Path to <wiki>-latest-linktarget.sql.gz; required when
                pagelinks stores pl_target_id instead of the target title
        """
        schema = pagelinks_schema(dump_columns(filepath, "pagelinks"))

        if schema == "linktarget":
            if linktarget_dump is None or not linktarget_dump.exists():
                raise FileNotFoundError(
                    f"{filepath.name} stores link targets as pl_target_id; the linktarget dump "
                    f"is needed to resolve them but was not found: {linktarget_dump}"
                )
            target_to_page = self.parse_linktarget_dump(linktarget_dump)
        else:
            title_to_id = {title: pid for pid, title in self.pages.items()}

        print(f"\n{'='*80}")
        print(f"Parsing pagelinks dump ({schema} schema)...")
        print(f"{'='*80}")

        total_links = 0
        valid_links = 0
        wanted = ("pl_from", "pl_target_id") if schema == "linktarget" else ("pl_from", "pl_namespace", "pl_title")
        for row in iter_dump_rows(filepath, "pagelinks", wanted, desc="Reading pagelinks dump"):
            total_links += 1
            from_id = int(row[0])
            # Only process if source page is valid
            if from_id not in self.valid_page_ids:
                continue
            if schema == "linktarget":
                to_id = target_to_page.get(int(row[1]))
            elif int(row[1]) == MAIN_NAMESPACE:
                to_id = title_to_id.get(sql_str(row[2]).replace('_', ' '))
            else:
                to_id = None
            if to_id is None:  # redlink or non-article target
                continue
            targets = self.links.setdefault(from_id, set())
            if to_id not in targets:
                targets.add(to_id)
                valid_links += 1
        
        print(f"\n✓ Parsed {total_links:,} total rows")
        print(f"✓ Kept {valid_links:,} valid article-to-article links")
        print(f"✗ Filtered {total_links - valid_links:,} links (non-article source, redlink, non-article target, duplicate)")
        
        # Validation
        if valid_links == 0:
            print("\n⚠️  CRITICAL WARNING: No valid links parsed!")
            print("Check that the page, pagelinks and linktarget dumps come from the same wiki and date.")
            raise ValueError("No valid links parsed from dump file!")
        
        if valid_links < 1000:
            print(f"\n⚠️  WARNING: Very few links parsed ({valid_links:,})")
            print("This is unusually low for Wikipedia. Please verify dump files.")
    
    def save_cleaned_data(self, output_dir: Path) -> None:
        """
        Save cleaned data to JSON files.
        
        Args:
            output_dir: Directory to save cleaned data
        """
        print(f"\n{'='*80}")
        print("Saving cleaned data...")
        print(f"{'='*80}")
        
        # Validation before saving
        if len(self.pages) == 0:
            raise ValueError("No pages to save! Parse may have failed.")
        
        if len(self.links) == 0:
            raise ValueError("No links to save! This will cause graph build to fail.")
        
        total_links = sum(len(to_ids) for to_ids in self.links.values())
        if total_links == 0:
            raise ValueError("Total links count is 0! Parse may have failed.")
        
        output_dir.mkdir(parents=True, exist_ok=True)
        
        # Save pages
        pages_file = output_dir / "pages.json"
        with open(pages_file, 'w', encoding='utf-8') as f:
            json.dump(self.pages, f, ensure_ascii=False, indent=2)
        print(f"✓ Saved {len(self.pages):,} pages to {pages_file}")
        
        # Verify file was written
        if not pages_file.exists() or pages_file.stat().st_size == 0:
            raise IOError(f"Failed to write {pages_file}")
        
        # Save links (convert sets to lists for JSON)
        links_file = output_dir / "links.json"
        links_serializable = {
            str(from_id): list(to_ids) 
            for from_id, to_ids in self.links.items()
        }
        with open(links_file, 'w', encoding='utf-8') as f:
            json.dump(links_serializable, f, indent=2)
        print(f"✓ Saved {len(self.links):,} link entries to {links_file}")
        
        # Verify file was written and has content
        if not links_file.exists():
            raise IOError(f"Failed to write {links_file}")
        
        file_size = links_file.stat().st_size
        if file_size < 1000:  # Less than 1KB is suspicious
            print(f"⚠️  WARNING: links.json is very small ({file_size} bytes)")
            print("This may indicate parsing issues.")
        else:
            print(f"✓ Links file size: {file_size / (1024*1024):.2f} MB")
        
        # Save statistics
        stats_file = output_dir / "statistics.json"
        avg_links = total_links / len(self.links) if self.links else 0
        
        stats = {
            "total_pages": len(self.pages),
            "total_link_entries": len(self.links),
            "total_links": total_links,
            "average_links_per_page": round(avg_links, 2),
            "links_file_size_bytes": file_size
        }
        with open(stats_file, 'w', encoding='utf-8') as f:
            json.dump(stats, f, indent=2)
        print(f"✓ Saved statistics to {stats_file}")
        
        print(f"\n{'='*80}")
        print("Data Cleaning Summary:")
        print(f"{'='*80}")
        print(f"Total articles: {stats['total_pages']:,}")
        print(f"Total links: {stats['total_links']:,}")
        print(f"Average links per page: {stats['average_links_per_page']:.2f}")
        
        # Final validation
        if stats['total_links'] < 1000:
            raise ValueError(f"Too few links parsed ({stats['total_links']:,}). Parse likely failed!")

def main(argv=None):
    """Main parsing function."""
    arg_parser = argparse.ArgumentParser(description="Parse Wikipedia SQL dumps")
    arg_parser.add_argument("--wiki", default=DEFAULT_WIKI,
                            help="Wiki database name; must match the one given to "
                                 "download_wikipedia_dumps.py")
    args = arg_parser.parse_args(argv)
    try:
        names = dump_filenames(args.wiki)
    except ValueError as e:
        print(f"✗ Error: {e}")
        return 1

    data_dir = Path("data/wikipedia_dumps")
    output_dir = Path("data/cleaned")
    
    # Check if output already exists (auto-skip)
    pages_file = output_dir / "pages.json"
    links_file = output_dir / "links.json"
    if pages_file.exists() and links_file.exists():
        print(f"⊘ Parsed data already exists in {output_dir}")
        print("  Skipping parse step. Delete output files to re-run.")
        return 0
    
    # Check if dump files exist
    page_dump = data_dir / names["page"]
    links_dump = data_dir / names["pagelinks"]
    
    if not page_dump.exists():
        print(f"✗ Error: {page_dump} not found!")
        print(f"Please run download_wikipedia_dumps.py --wiki {args.wiki} first.")
        return 1
    
    if not links_dump.exists():
        print(f"✗ Error: {links_dump} not found!")
        print(f"Please run download_wikipedia_dumps.py --wiki {args.wiki} first.")
        return 1

    # Fail before the long page parse if the pagelinks layout is unknown or needs a missing dump
    linktarget_dump = data_dir / names["linktarget"]
    try:
        schema = pagelinks_schema(dump_columns(links_dump, "pagelinks"))
    except ValueError as e:
        print(f"✗ Error: {e}")
        return 1
    if schema == "linktarget" and not linktarget_dump.exists():
        print(f"✗ Error: {linktarget_dump} not found (needed to resolve pl_target_id)!")
        print(f"Please run download_wikipedia_dumps.py --wiki {args.wiki} first.")
        return 1
    
    # Parse dumps
    parser = WikipediaParser(data_dir)
    
    try:
        parser.parse_page_dump(page_dump)
        parser.parse_pagelinks_dump(links_dump, linktarget_dump)
        parser.save_cleaned_data(output_dir)
        
        print("\n✓ Data cleaning completed successfully!")
        print("\nNext steps:")
        print("1. Build binary adjacency map (CSR format)")
        print("2. Generate embeddings for all pages")
        print("3. Create FAISS index")
        
        return 0
        
    except Exception as e:
        print(f"\n✗ Error during parsing: {e}")
        import traceback
        traceback.print_exc()
        return 1

if __name__ == "__main__":
    sys.exit(main())