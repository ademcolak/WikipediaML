# İnceleme ve plan (2026-12-09)

Kapsam: 224de6e üzerinde statik okuma. Hiçbir betik çalıştırılmadı, ölçüm yok.
Hedef (commit mesajından): rastgele sayfa çiftlerinde yol bulma oranını %100'e yaklaştırmak.

## Bulgular

### Ölçüm ve yeniden üretilebilirlik
- Depoda hiçbir benchmark sonucu yok. "Bir yere kadar gelebildi" denen seviye sayı olarak kayıtlı değil.
- Baseline yok. MLP'nin salt kosinüs benzerliğine ya da hub tercihine göre ne kazandırdığı bilinmiyor.
- Benchmark çiftleri her koşuda yeniden üretiliyor; koşular birbiriyle karşılaştırılamaz.
- Test ve CI yok.

### Eğitim verisi ve model
- Örnekleme hub ağırlıklı (`generate_training_samples`): çiftlerin yalnız %10'u rastgele-rastgele.
  Hedef ise tam bu dağılım. Eğitim ve hedef dağılımı uyuşmuyor.
- `split_data` aday-örnek düzeyinde karıştırıyor. Aynı (başlangıç, hedef) çiftinin adayları hem eğitimde
  hem doğrulamada; doğrulama kaybı iyimser çıkar.
- Etiket `dist(aday, hedef)`. Modele verilen "başlangıç" embedding'i bu etiketle ilgisiz girdi.
- Kayıp MSE (mesafe regresyonu). Arama ise yalnız adayların sırasına bakıyor; sıralama kaybı daha uygun.

### Arama
- `BeamSearchNavigator` adayları tek tek skorluyor; `score_candidates_batch` var ama kullanılmıyor.
  Hub sayfada binlerce komşu için binlerce ayrı model çağrısı.
- Hedefin gelen bağlantıları (in-link) kullanılmıyor. Grafik yerelde olduğu için hedefe 1 adım uzaktaki
  sayfalar önceden bilinebilir; bu, son adımı tahmin yerine kesin bilgiye çevirir.
- `search` ve `search_with_stats` aynı kodun iki kopyası.

### Kod ve depo
- `core/fast_hybrid_scorer.py` ve `core/wikipedia_fallback.py` hiçbir yerden çağrılmıyor.
- `requirements.txt`: networkx, python-igraph, pandas, diskcache, beautifulsoup4, lxml, scikit-learn, python-dateutil kodda geçmiyor;
  sürümler sabit değil.
- README'deki `--limit 1000` bayrağı yok (betik argüman almıyor).
- Kullanıcıya dönük giriş noktası yok: "A sayfasından B'ye yol bul" diyen bir komut bulunmuyor.
- `.cursor/worktrees.json` depoda.
- Son commit'te anlatılan KG çalışması depoda yok.

## İlerleme (2026-12-09, dal `claude/test-zemini`)
- Aşama 0: bitti (pytest, README, requirements, CI dosyası; CI henüz GitHub'da koşmadı).
- Aşama 2: kod bitti (toplu skorlama, tek gövde, in-link 1/2 adım). Kabul ölçütü (Aşama 1 tablosu)
  gerçek veri bekliyor; yalnız sentetik grafta gösterildi.
- Aşama 3: çift düzeyinde ayrım ve örnekleme karışımı bitti. Sıralama kaybı ve "başlangıç" girdisi
  AÇIK: gerçek veriyle ölçülmeden değiştirilmeyecek (kararlar.md).
- Aşama 4: kapandı (KG çalışması ve AWS verisi yok; kararlar.md).
- Aşama 5: `scripts/find_path.py` var; `python -m wikipediaml` paketi ve web arayüzü yok.
- Aşama 1: başlanmadı (veri gerekir). Sentetik karşılaştırma: `scripts/benchmark_synthetic.py`.
- Plan dışı bulgular: wiki/tuzaklar.md (BFS etiket hatası düzeltildi; hub bileşeni in_degrees.npy ile düzeltildi, etkisi ölçülmedi).

## Plan

### Aşama 0: Zemin (veri gerekmez)
- Birkaç yüz düğümlü sentetik graf + rastgele embedding fixture'ı.
- pytest: beam search (yol geçerli mi, hedef komşudaysa bulunuyor mu, döngü yok mu), çift yönlü BFS
  (bilinen mesafeler), hibrit skor (ağırlıklar).
- README düzelt, kullanılmayan bağımlılıkları çıkar, sürümleri sabitle, GitHub Actions ile pytest.
- Kabul: `pytest` yeşil, CI çalışıyor.

### Aşama 1: Ölçüm (veri gerekir)
- Sabit, seed'li benchmark seti; rastgele-rastgele çiftler ayrı raporlanır.
- Baseline'lar: BFS (en kısa yol, üst sınır), kosinüs-greedy, hub-greedy, mevcut MLP beam.
- Metrikler: başarı oranı, ortalama yol uzunluğu / en kısa yol, genişletilen düğüm, süre.
- Sonuçlar `results/` altında tarihli md olarak depoya girer.
- Kabul: tek komutla aynı tablo yeniden üretilir.

### Aşama 2: Arama iyileştirmeleri (model değişmeden)
- Toplu skorlama, tek `search` gövdesi.
- Hedefin in-link kümesi (1 ve 2 adım) ile erken bitirme.
- Kabul: Aşama 1 tablosunda başarı oranı düşmeden süre azalır; in-link ile başarı artışı ölçülür.

### Aşama 3: Model
- Çift düzeyinde train/val ayrımı.
- Örneklemede rastgele-rastgele payını artır; mesafe dağılımını raporla.
- Sıralama kaybı (aynı sayfanın adayları arasında pairwise) dene; MSE ile aynı benchmark'ta karşılaştır.
- "Başlangıç" girdisini çıkar ya da gerekçelendir.
- Kabul: rastgele çiftlerde başarı oranı Aşama 2'ye göre artar.

### Aşama 4: KG kararı
- KG kodu varsa dala al ve aynı benchmark'tan geçir; yoksa konuyu kapat.

### Aşama 5: Kullanıcı yüzü
- `python -m wikipediaml path "A" "B"` komutu, sonra küçük bir web arayüzü.
