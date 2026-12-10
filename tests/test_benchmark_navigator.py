"""Aşama 1 altyapısı: ortak benchmark kodu ve scripts/benchmark_navigator.py (yalnız sentetik artefakt)."""
import json
import re

import numpy as np
import pytest

from core import benchmark as cb
from core.synthetic import bfs_distances

pytest.importorskip("torch")
bn = pytest.importorskip("scripts.benchmark_navigator")   # modül adıyla: havuz fonksiyonları pickle edilebilsin


def _args(base, *extra):
    return ["--graph-dir", str(base / "graph"), "--embeddings-dir", str(base / "emb"),
            "--model-path", str(base / "ckpt" / "model.pt"),
            "--training-file", str(base / "training.json"),
            "--pairs-file", str(base / "out" / "pairs.json"),
            "--n-pairs", "25", "--beam-width", "3", "--max-depth", "8", *extra]


def _tables(text):
    """Süre sütunu (son hücre) dışındaki tablo satırları."""
    return [line.rsplit("|", 2)[0] for line in text.splitlines() if line.startswith("| ")]


def test_shortest_links_matches_reference_bfs(graph):
    pairs = cb.sample_pairs(graph.n_pages, 80, seed=5) + [(0, graph.n_pages - 1)]   # son düğüm izole
    for max_depth in (2, 20):
        expected = []
        for s, t in pairs:
            d = int(bfs_distances(graph.adjacency_matrix, s)[t])
            expected.append(d if 0 <= d <= max_depth else -1)
        links, seconds = cb.shortest_links(graph.adjacency_matrix, pairs, max_depth)
        assert links == expected and len(seconds) == len(pairs)
    assert -1 in expected and max(expected) > 2


def test_greedy_walks_return_real_paths(graph):
    adj = graph.adjacency_matrix
    in_degrees = np.bincount(adj.indices, minlength=adj.shape[0])
    found = 0
    for s, t in cb.sample_pairs(graph.n_pages, 60, seed=2):
        for path, expanded in (cb.cosine_greedy(adj, graph.embeddings, s, t, 10),
                               cb.hub_greedy(adj, in_degrees, s, t, 10)):
            assert 1 <= expanded <= 10
            if path is not None:
                found += 1
                assert path[0] == s and path[-1] == t and len(set(path)) == len(path)
                assert all(adj[a, b] != 0 for a, b in zip(path, path[1:]))
    assert found > 0


def test_pairs_file_roundtrip_and_mismatch(tmp_path):
    pairs = cb.sample_pairs(100, 10, seed=4)
    assert pairs == cb.sample_pairs(100, 10, seed=4) and all(s != t for s, t in pairs)
    f = tmp_path / "sub" / "pairs.json"
    cb.save_pairs(f, 4, 10, {"random": pairs})
    assert cb.load_pairs(f, 4, 10) == {"random": pairs}
    with pytest.raises(ValueError, match="seed=4"):
        cb.load_pairs(f, 5, 10)


def test_summarize_counts_failures_and_ratio():
    row = cb.summarize("x", links=[2, -1, 6, 3], optimum=[2, 3, 3, -1], expanded=[1, 5, 3, 3], seconds=2.0)
    assert row["success_rate"] == 75.0
    assert row["avg_links"] == pytest.approx(11 / 3)
    assert row["avg_ratio"] == pytest.approx(1.5)      # (2/2 + 6/3) / 2; optimumu bilinmeyen sayılmaz
    assert row["avg_expanded"] == 3.0
    assert "| x | 75.0 |" in cb.format_table([row]) and "500.00" in cb.format_table([row])


def test_benchmark_writes_table_and_reuses_pairs(artifacts, graph, capsys, monkeypatch):
    monkeypatch.chdir(artifacts)                       # varsayılan results/ depoya değil tmp'ye düşsün
    out1, out2 = artifacts / "out" / "a.md", artifacts / "out" / "b.md"
    assert bn.main(_args(artifacts, "--inlinks", "2", "--output", str(out1))) == 0
    text = out1.read_text(encoding="utf-8")
    pairs_file = artifacts / "out" / "pairs.json"
    saved = json.loads(pairs_file.read_text(encoding="utf-8"))
    assert list(saved["sets"]) == ["random"] and len(saved["sets"]["random"]) == 25
    assert set(p for pair in saved["sets"]["random"] for p in pair) <= set(graph.page_mappings["pages"])

    rows = _tables(text)
    assert len(rows) == 1 + 6                          # başlık + BFS, 2 greedy, beam, in-link 1 ve 2
    for name in ("BFS optimum", "Kosinüs-greedy", "Hub-greedy", "Beam k=3 (MLP hibrit)", "in-link 2 adım"):
        assert name in text
    rate = {r.split("|")[1].strip(): float(r.split("|")[2]) for r in rows[1:]}
    assert all(v <= rate["BFS optimum (üst sınır)"] for v in rate.values())
    assert rate["Beam k=3 (MLP hibrit)"] <= rate["Beam k=3 + in-link 1 adım"] <= rate["Beam k=3 + in-link 2 adım"]
    assert "Rastgele-rastgele çiftler" in text and "Bu set çift dosyasında yok" in text
    assert re.search(r"Commit: `\S+`", text) and "seed=0" in text and "hub skoru: açık" in text

    before = pairs_file.read_bytes()
    assert bn.main(_args(artifacts, "--inlinks", "2", "--output", str(out2))) == 0
    assert pairs_file.read_bytes() == before
    assert _tables(out2.read_text(encoding="utf-8")) == rows     # aynı çiftler, aynı tablo (süre hariç)
    assert not (artifacts / "results").exists()
    capsys.readouterr()


def test_training_set_is_reported_separately(artifacts, graph):
    i2p = graph.page_mappings["index_to_page_id"]
    samples = [{"start_page_id": i2p[s], "target_page_id": i2p[t]} for s, t in cb.sample_pairs(graph.n_pages, 40, 9)]
    samples += samples[:5] + [{"start_page_id": -1, "target_page_id": i2p[0]}]     # yinelenen ve grafta olmayan
    (artifacts / "training.json").write_text(json.dumps(samples), encoding="utf-8")
    out = artifacts / "out" / "t.md"
    assert bn.main(_args(artifacts, "--output", str(out))) == 0
    text = out.read_text(encoding="utf-8")
    saved = json.loads((artifacts / "out" / "pairs.json").read_text(encoding="utf-8"))
    assert len(saved["sets"]["training"]) == 25 and len({tuple(p) for p in saved["sets"]["training"]}) == 25
    assert text.index("Rastgele-rastgele") < text.index("Eğitim verisindeki çiftler")
    assert len(_tables(text)) == 2 * (1 + 4)


def test_mismatched_pairs_file_and_missing_files_exit_cleanly(artifacts, tmp_path, capsys):
    out = artifacts / "out" / "x.md"
    assert bn.main(_args(artifacts, "--output", str(out))) == 0
    assert bn.main(_args(artifacts, "--output", str(out), "--seed", "1")) == 2
    assert "seed=0" in capsys.readouterr().out
    pairs_file = artifacts / "out" / "pairs.json"
    data = json.loads(pairs_file.read_text(encoding="utf-8"))
    data["sets"]["random"][0][0] = -5
    pairs_file.write_text(json.dumps(data), encoding="utf-8")
    assert bn.main(_args(artifacts, "--output", str(out))) == 2
    assert "bu grafta yok" in capsys.readouterr().out
    assert bn.main(_args(tmp_path / "bos")) == 2
    assert "eksik" in capsys.readouterr().out


def test_pool_gives_same_table_as_single_process(artifacts, capsys):
    a, b = artifacts / "out" / "tek.md", artifacts / "out" / "havuz.md"
    assert bn.main(_args(artifacts, "--output", str(a))) == 0
    assert bn.main(_args(artifacts, "--output", str(b), "--n-workers", "2", "--navigator", "advanced")) == 0
    one, two = _tables(a.read_text(encoding="utf-8")), _tables(b.read_text(encoding="utf-8"))
    assert one[:4] == two[:4] and "Advanced" in two[4]       # BFS ve greedy satırları süreçten bağımsız
    capsys.readouterr()
