# Tuzaklar ve bulgular

## Çift yönlü BFS etiket hatası (düzeltildi, 39dede5)
`generate_training_data.bidirectional_bfs` düğüm düğüm ilerleyip ilk kesişimde dönüyordu; mesafeyi
olduğundan büyük verebiliyordu (sentetik grafta 4 yerine 5 örneği). Eğitim etiketleri (`distance`,
`candidate_dist`) bu fonksiyondan geldiği için eski eğitim verisi gürültülüydü. Yeni sürüm seviye
seviye genişletir, seviyenin en iyi kesişimini döndürür. `max_depth` anlamı da netleşti: mesafe
`max_depth`'ten büyükse -1.

## Hub bileşeni: in_degrees.npy
Eskiden `HybridScorer` hub skorunu `graph_stats['in_degrees']` üzerinden bekliyor ama hat bu anahtarı
hiç yazmıyordu; gerçek veride `hub_scores` hep `None`, gamma terimi sabit ekti. Artık
`build_adjacency_map.py` `data/graph/in_degrees.npy` yazar, `load_hybrid_scorer` okur. Dosyası
olmayan eski grafta hub kapalı kalır (stderr uyarısı); build adımı matris varsa atlandığı için eski
graf kendiliğinden güncellenmez. Düzeltme gerçek veride skorları değiştirir, etkisi ölçülmedi.
Ders: fixture üreticinin yazmadığı alanı içeriyordu; gidiş-dönüş testi gerçek üreticiyi kullanmalı
(`tests/test_hub_roundtrip.py`).

## Pagelinks şeması (DOĞRULANMADI, veri indirmeden önce bak)
`parse_wikipedia_dumps.py` pagelinks satırını `(kaynak id, hedef ad alanı, hedef başlık ya da sayfa id)`
sayar. Wikimedia 2024'te `pl_namespace`/`pl_title` sütunlarını kaldırdı; güncel dökümde satır büyük
olasılıkla `(pl_from, pl_from_namespace, pl_target_id)` ve `pl_target_id` sayfa kimliği değil,
`linktarget` tablosundaki `lt_id`. Öyleyse "direct page ID" dalı hata vermeden YANLIŞ graf kurar.
Kontrol: pagelinks dökümünün başındaki `CREATE TABLE` sütunları. Düzeltme üçüncü bir döküm
(`<wiki>-latest-linktarget.sql.gz`) ve ayrıştırıcıda lt_id -> (ad alanı, başlık) -> sayfa id eşlemesi ister.

## Beam içinde yinelenen sayfa
Aynı sayfa farklı beam düğümlerinin komşusuysa beam'e birden çok kez girebilir (`visited` yalnız
beam seçildikten sonra güncellenir). Eski davranış bilerek korundu; tekilleştirmek beam'i daha iyi
kullanır ama sonuçları değiştirir.

## Küçük grafla hat
- `--wiki simplewiki` download ve parse'a birlikte verilir (aws: `WIKI=simplewiki`).
- `data/cleaned`, `data/graph`, `data/embeddings`, `data/training`, `models/checkpoints` wiki'ye göre
  ayrılmaz ve her adım var olan çıktıyı atlar: wiki değiştirirken temiz dizinle başla.
- `load_data` tabanı `--min-edges` ile iner; parse ve build'deki 1000 tabanları sabit.
- `generate_training_data.py` `multiprocessing` için `fork` zorlar: yerel Windows'ta çalışmaz.

## In-link belleği
`use_inlinks=True` ilk aramada `adjacency_matrix.tocsc()` kurar; tam grafta belleği kabaca ikiye katlar.

## Ortam
- Windows konsolunda (cp125x) ✓/→ karakterleri `UnicodeEncodeError` verebilir; `find_path.py` ve
  `benchmark_synthetic.py` stdout'u `errors="replace"` ile ayarlar, eski betikler ayarlamaz.
- Depoda `core/__init__.py` ve `scripts/__init__.py` yok (namespace paketleri); testler kök
  `conftest.py` ile depo kökünü `sys.path`'e ekler.
- Cowork VM'inde arka plan süreçleri çağrı bitince öldürülür; kurulum tek çağrıya (180 sn) sığmalı.
