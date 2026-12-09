"""in_degrees.npy gidiş-dönüşü: gerçek AdjacencyMapBuilder sentetik grafla tmp_path içinde çalışır."""
import json

import numpy as np
import pytest

from scripts.build_adjacency_map import AdjacencyMapBuilder


def test_built_graph_feeds_hub_score(tmp_path, graph, mlp, capsys):
    """build_adjacency_map çıktısı -> load_hybrid_scorer: hub bileşeni canlı."""
    torch = pytest.importorskip("torch")
    from core.hybrid_scorer import load_hybrid_scorer

    cleaned, graph_dir, emb_dir = tmp_path / "cleaned", tmp_path / "graph", tmp_path / "emb"
    cleaned.mkdir()
    emb_dir.mkdir()
    idx_to_id = graph.page_mappings["index_to_page_id"]
    adj = graph.adjacency_matrix
    (cleaned / "pages.json").write_text(json.dumps(graph.page_mappings["pages"]), encoding="utf-8")
    (cleaned / "links.json").write_text(json.dumps(
        {str(idx_to_id[i]): [idx_to_id[int(j)] for j in adj[i].indices] for i in range(graph.n_pages)}
    ), encoding="utf-8")

    builder = AdjacencyMapBuilder(cleaned)
    builder.load_cleaned_data()
    built = builder.build_csr_matrix()
    builder.save_adjacency_map(built, builder.calculate_statistics(built), graph_dir)
    assert (built != adj).nnz == 0

    stats = json.loads((graph_dir / "graph_statistics.json").read_text(encoding="utf-8"))
    assert "in_degrees" not in stats         # JSON küçük kalır; dizi ayrı dosyada
    saved = np.load(graph_dir / "in_degrees.npy")
    assert saved.dtype == np.int32 and saved.shape == (graph.n_pages,)

    np.save(emb_dir / "embeddings.npy", graph.embeddings)
    torch.save({"model_state_dict": mlp.state_dict()}, tmp_path / "model.pt")
    kw = dict(device="cpu", alpha=0.0, beta=0.0, gamma=1.0)
    scorer = load_hybrid_scorer(tmp_path / "model.pt", emb_dir, graph_dir, **kw)

    in_deg = np.asarray(adj.sum(axis=0)).ravel()
    assert np.allclose(scorer.hub_scores, in_deg / in_deg.max())
    top, isolated = int(in_deg.argmax()), graph.n_pages - 1
    # yalnız gamma: skor = 1 - hub; en çok bağlantı alan sayfa en iyi (0), izole en kötü (1)
    scores = scorer.score_candidates_array(0, 50, [top, isolated])
    assert scores[0] == pytest.approx(0.0) and scores[1] == pytest.approx(1.0)

    # in_degrees.npy olmayan eski graf: hub kapalı ve bu görünür şekilde söylenir
    (graph_dir / "in_degrees.npy").unlink()
    capsys.readouterr()
    assert load_hybrid_scorer(tmp_path / "model.pt", emb_dir, graph_dir, **kw).hub_scores is None
    assert "in_degrees.npy not found" in capsys.readouterr().err
