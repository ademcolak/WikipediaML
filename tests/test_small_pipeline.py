"""Küçük veriyle hat: wiki seçimi (dosya adı/URL) ve load_data kenar tabanı. Hiçbir şey indirilmez."""
import pickle

import numpy as np
import pytest
from scipy.sparse import csr_matrix, save_npz

from core.synthetic import build_page_mappings
from scripts.download_wikipedia_dumps import dump_filenames, dump_urls


def test_enwiki_names_unchanged():
    assert dump_filenames() == {"pagelinks": "enwiki-latest-pagelinks.sql.gz",
                                "linktarget": "enwiki-latest-linktarget.sql.gz",
                                "page": "enwiki-latest-page.sql.gz"}
    assert dump_urls() == {
        "enwiki-latest-pagelinks.sql.gz":
            "https://dumps.wikimedia.org/enwiki/latest/enwiki-latest-pagelinks.sql.gz",
        "enwiki-latest-linktarget.sql.gz":
            "https://dumps.wikimedia.org/enwiki/latest/enwiki-latest-linktarget.sql.gz",
        "enwiki-latest-page.sql.gz":
            "https://dumps.wikimedia.org/enwiki/latest/enwiki-latest-page.sql.gz",
    }


def test_small_wiki_names():
    assert dump_filenames("simplewiki")["page"] == "simplewiki-latest-page.sql.gz"
    assert list(dump_urls("simplewiki").values()) == [
        "https://dumps.wikimedia.org/simplewiki/latest/simplewiki-latest-pagelinks.sql.gz",
        "https://dumps.wikimedia.org/simplewiki/latest/simplewiki-latest-linktarget.sql.gz",
        "https://dumps.wikimedia.org/simplewiki/latest/simplewiki-latest-page.sql.gz",
    ]
    assert dump_filenames("zh_min_nanwiki")["page"].startswith("zh_min_nanwiki-latest-")


@pytest.mark.parametrize("bad", ["", "simple", "../enwiki", "enwiki/latest", "EnWiki", "en wiki",
                                 "enwiki?x=1"])
def test_bad_wiki_name_rejected(bad):
    with pytest.raises(ValueError):
        dump_urls(bad)


def test_parse_script_uses_same_names():
    """parse betiği dosya adlarını indirme betiğinin fonksiyonundan alır (main çağrılmaz)."""
    pytest.importorskip("tqdm")
    from scripts import parse_wikipedia_dumps as parse

    assert parse.dump_filenames is dump_filenames


def test_load_data_edge_floor_is_adjustable(tmp_path, monkeypatch):
    gtd = pytest.importorskip("scripts.generate_training_data")
    n = 20
    adj = csr_matrix((np.ones(n - 1, dtype=np.int8), (range(n - 1), range(1, n))), shape=(n, n))
    save_npz(tmp_path / "adjacency_matrix.npz", adj)
    with open(tmp_path / "page_mappings.pkl", "wb") as f:
        pickle.dump(build_page_mappings(n), f)
    np.save(tmp_path / "embeddings.npy", np.zeros((n, 4), dtype=np.float32))
    # load_data modül globallerini yazar; diğer testlere sızmasın
    monkeypatch.setattr(gtd, "SHARED_MATRIX_FWD", None)
    monkeypatch.setattr(gtd, "SHARED_MATRIX_BWD", None)

    gen = gtd.TrainingDataGenerator(tmp_path, tmp_path)
    with pytest.raises(ValueError, match="Too few edges"):
        gen.load_data()                      # varsayılan taban: bozuk ayrıştırma koruması
    gen.load_data(min_edges=10)
    assert gen.adjacency_matrix.nnz == n - 1 and len(gen.pages) == n
    assert gen.bfs_shortest_path(0, 5, max_depth=20) == 5

    save_npz(tmp_path / "adjacency_matrix.npz", csr_matrix((n, n), dtype=np.int8))
    with pytest.raises(ValueError, match="0 edges"):
        gen.load_data(min_edges=0)           # boş graf her zaman reddedilir
