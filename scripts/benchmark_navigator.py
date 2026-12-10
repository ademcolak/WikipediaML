#!/usr/bin/env python3
"""
Gerçek artefaktlar üzerinde karşılaştırma tablosu (plan Aşama 1).

    python scripts/benchmark_navigator.py

Aynı sabit çift setinde BFS optimum (üst sınır), kosinüs-greedy, hub-greedy ve MLP'li
aramayı karşılaştırır; tabloyu ``results/benchmark_<tarih>.md`` dosyasına yazar.

Çift seti ilk koşuda seed ile üretilip ``results/pairs_seed<seed>_n<n>.json`` dosyasına
yazılır, sonraki koşular aynı dosyayı okur: koşular birbiriyle karşılaştırılabilir.
İki set ayrı raporlanır: rastgele-rastgele çiftler ve (dosya varsa) eğitim verisindeki çiftler.

Yalnız YERELDE üretilmiş graf/embedding/model dosyalarıyla çalışır; hiçbir şey indirmez.
Çıkış kodları: 0 tablo yazıldı, 2 gerekli dosya eksik ya da çift dosyası bu grafla uyuşmuyor.
"""

import argparse
import concurrent.futures
import json
import multiprocessing
import pickle
import random
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
from tqdm import tqdm

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from core.benchmark import (TABLE_NOTE, Pair, cosine_greedy, format_table, hub_greedy,  # noqa: E402
                            load_pairs, sample_pairs, save_pairs, shortest_links, summarize)
from scripts.find_path import PIPELINE_HELP, _safe_stdout, find_missing  # noqa: E402

SET_TITLES = {
    "random": "Rastgele-rastgele çiftler",
    "training": "Eğitim verisindeki çiftler (model bu çiftleri eğitimde görmüş olabilir)",
}

# İşçi sürecin durumu: yöntem anahtarı -> fn(başlangıç kimliği, hedef kimliği) -> (yol, genişletilen)
METHODS: Optional[Dict[str, Callable]] = None


def method_labels(navigator_type: str, beam_width: int, inlinks: int) -> Dict[str, str]:
    """Tablo sırasıyla yöntem anahtarı -> satır adı (BFS satırı ayrıca eklenir)."""
    labels = {"cosine": "Kosinüs-greedy", "hub": "Hub-greedy"}
    if navigator_type == "advanced":
        labels["mlp"] = "Advanced (MLP hibrit; genişletilen = ziyaret edilen)"
    else:
        labels["mlp"] = f"Beam k={beam_width} (MLP hibrit)"
        for hops in range(1, inlinks + 1):
            labels[f"inlink{hops}"] = f"Beam k={beam_width} + in-link {hops} adım"
    return labels


def init_worker(
    navigator_type: str,
    graph_dir: Path,
    model_path: Path,
    embeddings_dir: Path,
    beam_width: int,
    max_depth: int,
    scorer_kwargs: Dict,
    inlinks: int = 0,
):
    """Graf, embedding ve modeli bir kez yükle; bütün yöntemler aynı kopyayı kullanır."""
    global METHODS
    from core.beam_search import BeamSearchNavigator, load_beam_search_navigator

    nav = load_beam_search_navigator(
        graph_dir=graph_dir, model_path=model_path, embeddings_dir=embeddings_dir,
        beam_width=beam_width, max_depth=max_depth, **scorer_kwargs)
    adj, scorer, p2i = nav.adjacency_matrix, nav.hybrid_scorer, nav.page_id_to_index
    mappings = {"pages": nav.pages, "page_id_to_index": p2i, "index_to_page_id": nav.index_to_page_id}
    in_degrees = np.bincount(adj.indices, minlength=adj.shape[0])

    def with_stats(navigator, key):
        def run(s, t):
            path, stats = navigator.search_with_stats(s, t)
            return path, stats[key]
        return run

    METHODS = {
        "cosine": lambda s, t: cosine_greedy(adj, scorer.embeddings, p2i[s], p2i[t], max_depth),
        "hub": lambda s, t: hub_greedy(adj, in_degrees, p2i[s], p2i[t], max_depth),
    }
    if navigator_type == "advanced":
        from core.advanced_navigator import AdvancedNavigator
        METHODS["mlp"] = with_stats(
            AdvancedNavigator(adj, mappings, scorer, max_depth=max_depth, tabu_size=50, backtrack_limit=3),
            "nodes_visited")
    else:
        METHODS["mlp"] = with_stats(nav, "nodes_expanded")
        for hops in range(1, inlinks + 1):
            METHODS[f"inlink{hops}"] = with_stats(
                BeamSearchNavigator(adj, mappings, scorer, beam_width=beam_width, max_depth=max_depth,
                                    use_inlinks=True, inlink_hops=hops),
                "nodes_expanded")


def run_single_test(task: Tuple[str, int, int]) -> Tuple[int, int, float]:
    """Tek (yöntem, başlangıç, hedef) koşusu: (bağlantı sayısı ya da -1, genişletilen, saniye)."""
    method, start_id, target_id = task
    t0 = time.perf_counter()
    path, expanded = METHODS[method](start_id, target_id)
    return (len(path) - 1 if path else -1), expanded, time.perf_counter() - t0


def run_tasks(tasks: List[Tuple[str, int, int]], n_workers: int, initargs: tuple) -> List[Tuple[int, int, float]]:
    """Görevleri sırayı koruyarak koş. Tek işçide havuz açılmaz (süre ölçümü için varsayılan)."""
    if n_workers <= 1:
        init_worker(*initargs)
        return [run_single_test(t) for t in tqdm(tasks, desc="Benchmark")]
    # Always spawn: forking after the parent has loaded torch deadlocks on Linux, and
    # init_worker loads everything from disk anyway, so fork saves nothing here
    ctx = multiprocessing.get_context('spawn')
    with concurrent.futures.ProcessPoolExecutor(
            max_workers=n_workers, mp_context=ctx, initializer=init_worker, initargs=initargs) as executor:
        return list(tqdm(executor.map(run_single_test, tasks), total=len(tasks), desc="Benchmark"))


def training_pairs(training_file: Path, page_id_to_index: Dict[int, int], n_pairs: int, seed: int) -> List[Pair]:
    """Eğitim verisindeki (başlangıç, hedef) çiftlerinden seed'li örnek. Dosya yoksa boş liste."""
    if not training_file.is_file():
        return []
    with open(training_file, 'r', encoding='utf-8') as f:
        samples = json.load(f)
    unique = list(dict.fromkeys(
        (s['start_page_id'], s['target_page_id']) for s in samples
        if s.get('start_page_id') in page_id_to_index and s.get('target_page_id') in page_id_to_index))
    return random.Random(seed).sample(unique, min(n_pairs, len(unique)))


def get_pair_sets(pairs_file: Path, mappings: Dict, n_pairs: int, seed: int, training_file: Path) -> Dict[str, List[Pair]]:
    """Çift dosyası varsa onu oku, yoksa üretip yaz. Kimlikler sayfa kimliğidir."""
    p2i, i2p = mappings['page_id_to_index'], mappings['index_to_page_id']
    if pairs_file.is_file():
        sets = load_pairs(pairs_file, seed, n_pairs)
        unknown = [p for pairs in sets.values() for pair in pairs for p in pair if p not in p2i]
        if unknown:
            raise ValueError(f"{pairs_file}: {len(unknown)} sayfa kimliği bu grafta yok (ör. {unknown[0]}). "
                             f"Dosya başka bir grafla üretilmiş; başka bir --pairs-file verin ya da dosyayı silin.")
        return sets
    sets = {"random": [(i2p[s], i2p[t]) for s, t in sample_pairs(len(i2p), n_pairs, seed)]}
    from_training = training_pairs(training_file, p2i, n_pairs, seed)
    if from_training:
        sets["training"] = from_training
    save_pairs(pairs_file, seed, n_pairs, sets)
    return sets


def git_commit() -> str:
    try:
        return subprocess.run(["git", "describe", "--always", "--dirty"], cwd=str(REPO_ROOT),
                              capture_output=True, stdin=subprocess.DEVNULL, text=True, timeout=30).stdout.strip() or "bilinmiyor"
    except OSError:
        return "bilinmiyor"


def run_benchmark(args, argv: List[str], pairs_file: Path, sets: Dict[str, List[Pair]],
                  p2i: Dict[int, int]) -> str:
    """Tabloyu üret ve md metnini döndür."""
    from scipy.sparse import load_npz

    graph_dir, embeddings_dir, model_path = Path(args.graph_dir), Path(args.embeddings_dir), Path(args.model_path)

    # BFS optimum ana süreçte: devrik graf yalnız burada ve bir kez kurulur
    adjacency = load_npz(graph_dir / "adjacency_matrix.npz")
    n_pages, n_links = adjacency.shape[0], adjacency.nnz
    links, seconds = shortest_links(
        adjacency, [(p2i[s], p2i[t]) for pairs in sets.values() for s, t in pairs], args.max_depth)
    del adjacency
    optimum, bfs_seconds, offset = {}, {}, 0
    for name, pairs in sets.items():
        optimum[name] = links[offset:offset + len(pairs)]
        bfs_seconds[name] = sum(seconds[offset:offset + len(pairs)])
        offset += len(pairs)

    scorer_kwargs = {k: getattr(args, k) for k in ("alpha", "beta", "gamma") if getattr(args, k) is not None}
    labels = method_labels(args.navigator, args.beam_width, args.inlinks)
    tasks = [(m, s, t) for name, pairs in sets.items() for m in labels for s, t in pairs]
    results = iter(run_tasks(tasks, args.n_workers, (
        args.navigator, graph_dir, model_path, embeddings_dir,
        args.beam_width, args.max_depth, scorer_kwargs, args.inlinks)))

    hub = "açık" if (graph_dir / "in_degrees.npy").is_file() else "KAPALI (in_degrees.npy yok)"
    lines = [
        f"# Benchmark: {datetime.now():%Y-%m-%d %H:%M}",
        "",
        f"- Commit: `{git_commit()}`",
        f"- Komut: `{' '.join(['python scripts/benchmark_navigator.py', *argv])}`",
        f"- Graf: {n_pages:,} sayfa, {n_links:,} bağlantı (`{graph_dir}`); model: `{model_path}`",
        f"- Arama: navigator={args.navigator}, beam_width={args.beam_width}, max_depth={args.max_depth}, "
        f"ağırlıklar: {scorer_kwargs or 'varsayılan'}, hub skoru: {hub}",
        f"- Çift dosyası: `{pairs_file}` (seed={args.seed}, set başına en çok {args.n_pairs} çift)",
        f"- İşçi sayısı: {args.n_workers}" + (" (süre sütunu paralel koşudan etkilenir)" if args.n_workers > 1 else ""),
    ]
    for name, title in SET_TITLES.items():
        lines += ["", f"## {title}", ""]
        if name not in sets:
            lines.append(f"Bu set çift dosyasında yok (dosya üretilirken `{args.training_file}` bulunamadı ya da boştu).")
            continue
        pairs, opt = sets[name], optimum[name]
        rows = [summarize("BFS optimum (üst sınır)", opt, opt, [None] * len(pairs), bfs_seconds[name])]
        for label in labels.values():
            res = [next(results) for _ in pairs]
            rows.append(summarize(label, [r[0] for r in res], opt, [r[1] for r in res], sum(r[2] for r in res)))
        lines += [f"{len(pairs)} çift.", "", format_table(rows)]
    lines += ["", TABLE_NOTE, ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    _safe_stdout()
    parser = argparse.ArgumentParser(
        description="Sabit çift setinde baseline'lar ve MLP'li arama; tablo results/ altına yazılır",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    parser.add_argument("--graph-dir", type=str, default="data/graph")
    parser.add_argument("--embeddings-dir", type=str, default="data/embeddings")
    parser.add_argument("--model-path", type=str, default="models/checkpoints/mlp_scorer_best.pt")
    parser.add_argument("--training-file", type=str, default="data/training/training_samples.json",
                        help="Eğitim verisi seti için kaynak (yoksa o set raporlanmaz)")
    parser.add_argument("--navigator", type=str, default="beam", choices=["beam", "advanced"])
    parser.add_argument("--n-pairs", type=int, default=200, help="Set başına çift sayısı")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--pairs-file", type=str, default=None,
                        help="Çift dosyası (varsayılan: results/pairs_seed<seed>_n<n-pairs>.json); yoksa üretilir")
    parser.add_argument("--output", type=str, default=None,
                        help="Tablo dosyası (varsayılan: results/benchmark_<tarih>_<saat>.md)")
    parser.add_argument("--n-workers", type=int, default=1,
                        help="1'den büyükse süreç havuzu; hızlandırır ama süre sütununu bozar")
    parser.add_argument("--beam-width", type=int, default=10)
    parser.add_argument("--max-depth", type=int, default=20)
    parser.add_argument("--inlinks", type=int, choices=[0, 1, 2], default=0,
                        help="In-link'li beam satırları da eklensin (1 ya da 1 ve 2 adım)")
    parser.add_argument("--alpha", type=float, default=None)
    parser.add_argument("--beta", type=float, default=None)
    parser.add_argument("--gamma", type=float, default=None)
    argv = sys.argv[1:] if argv is None else list(argv)
    args = parser.parse_args(argv)

    missing = find_missing(Path(args.graph_dir), Path(args.embeddings_dir), Path(args.model_path))
    if missing:
        print("✗ Benchmark için gereken dosyalar eksik:")
        for path, how in missing:
            print(f"  - {path}    (üretmek için: {how})")
        print()
        print(PIPELINE_HELP)
        return 2

    pairs_file = Path(args.pairs_file or f"results/pairs_seed{args.seed}_n{args.n_pairs}.json")
    with open(Path(args.graph_dir) / "page_mappings.pkl", 'rb') as f:
        mappings = pickle.load(f)
    try:
        sets = get_pair_sets(pairs_file, mappings, args.n_pairs, args.seed, Path(args.training_file))
    except ValueError as e:   # çift dosyası bu koşuyla ya da bu grafla uyuşmuyor
        print(f"✗ {e}")
        return 2
    report = run_benchmark(args, argv, pairs_file, sets, mappings['page_id_to_index'])

    output = Path(args.output or f"results/benchmark_{datetime.now():%Y-%m-%d_%H%M}.md")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report, encoding="utf-8")
    print(report)
    print(f"✓ Tablo yazıldı: {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
