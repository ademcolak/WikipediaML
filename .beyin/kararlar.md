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

## [2026-12-10] Pagelinks şeması: başlık sütunları varsa onlar, yoksa pl_target_id + linktarget
Neden: MediaWiki 1.43+ `pl_namespace`/`pl_title` sütunlarını kaldırdı (hedef `linktarget.lt_id`).
Geçiş dönemi dökümlerinde iki biçim birlikte bulunabilir ve `pl_target_id` dolmamış olabilir; başlık
sütunları varken onlar güvenli seçimdir. Sütun sırası varsayılmaz, dökümün `CREATE TABLE` bölümünden
okunur. Tanınmayan düzen ve okunamayan satır hatadır: sessizce yanlış graf, hatadan kötüdür.
Kapsam: `parse_wikipedia_dumps.pagelinks_schema`, `iter_dump_rows`. 2026-12-09 tarihli "pagelinks
şeması şüphesi" (tuzaklar.md) bu kararla kapandı.

## [2026-12-10] İşçi havuzu: fork varsa fork, yoksa spawn + initializer
Neden: Windows'ta fork yok. Tek süreç yolu ayrı bir kod dalı gerektirirdi; initializer iki platformda
aynı yolu kullanır ve fork'ta graf yine kopyalanmaz. Bedel: spawn'da graf her işçiye bir kez kopyalanır.
Kapsam: `generate_training_data._mp_context/_init_worker`, `benchmark_navigator.py`.

## [2026-12-10] Yetki notu (üst ajanın yorumu)
Kullanıcı 2026-12-10'da "her şeye yetkin var, inisiyatif al" dedi. Üst ajanın yorumu: bu
commit/merge/push ve geri alınabilir tasarım kararlarını kapsar. Kullanıcının "ben açıkça istemeden
çalıştırma" dediği veri adımları (download/parse/build/generate betikleri, `aws/*.sh`, canlı
Wikipedia API) genel yetkiyle açılmış sayılmaz; hâlâ kapalı.

## [2026-12-10] Benchmark: BFS optimumu ana süreçte, mevcut çift yönlü BFS ile (ajan kararı)
Neden: `core.synthetic.bfs_distances` saf Python, gerçek grafta kullanılamaz. Eğitim etiketlerini
üreten `bidirectional_bfs` zaten testli ve hızlı; ikinci bir BFS yazılmadı. Devrik graf gerektiği için
optimum işçilerde değil ana süreçte bir kez hesaplanır, sonra bırakılır.
Kapsam: `core/benchmark.shortest_links`. Bedel: `core`, `scripts.generate_training_data`'yı import eder.

## [2026-12-10] Benchmark varsayılanları ve davranışı (ajan kararı)
- Varsayılan 200 çift (eski 50: başarı oranında yaklaşık ±7 puan gürültü) ve tek işçi (paralel koşu
  süre sütununu bozar; `--n-workers` duruyor).
- Eğitim verisi yokken sessizce rastgele çifte düşme kalktı: o set "yok" diye raporlanır.
- Eğitim setinde "3 adımdan kısa yolları tercih et" kuralı kalktı; optimum artık BFS satırında.
- Aramadaki istisna artık başarısızlık sayılmaz, koşuyu durdurur (hata, ölçüm diye görünmesin).
- Çift dosyası seed/n ya da graf ile uyuşmazsa hata; üzerine yazılmaz.
- `results/` `.gitignore`'dan çıktı (plan: sonuçlar depoya girer). Sentetik sonuç oraya yazılmaz.
- `--navigator advanced` korundu; o satırda "genişletilen" yerine ziyaret edilen düğüm yazılır.

## [2026-12-10] Kullanılmayan iki modül silindi (ajan kararı)
`core/fast_hybrid_scorer.py` ve `core/wikipedia_fallback.py` hiçbir yerden import edilmiyordu
(grep). İkincisi canlı Wikipedia API'sine istek atıyordu. Geri almak: 175d871'i revert et.
