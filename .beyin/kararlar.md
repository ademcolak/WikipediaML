# Kararlar

Yalnız sona eklenir.

## [2026-12-09] Veri çekme ve işleme adımları istenmeden çalıştırılmaz
Neden: Kullanıcı açıkça istedi ("veri çekme olayına girme, çalıştırma").
Kapsam: `scripts/download_wikipedia_dumps.py`, `parse_wikipedia_dumps.py`, `build_adjacency_map.py`,
`build_embedding_index.py`, `generate_training_data.py`, `aws/*.sh` ve `core/wikipedia_fallback.py`
içindeki canlı Wikipedia API çağrıları.

## [2026-12-09] Testler gerçek veriyle değil küçük sentetik grafla yazılır
Neden: Gerçek veri onlarca GB ve yukarıdaki karar gereği çekilmiyor; arama ve skorlama mantığı
birkaç yüz düğümlü yapay grafla sınanabilir.
Kapsam: Aşama 0 testleri.

## [2026-12-09] KG konusu kapandı; veri ve model baştan üretilecek
Neden: Proje sahibi bildirdi: KG (bilgi grafı) çalışması ve AWS'te üretilen veri/model artık yok
(boyut çok büyüktü, bırakıldı). Elde kalan yalnız bu depodaki kod.
Sonuç: plan.md Aşama 4 (KG kararı) kapandı. Her şey ileride baştan üretileceği için hattın küçük
veriyle de uçtan uca çalışabilmesi değerli; yeni kod küçük graf varsayımıyla da sınanır.
