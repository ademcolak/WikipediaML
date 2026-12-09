"""Adım 3: hedefin gelen bağlantıları (in-link) ile kesin yol tamamlama."""
import numpy as np
import pytest
from scipy.sparse import csr_matrix

torch = pytest.importorskip("torch")

from core.beam_search import BeamSearchNavigator  # noqa: E402
from core.hybrid_scorer import HybridScorer  # noqa: E402
from core.synthetic import build_graph_stats, build_page_mappings, is_valid_path  # noqa: E402


class ZeroModel(torch.nn.Module):
    def forward(self, s, t, c):
        return torch.zeros(c.shape[0], 1)


def _tiny(edges, n, embeddings):
    rows, cols = zip(*edges)
    adj = csr_matrix((np.ones(len(edges), dtype=np.int8), (rows, cols)), shape=(n, n))
    mappings = build_page_mappings(n)
    scorer = HybridScorer(None, embeddings, build_graph_stats(adj), device="cpu",
                          alpha=0.0, beta=1.0, gamma=0.0, model=ZeroModel())
    return adj, mappings, scorer


def _unit(*rows):
    e = np.array(rows, dtype=np.float32)
    return e / np.linalg.norm(e, axis=1, keepdims=True)


def test_predecessor_sets_match_transpose(graph, make_navigator):
    nav = make_navigator(use_inlinks=True, inlink_hops=2)
    adj = graph.adjacency_matrix
    dense = adj.toarray() != 0
    for t in (0, 9, 150, graph.n_pages - 1):
        expected1 = set(np.nonzero(dense[:, t])[0].tolist())
        one, two = nav.target_inlink_sets(t, hops=2)
        assert set(one.tolist()) == expected1
        assert list(one) == sorted(one)
        expected2 = set()
        for p in expected1:
            expected2 |= set(np.nonzero(dense[:, p])[0].tolist())
        assert set(two.tolist()) == expected2
        only_one, none = nav.target_inlink_sets(t, hops=1)
        assert none is None and set(only_one.tolist()) == expected1


def test_handmade_example_where_inlinks_rescue_the_search():
    """Skor yanıltıcı adayı seçiyor; in-link bilgisi doğru adayı kesin olarak gösteriyor.

    0=başlangıç, 1=tuzak (embedding'i hedefle aynı), 2=köprü, 3=hedef, 4=çıkmaz
    """
    target = [1.0, 0.0, 0.0]
    emb = _unit([0.0, 1.0, 0.0], target, [0.0, 0.0, 1.0], target, [0.0, 1.0, 1.0])
    edges = [(0, 1), (0, 2), (2, 3), (1, 4)]
    adj, mappings, scorer = _tiny(edges, 5, emb)
    pid = mappings["index_to_page_id"]

    base = BeamSearchNavigator(adj, mappings, scorer, beam_width=1, max_depth=5)
    assert base.search(pid[0], pid[3]) is None            # tuzağa gidip çıkmaza giriyor

    nav = BeamSearchNavigator(adj, mappings, scorer, beam_width=1, max_depth=5, use_inlinks=True)
    path, stats = nav.search_with_stats(pid[0], pid[3])
    assert path == [pid[0], pid[2], pid[3]]
    assert stats["success"] and stats["inlink_shortcut"] and stats["path_length"] == 3


def test_handmade_example_needing_two_hops():
    """0 -> 1 (tuzak) -> 5 ; 0 -> 2 -> 3 -> 4 (hedef). 1 adım yetmiyor, 2 adım yetiyor."""
    target = [1.0, 0.0, 0.0]
    emb = _unit([0.0, 1.0, 0.0], target, [0.0, 0.0, 1.0], [0.0, 1.0, 1.0], target, [0.0, 1.0, 0.5])
    edges = [(0, 1), (1, 5), (0, 2), (2, 3), (3, 4)]
    adj, mappings, scorer = _tiny(edges, 6, emb)
    pid = mappings["index_to_page_id"]

    def run(**kw):
        nav = BeamSearchNavigator(adj, mappings, scorer, beam_width=1, max_depth=6, **kw)
        return nav.search(pid[0], pid[4])

    assert run() is None
    assert run(use_inlinks=True, inlink_hops=1) is None
    assert run(use_inlinks=True, inlink_hops=2) == [pid[0], pid[2], pid[3], pid[4]]


def test_direct_link_still_preferred_over_shortcut():
    # 0 -> 3 doğrudan var; 0 -> 2 -> 3 de var. Kısa olan dönmeli.
    emb = _unit([1, 0], [0, 1], [1, 1], [1, 0.5])
    adj, mappings, scorer = _tiny([(0, 3), (0, 2), (2, 3), (0, 1)], 4, emb)
    pid = mappings["index_to_page_id"]
    nav = BeamSearchNavigator(adj, mappings, scorer, beam_width=2, max_depth=4,
                              use_inlinks=True, inlink_hops=2)
    path, stats = nav.search_with_stats(pid[0], pid[3])
    assert path == [pid[0], pid[3]]
    assert stats["inlink_shortcut"] is False


def test_shortcut_respects_max_depth():
    # tek yol 0 -> 1 -> 2 (2 bağlantı). max_depth=1 iken bulunmamalı.
    emb = _unit([1, 0], [0, 1], [1, 1])
    adj, mappings, scorer = _tiny([(0, 1), (1, 2)], 3, emb)
    pid = mappings["index_to_page_id"]
    for hops in (1, 2):
        short = BeamSearchNavigator(adj, mappings, scorer, beam_width=3, max_depth=1,
                                    use_inlinks=True, inlink_hops=hops)
        assert short.search(pid[0], pid[2]) is None
        ok = BeamSearchNavigator(adj, mappings, scorer, beam_width=3, max_depth=2,
                                 use_inlinks=True, inlink_hops=hops)
        assert ok.search(pid[0], pid[2]) == [pid[0], pid[1], pid[2]]


def test_invalid_hops_rejected(graph, scorer):
    with pytest.raises(ValueError):
        BeamSearchNavigator(graph.adjacency_matrix, graph.page_mappings, scorer,
                            use_inlinks=True, inlink_hops=3)


def test_disabled_by_default_and_transpose_not_built(graph, make_navigator):
    nav = make_navigator()
    assert nav.use_inlinks is False
    nav.search(graph.page_id(0), graph.page_id(100))
    assert nav._adjacency_csc is None


@pytest.mark.parametrize("beam_width", [1, 2, 5])
def test_inlinks_never_hurt_and_sometimes_help(graph, make_navigator, beam_width):
    """Aynı beam genişliğinde: başarı kümesi yalnız büyür, yol uzamaz."""
    max_depth = 8
    base = make_navigator(beam_width=beam_width, max_depth=max_depth)
    hop1 = make_navigator(beam_width=beam_width, max_depth=max_depth, use_inlinks=True, inlink_hops=1)
    hop2 = make_navigator(beam_width=beam_width, max_depth=max_depth, use_inlinks=True, inlink_hops=2)

    rng = np.random.default_rng(100 + beam_width)
    wins = {"base": 0, "hop1": 0, "hop2": 0}
    for _ in range(150):
        s, t = (int(x) for x in rng.choice(graph.n_pages, 2, replace=False))
        args = (graph.page_id(s), graph.page_id(t))
        p0, p1, p2 = base.search(*args), hop1.search(*args), hop2.search(*args)
        for p in (p1, p2):
            if p is not None:
                assert p[0] == args[0] and p[-1] == args[1]
                assert is_valid_path(graph, p)
                assert len(set(p)) == len(p)
                assert len(p) - 1 <= max_depth
        if p0 is not None:
            assert p1 is not None and len(p1) <= len(p0)
        if p1 is not None:
            assert p2 is not None and len(p2) <= len(p1)
        wins["base"] += p0 is not None
        wins["hop1"] += p1 is not None
        wins["hop2"] += p2 is not None

    assert wins["base"] <= wins["hop1"] <= wins["hop2"]
    if beam_width == 1:
        # dar beam'de kazanç belirgin olmalı
        assert wins["hop1"] > wins["base"]
        assert wins["hop2"] > wins["hop1"]
