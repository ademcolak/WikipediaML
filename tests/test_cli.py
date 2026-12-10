"""``python -m wikipediaml path A B``: scripts/find_path.py'ye ince sarmalayıcı."""
import os
import subprocess
import sys
from pathlib import Path

from core.synthetic import is_valid_path
from wikipediaml.__main__ import main

ROOT = Path(__file__).resolve().parent.parent


def _dirs(base):
    return ["--graph-dir", str(base / "graph"), "--embeddings-dir", str(base / "emb"),
            "--model-path", str(base / "ckpt" / "model.pt")]


def test_missing_files_as_module_exits_cleanly(tmp_path):
    proc = subprocess.run([sys.executable, "-m", "wikipediaml", "path", "A", "B"] + _dirs(tmp_path),
                          capture_output=True, stdin=subprocess.DEVNULL, cwd=str(ROOT), timeout=60,
                          encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert proc.returncode == 2
    assert "eksik" in proc.stdout and "adjacency_matrix.npz" in proc.stdout
    assert proc.stderr.strip() == ""


def test_path_on_synthetic_artifacts(artifacts, graph, capsys):
    s = 0
    t = int(graph.adjacency_matrix[int(graph.adjacency_matrix[s].indices[0])].indices[0])
    assert main(["path", f"Sayfa_{s}", f"Sayfa_{t}", "--inlinks", "1"] + _dirs(artifacts)) == 0
    titles = capsys.readouterr().out.splitlines()[0].split(" → ")
    title_to_id = {v: k for k, v in graph.page_mappings["pages"].items()}
    assert titles[0] == f"Sayfa_{s}" and titles[-1] == f"Sayfa_{t}"
    assert is_valid_path(graph, [title_to_id[x] for x in titles])


def test_usage_without_subcommand(capsys):
    assert main([]) == 2
    assert main(["yol", "A", "B"]) == 2
    assert "python -m wikipediaml path" in capsys.readouterr().err
