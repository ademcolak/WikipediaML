"""Adım 4: eğitim çifti örnekleme karışımı ve aday örnek üretimi (yalnız sentetik graf)."""
from collections import Counter

import numpy as np
import pytest

from core.synthetic import bfs_distances

gtd = pytest.importorskip("scripts.generate_training_data")


def test_default_mix_favors_random_random():
    mix = gtd.normalize_pair_mix()
    assert sum(mix.values()) == pytest.approx(1.0)
    assert mix["random_random"] >= 0.5
    assert mix["random_random"] > 3 * gtd.LEGACY_PAIR_MIX["random_random"]
    assert gtd.LEGACY_PAIR_MIX == {"hub_random": 0.4, "hub_hub": 0.3, "random_hub": 0.2, "random_random": 0.1}


def test_normalize_scales_and_validates():
    mix = gtd.normalize_pair_mix({"hub_hub": 1, "random_random": 3})
    assert mix == {"hub_random": 0.0, "hub_hub": 0.25, "random_hub": 0.0, "random_random": 0.75}
    with pytest.raises(ValueError):
        gtd.normalize_pair_mix({"hub_hub": -1, "random_random": 2})
    with pytest.raises(ValueError):
        gtd.normalize_pair_mix({"hub_hub": 0})
    with pytest.raises(ValueError):
        gtd.normalize_pair_mix({"bilinmeyen": 1})


@pytest.mark.parametrize("mix_name", ["DEFAULT_PAIR_MIX", "LEGACY_PAIR_MIX"])
def test_sampled_kinds_follow_mix(mix_name):
    mix = gtd.normalize_pair_mix(getattr(gtd, mix_name))
    rng = np.random.RandomState(0)
    hubs = [0, 1, 2, 3, 4]
    n = 4000
    counts = Counter()
    for _ in range(n):
        s, t, kind = gtd.sample_pair(hubs, 1000, mix, rng)
        counts[kind] += 1
        start_kind, target_kind = kind.split("_")
        assert 0 <= s < 1000 and 0 <= t < 1000
        if start_kind == "hub":
            assert s in hubs
        if target_kind == "hub":
            assert t in hubs
    for kind, share in mix.items():
        assert counts[kind] / n == pytest.approx(share, abs=0.03)


def test_pure_random_mix_never_touches_hubs():
    mix = gtd.normalize_pair_mix({"random_random": 1})
    rng = np.random.RandomState(1)
    kinds = {gtd.sample_pair([], 50, mix, rng)[2] for _ in range(200)}   # boş hub listesi sorun değil
    assert kinds == {"random_random"}


def test_sampling_is_seeded():
    mix = gtd.normalize_pair_mix()
    a = [gtd.sample_pair([1, 2, 3], 100, mix, np.random.RandomState(5)) for _ in range(3)]
    b = [gtd.sample_pair([1, 2, 3], 100, mix, np.random.RandomState(5)) for _ in range(3)]
    assert a == b


def _generator(graph):
    gen = gtd.TrainingDataGenerator.__new__(gtd.TrainingDataGenerator)
    gen.adjacency_matrix = graph.adjacency_matrix
    gen.adjacency_matrix_rev = graph.adjacency_matrix.transpose().tocsr()
    gen.embeddings = graph.embeddings
    gen.pages = graph.page_mappings["pages"]
    gen.page_id_to_index = graph.page_mappings["page_id_to_index"]
    gen.index_to_page_id = graph.page_mappings["index_to_page_id"]
    return gen


def test_candidate_samples_have_exact_labels(graph, monkeypatch):
    gen = _generator(graph)
    monkeypatch.setattr(gtd, "SHARED_MATRIX_FWD", gen.adjacency_matrix)
    monkeypatch.setattr(gtd, "SHARED_MATRIX_BWD", gen.adjacency_matrix_rev)
    np.random.seed(0)

    base = []
    for s, t in [(0, 50), (10, 200), (33, 7), (5, graph.n_pages - 1)]:   # sonuncusu ulaşılamaz hedef
        base.append({"start_idx": s, "target_idx": t, "distance": 0})
    out = gen.generate_candidate_samples(base, n_candidates_per_sample=5)

    assert out, "hiç aday üretilmedi"
    ref_cache = {}
    for row in out:
        s, t, c = row["start_idx"], row["target_idx"], row["candidate_idx"]
        assert graph.adjacency_matrix[s, c] != 0                 # aday gerçekten komşu
        ref = ref_cache.setdefault(c, bfs_distances(graph.adjacency_matrix, c))
        assert row["candidate_dist"] == ref[t]                    # etiket = kesin en kısa mesafe
        assert row["candidate_page_id"] == graph.page_id(c)
    assert all(row["target_idx"] != graph.n_pages - 1 for row in out)   # ulaşılamayanlar atılır

    stats = gen.analyze_dataset(out)
    assert stats["total_samples"] == len(out)
    assert sum(stats["distance_distribution"].values()) == len(out)


def test_hub_selection_by_out_degree(graph):
    gen = _generator(graph)
    hubs = gen.get_high_degree_pages(top_k=10)
    out_deg = np.asarray(graph.adjacency_matrix.sum(axis=1)).ravel()
    assert len(hubs) == 10
    assert min(out_deg[hubs]) >= np.sort(out_deg)[-10]
    assert len(gen.get_high_degree_pages(top_k=10 ** 6)) == graph.n_pages   # küçük grafta taşmaz


@pytest.mark.parametrize("method", [None, "spawn"])
def test_generate_samples_in_worker_processes(graph, monkeypatch, method):
    """İşçi süreçler grafı initializer'dan alır: fork olmayan platformda (Windows, spawn) da çalışır."""
    import multiprocessing

    gen = _generator(graph)
    # ana süreçte globaller boş: işçiler onları yalnız initializer'dan alabilir
    monkeypatch.setattr(gtd, "SHARED_MATRIX_FWD", None)
    monkeypatch.setattr(gtd, "SHARED_MATRIX_BWD", None)
    if method:
        monkeypatch.setattr(gtd, "_mp_context", lambda: multiprocessing.get_context(method))
    np.random.seed(0)

    samples = gen.generate_training_samples(n_samples=15, max_depth=10, min_distance=1,
                                            max_distance=10, n_workers=2)
    assert len(samples) == 15
    for row in samples:
        ref = bfs_distances(graph.adjacency_matrix, row["start_idx"])[row["target_idx"]]
        assert row["distance"] == ref and 1 <= ref <= 10


def test_generate_samples_stops_when_no_pair_is_in_range(graph):
    """Aralığa uyan çift yoksa döngü sonsuza gitmez, açık hata verir."""
    gen = _generator(graph)
    with pytest.raises(RuntimeError, match="usable pairs"):
        gen.generate_training_samples(n_samples=5, max_depth=10, min_distance=50,
                                      max_distance=60, n_workers=1)
