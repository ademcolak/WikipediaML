import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("torch")

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "benchmark_synthetic.py"


def _load():
    spec = importlib.util.spec_from_file_location("benchmark_synthetic", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_benchmark_rows_are_consistent(capsys):
    mod = _load()
    rows = mod.run_benchmark(n_pages=150, n_pairs=60, beam_width=2, max_depth=8, seed=0)
    assert len(rows) == 6
    bfs, greedy, hub, beam, hop1, hop2 = rows
    assert bfs["avg_expanded"] is None and all(r["avg_expanded"] >= 1 for r in rows[1:])
    # hiçbir yöntem BFS üst sınırını geçemez
    for r in rows[1:]:
        assert r["success_rate"] <= bfs["success_rate"] + 1e-9
        if r["success_rate"] > 0:
            assert r["avg_ratio"] >= 1.0 - 1e-9
    assert beam["success_rate"] <= hop1["success_rate"] <= hop2["success_rate"]
    assert bfs["avg_ratio"] == pytest.approx(1.0)


def test_benchmark_is_deterministic():
    mod = _load()
    a = mod.run_benchmark(n_pages=120, n_pairs=30, seed=3)
    b = mod.run_benchmark(n_pages=120, n_pairs=30, seed=3)
    strip = lambda rows: [{k: v for k, v in r.items() if k != "seconds"} for r in rows]
    assert strip(a) == strip(b)


def test_cli_prints_table_and_disclaimer(capsys):
    mod = _load()
    assert mod.main(["--n-pages", "120", "--n-pairs", "20"]) == 0
    out = capsys.readouterr().out
    assert "gerçek Wikipedia performansını göstermez" in out
    assert "BFS optimum" in out and "in-link 2 adım" in out and "Hub-greedy" in out
