# Test zemini

## Koşma
- `python -m pytest` (depo kökünden). Veri, ağ, eğitilmiş model gerekmez.
- Gerekenler: torch, numpy, scipy, tqdm, pytest. sentence-transformers ve faiss gerekmez.
- CI: `.github/workflows/test.yml` (Python 3.11, CPU torch).

## Yapı
- `core/synthetic.py`: `make_synthetic_graph(n_pages, embedding_dim, seed)` projedeki dosya
  biçimleriyle aynı nesneleri kurar (CSR komşuluk, `page_mappings`, normalize embedding, `graph_stats`).
  Kenarların yarısı embedding'e göre yakın düğümlere gider; kosinüs zayıf ama gerçek bir sinyal taşır.
  Son düğüm izole, ondan önceki iki düğümün giren kenarı yok (ulaşılamazlık testleri için).
  Sayfa kimlikleri bilerek indekslerden farklı (1000 + 7·idx).
- `tests/conftest.py`: `graph`, `mlp` (eğitilmemiş, son bias 3.0), `scorer`, `make_navigator`.
- `artifacts` fixture'ı: sentetik grafı projedeki dosya biçimleriyle tmp_path'e yazar (find_path, CLI,
  benchmark_navigator testleri). Havuz deneyen test betiği `scripts.<ad>` adıyla import eder (pickle).
- Dosyadan yüklemeden kurma: `HybridScorer(model_path=None, ..., model=mlp)`.
- Checkpoint mimarisi (embedding boyutu, gizli katmanlar) artık state dict'ten okunur; küçük
  modeller de yüklenir.

## Sözleşme testleri (değiştirirken bozulmaması gerekenler)
- Toplu ve tekil skor aynı sıralamayı verir (`test_hybrid_scorer.py`).
- Yeni beam search, eski tek tek skorlayan algoritmanın testteki kopyasıyla aynı yolu döndürür
  (`test_beam_batching.py`).
- In-link açıkken başarı kümesi yalnız büyür, yol uzamaz (`test_inlinks.py`).
- Çift yönlü BFS referans BFS ile birebir aynı mesafeyi verir (`test_bidirectional_bfs.py`).
- Train/val arasında ortak (başlangıç, hedef) çifti olmaz (`test_training_split.py`).

## Sentetik karşılaştırma
`python scripts/benchmark_synthetic.py`. Sayılar gerçek Wikipedia performansını göstermez. Küçük
grafta 2 adımlık in-link kümesi grafın büyük kısmını kapsar; kazanç abartılı görünür.
