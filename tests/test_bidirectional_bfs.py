"""Eğitim verisi üretiminde etiket kaynağı olan çift yönlü BFS'in doğruluğu."""
import numpy as np
import pytest
from scipy.sparse import csr_matrix

from core.synthetic import bfs_distances

gtd = pytest.importorskip("scripts.generate_training_data")


@pytest.fixture()
def bfs(monkeypatch):
    """Verilen graf için modül düzeyindeki paylaşımlı matrisleri kurup BFS döndürür."""
    def _bind(adjacency):
        monkeypatch.setattr(gtd, "SHARED_MATRIX_FWD", adjacency)
        monkeypatch.setattr(gtd, "SHARED_MATRIX_BWD", adjacency.transpose().tocsr())
        return gtd.bidirectional_bfs
    return _bind


def test_known_distances_on_handmade_graph(bfs):
    # 0 -> 1 -> 2 -> 3 -> 4 (zincir), 0 -> 5 -> 4 (kısa yol), 6 kopuk
    rows = [0, 1, 2, 3, 0, 5]
    cols = [1, 2, 3, 4, 5, 4]
    adj = csr_matrix((np.ones(len(rows)), (rows, cols)), shape=(7, 7))
    f = bfs(adj)
    assert f(0, 0) == 0
    assert f(0, 1) == 1
    assert f(0, 4) == 2      # 0 -> 5 -> 4
    assert f(1, 4) == 3      # 1 -> 2 -> 3 -> 4
    assert f(4, 0) == -1     # yönlü: geri dönüş yok
    assert f(0, 6) == -1     # kopuk düğüm
    assert f(6, 0) == -1


def test_matches_reference_bfs_on_synthetic_graph(graph, bfs):
    f = bfs(graph.adjacency_matrix)
    rng = np.random.default_rng(1)
    n = graph.n_pages
    checked = 0
    for s in rng.choice(n, size=25, replace=False):
        ref = bfs_distances(graph.adjacency_matrix, int(s))
        for t in rng.choice(n, size=40, replace=False):
            assert f(int(s), int(t), max_depth=50) == ref[t], (s, t)
            checked += 1
    assert checked == 1000


def test_unreachable_pairs_return_minus_one(graph, bfs):
    f = bfs(graph.adjacency_matrix)
    n = graph.n_pages
    isolated, source_only = n - 1, n - 2
    assert f(0, isolated) == -1          # izole düğüme girilemez
    assert f(isolated, 0) == -1          # izole düğümden çıkılamaz
    assert f(0, source_only) == -1       # giren kenarı olmayan düğüm hedef olamaz
    assert f(source_only, 0) >= 1        # ama başlangıç olabilir


def test_max_depth_is_respected(bfs):
    n = 12
    rows, cols = list(range(n - 1)), list(range(1, n))
    adj = csr_matrix((np.ones(n - 1), (rows, cols)), shape=(n, n))
    f = bfs(adj)
    assert f(0, 11, max_depth=20) == 11
    assert f(0, 11, max_depth=5) == -1


def test_instance_wrapper_without_files(graph):
    gen = gtd.TrainingDataGenerator.__new__(gtd.TrainingDataGenerator)
    gen.adjacency_matrix = graph.adjacency_matrix
    gen.adjacency_matrix_rev = graph.adjacency_matrix.transpose().tocsr()
    old = gtd.SHARED_MATRIX_FWD, gtd.SHARED_MATRIX_BWD
    gtd.SHARED_MATRIX_FWD = gtd.SHARED_MATRIX_BWD = None
    try:
        ref = bfs_distances(graph.adjacency_matrix, 3)
        assert gen.bfs_shortest_path(3, 40, max_depth=50) == ref[40]
    finally:
        gtd.SHARED_MATRIX_FWD, gtd.SHARED_MATRIX_BWD = old
