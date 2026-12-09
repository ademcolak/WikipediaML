# Durum
Tarih: 2026-12-09 · Dal: claude/kucuk-veri-hub · Son commit: 180631b (+ bu checkpoint) · Yazan: Claude

## Şu an
`claude/kucuk-veri-hub` dalı (main 179e922 üzerinde, 2 kod commit'i) gözden geçirme bekliyor: küçük
wiki seçeneği, ayarlanabilir kenar tabanı ve hub skoru düzeltmesi. `pytest`: 96 geçti (Windows,
Python 3.11). Push ve birleştirme yapılmadı. Hiçbir veri adımı koşmadı; yerelde gerçek veri/model yok.

## Yapılan
- `download_wikipedia_dumps.py --wiki <ad>` ve `parse_wikipedia_dumps.py --wiki <ad>` (varsayılan
  enwiki); AWS hattında `WIKI=simplewiki`. Ad/URL üretimi saf fonksiyon: `dump_filenames`, `dump_urls`.
- `load_data(min_edges=1000)` ve `generate_training_data.py --min-edges`; boş graf hep reddedilir.
- `build_adjacency_map.py` artık `data/graph/in_degrees.npy` yazar, `load_hybrid_scorer` okur:
  hub bileşeni gerçek hatta canlı. Dosya yoksa stderr'e uyarı, hub kapalı (eski davranış).
- Testler: `tests/test_small_pipeline.py`, `tests/test_hub_roundtrip.py` (gerçek builder, sentetik graf).

## Sıradaki
1. Dalı gözden geçir, push et, CI'ı gör, birleştirme kararını ver.
2. Veri indirmeden ÖNCE pagelinks şemasını doğrula (wiki/tuzaklar.md "Pagelinks şeması"): ayrıştırıcı
   büyük olasılıkla güncel dökümlerle yanlış graf kurar; düzeltme `linktarget` dökümü gerektirir.
3. Sonra simplewiki ile uçtan uca koşu (temiz `data/`, Linux/WSL): download --wiki simplewiki,
   parse --wiki simplewiki, build_adjacency_map, build_embedding_index, generate_training_data,
   train_mlp_scorer, validate_mlp_scorer, benchmark_navigator.
4. Aynı benchmark'ta ölç: hub açık, eski davranış (in_degrees.npy'yi kaldır; gamma terimi sabit ek olarak
   kalır) ve gamma=0 (terim tümden yok; eski davranışla aynı DEĞİL), ayrıca in-link, örnekleme karışımı.

## Açık konular
- Pagelinks şeması doğrulanmadı (yukarıda); doğruysa önceki enwiki grafı da hatalıydı.
- Hub düzeltmesi gerçek veride skorları ve sıralamayı değiştirir; etkisi ölçülmedi. gamma (0.1) ve
  "MLP > 5 ise 2 katı" kuralı hub hep 0 iken ayarlanmıştı.
- `generate_training_data.py` `fork` başlatma yöntemini zorlar: yerel Windows'ta çalışmaz (Linux/WSL).
- `data/` çıktıları wiki'ye göre ayrılmıyor, adımlar var olan çıktıyı atlıyor: wiki değişince temiz
  `data/` gerekir. Ayrı dizin seçeneği eklenmedi.
- Diğer 1000 tabanları duruyor (parse: bağlantı sayısı; build: links.json bayt ve kenar sayısı;
  check_graph_connectivity; aws). simplewiki bunları aşar; birkaç yüz kenarlı gerçek graf aşamaz.
- In-link varsayılanı kapalı; gerçek grafta bellek ve kazanç ölçülünce açılabilir.
- Beam içinde aynı sayfa birden çok kez yer alabiliyor (eski davranış korundu).
- Kayıp fonksiyonu (MSE) ve "başlangıç" girdisi bilerek değiştirilmedi: wiki/plan.md Aşama 3.
- `core/fast_hybrid_scorer.py`, `core/wikipedia_fallback.py` kullanılmıyor; silinsin mi?

## Denendi, olmadı
- (Commit geçmişinden) KG üzerinden veri seti üretip ilerlemek rastgele çiftlerde beklentiyi
  karşılamadı; KG çalışması ve AWS verisi artık yok (kararlar.md).
- Uyarıyı stdout'a yazmak `find_path` çıktısının ilk satırını (yol) bozdu; uyarılar stderr'e gider.
