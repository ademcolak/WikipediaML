#!/usr/bin/env python3
"""
Wikipedia Data Dumps Downloader
Downloads the necessary Wikipedia SQL dumps for building the knowledge graph.
"""

import argparse
import re
import sys
from pathlib import Path
from tqdm import tqdm

DEFAULT_WIKI = "enwiki"


def dump_filenames(wiki: str = DEFAULT_WIKI) -> dict:
    """Dump file names for a wiki database name (enwiki, simplewiki, trwiki, ...)."""
    if not re.fullmatch(r"[a-z][a-z0-9_]*wiki", wiki):  # goes into a URL and a file path
        raise ValueError(f"Invalid wiki name: {wiki!r} (expected e.g. enwiki, simplewiki)")
    return {table: f"{wiki}-latest-{table}.sql.gz" for table in ("pagelinks", "linktarget", "page")}


def dump_urls(wiki: str = DEFAULT_WIKI) -> dict:
    """File name -> download URL for the dumps of a wiki."""
    return {name: f"https://dumps.wikimedia.org/{wiki}/latest/{name}"
            for name in dump_filenames(wiki).values()}

def download_file(url: str, destination: Path) -> bool:
    """
    Download a file with progress bar.
    
    Args:
        url: URL to download from
        destination: Local path to save the file
        
    Returns:
        True if successful, False otherwise
    """
    try:
        import requests  # lazy: file naming above must be importable without it
        print(f"\nDownloading: {url}")
        response = requests.get(url, stream=True)
        response.raise_for_status()
        
        total_size = int(response.headers.get('content-length', 0))
        
        with open(destination, 'wb') as f, tqdm(
            desc=destination.name,
            total=total_size,
            unit='iB',
            unit_scale=True,
            unit_divisor=1024,
        ) as pbar:
            for chunk in response.iter_content(chunk_size=8192):
                size = f.write(chunk)
                pbar.update(size)
        
        print(f"✓ Successfully downloaded: {destination.name}")
        return True
        
    except Exception as e:
        print(f"✗ Error downloading {url}: {e}")
        return False

def main(argv=None):
    """Main download function."""
    parser = argparse.ArgumentParser(description="Download Wikipedia SQL dumps")
    parser.add_argument("--wiki", default=DEFAULT_WIKI,
                        help="Wiki database name. Default enwiki is tens of GB; "
                             "simplewiki is a small one for trying the pipeline end to end")
    args = parser.parse_args(argv)
    try:
        urls = dump_urls(args.wiki)
    except ValueError as e:
        print(f"✗ Error: {e}")
        return 1
    filenames = list(urls)

    # Create data directory if it doesn't exist
    data_dir = Path("data/wikipedia_dumps")
    data_dir.mkdir(parents=True, exist_ok=True)
    
    print("=" * 80)
    print("Wikipedia Data Dumps Downloader")
    print("=" * 80)
    print(f"\nDownload directory: {data_dir.absolute()}")
    print(f"Files to download: {len(filenames)}")
    
    # Check existing files and auto-skip
    existing_files = []
    for filename in filenames:
        filepath = data_dir / filename
        if filepath.exists():
            size_mb = filepath.stat().st_size / (1024 * 1024)
            existing_files.append(filename)
            print(f"⊘ File already exists: {filename} ({size_mb:.2f} MB) - skipping")
    
    # Download files (auto-skip existing)
    success_count = 0
    for filename in filenames:
        filepath = data_dir / filename
        
        if filepath.exists():
            success_count += 1
            continue
        
        if download_file(urls[filename], filepath):
            success_count += 1
    
    # Summary
    print("\n" + "=" * 80)
    print(f"Download Summary: {success_count}/{len(filenames)} files successful")
    print("=" * 80)
    
    if success_count == len(filenames):
        print("\n✓ All files downloaded successfully!")
        print(f"\nNext steps:")
        print("1. Extract and parse the SQL dumps")
        print("2. Clean and normalize the data")
        print("3. Build the binary adjacency map")
        return 0
    else:
        print("\n✗ Some downloads failed. Please check the errors above.")
        return 1

if __name__ == "__main__":
    sys.exit(main())