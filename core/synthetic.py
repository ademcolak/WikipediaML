#!/usr/bin/env python3
"""
Sentetik graf üretici (testler ve küçük karşılaştırmalar için).

Gerçek Wikipedia verisi olmadan arama/skorlama mantığını sınamak için, projedeki
dosya biçimleriyle aynı yapıda (CSR ``adjacency_matrix``, ``page_mappings`` sözlüğü,
normalize embedding matrisi, ``graph_stats``) küçük bir yönlü graf kurar.

Kenarların bir kısmı embedding uzayında yakın düğümlere gider; böylece kosinüs
benzerliği zayıf ama gerçek bir sinyal taşır (Wikipedia'daki "ilgili sayfalar
birbirine bağlanır" varsayımının kaba bir taklidi). Buradan çıkan sayılar gerçek
Wikipedia performansını GÖSTERMEZ.
"""

from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional

import numpy as np
from scipy.sparse import csr_matrix


@dataclass
class SyntheticGraph:
    """Sentetik grafın tüm parçaları (projedeki artefaktlarla aynı biçimde)."""
    adjacency_matrix: csr_matrix
    page_mappings: dict
    embeddings: np.ndarray
    graph_stats: dict

    @property
    def n_pages(self) -> int:
        return self.adjacency_matrix.shape[0]

    def page_id(self, idx: int) -> int:
        return self.page_mappings['index_to_page_id'][int(idx)]


def build_page_mappings(n_pages: int, id_offset: int = 1000, id_step: int = 7) -> dict:
    """``build_adjacency_map.py`` çıktısıyla aynı anahtarlara sahip eşleme sözlüğü.

    Sayfa kimlikleri bilerek indekslerden farklı seçilir (id = offset + step * idx);
    böylece kimlik/indeks karıştıran hatalar testte ortaya çıkar.
    """
    index_to_page_id = {i: id_offset + id_step * i for i in range(n_pages)}
    page_id_to_index = {pid: i for i, pid in index_to_page_id.items()}
    pages = {pid: f"Sayfa_{i}" for i, pid in index_to_page_id.items()}
    return {
        'pages': pages,
        'page_id_to_index': page_id_to_index,
        'index_to_page_id': index_to_page_id,
        'pages_fingerprint': None,
        'pages_count': n_pages,
    }


def build_graph_stats(adjacency_matrix: csr_matrix, include_in_degrees: bool = True) -> dict:
    """Graf istatistikleri. ``in_degrees`` HybridScorer'ın hub bileşeni içindir."""
    in_degrees = np.asarray(adjacency_matrix.sum(axis=0)).ravel()
    out_degrees = np.asarray(adjacency_matrix.sum(axis=1)).ravel()
    stats = {
        'total_pages': int(adjacency_matrix.shape[0]),
        'total_edges': int(adjacency_matrix.nnz),
        'avg_out_degree': float(out_degrees.mean()),
        'avg_in_degree': float(in_degrees.mean()),
        'max_in_degree': int(in_degrees.max()),
    }
    if include_in_degrees:
        stats['in_degrees'] = [int(x) for x in in_degrees]
    return stats


def make_synthetic_graph(
    n_pages: int = 300,
    embedding_dim: int = 32,
    seed: int = 0,
    min_out: int = 2,
    max_out: int = 8,
    local_fraction: float = 0.5,
    n_nearest: int = 20,
    n_isolated: int = 1,
    n_sources: int = 2,
) -> SyntheticGraph:
    """Seed'li sentetik yönlü graf kur.

    Args:
        n_pages: Düğüm sayısı.
        embedding_dim: Embedding boyutu.
        seed: Rastgelelik tohumu (aynı seed aynı grafı verir).
        min_out, max_out: Düğüm başına çıkış derecesi aralığı (kapalı aralık).
        local_fraction: Kenarların embedding'e göre en yakın ``n_nearest`` düğümden
            seçilen payı; kalanı tümüyle rastgeledir.
        n_isolated: Son ``n_isolated`` düğümün hiç giren/çıkan kenarı yoktur
            (ulaşılamaz çift testleri için).
        n_sources: İzole düğümlerden önceki ``n_sources`` düğümün çıkışı vardır ama
            hiç giren kenarı yoktur (hedef olarak ulaşılamaz).
    """
    if n_pages < n_isolated + n_sources + 10:
        raise ValueError("n_pages çok küçük")
    rng = np.random.default_rng(seed)

    embeddings = rng.standard_normal((n_pages, embedding_dim)).astype(np.float32)
    embeddings /= np.linalg.norm(embeddings, axis=1, keepdims=True)

    n_linkable = n_pages - n_isolated - n_sources   # kenar hedefi olabilen düğümler
    n_active = n_pages - n_isolated                 # çıkış kenarı olan düğümler

    sims = embeddings[:n_active] @ embeddings[:n_linkable].T
    rows: List[int] = []
    cols: List[int] = []
    for i in range(n_active):
        k = int(rng.integers(min_out, max_out + 1))
        n_local = int(round(k * local_fraction))
        order = np.argsort(-sims[i])
        nearest = order[order != i][:n_nearest]
        chosen = set(rng.choice(nearest, size=min(n_local, len(nearest)), replace=False).tolist())
        while len(chosen) < k:
            j = int(rng.integers(0, n_linkable))
            if j != i:
                chosen.add(j)
        for j in sorted(chosen):
            rows.append(i)
            cols.append(j)

    data = np.ones(len(rows), dtype=np.int8)
    adjacency = csr_matrix((data, (rows, cols)), shape=(n_pages, n_pages))
    adjacency.sum_duplicates()
    adjacency.sort_indices()

    return SyntheticGraph(
        adjacency_matrix=adjacency,
        page_mappings=build_page_mappings(n_pages),
        embeddings=embeddings,
        graph_stats=build_graph_stats(adjacency),
    )


def bfs_distances(adjacency_matrix: csr_matrix, source_idx: int) -> np.ndarray:
    """Tek kaynaktan tüm düğümlere en kısa yol uzunluğu (ulaşılamayan: -1).

    Bilerek en yalın haliyle yazıldı; testlerde ve karşılaştırmada referans olarak
    kullanılır.
    """
    indptr, indices = adjacency_matrix.indptr, adjacency_matrix.indices
    dist = np.full(adjacency_matrix.shape[0], -1, dtype=np.int64)
    dist[source_idx] = 0
    queue = deque([int(source_idx)])
    while queue:
        u = queue.popleft()
        for v in indices[indptr[u]:indptr[u + 1]]:
            if dist[v] < 0:
                dist[v] = dist[u] + 1
                queue.append(int(v))
    return dist


def is_valid_path(graph: SyntheticGraph, path_ids: Optional[List[int]]) -> bool:
    """Yol (sayfa kimlikleri) gerçekten ardışık kenarlardan mı oluşuyor?"""
    if not path_ids:
        return False
    p2i: Dict[int, int] = graph.page_mappings['page_id_to_index']
    idx = [p2i[p] for p in path_ids]
    return all(graph.adjacency_matrix[a, b] != 0 for a, b in zip(idx, idx[1:]))
