"""Adım 2: tek gövdeli arama, toplu skorlama ve eski (tek tek skorlayan) davranışla eşdeğerlik."""
import numpy as np
import pytest

pytest.importorskip("torch")

from core.advanced_navigator import AdvancedNavigator  # noqa: E402
from core.beam_search import BeamSearchNavigator  # noqa: E402
from core.synthetic import is_valid_path  # noqa: E402


def reference_beam_search(graph, scorer, start_idx, target_idx, beam_width, max_depth):
    """Birleştirmeden ÖNCEKİ algoritmanın yalın kopyası (aday başına bir skor çağrısı)."""
    adj = graph.adjacency_matrix
    if start_idx == target_idx:
        return [start_idx]
    beam = [(0.0, start_idx, [start_idx])]
    visited = {start_idx}
    for depth in range(max_depth):
        candidates = []
        for _, current, path in beam:
            neighbors = list(adj[current].indices)
            if target_idx in neighbors:
                return path + [target_idx]
            for n in neighbors:
                if n in visited:
                    continue
                score = scorer.score_candidate(current, target_idx, n, depth)
                candidates.append((score, int(n), path + [int(n)]))
        if not candidates:
            return None
        candidates.sort(key=lambda x: x[0])
        beam = candidates[:beam_width]
        visited.update(c[1] for c in beam)
    return None


@pytest.mark.parametrize("beam_width", [1, 3, 8])
def test_batched_search_equals_per_candidate_reference(graph, scorer, make_navigator, beam_width):
    nav = make_navigator(beam_width=beam_width, max_depth=10)
    rng = np.random.default_rng(beam_width)
    found = 0
    for _ in range(60):
        s, t = (int(x) for x in rng.choice(graph.n_pages, 2, replace=False))
        expected = reference_beam_search(graph, scorer, s, t, beam_width, 10)
        got = nav.search(graph.page_id(s), graph.page_id(t))
        if expected is None:
            assert got is None
        else:
            found += 1
            assert got == [graph.page_id(i) for i in expected]
    assert found > 0


def test_search_uses_batch_scoring_only(graph, scorer, make_navigator, monkeypatch):
    calls = {"batch": 0, "single": 0}
    real_batch = scorer.score_candidates_array

    def spy_batch(*a, **kw):
        calls["batch"] += 1
        return real_batch(*a, **kw)

    def spy_single(*a, **kw):
        calls["single"] += 1
        raise AssertionError("tekil skorlama çağrılmamalı")

    monkeypatch.setattr(scorer, "score_candidates_array", spy_batch)
    monkeypatch.setattr(scorer, "score_candidate", spy_single)

    nav = make_navigator(beam_width=4, max_depth=6)
    _, stats = nav.search_with_stats(graph.page_id(0), graph.page_id(graph.n_pages - 1))
    assert calls["single"] == 0
    # genişletilen her beam düğümü için en çok bir toplu çağrı
    assert 0 < calls["batch"] <= stats["nodes_expanded"]


def test_single_search_body(make_navigator, monkeypatch):
    nav = make_navigator()
    seen = []

    def fake(start, target, verbose=False):
        seen.append((start, target, verbose))
        return [start, target], {"success": True}

    monkeypatch.setattr(nav, "_search", fake)
    assert nav.search(1, 2) == [1, 2]
    assert nav.search_with_stats(3, 4, verbose=True) == ([3, 4], {"success": True})
    assert seen == [(1, 2, False), (3, 4, True)]


def test_neighbor_membership_helpers(graph, make_navigator):
    nav = make_navigator()
    adj = graph.adjacency_matrix
    for idx in (0, 5, 123, graph.n_pages - 1):
        row = nav._neighbors_array(idx)
        assert list(row) == sorted(adj[idx].indices.tolist())
        assert nav.get_neighbors(idx) == list(row)
        members = set(int(x) for x in row)
        for probe in range(0, graph.n_pages, 13):
            assert nav._contains(row, probe) == (probe in members)
    assert nav.get_neighbors(-1) == []
    assert nav.get_neighbors(10 ** 9) == []


def test_unsorted_adjacency_is_handled(graph, scorer):
    adj = graph.adjacency_matrix.copy()
    # satır içi sırayı ters çevir: sıralı olmayan CSR
    for i in range(adj.shape[0]):
        lo, hi = adj.indptr[i], adj.indptr[i + 1]
        adj.indices[lo:hi] = adj.indices[lo:hi][::-1].copy()
    adj.has_sorted_indices = False
    nav = BeamSearchNavigator(adj, graph.page_mappings, scorer, beam_width=1, max_depth=1)
    s = 0
    for t in graph.adjacency_matrix[s].indices:
        assert nav.search(graph.page_id(s), graph.page_id(int(t))) is not None


def test_verbose_search_prints_and_returns_same(graph, make_navigator, capsys):
    nav = make_navigator(beam_width=3, max_depth=6)
    quiet = nav.search(graph.page_id(2), graph.page_id(77))
    loud = nav.search(graph.page_id(2), graph.page_id(77), verbose=True)
    assert quiet == loud
    assert "Beam Search" in capsys.readouterr().out


def test_advanced_navigator_valid_paths_and_batch(graph, scorer, monkeypatch):
    nav = AdvancedNavigator(graph.adjacency_matrix, graph.page_mappings, scorer,
                            max_depth=15, backtrack_limit=5)
    monkeypatch.setattr(scorer, "score_candidate",
                        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("tekil çağrı")))
    rng = np.random.default_rng(0)
    found = 0
    for _ in range(40):
        s, t = (int(x) for x in rng.choice(graph.n_pages, 2, replace=False))
        a = nav.search(graph.page_id(s), graph.page_id(t))
        b, stats = nav.search_with_stats(graph.page_id(s), graph.page_id(t))
        assert a == b
        if a is not None:
            found += 1
            assert is_valid_path(graph, a)
            assert a[0] == graph.page_id(s) and a[-1] == graph.page_id(t)
            assert stats["success"]
    assert found > 0
    assert nav.search(-1, graph.page_id(0)) is None
