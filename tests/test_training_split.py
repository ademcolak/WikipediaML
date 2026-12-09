"""Adım 4: çift düzeyinde train/val ayrımı (sızıntı yok) ve veri kümesi sınıfı."""
import numpy as np
import pytest

pytest.importorskip("torch")
train = pytest.importorskip("scripts.train_mlp_scorer")


def _samples(n_pairs=50, per_pair=(1, 10), seed=0):
    rng = np.random.default_rng(seed)
    out = []
    for p in range(n_pairs):
        start, target = p, 1000 + p
        for c in range(int(rng.integers(per_pair[0], per_pair[1] + 1))):
            out.append({"start_idx": start, "target_idx": target,
                        "candidate_idx": 2000 + c, "candidate_dist": int(rng.integers(0, 6))})
    rng.shuffle(out)   # aynı çiftin adayları dosyada ardışık olmak zorunda değil
    return out


def _pairs(samples):
    return {(s["start_idx"], s["target_idx"]) for s in samples}


def test_no_pair_appears_on_both_sides():
    samples = _samples()
    tr, va = train.split_data(samples, train_ratio=0.8, seed=1)
    assert _pairs(tr).isdisjoint(_pairs(va))
    assert _pairs(tr) | _pairs(va) == _pairs(samples)
    assert len(tr) + len(va) == len(samples)


def test_ratio_applies_to_pairs():
    samples = _samples(n_pairs=50)
    tr, va = train.split_data(samples, train_ratio=0.8, seed=0)
    assert len(_pairs(tr)) == 40 and len(_pairs(va)) == 10


def test_split_is_seeded_and_does_not_mutate_input():
    samples = _samples()
    snapshot = [dict(s) for s in samples]
    a = train.split_data(samples, seed=7)
    b = train.split_data(samples, seed=7)
    c = train.split_data(samples, seed=8)
    assert a == b
    assert _pairs(a[1]) != _pairs(c[1])
    assert samples == snapshot


def test_old_sample_level_shuffle_would_leak():
    """Testin anlamlı olduğunu göster: aday düzeyinde karıştırma bu veride sızdırır."""
    samples = _samples()
    shuffled = list(samples)
    np.random.default_rng(0).shuffle(shuffled)
    cut = int(len(shuffled) * 0.8)
    assert not _pairs(shuffled[:cut]).isdisjoint(_pairs(shuffled[cut:]))


def test_edge_cases():
    with pytest.raises(ValueError):
        train.split_data([])
    one_pair = [{"start_idx": 1, "target_idx": 2, "candidate_idx": i, "candidate_dist": 1} for i in range(5)]
    with pytest.raises(ValueError):
        train.split_data(one_pair)
    two_pairs = one_pair + [{"start_idx": 3, "target_idx": 4, "candidate_idx": 9, "candidate_dist": 2}]
    for ratio in (0.0, 0.5, 1.0):
        tr, va = train.split_data(two_pairs, train_ratio=ratio)
        assert len(_pairs(tr)) == 1 and len(_pairs(va)) == 1


def test_dataset_and_one_training_step(graph, mlp):
    """Sentetik örneklerle veri kümesi + tek epoch (dosya yazmadan)."""
    import copy
    import torch
    from torch.utils.data import DataLoader

    rng = np.random.default_rng(0)
    samples = []
    for p in range(20):
        s, t = (int(x) for x in rng.choice(graph.n_pages, 2, replace=False))
        for c in graph.adjacency_matrix[s].indices[:4]:
            samples.append({"start_idx": s, "target_idx": t, "candidate_idx": int(c),
                            "candidate_dist": int(rng.integers(1, 6))})
    tr, va = train.split_data(samples, seed=0)
    ds = train.WikipediaLinkDataset(tr, graph.embeddings)
    s_emb, t_emb, c_emb, dist = ds[0]
    assert s_emb.shape == t_emb.shape == c_emb.shape == (graph.embeddings.shape[1],)
    assert dist.shape == (1,) and dist.dtype == torch.float32

    trainer = train.MLPScorerTrainer(copy.deepcopy(mlp), device="cpu", learning_rate=1e-3)
    loss, mae = trainer.train_epoch(DataLoader(ds, batch_size=16, shuffle=False))
    val_loss, val_mae = trainer.validate(
        DataLoader(train.WikipediaLinkDataset(va, graph.embeddings), batch_size=16))
    assert all(np.isfinite(x) for x in (loss, mae, val_loss, val_mae))
