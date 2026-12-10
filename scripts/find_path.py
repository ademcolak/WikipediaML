#!/usr/bin/env python3
"""
İki Wikipedia sayfası arasında yol bul.

    python scripts/find_path.py "Albert Einstein" "Banana"
    python -m wikipediaml path "Albert Einstein" "Banana"     # aynı şey

Yalnız YERELDE üretilmiş graf/embedding/model dosyalarıyla çalışır; hiçbir şey
indirmez ve Wikipedia'ya istek atmaz. Dosyalar yoksa hangilerinin eksik olduğunu
ve nasıl üretileceğini yazıp çıkar.

Çıkış kodları: 0 yol bulundu, 1 yol bulunamadı, 2 gerekli dosya eksik,
3 sayfa başlığı grafta yok.
"""

import argparse
import pickle
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

EXIT_FOUND = 0
EXIT_NOT_FOUND = 1
EXIT_MISSING_FILES = 2
EXIT_UNKNOWN_PAGE = 3

PIPELINE_HELP = """Üretim sırası (depo kökünden):
  1) python scripts/download_wikipedia_dumps.py   # DİKKAT: tam enwiki dökümü, onlarca GB indirir
  2) python scripts/parse_wikipedia_dumps.py      # küçük deneme: 1 ve 2'ye --wiki simplewiki
  3) python scripts/build_adjacency_map.py        # data/graph/
  4) python scripts/build_embedding_index.py      # data/embeddings/
  5) python scripts/generate_training_data.py     # data/training/
  6) python scripts/train_mlp_scorer.py           # models/checkpoints/
Veri olmadan arama mantığını denemek için: python scripts/benchmark_synthetic.py"""


def required_files(graph_dir: Path, embeddings_dir: Path, model_path: Path) -> List[Tuple[Path, str]]:
    """(dosya, onu üreten komut) listesi."""
    return [
        (graph_dir / "adjacency_matrix.npz", "python scripts/build_adjacency_map.py"),
        (graph_dir / "page_mappings.pkl", "python scripts/build_adjacency_map.py"),
        (graph_dir / "graph_statistics.json", "python scripts/build_adjacency_map.py"),
        (embeddings_dir / "embeddings.npy", "python scripts/build_embedding_index.py"),
        (model_path, "python scripts/train_mlp_scorer.py"),
    ]


def find_missing(graph_dir: Path, embeddings_dir: Path, model_path: Path) -> List[Tuple[Path, str]]:
    """Var olmayan gerekli dosyalar ve üretim komutları."""
    return [(p, how) for p, how in required_files(graph_dir, embeddings_dir, model_path)
            if not p.is_file()]


def resolve_title(pages: Dict[int, str], query: str) -> Optional[int]:
    """Başlıktan sayfa kimliği bul: önce birebir, sonra boşluk/alt çizgi ve harf duyarsız."""
    variants = [query, query.replace(" ", "_"), query.replace("_", " ")]
    by_title = {}
    for page_id, title in pages.items():
        by_title.setdefault(title, page_id)
    for v in variants:
        if v in by_title:
            return by_title[v]
    wanted = {v.casefold() for v in variants}
    for title, page_id in by_title.items():
        if title.casefold() in wanted:
            return page_id
    return None


def _safe_stdout() -> None:
    """Windows konsolu (cp125x) ✓/→ gibi karakterleri basamazsa çökmesin."""
    try:
        sys.stdout.reconfigure(errors="replace")  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        pass


def main(argv=None, prog=None) -> int:
    _safe_stdout()
    parser = argparse.ArgumentParser(
        prog=prog,
        description="İki Wikipedia sayfası arasında yerel graf + model ile yol bul",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("start", help="Başlangıç sayfasının başlığı")
    parser.add_argument("target", help="Hedef sayfanın başlığı")
    parser.add_argument("--graph-dir", type=str, default="data/graph")
    parser.add_argument("--embeddings-dir", type=str, default="data/embeddings")
    parser.add_argument("--model-path", type=str, default="models/checkpoints/mlp_scorer_best.pt")
    parser.add_argument("--beam-width", type=int, default=10)
    parser.add_argument("--max-depth", type=int, default=20)
    parser.add_argument("--inlinks", type=int, choices=[0, 1, 2], default=0,
                        help="Hedefin gelen bağlantılarıyla kesin tamamlama: 0 kapalı, 1 ya da 2 adım "
                             "(grafın devriğini bellekte kurar)")
    parser.add_argument("--verbose", action="store_true", help="Arama adımlarını yazdır")
    args = parser.parse_args(argv)

    graph_dir = Path(args.graph_dir)
    embeddings_dir = Path(args.embeddings_dir)
    model_path = Path(args.model_path)

    missing = find_missing(graph_dir, embeddings_dir, model_path)
    if missing:
        print("✗ Yol aramak için gereken dosyalar eksik:")
        for path, how in missing:
            print(f"  - {path}    (üretmek için: {how})")
        print()
        print(PIPELINE_HELP)
        return EXIT_MISSING_FILES

    # Başlıkları, ağır yüklemelerden (model, embedding) önce doğrula
    with open(graph_dir / "page_mappings.pkl", "rb") as f:
        pages = pickle.load(f)["pages"]

    ids = []
    for label, title in (("Başlangıç", args.start), ("Hedef", args.target)):
        page_id = resolve_title(pages, title)
        if page_id is None:
            print(f"✗ {label} sayfası grafta yok: {title!r}")
            return EXIT_UNKNOWN_PAGE
        ids.append(page_id)

    try:
        from core.beam_search import load_beam_search_navigator
    except ImportError as e:
        print(f"✗ Bağımlılık eksik ({e}). Kurulum: pip install -r requirements.txt")
        return EXIT_MISSING_FILES

    navigator = load_beam_search_navigator(
        graph_dir=graph_dir,
        model_path=model_path,
        embeddings_dir=embeddings_dir,
        beam_width=args.beam_width,
        max_depth=args.max_depth,
        use_inlinks=args.inlinks > 0,
        inlink_hops=max(args.inlinks, 1),
    )
    path, stats = navigator.search_with_stats(ids[0], ids[1], verbose=args.verbose)

    if path is None:
        print(f"✗ Yol bulunamadı: {pages[ids[0]]} → {pages[ids[1]]} "
              f"(beam={args.beam_width}, max_depth={args.max_depth}). "
              f"--beam-width büyütmeyi ya da --inlinks 1 denemeyi düşünün.")
        return EXIT_NOT_FOUND

    print(" → ".join(pages[pid] for pid in path))
    print(f"({len(path) - 1} bağlantı, {stats['nodes_expanded']} düğüm genişletildi)")
    return EXIT_FOUND


if __name__ == "__main__":
    sys.exit(main())
