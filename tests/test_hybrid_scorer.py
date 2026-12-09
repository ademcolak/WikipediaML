"""Hibrit skor: ağırlıklar, bileşenler, toplu/tekil tutarlılık."""
import numpy as np
import pytest

torch = pytest.importorskip("torch")

from core.hybrid_scorer import HybridScorer, infer_mlp_architecture  # noqa: E402


def _scorer(graph, mlp, **kw):
    kw.setdefault("graph_stats", graph.graph_stats)
    return HybridScorer(model_path=None, embeddings=graph.embeddings, device="cpu", model=mlp, **kw)


def test_requires_model_or_path(graph):
    with pytest.raises(ValueError):
        HybridScorer(model_path=None, embeddings=graph.embeddings, graph_stats={}, device="cpu")


def test_cosine_similarity_range(scorer):
    a = np.array([1.0, 0.0])
    assert scorer.cosine_similarity(a, a) == pytest.approx(1.0)
    assert scorer.cosine_similarity(a, -a) == pytest.approx(0.0)
    assert scorer.cosine_similarity(a, np.array([0.0, 1.0])) == pytest.approx(0.5)
    assert scorer.cosine_similarity(a, np.zeros(2)) == 0.0


def test_hub_score_normalized(graph, scorer):
    in_deg = np.array(graph.graph_stats["in_degrees"])
    top = int(in_deg.argmax())
    assert scorer.get_hub_score(top) == pytest.approx(1.0)
    assert scorer.get_hub_score(graph.n_pages - 1) == 0.0   # izole düğüm
    assert scorer.get_hub_score(-1) == 0.0
    assert scorer.get_hub_score(10 ** 9) == 0.0


def test_hub_score_absent_without_in_degrees(graph, mlp):
    s = _scorer(graph, mlp, graph_stats={"total_pages": graph.n_pages})
    assert s.hub_scores is None
    assert s.get_hub_score(0) == 0.0


def test_weights_select_components(graph, mlp):
    cur, tgt, cand = 0, 50, 7
    only_mlp = _scorer(graph, mlp, alpha=1.0, beta=0.0, gamma=0.0)
    only_cos = _scorer(graph, mlp, alpha=0.0, beta=1.0, gamma=0.0)
    only_hub = _scorer(graph, mlp, alpha=0.0, beta=0.0, gamma=1.0)

    mlp_d = only_mlp.predict_mlp_distance(cur, tgt, cand)
    assert only_mlp.score_candidate(cur, tgt, cand) == pytest.approx(mlp_d)

    cos = only_cos.cosine_similarity(graph.embeddings[cand], graph.embeddings[tgt])
    assert only_cos.score_candidate(cur, tgt, cand) == pytest.approx(1.0 - cos)

    # mlp_d <= 5 iken gamma olduğu gibi kullanılır
    assert mlp_d <= 5
    assert only_hub.score_candidate(cur, tgt, cand) == pytest.approx(1.0 - only_hub.get_hub_score(cand))


def test_score_is_linear_in_weights(graph, mlp):
    cur, tgt, cand = 3, 120, 44
    a, b, g = 0.6, 0.3, 0.1
    combined = _scorer(graph, mlp, alpha=a, beta=b, gamma=g).score_candidate(cur, tgt, cand)
    parts = (
        a * _scorer(graph, mlp, alpha=1, beta=0, gamma=0).score_candidate(cur, tgt, cand)
        + b * _scorer(graph, mlp, alpha=0, beta=1, gamma=0).score_candidate(cur, tgt, cand)
        + g * _scorer(graph, mlp, alpha=0, beta=0, gamma=1).score_candidate(cur, tgt, cand)
    )
    assert combined == pytest.approx(parts, rel=1e-6)


def test_cosine_only_prefers_target_like_candidate(graph, mlp):
    s = _scorer(graph, mlp, alpha=0.0, beta=1.0, gamma=0.0)
    tgt = 10
    # hedefin kendisi aday olursa kosinüs mesafesi 0: en iyi skor
    scores = s.score_candidates_array(0, tgt, [tgt, 11, 12, 13])
    assert scores.argmin() == 0
    assert scores[0] == pytest.approx(0.0, abs=1e-6)


def test_far_prediction_doubles_hub_weight(graph):
    class Far(torch.nn.Module):
        def forward(self, s, t, c):
            return torch.full((c.shape[0], 1), 9.0)

    s = HybridScorer(None, graph.embeddings, graph.graph_stats, device="cpu",
                     alpha=0.0, beta=0.0, gamma=0.1, model=Far())
    cand = 5
    expected = 0.2 * (1.0 - s.get_hub_score(cand))
    assert s.score_candidate(0, 50, cand) == pytest.approx(expected)
    assert s.score_candidates_array(0, 50, [cand])[0] == pytest.approx(expected)


def test_batch_matches_single_scores(graph, scorer):
    rng = np.random.default_rng(0)
    for _ in range(5):
        cur, tgt = (int(x) for x in rng.choice(graph.n_pages, 2, replace=False))
        cands = rng.choice(graph.n_pages, size=40, replace=False).tolist()
        single = np.array([scorer.score_candidate(cur, tgt, c) for c in cands])
        batch = scorer.score_candidates_array(cur, tgt, cands)
        assert batch.shape == (40,)
        assert np.allclose(batch, single, atol=1e-5)
        # tekil skorlar gerçekten ayrışıyor mu (test anlamlı mı)?
        assert np.ptp(single) > 1e-3


def test_batch_and_single_give_same_ranking(graph, scorer):
    rng = np.random.default_rng(1)
    for _ in range(5):
        cur, tgt = (int(x) for x in rng.choice(graph.n_pages, 2, replace=False))
        cands = rng.choice(graph.n_pages, size=60, replace=False).tolist()
        single = [(c, scorer.score_candidate(cur, tgt, c)) for c in cands]
        single.sort(key=lambda x: x[1])
        ranked = scorer.score_candidates_batch(cur, tgt, cands)
        assert [c for c, _ in ranked] == [c for c, _ in single]
        assert [sc for _, sc in ranked] == sorted(sc for _, sc in ranked)
        assert scorer.get_best_candidates(cur, tgt, cands, top_k=7) == [c for c, _ in single[:7]]


def test_batch_chunking_does_not_change_scores(graph, scorer):
    cands = list(range(100))
    whole = scorer.score_candidates_array(1, 200, cands)
    chunked = scorer.score_candidates_array(1, 200, cands, batch_size=7)
    assert np.allclose(whole, chunked, atol=1e-6)


def test_batch_empty(scorer):
    assert scorer.score_candidates_array(0, 1, []).shape == (0,)
    assert scorer.score_candidates_batch(0, 1, []) == []


def test_infer_architecture_and_checkpoint_roundtrip(graph, mlp, tmp_path):
    assert infer_mlp_architecture(mlp.state_dict()) == (32, (16, 8))
    ckpt = tmp_path / "mlp.pt"
    torch.save({"model_state_dict": mlp.state_dict()}, ckpt)
    loaded = HybridScorer(ckpt, graph.embeddings, graph.graph_stats, device="cpu")
    direct = _scorer(graph, mlp)
    assert loaded.score_candidate(0, 50, 7) == pytest.approx(direct.score_candidate(0, 50, 7))


def test_checkpoint_dim_mismatch_raises(graph, tmp_path):
    from models.mlp_scorer import MLPScorer

    ckpt = tmp_path / "mlp.pt"
    torch.save({"model_state_dict": MLPScorer(embedding_dim=8, hidden_dims=(4,)).state_dict()}, ckpt)
    with pytest.raises(ValueError):
        HybridScorer(ckpt, graph.embeddings, graph.graph_stats, device="cpu")
