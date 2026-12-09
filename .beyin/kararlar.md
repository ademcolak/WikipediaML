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

## [2026-12-09] In-link kısayolu varsayılan olarak kapalı
Neden: Sentetik grafta başarıyı düşürmediği ve artırdığı testle gösterildi, ama gerçek grafta
kazancı ve devrik matrisin bellek maliyeti ölçülmedi. Ölçülmeden varsayılan davranış değişmez.
Kapsam: `BeamSearchNavigator(use_inlinks=False)`, `find_path.py --inlinks 0`.

## [2026-12-09] Örnekleme karışımı varsayılanı: rastgele-rastgele %50
Neden: Hedef dağılım rastgele çiftler; eski sabit karışımda payı %10'du. Yeni varsayılan
(hub-rastgele 0.2, hub-hub 0.1, rastgele-hub 0.2, rastgele-rastgele 0.5) gerekçeli ama ölçülmemiş
bir seçimdir; eski karışım `--legacy-mix` ile karşılaştırma için korunur.

## [2026-12-09] Kayıp fonksiyonu ve model girdisi ölçüm olmadan değiştirilmez
Neden: MSE yerine sıralama kaybı ve "başlangıç" girdisinin çıkarılması makul görünüyor, ama
gerçek veriyle aynı benchmark'ta karşılaştırılmadan karar verilmez. Madde plan.md Aşama 3'te durur.

## [2026-12-09] In-degree'ler ayrı dosyada: data/graph/in_degrees.npy (int32)
Neden: `graph_statistics.json` içine liste koymak enwiki'de (~7 milyon sayfa) onlarca MB metin ve
yüklerken yüzlerce MB'lık Python listesi demek; JSON'u insan ve doğrulama betikleri de okuyor. int32
dizi sayfa başına 4 bayt (~28 MB), tek okuma. Yükleme anında komşuluk matrisinden hesaplamak da
mümkündü ama `load_hybrid_scorer` matrisi yüklemiyor; ikinci kez yüklemek belleği ikiye katlardı.
Kapsam: `build_adjacency_map.save_adjacency_map` yazar, `load_hybrid_scorer` okur. Dosya yoksa hub
kapalı kalır ve uyarı verilir (eski graflar yeniden kurulmalı). Sentetik graf bellekte listeyi korur.

## [2026-12-09] Kenar tabanı varsayılanı (1000) korunur, yalnız parametre olur
Neden: Taban, ayrıştırıcının biçimi tanıyamayıp neredeyse boş graf ürettiği durumu yakalıyor; gerçek
bir wiki milyonlarca kenar içerir. Silmek bu korumayı kaldırırdı.
Kapsam: `TrainingDataGenerator.load_data(min_edges)`, `--min-edges`. parse/build/aws tabanlarına dokunulmadı.
