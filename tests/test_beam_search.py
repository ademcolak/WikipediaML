"""Beam search: dönen yolun geçerliliği ve temel sözleşmeler."""
import numpy as np
import pytest

pytest.importorskip("torch")

from core.synthetic import bfs_distances, is_valid_path  # noqa: E402


def _pairs(graph, n, seed=0):
    rng = np.random.default_rng(seed)
    out = []
    while len(out) < n:
        s, t = (int(x) for x in rng.choice(graph.n_pages, 2, replace=False))
        out.append((s, t))
    return out


def test_returned_paths_are_real_edge_sequences(graph, make_navigator):
    nav = make_navigator(beam_width=5, max_depth=10)
    found = 0
    for s, t in _pairs(graph, 60):
        path = nav.search(graph.page_id(s), graph.page_id(t))
        if path is None:
            continue
        found += 1
        assert path[0] == graph.page_id(s)
        assert path[-1] == graph.page_id(t)
        assert is_valid_path(graph, path)
        assert len(path) - 1 <= nav.max_depth
    assert found >= 10   # test boş geçmesin


def test_paths_have_no_cycles(graph, make_navigator):
    nav = make_navigator(beam_width=3, max_depth=12)
    for s, t in _pairs(graph, 60, seed=1):
        path = nav.search(graph.page_id(s), graph.page_id(t))
        if path is not None:
            assert len(set(path)) == len(path)


def test_path_never_shorter_than_bfs_optimum(graph, make_navigator):
    nav = make_navigator(beam_width=5, max_depth=10)
    for s, t in _pairs(graph, 40, seed=2):
        path = nav.search(graph.page_id(s), graph.page_id(t))
        optimum = bfs_distances(graph.adjacency_matrix, s)[t]
        if path is not None:
            assert optimum != -1
            assert len(path) - 1 >= optimum


def test_direct_neighbor_target_is_always_found(graph, make_navigator):
    nav = make_navigator(beam_width=1, max_depth=1)
    adj = graph.adjacency_matrix
    for s in range(0, 100, 5):
        for t in adj[s].indices:
            path = nav.search(graph.page_id(s), graph.page_id(int(t)))
            assert path == [graph.page_id(s), graph.page_id(int(t))]


def test_start_equals_target(graph, make_navigator):
    nav = make_navigator()
    pid = graph.page_id(4)
    assert nav.search(pid, pid) == [pid]
    path, stats = nav.search_with_stats(pid, pid)
    assert path == [pid] and stats["success"] and stats["path_length"] == 1


def test_unknown_pages_return_none(graph, make_navigator):
    nav = make_navigator()
    known = graph.page_id(0)
    assert nav.search(-12345, known) is None
    assert nav.search(known, -12345) is None
    path, stats = nav.search_with_stats(-12345, known)
    assert path is None and stats["success"] is False


def test_unreachable_target_returns_none(graph, make_navigator):
    nav = make_navigator(beam_width=10, max_depth=8)
    isolated = graph.page_id(graph.n_pages - 1)
    assert nav.search(graph.page_id(0), isolated) is None
    assert nav.search(isolated, graph.page_id(0)) is None   # çıkışı yok


def test_search_and_search_with_stats_agree(graph, make_navigator):
    nav = make_navigator(beam_width=4, max_depth=10)
    for s, t in _pairs(graph, 40, seed=3):
        a = nav.search(graph.page_id(s), graph.page_id(t))
        b, stats = nav.search_with_stats(graph.page_id(s), graph.page_id(t))
        assert a == b
        assert stats["success"] == (b is not None)
        if b is not None:
            assert stats["path_length"] == len(b)
        assert stats["nodes_expanded"] >= 1
        assert stats["max_beam_size"] <= nav.beam_width


def test_wider_beam_with_cosine_scorer_finds_at_least_some(graph, mlp):
    """Kaba akıl sağlığı testi: geniş beam, ulaşılabilir çiftlerin çoğunu bulur."""
    from core.beam_search import BeamSearchNavigator
    from core.hybrid_scorer import HybridScorer

    cos = HybridScorer(None, graph.embeddings, graph.graph_stats, device="cpu",
                       alpha=0.0, beta=1.0, gamma=0.0, model=mlp)
    nav = BeamSearchNavigator(graph.adjacency_matrix, graph.page_mappings, cos,
                              beam_width=30, max_depth=12)
    reachable = found = 0
    for s, t in _pairs(graph, 40, seed=4):
        if bfs_distances(graph.adjacency_matrix, s)[t] == -1:
            continue
        reachable += 1
        found += nav.search(graph.page_id(s), graph.page_id(t)) is not None
    assert reachable > 20
    assert found / reachable > 0.8
