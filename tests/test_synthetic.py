import numpy as np

from core.synthetic import bfs_distances, make_synthetic_graph


def test_shapes_and_mappings(graph):
    n = graph.n_pages
    assert graph.adjacency_matrix.shape == (n, n)
    assert graph.embeddings.shape[0] == n
    m = graph.page_mappings
    assert set(m) >= {"pages", "page_id_to_index", "index_to_page_id"}
    assert len(m["pages"]) == n
    for idx in (0, 17, n - 1):
        pid = m["index_to_page_id"][idx]
        assert pid != idx  # kimlik ve indeks bilerek farklı
        assert m["page_id_to_index"][pid] == idx
        assert isinstance(m["pages"][pid], str)


def test_embeddings_normalized(graph):
    norms = np.linalg.norm(graph.embeddings, axis=1)
    assert np.allclose(norms, 1.0, atol=1e-5)


def test_seed_determinism():
    a = make_synthetic_graph(n_pages=80, embedding_dim=8, seed=3)
    b = make_synthetic_graph(n_pages=80, embedding_dim=8, seed=3)
    c = make_synthetic_graph(n_pages=80, embedding_dim=8, seed=4)
    assert (a.adjacency_matrix != b.adjacency_matrix).nnz == 0
    assert np.array_equal(a.embeddings, b.embeddings)
    assert (a.adjacency_matrix != c.adjacency_matrix).nnz > 0


def test_no_self_loops_and_special_nodes(graph):
    adj = graph.adjacency_matrix
    n = graph.n_pages
    assert adj.diagonal().sum() == 0
    in_deg = np.asarray(adj.sum(axis=0)).ravel()
    out_deg = np.asarray(adj.sum(axis=1)).ravel()
    # son düğüm izole
    assert in_deg[n - 1] == 0 and out_deg[n - 1] == 0
    # ondan önceki iki düğüm: çıkış var, giriş yok
    assert (in_deg[n - 3:n - 1] == 0).all() and (out_deg[n - 3:n - 1] > 0).all()
    assert graph.graph_stats["in_degrees"] == in_deg.tolist()


def test_reference_bfs_on_tiny_chain():
    from scipy.sparse import csr_matrix

    # 0 -> 1 -> 2 -> 3, 0 -> 2 ; 4 kopuk
    rows, cols = [0, 1, 2, 0], [1, 2, 3, 2]
    adj = csr_matrix((np.ones(4), (rows, cols)), shape=(5, 5))
    assert bfs_distances(adj, 0).tolist() == [0, 1, 1, 2, -1]
    assert bfs_distances(adj, 3).tolist() == [-1, -1, -1, 0, -1]
