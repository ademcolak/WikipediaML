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
