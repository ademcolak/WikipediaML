# Log

Yalnız sona eklenir. Başlık biçimi: `## [YYYY-AA-GG] tür | başlık`

## [2026-12-09] kur | .beyin kuruldu
Depo klonlandı, statik inceleme yapıldı, plan yazıldı. Betik çalıştırılmadı, bağımlılık kurulmadı.

## [2026-12-09] geliştirme | test zemini, arama düzeltmeleri, in-link, temizlik
Dal `claude/test-zemini` (d3a29a6..c2f488b). Sentetik graf + 84 pytest, beam search tek gövde ve
toplu skorlama, hedef in-link kümesiyle kesin tamamlama, çift yönlü BFS hatası düzeltmesi, çift
düzeyinde train/val ayrımı, argümanlı örnekleme karışımı, requirements/README/CI temizliği,
`scripts/find_path.py` ve `scripts/benchmark_synthetic.py`. Veri adımı çalıştırılmadı, ağdan veri
çekilmedi. Push yapılmadı.

## [2026-12-09] birlestir | Dal main'e alındı
Üst ajan testleri yeniden koşup dalı `main`'e ileri sardı. Push kullanıcıda.

## [2026-12-09] geliştirme | küçük wiki seçeneği, kenar tabanı, hub skoru
Dal `claude/kucuk-veri-hub`. `--wiki` (download/parse/aws), `load_data(min_edges)`, `in_degrees.npy`
ile hub bileşeni. 96 pytest. Veri adımı çalıştırılmadı. Pagelinks şeması şüphesi tuzaklar.md'ye yazıldı.

## [2026-12-09] birleştirme | claude/kucuk-veri-hub doğrulandı, main'e alındı, push edildi; CI yeşil.

## [2026-12-10] geliştirme | pagelinks/linktarget ayrıştırıcısı, Windows'ta işçi havuzu
Dal `claude/pagelinks-semasi` (1247f11, 11aae6a). Ayrıştırıcı sütun sırasını dökümden okur, hedefi
linktarget üzerinden çözer; fork zorlaması kalktı. 114 pytest. Veri adımı çalıştırılmadı.

## [2026-12-10] birleştirme | claude/pagelinks-semasi doğrulandı, main'e alındı, push edildi; CI yeşil.

## [2026-12-10] düzeltme | Eğitim verisi üretimi: aralığa uyan çift bulunamazsa (deneme/örnek oranı 1000'i aşınca) sonsuz döngü yerine hata. 115 pytest.

## [2026-12-10] geliştirme | benchmark altyapısı, `python -m wikipediaml`, ölü modüller
Dal `claude/benchmark-altyapisi` (175d871, 3b4c8f8, c315917). Ortak `core/benchmark.py`, tek komutluk
`benchmark_navigator.py` (tablo `results/` altına), CLI sarmalayıcı, iki kullanılmayan modül silindi.
126 pytest. Veri adımı çalıştırılmadı; gerçek veriyle ölçüm yok.

## [2026-12-10] düzeltme | Benchmark BFS süresi devrik graf kurulumunu saymaz (1137d16). 126 pytest.

## [2026-12-10] düzeltme | claude/benchmark-altyapisi main'e alındı; Linux CI'da havuz testi takıldı (torch yüklüyken fork). benchmark_navigator havuzu artık hep spawn.
