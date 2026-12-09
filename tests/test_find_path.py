"""Adım 6: scripts/find_path.py — eksik dosya davranışı ve sentetik uçtan uca koşu."""
import importlib.util
import json
import os
import pickle
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.sparse import save_npz

from core.synthetic import bfs_distances, is_valid_path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "find_path.py"


@pytest.fixture(scope="module")
def find_path():
    spec = importlib.util.spec_from_file_location("find_path", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _dirs(tmp_path):
    return ["--graph-dir", str(tmp_path / "graph"),
            "--embeddings-dir", str(tmp_path / "emb"),
            "--model-path", str(tmp_path / "ckpt" / "model.pt")]


def test_missing_everything_lists_files_and_exits_cleanly(find_path, tmp_path, capsys):
    code = find_path.main(["A", "B"] + _dirs(tmp_path))
    out = capsys.readouterr().out
    assert code == find_path.EXIT_MISSING_FILES == 2
    for name in ("adjacency_matrix.npz", "page_mappings.pkl", "graph_statistics.json",
                 "embeddings.npy", "model.pt"):
        assert name in out
    for script in ("build_adjacency_map.py", "build_embedding_index.py", "train_mlp_scorer.py",
                   "download_wikipedia_dumps.py"):
        assert script in out
    assert "onlarca GB" in out          # indirme boyutu uyarısı
    assert "Traceback" not in out


def test_only_missing_files_are_listed(find_path, tmp_path, capsys):
    (tmp_path / "graph").mkdir()
    (tmp_path / "graph" / "adjacency_matrix.npz").write_bytes(b"x")
    (tmp_path / "graph" / "page_mappings.pkl").write_bytes(b"x")
    code = find_path.main(["A", "B"] + _dirs(tmp_path))
    out = capsys.readouterr().out
    assert code == 2
    listed = [line for line in out.splitlines() if line.startswith("  - ")]
    assert len(listed) == 3
    assert not any("adjacency_matrix.npz" in line or "page_mappings.pkl" in line for line in listed)


def test_missing_files_as_subprocess_has_no_traceback(tmp_path):
    """Gerçek komut satırı çağrısı; torch import edilmeden önce düzgün çıkmalı."""
    proc = subprocess.run([sys.executable, str(SCRIPT), "A", "B"] + _dirs(tmp_path),
                          capture_output=True, stdin=subprocess.DEVNULL, cwd=str(tmp_path), timeout=60,
                          encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert proc.returncode == 2
    assert "eksik" in proc.stdout
    assert proc.stderr.strip() == ""


def test_resolve_title(find_path):
    pages = {1: "Albert_Einstein", 2: "Banana", 3: "banana"}
    assert find_path.resolve_title(pages, "Banana") == 2
    assert find_path.resolve_title(pages, "banana") == 3
    assert find_path.resolve_title(pages, "Albert Einstein") == 1
    assert find_path.resolve_title(pages, "albert einstein") == 1
    assert find_path.resolve_title(pages, "Yok") is None


@pytest.fixture()
def artifacts(tmp_path, graph, mlp):
    """Projedeki dosya biçimleriyle sentetik artefaktlar (gerçek veri yok)."""
    torch = pytest.importorskip("torch")
    (tmp_path / "graph").mkdir()
    (tmp_path / "emb").mkdir()
    (tmp_path / "ckpt").mkdir()
    save_npz(tmp_path / "graph" / "adjacency_matrix.npz", graph.adjacency_matrix)
    with open(tmp_path / "graph" / "page_mappings.pkl", "wb") as f:
        pickle.dump(graph.page_mappings, f)
    stats = {k: v for k, v in graph.graph_stats.items() if k != "in_degrees"}   # gerçek hattaki gibi:
    np.save(tmp_path / "graph" / "in_degrees.npy",                              # dizi ayrı dosyada
            np.array(graph.graph_stats["in_degrees"], dtype=np.int32))
    (tmp_path / "graph" / "graph_statistics.json").write_text(json.dumps(stats), encoding="utf-8")
    np.save(tmp_path / "emb" / "embeddings.npy", graph.embeddings)
    torch.save({"model_state_dict": mlp.state_dict()}, tmp_path / "ckpt" / "model.pt")
    return tmp_path


def test_end_to_end_on_synthetic_artifacts(find_path, artifacts, graph, capsys):
    s = 0
    t = int(graph.adjacency_matrix[int(graph.adjacency_matrix[s].indices[0])].indices[0])
    assert bfs_distances(graph.adjacency_matrix, s)[t] in (1, 2)
    code = find_path.main([f"Sayfa_{s}", f"sayfa {t}", "--inlinks", "1", "--beam-width", "3"]
                          + _dirs(artifacts))
    out = capsys.readouterr().out
    assert code == find_path.EXIT_FOUND
    titles = out.splitlines()[0].split(" → ")
    assert titles[0] == f"Sayfa_{s}" and titles[-1] == f"Sayfa_{t}"
    title_to_id = {v: k for k, v in graph.page_mappings["pages"].items()}
    assert is_valid_path(graph, [title_to_id[x] for x in titles])
    assert "bağlantı" in out


def test_unknown_title_and_unreachable_target(find_path, artifacts, graph, capsys):
    assert find_path.main(["Sayfa_0", "Böyle Sayfa Yok"] + _dirs(artifacts)) == find_path.EXIT_UNKNOWN_PAGE
    assert "grafta yok" in capsys.readouterr().out
    isolated = f"Sayfa_{graph.n_pages - 1}"
    code = find_path.main(["Sayfa_0", isolated, "--max-depth", "4"] + _dirs(artifacts))
    assert code == find_path.EXIT_NOT_FOUND
    assert "Yol bulunamadı" in capsys.readouterr().out
