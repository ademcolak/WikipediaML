"""
Karşılaştırmaların ortak parçaları: sabit çift seti, baseline yürüyüşleri, özet satırı, tablo.

``scripts/benchmark_navigator.py`` (gerçek artefaktlar) ve ``scripts/benchmark_synthetic.py``
(sentetik graf) aynı kodu kullanır. Buradaki her şey graf İNDEKSLERİ ile çalışır; sayfa
kimliği çevirisi çağıranın işidir.
"""
import json
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

Pair = Tuple[int, int]


def sample_pairs(n_pages: int, n_pairs: int, seed: int) -> List[Pair]:
    """Seed'li, sabit rastgele-rastgele (başlangıç, hedef) indeks çiftleri."""
    rng = np.random.default_rng(seed)
    return [tuple(int(x) for x in rng.choice(n_pages, 2, replace=False)) for _ in range(n_pairs)]


def save_pairs(path: Path, seed: int, n_pairs: int, sets: Dict[str, Sequence[Pair]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"seed": seed, "n_pairs": n_pairs, "sets": {k: [list(p) for p in v] for k, v in sets.items()}}
    path.write_text(json.dumps(data), encoding="utf-8")


def load_pairs(path: Path, seed: int, n_pairs: int) -> Dict[str, List[Pair]]:
    """Kayıtlı çift setlerini oku; istenen seed/n ile üretilmemişse sessizce kullanma."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if (data["seed"], data["n_pairs"]) != (seed, n_pairs):
        raise ValueError(
            f"{path}: seed={data['seed']}, n_pairs={data['n_pairs']} ile üretilmiş; "
            f"istenen seed={seed}, n_pairs={n_pairs}. Başka bir --pairs-file verin ya da dosyayı silin.")
    return {k: [tuple(p) for p in v] for k, v in data["sets"].items()}


def shortest_links(adjacency, pairs: Sequence[Pair], max_depth: int) -> Tuple[List[int], List[float]]:
    """Her çift için en kısa yolun bağlantı sayısı (yol yok ya da > max_depth: -1) ve arama süresi.

    Eğitim etiketlerini de üreten, testli çift yönlü BFS'i kullanır; grafın devriğini
    bellekte kurar (çağrı bitince bırakılır). Süreler devrik kurulumunu içermez.
    """
    import time
    from scripts import generate_training_data as gtd

    saved = gtd.SHARED_MATRIX_FWD, gtd.SHARED_MATRIX_BWD
    gtd.SHARED_MATRIX_FWD, gtd.SHARED_MATRIX_BWD = adjacency, adjacency.transpose().tocsr()
    try:
        links, seconds = [], []
        for s, t in pairs:
            t0 = time.perf_counter()
            links.append(gtd.bidirectional_bfs(s, t, max_depth))
            seconds.append(time.perf_counter() - t0)
        return links, seconds
    finally:
        gtd.SHARED_MATRIX_FWD, gtd.SHARED_MATRIX_BWD = saved


def greedy_walk(adjacency, start: int, target: int, max_depth: int,
                score: Callable[[np.ndarray], np.ndarray]) -> Tuple[Optional[List[int]], int]:
    """Geri dönüşsüz açgözlü yürüyüş: ziyaret edilmemiş komşulardan skoru en yüksek olana git.

    Dönüş: (yol ya da None, genişletilen düğüm sayısı).
    """
    indptr, indices = adjacency.indptr, adjacency.indices
    path, visited, current = [start], {start}, start
    for expanded in range(1, max_depth + 1):
        neighbors = indices[indptr[current]:indptr[current + 1]]
        if (neighbors == target).any():
            return path + [target], expanded
        fresh = np.array([n for n in neighbors.tolist() if n not in visited], dtype=np.int64)
        if len(fresh) == 0:
            return None, expanded
        current = int(fresh[np.argmax(score(fresh))])
        visited.add(current)
        path.append(current)
    return None, max_depth


def cosine_greedy(adjacency, embeddings, start: int, target: int, max_depth: int):
    """Hedefe embedding'i en benzer komşu (embedding'ler normalize varsayılır)."""
    return greedy_walk(adjacency, start, target, max_depth, lambda c: embeddings[c] @ embeddings[target])


def hub_greedy(adjacency, in_degrees, start: int, target: int, max_depth: int):
    """Gelen bağlantısı en çok olan komşu (hedefe bakmaz)."""
    return greedy_walk(adjacency, start, target, max_depth, lambda c: in_degrees[c])


def summarize(method: str, links: Sequence[int], optimum: Sequence[int],
              expanded: Sequence[Optional[int]], seconds: float) -> Dict:
    """Yöntem başına tablo satırı. ``links``: çift başına bağlantı sayısı, bulunamadıysa -1.

    Başarı ve genişletilen düğüm tüm çiftler üzerinden; ortalama bağlantı ve yol/optimum
    yalnız bulunan yollar üzerinden.
    """
    found = [l for l in links if l >= 0]
    ratios = [l / o for l, o in zip(links, optimum) if l >= 0 and o > 0]
    counted = [e for e in expanded if e is not None]
    mean = lambda xs: float(np.mean(xs)) if xs else float("nan")
    return {
        "method": method,
        "n_pairs": len(links),
        "success_rate": 100.0 * len(found) / len(links),
        "avg_links": mean(found),
        "avg_ratio": mean(ratios),
        "avg_expanded": mean(counted) if counted else None,   # BFS satırında ölçülmez
        "seconds": seconds,
    }


def format_table(rows: Sequence[Dict]) -> str:
    """Markdown tablo (konsolda da okunur)."""
    num = lambda x, fmt: "-" if x is None or x != x else format(x, fmt)   # None/nan -> "-"
    lines = ["| Yöntem | Başarı % | Ort. bağlantı | Yol/optimum | Genişletilen düğüm | Süre (ms/çift) |",
             "|---|---:|---:|---:|---:|---:|"]
    for r in rows:
        lines.append(f"| {r['method']} | {r['success_rate']:.1f} | {num(r['avg_links'], '.2f')} | "
                     f"{num(r['avg_ratio'], '.2f')} | {num(r['avg_expanded'], '.1f')} | "
                     f"{1000 * r['seconds'] / r['n_pairs']:.2f} |")
    return "\n".join(lines)


TABLE_NOTE = ("Başarı % ve genişletilen düğüm tüm çiftler üzerinden; ort. bağlantı ve yol/optimum "
              "yalnız bulunan yollar üzerinden. BFS satırı üst sınırdır (yolu olan çiftlerin oranı).")
