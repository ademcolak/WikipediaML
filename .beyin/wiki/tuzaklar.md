# Tuzaklar ve bulgular

## Çift yönlü BFS etiket hatası (düzeltildi, 39dede5)
`generate_training_data.bidirectional_bfs` düğüm düğüm ilerleyip ilk kesişimde dönüyordu; mesafeyi
olduğundan büyük verebiliyordu (sentetik grafta 4 yerine 5 örneği). Eğitim etiketleri (`distance`,
`candidate_dist`) bu fonksiyondan geldiği için eski eğitim verisi gürültülüydü. Yeni sürüm seviye
seviye genişletir, seviyenin en iyi kesişimini döndürür. `max_depth` anlamı da netleşti: mesafe
`max_depth`'ten büyükse -1.

## Hub bileşeni gerçek hatta ölü (düzeltilmedi)
`HybridScorer` hub skorunu `graph_stats['in_degrees']` üzerinden hesaplar, ama
`build_adjacency_map.py` bu anahtarı `graph_statistics.json` içine yazmıyor. Gerçek veride
`hub_scores` hep `None`; gamma terimi sabit bir ek olur (MLP tahmini > 5 ise 2 katı). Sentetik
fixture `in_degrees` içerir, yani testler hub bileşenini sınar ama gerçek hat kullanmaz.
Düzeltme (in-degree'yi komşuluk matrisinden hesaplamak) skorları değiştirir; ölçümle birlikte yapılmalı.

## Beam içinde yinelenen sayfa
Aynı sayfa farklı beam düğümlerinin komşusuysa beam'e birden çok kez girebilir (`visited` yalnız
beam seçildikten sonra güncellenir). Eski davranış bilerek korundu; tekilleştirmek beam'i daha iyi
kullanır ama sonuçları değiştirir.

## Küçük grafla hat
`TrainingDataGenerator.load_data` 1000'den az kenarlı grafı reddeder. İndirme betiği yalnız tam
enwiki dökümünü bilir (argüman yok, onlarca GB). Küçük veriyle uçtan uca deneme için ikisi de engel.

## In-link belleği
`use_inlinks=True` ilk aramada `adjacency_matrix.tocsc()` kurar; tam grafta belleği kabaca ikiye katlar.

## Ortam
- Windows konsolunda (cp125x) ✓/→ karakterleri `UnicodeEncodeError` verebilir; `find_path.py` ve
  `benchmark_synthetic.py` stdout'u `errors="replace"` ile ayarlar, eski betikler ayarlamaz.
- Depoda `core/__init__.py` ve `scripts/__init__.py` yok (namespace paketleri); testler kök
  `conftest.py` ile depo kökünü `sys.path`'e ekler.
- Cowork VM'inde arka plan süreçleri çağrı bitince öldürülür; kurulum tek çağrıya (180 sn) sığmalı.
