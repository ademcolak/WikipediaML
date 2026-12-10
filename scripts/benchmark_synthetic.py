#!/usr/bin/env python3
"""
Sentetik graf üzerinde küçük karşılaştırma.

Gerçek veri, ağ ya da eğitilmiş model GEREKTİRMEZ: ``core.synthetic`` ile seed'li
küçük bir graf kurar ve aynı sabit çift setinde şu yöntemleri karşılaştırır:

  - BFS optimum          : en kısa yol (üst sınır)
  - Kosinüs-greedy       : her adımda hedefe kosinüsçe en yakın komşuya git
  - Hub-greedy           : her adımda gelen bağlantısı en çok olan komşuya git
  - Beam                 : mevcut BeamSearchNavigator (hibrit skor)
  - Beam + in-link (1)   : hedefe 1 adım uzaktaki sayfa kümesiyle kesin tamamlama
  - Beam + in-link (2)   : 1 ve 2 adım uzaktaki kümelerle

UYARI: Graf yapay, embedding'ler rastgele ve MLP EĞİTİLMEMİŞTİR. Buradaki sayılar
gerçek Wikipedia performansını GÖSTERMEZ; yalnız arama mantığının göreli
davranışını (ör. in-link'in aynı beam genişliğinde ne kazandırdığını) gösterir.

Kullanım:
    python scripts/benchmark_synthetic.py
    python scripts/benchmark_synthetic.py --n-pages 1000 --n-pairs 500 --beam-width 5
"""

import argparse
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.benchmark import (TABLE_NOTE, cosine_greedy, format_table, hub_greedy,  # noqa: E402
                            sample_pairs, shortest_links, summarize)
from core.synthetic import SyntheticGraph, make_synthetic_graph  # noqa: E402

DISCLAIMER = (
    "UYARI: Sentetik graf + rastgele embedding + eğitilmemiş MLP. Bu sayılar gerçek "
    "Wikipedia performansını göstermez."
)


def build_scorer(graph: SyntheticGraph, seed: int, scorer_kind: str):
    """Eğitilmemiş küçük MLP ile HybridScorer (dosya okumaz)."""
    import torch
    from core.hybrid_scorer import HybridScorer
    from models.mlp_scorer import MLPScorer

    torch.manual_seed(seed)
    model = MLPScorer(embedding_dim=graph.embeddings.shape[1], hidden_dims=(32, 16), dropout=0.0)
    with torch.no_grad():
        model.network[-1].bias.fill_(3.0)
    model.eval()
    weights = {} if scorer_kind == "hybrid" else {"alpha": 0.0, "beta": 1.0, "gamma": 0.0}
    return HybridScorer(None, graph.embeddings, graph.graph_stats, device="cpu", model=model, **weights)


def run_benchmark(
    n_pages: int = 500,
    embedding_dim: int = 32,
    n_pairs: int = 300,
    beam_width: int = 3,
    max_depth: int = 10,
    seed: int = 0,
    scorer_kind: str = "hybrid",
) -> List[Dict]:
    """Karşılaştırmayı koş, yöntem başına bir satır (sözlük) döndür."""
    from core.beam_search import BeamSearchNavigator

    graph = make_synthetic_graph(n_pages=n_pages, embedding_dim=embedding_dim, seed=seed)
    pairs = sample_pairs(n_pages, n_pairs, seed + 1)
    scorer = build_scorer(graph, seed, scorer_kind)
    i2p = graph.page_mappings['index_to_page_id']

    t0 = time.perf_counter()
    optimum = shortest_links(graph.adjacency_matrix, pairs, max_depth)
    bfs_seconds = time.perf_counter() - t0

    def beam(**kw) -> Callable[[int, int], Tuple[Optional[List[int]], int]]:
        nav = BeamSearchNavigator(graph.adjacency_matrix, graph.page_mappings, scorer,
                                  beam_width=beam_width, max_depth=max_depth, **kw)

        def run(s, t):
            path, stats = nav.search_with_stats(i2p[s], i2p[t])
            return path, stats['nodes_expanded']
        return run

    adj, in_degrees = graph.adjacency_matrix, np.asarray(graph.graph_stats['in_degrees'])
    scorer_label = "hibrit, eğitilmemiş MLP" if scorer_kind == "hybrid" else "yalnız kosinüs"
    methods: List[Tuple[str, Callable]] = [
        ("Kosinüs-greedy", lambda s, t: cosine_greedy(adj, graph.embeddings, s, t, max_depth)),
        ("Hub-greedy", lambda s, t: hub_greedy(adj, in_degrees, s, t, max_depth)),
        (f"Beam k={beam_width} ({scorer_label})", beam()),
        (f"Beam k={beam_width} + in-link 1 adım", beam(use_inlinks=True, inlink_hops=1)),
        (f"Beam k={beam_width} + in-link 2 adım", beam(use_inlinks=True, inlink_hops=2)),
    ]

    rows = [summarize("BFS optimum (üst sınır)", optimum, optimum, [None] * len(pairs), bfs_seconds)]
    for name, fn in methods:
        t0 = time.perf_counter()
        results = [fn(s, t) for s, t in pairs]
        seconds = time.perf_counter() - t0
        rows.append(summarize(name, [len(p) - 1 if p is not None else -1 for p, _ in results],
                              optimum, [e for _, e in results], seconds))
    return rows


def _safe_stdout() -> None:
    """Windows konsolu (cp125x) ✓/→ gibi karakterleri basamazsa çökmesin."""
    try:
        sys.stdout.reconfigure(errors="replace")  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        pass


def main(argv=None) -> int:
    _safe_stdout()
    parser = argparse.ArgumentParser(
        description="Sentetik grafta arama yöntemlerini karşılaştır (gerçek veri gerekmez)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--n-pages", type=int, default=500)
    parser.add_argument("--embedding-dim", type=int, default=32)
    parser.add_argument("--n-pairs", type=int, default=300)
    parser.add_argument("--beam-width", type=int, default=3)
    parser.add_argument("--max-depth", type=int, default=10)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--scorer", choices=["hybrid", "cosine"], default="hybrid",
                        help="hybrid: varsayılan ağırlıklar + eğitilmemiş MLP; cosine: yalnız kosinüs")
    args = parser.parse_args(argv)

    try:
        import torch  # noqa: F401
    except ImportError:
        print("✗ torch kurulu değil. Kurulum: pip install -r requirements.txt")
        return 1

    rows = run_benchmark(
        n_pages=args.n_pages, embedding_dim=args.embedding_dim, n_pairs=args.n_pairs,
        beam_width=args.beam_width, max_depth=args.max_depth, seed=args.seed,
        scorer_kind=args.scorer,
    )
    print(f"Sentetik karşılaştırma: {args.n_pages} sayfa, {args.n_pairs} rastgele çift, "
          f"beam={args.beam_width}, max_depth={args.max_depth}, seed={args.seed}")
    print(DISCLAIMER)
    print()
    print(format_table(rows))
    print()
    print(TABLE_NOTE)
    print(DISCLAIMER)
    return 0


if __name__ == "__main__":
    sys.exit(main())
