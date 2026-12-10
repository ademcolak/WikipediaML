# Durum
Tarih: 2026-12-10 · Dal: claude/benchmark-altyapisi (main 9f6e067 üzerinde) · Son kod commit'i: c315917 · Yazan: Claude

## Şu an
Kod hazır, gerçek veriyle hiçbir şey koşmadı. Yerelde veri/model yok; her şey yalnız sentetik
grafla doğrulandı. `pytest`: 126 geçti (Windows, Python 3.11). Hiçbir sonuç sayısı yok.
Dal `claude/benchmark-altyapisi` (3 kod commit'i) main'e alınmadı, push edilmedi.

## Ajan kararıyla yapılan, main'de
Sen yokken sormadan yapıldı. Geri almak için ilgili commit'i `git revert` etmek yeter.
- Küçük wiki seçeneği: download/parse `--wiki simplewiki`, aws `WIKI=simplewiki` (c78ac70).
- Kenar tabanı parametre oldu: `generate_training_data --min-edges`, varsayılan 1000 (c78ac70).
- Hub skoru: `build_adjacency_map` `in_degrees.npy` yazar, skorlayıcı okur. Eskiden hub hep 0'dı;
  bu, gerçek veride skorları değiştirir (180631b).
- Ayrıştırıcı: sütun sırası dökümden okunur, pagelinks hedefi `linktarget` ile çözülür; üçüncü
  döküm (linktarget) gerekir (1247f11).
- İşçi havuzu fork yoksa spawn kullanır, Windows'ta çalışır (11aae6a).
- Örnekleme: 10.000 denemede aralığa uyan tek çift çıkmazsa sonsuz döngü yerine hata (f5ad7d0, 9f6e067).

## Ajan kararıyla yapılan, bu dalda (main'e alınmayı bekliyor)
- Benchmark altyapısı (c315917): `python scripts/benchmark_navigator.py` sabit çift setinde BFS,
  kosinüs-greedy, hub-greedy, MLP beam tablosunu `results/benchmark_<tarih>_<saat>.md`'ye yazar.
  Çift seti `results/pairs_seed0_n200.json`'a yazılır, sonraki koşular onu okur. `results/`
  `.gitignore`'dan çıktı. Varsayılanlar değişti: 200 çift (eski 50), tek işçi (eski 2).
- `python -m wikipediaml path "A" "B"` (3b4c8f8): `scripts/find_path.py`'ye devreder.
- `core/fast_hybrid_scorer.py`, `core/wikipedia_fallback.py` silindi (175d871); `requests` kaldı
  (indirme betiği kullanıyor).

## Seni bekleyen
1. Gerçek veriyle koşu onayı. Ajan veri adımı çalıştırmaz. simplewiki sırası (temiz `data/` ve
   `models/checkpoints/` ile): `download_wikipedia_dumps.py --wiki simplewiki`,
   `parse_wikipedia_dumps.py --wiki simplewiki`, `build_adjacency_map.py`, `build_embedding_index.py`,
   `generate_training_data.py --num-samples 2000`, `train_mlp_scorer.py`, `validate_mlp_scorer.py`,
   `benchmark_navigator.py`.
2. Ölçüm (plan Aşama 1): tablo çıkınca `results/` altındaki md ve çift dosyası commit edilir.
3. Hub gamma ölçümü, aynı çift dosyasıyla üç koşu: varsayılan, `--gamma 0`, ve `in_degrees.npy`
   kaldırılmış (eski davranış). gamma=0.1 hub hep 0 iken ayarlanmıştı.
4. Eski ayrıştırıcıyla üretilmiş her çıktı (varsa, AWS dahil) geçersiz; yeniden üretilmeli.
5. Ayrıştırıcı gerçek dökümle hiç denenmedi; ilk koşuda biçim hatası çıkarsa açık hata verir.

## Açık konular
- Yönlendirme (redirect) sayfaları grafta ayrı düğüm; hedefine çözülmüyor.
- `data/` çıktıları wiki'ye göre ayrılmıyor, adımlar var olan çıktıyı atlıyor. Çift dosyası da
  grafa bağlı: graf değişince betik hata verir, yeni `--pairs-file` gerekir.
- Diğer 1000 tabanları duruyor (parse, build, check_graph_connectivity, aws); simplewiki aşar.
- Beam içinde aynı sayfa birden çok kez yer alabiliyor (eski davranış korundu).
- BFS optimumu grafın devriğini bellekte kurar; enwiki'de bellek ve Windows'ta spawn maliyeti ölçülmedi.
- Aşama 3'te açık kalanlar (sıralama kaybı, "başlangıç" girdisi) ölçüm bekliyor.

## Test ortamı kurulumu
`uv venv <yol> --python 3.11`; `uv pip install --python <py> torch --index-url https://download.pytorch.org/whl/cpu`;
`uv pip install --python <py> -c requirements.txt numpy scipy tqdm`; `uv pip install --python <py> -r requirements-dev.txt`;
sonra `<py> -m pytest -q`. Alt süreç başlatan testlerde `stdin=subprocess.DEVNULL` verilir.

## Denendi, olmadı
- (Commit geçmişinden) KG üzerinden veri seti üretip ilerlemek rastgele çiftlerde beklentiyi
  karşılamadı; KG çalışması ve AWS verisi artık yok (kararlar.md).
- Uyarıyı stdout'a yazmak `find_path` çıktısının ilk satırını (yol) bozdu; uyarılar stderr'e gider.
