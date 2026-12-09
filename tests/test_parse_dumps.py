"""Döküm ayrıştırıcı: sütun sırası CREATE TABLE'dan okunur, hedefler linktarget üzerinden çözülür.

Fixture'lar burada elle yazılan birkaç satırlık .sql.gz dosyalarıdır; gerçek döküm okunmaz,
betiğin main'i çağrılmaz.
"""
import gzip

import pytest

pytest.importorskip("tqdm")

from scripts.parse_wikipedia_dumps import (  # noqa: E402
    WikipediaParser, dump_columns, iter_dump_rows, pagelinks_schema, sql_str,
)

# sayfa kimliği -> başlık (dökümdeki hâliyle). 5: Talk ad alanı, grafa girmez.
PAGES = [
    (1, 0, "Ankara"),
    (2, 0, "Rock_\\'n\\'_Roll"),
    (3, 0, "A_(b),_c);_d"),          # virgül, parantez ve ); içeren başlık
    (4, 0, "Yol"),
    (5, 1, "Ankara"),
]
# lt_id'ler bilerek sayfa kimlikleriyle çakışır ama başka sayfayı gösterir:
# lt_id'yi sayfa kimliği sanan eski okuma farklı (yanlış) graf verir.
LINKTARGETS = [
    (1, 0, "Yol"),                    # -> sayfa 4
    (2, 0, "Ankara"),                 # -> sayfa 1
    (3, 0, "Rock_\\'n\\'_Roll"),      # -> sayfa 2
    (4, 0, "A_(b),_c);_d"),           # -> sayfa 3
    (6, 0, "Olmayan_Sayfa"),          # kırmızı bağlantı
    (7, 1, "Ankara"),                 # Talk: sayılmaz
    (8, -1, "Yol"),                   # Special (eksi ad alanı): sayılmaz
]
# (kaynak sayfa, kaynak ad alanı, lt_id)
LINKS = [(1, 0, 1), (1, 0, 3), (2, 0, 4), (3, 0, 2), (3, 0, 2), (4, 0, 6), (4, 0, 7), (4, 0, 8),
         (5, 1, 2), (4, 0, 2)]
EXPECTED = {1: {4, 2}, 2: {3}, 3: {1}, 4: {1}}

PAGE_COLS = ["page_id", "page_namespace", "page_title", "page_is_redirect", "page_random",
             "page_touched", "page_links_updated", "page_len"]


def _dump(path, table, columns, rows, per_insert=2, create=True, newline="\n"):
    """mysqldump biçiminde küçük .sql.gz yaz. rows: sütun sırasına göre hazır SQL değer listeleri."""
    lines = ["-- MySQL dump", f"DROP TABLE IF EXISTS `{table}`;"]
    if create:
        lines.append(f"CREATE TABLE `{table}` (")
        lines += [f"  `{c}` varbinary(255) NOT NULL DEFAULT ''," for c in columns]
        lines += [f"  PRIMARY KEY (`{columns[0]}`),", f"  KEY `{table}_x` (`{columns[-1]}`,`{columns[0]}`)",
                  ") ENGINE=InnoDB DEFAULT CHARSET=binary;"]
    for i in range(0, len(rows), per_insert):
        values = ",".join("(" + ",".join(r) + ")" for r in rows[i:i + per_insert])
        lines.append(f"INSERT INTO `{table}` VALUES {values};")
    lines.append("/*!40000 ALTER TABLE `x` ENABLE KEYS */;")
    with gzip.open(path, "wb") as f:
        f.write((newline.join(lines) + newline).encode("utf-8"))
    return path


def _page_dump(tmp_path, **kw):
    rows = [[str(i), str(ns), f"'{t}'", "0", "0.123456", "'20240101000000'", "NULL", "-1"]
            for i, ns, t in PAGES]
    return _dump(tmp_path / "page.sql.gz", "page", PAGE_COLS, rows, **kw)


def _linktarget_dump(tmp_path):
    rows = [[str(i), str(ns), f"'{t}'"] for i, ns, t in LINKTARGETS]
    return _dump(tmp_path / "linktarget.sql.gz", "linktarget", ["lt_id", "lt_namespace", "lt_title"], rows)


def _pagelinks_dump(tmp_path, columns):
    by_name = [{"pl_from": str(f), "pl_from_namespace": str(ns), "pl_target_id": str(t)} for f, ns, t in LINKS]
    return _dump(tmp_path / "pagelinks.sql.gz", "pagelinks", columns, [[r[c] for c in columns] for r in by_name])


def _parser(tmp_path, **kw):
    parser = WikipediaParser(tmp_path)
    parser.parse_page_dump(_page_dump(tmp_path, **kw))
    return parser


def test_sql_str():
    assert sql_str("'Yol'") == "Yol"
    assert sql_str(r"'Rock_\'n\'_Roll'") == "Rock_'n'_Roll"
    assert sql_str(r"'a\\b\"c'") == 'a\\b"c'
    with pytest.raises(ValueError):
        sql_str("NULL")


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_page_dump_titles_survive_quotes_and_parentheses(tmp_path, newline):
    parser = _parser(tmp_path, newline=newline)
    assert parser.pages == {1: "Ankara", 2: "Rock 'n' Roll", 3: "A (b), c); d", 4: "Yol"}
    assert parser.valid_page_ids == {1, 2, 3, 4}


def test_columns_are_read_from_create_table_not_position(tmp_path):
    path = _page_dump(tmp_path)
    assert dump_columns(path, "page") == PAGE_COLS
    rows = list(iter_dump_rows(path, "page", ("page_len", "page_id")))
    assert rows == [("-1", str(i)) for i, _, _ in PAGES]


@pytest.mark.parametrize("columns", [
    ["pl_from", "pl_from_namespace", "pl_target_id"],
    ["pl_from", "pl_target_id", "pl_from_namespace"],
    ["pl_target_id", "pl_from_namespace", "pl_from"],
])
def test_pagelinks_resolved_through_linktarget_in_any_column_order(tmp_path, columns):
    parser = _parser(tmp_path)
    parser.parse_pagelinks_dump(_pagelinks_dump(tmp_path, columns), _linktarget_dump(tmp_path))
    assert parser.links == EXPECTED
    # lt_id'yi doğrudan sayfa kimliği sayan eski okuma şunu verirdi; aynı olmadığı için test anlamlı
    naive = {}
    for f, ns, t in LINKS:
        if ns == 0 and t in parser.valid_page_ids:
            naive.setdefault(f, set()).add(t)
    assert naive != EXPECTED


def test_legacy_pagelinks_gives_same_graph(tmp_path):
    title = {i: t for i, _, t in LINKTARGETS}
    ns = {i: n for i, n, _ in LINKTARGETS}
    rows = [[str(f), str(ns[t]), f"'{title[t]}'", str(fns)] for f, fns, t in LINKS]
    path = _dump(tmp_path / "pagelinks.sql.gz", "pagelinks",
                 ["pl_from", "pl_namespace", "pl_title", "pl_from_namespace"], rows)
    parser = _parser(tmp_path)
    parser.parse_pagelinks_dump(path)             # linktarget dökümü gerekmez
    assert parser.links == EXPECTED


def test_pagelinks_schema_decision():
    assert pagelinks_schema(["pl_from", "pl_from_namespace", "pl_target_id"]) == "linktarget"
    assert pagelinks_schema(["pl_from", "pl_namespace", "pl_title", "pl_from_namespace"]) == "legacy"
    # geçiş dönemi: ikisi de varsa başlık sütunları kullanılır (pl_target_id boş olabilir)
    assert pagelinks_schema(["pl_from", "pl_namespace", "pl_title", "pl_from_namespace",
                             "pl_target_id"]) == "legacy"
    for bad in (["pl_from", "pl_from_namespace"], ["pl_target_id"], ["pl_from", "pl_title"], []):
        with pytest.raises(ValueError, match="Unrecognised pagelinks columns"):
            pagelinks_schema(bad)


def test_unknown_pagelinks_layout_is_an_error(tmp_path):
    parser = _parser(tmp_path)
    path = _dump(tmp_path / "pagelinks.sql.gz", "pagelinks", ["pl_from", "pl_to"], [["1", "2"]])
    with pytest.raises(ValueError, match="Unrecognised pagelinks columns"):
        parser.parse_pagelinks_dump(path, _linktarget_dump(tmp_path))
    assert parser.links == {}


def test_missing_linktarget_dump_is_an_error(tmp_path):
    parser = _parser(tmp_path)
    path = _pagelinks_dump(tmp_path, ["pl_from", "pl_from_namespace", "pl_target_id"])
    with pytest.raises(FileNotFoundError, match="linktarget"):
        parser.parse_pagelinks_dump(path)
    with pytest.raises(FileNotFoundError, match="linktarget"):
        parser.parse_pagelinks_dump(path, tmp_path / "yok.sql.gz")


def test_dump_without_create_table_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="No CREATE TABLE"):
        WikipediaParser(tmp_path).parse_page_dump(_page_dump(tmp_path, create=False))


@pytest.mark.parametrize("rows", [
    [["1", "0"], ["2", "0", "3"]],               # eksik sütunlu satır
    [["1", "0", "3", "9"]],                      # fazla sütun
    [["1", "0", "3"], ["2", "0", "_binary 'x'"]],   # tanınmayan değer biçimi
])
def test_unreadable_row_is_an_error_not_skipped(tmp_path, rows):
    path = _dump(tmp_path / "pagelinks.sql.gz", "pagelinks",
                 ["pl_from", "pl_from_namespace", "pl_target_id"], rows)
    with pytest.raises(ValueError, match="cannot read"):
        list(iter_dump_rows(path, "pagelinks", ("pl_from", "pl_target_id")))


def test_no_valid_links_is_an_error(tmp_path):
    parser = _parser(tmp_path)
    path = _dump(tmp_path / "pagelinks.sql.gz", "pagelinks",
                 ["pl_from", "pl_from_namespace", "pl_target_id"], [["1", "0", "6"]])
    with pytest.raises(ValueError, match="No valid links"):
        parser.parse_pagelinks_dump(path, _linktarget_dump(tmp_path))
