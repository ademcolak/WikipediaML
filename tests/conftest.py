"""
Ortak test fixture'ları.

Hiçbir test gerçek Wikipedia verisine, ağa ya da diskteki artefaktlara ihtiyaç
duymaz: her şey ``core.synthetic`` ile kurulan birkaç yüz düğümlü seed'li graf,
rastgele normalize embedding'ler ve EĞİTİLMEMİŞ küçük bir MLP üzerinde çalışır.
"""
import json
import pickle

import numpy as np
import pytest
from scipy.sparse import save_npz

from core.synthetic import make_synthetic_graph

EMBEDDING_DIM = 32
N_PAGES = 300


@pytest.fixture(scope="session")
def graph():
    """300 düğümlü sentetik yönlü graf (son düğüm izole, ondan önceki 2 düğüm kaynaksız)."""
    return make_synthetic_graph(n_pages=N_PAGES, embedding_dim=EMBEDDING_DIM, seed=0)


@pytest.fixture(scope="session")
def mlp():
    """Eğitilmemiş, deterministik küçük MLPScorer (eval kipinde)."""
    torch = pytest.importorskip("torch")
    from models.mlp_scorer import MLPScorer

    torch.manual_seed(0)
    model = MLPScorer(embedding_dim=EMBEDDING_DIM, hidden_dims=(16, 8), dropout=0.0)
    # Xavier + sıfır bias ile son katman çıktısı sıklıkla ReLU'da sıfırlanır; skorların
    # adaydan adaya değişmesi için son bias'ı pozitif yap.
    with torch.no_grad():
        model.network[-1].bias.fill_(3.0)
    model.eval()
    return model


@pytest.fixture(scope="session")
def scorer(graph, mlp):
    """Dosya okumadan kurulan HybridScorer."""
    from core.hybrid_scorer import HybridScorer

    return HybridScorer(
        model_path=None,
        embeddings=graph.embeddings,
        graph_stats=graph.graph_stats,
        device="cpu",
        model=mlp,
    )


@pytest.fixture()
def make_navigator(graph, scorer):
    """BeamSearchNavigator üreten fabrika (parametreler testten verilir)."""
    from core.beam_search import BeamSearchNavigator

    def _make(**kwargs):
        kwargs.setdefault("beam_width", 5)
        kwargs.setdefault("max_depth", 10)
        kwargs.setdefault("hybrid_scorer", scorer)
        return BeamSearchNavigator(
            adjacency_matrix=graph.adjacency_matrix,
            page_mappings=graph.page_mappings,
            **kwargs,
        )

    return _make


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
