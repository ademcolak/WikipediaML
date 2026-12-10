# Durum
Tarih: 2026-12-10 · Dal: claude/pagelinks-semasi · Son commit: 11aae6a (+ bu checkpoint) · Yazan: Claude

## Şu an
`claude/pagelinks-semasi` dalı (main 5707bd1 üzerinde, 2 kod commit'i) gözden geçirme bekliyor:
ayrıştırıcının pagelinks/linktarget düzeltmesi ve Windows'ta çalışan işçi havuzu. `pytest`: 114 geçti
(Windows, Python 3.11). Push ve birleştirme yapılmadı; CI bu dalda koşmadı. Hiçbir veri adımı
koşmadı, yerelde gerçek veri/model yok: aşağıdaki her şey yalnız sentetik fixture'la doğrulandı.

## Yapılan
- Ayrıştırıcı sütun adlarını dökümün `CREATE TABLE` bölümünden okur (`dump_columns`,
  `iter_dump_rows`); page, linktarget, pagelinks aynı satır okuyucudan geçer. Okunamayan satır hata.
- Yeni şemada (`pl_target_id`) hedef `linktarget` üzerinden çözülür; eski şema (`pl_namespace` +
  `pl_title`) okunur; tanınmayan düzen ve eksik linktarget dökümü açık hata (`pagelinks_schema`).
- İndirme adlarına `<wiki>-latest-linktarget.sql.gz` eklendi (aws denetimi, README dahil).
- `generate_training_data.py` ve `benchmark_navigator.py`: fork varsa fork, yoksa spawn; işçiler
  grafı havuz initializer'ından alır. `generate_training_samples(n_workers=...)`.
- `test_parse_script_uses_same_names` artık `parse.main` çağırmıyor; hiçbir test veri adımı betiğinin
  (download/parse/build/generate) `main`'ini çağırmaz. `find_path` ve `benchmark_synthetic` testleri kendi `main`'lerini çağırır.
- Testler: `tests/test_parse_dumps.py` (elle yazılmış .sql.gz), `tests/test_training_sampling.py`.

## Sıradaki
1. Dalı gözden geçir, birleştir, push et, CI'ı gör.
2. Kullanıcı açıkça isteyince simplewiki ile uçtan uca koşu (temiz `data/` ve `models/checkpoints/`):
   download --wiki simplewiki, parse --wiki simplewiki, build_adjacency_map, build_embedding_index,
   generate_training_data --num-samples 2000, train_mlp_scorer, validate_mlp_scorer, benchmark_navigator.

## Gerçek veri bekleyen işler (hiçbiri yapılmadı)
- Ayrıştırıcının gerçek dökümle ilk koşusu: sütun adları, değer biçimleri (ör. `_binary` öneki
  çıkarsa okuyucu açık hata verir), hız ve bellek (enwiki'de lt_id eşlemesi ve `links` sözlüğü).
- Ayrıştırılan grafın akıl sağlığı denetimi: bilinen birkaç sayfanın bağlantıları Wikipedia ile uyuşuyor mu.
- Hub ölçümü: hub açık, eski davranış (`in_degrees.npy`'yi kaldır) ve gamma=0 (eski davranışla aynı
  DEĞİL) aynı benchmark'ta. gamma (0.1) ve "MLP > 5 ise 2 katı" kuralı hub hep 0 iken ayarlanmıştı.
- In-link kazancı ve bellek maliyeti; örnekleme karışımı; sıralama kaybı (wiki/plan.md Aşama 1 ve 3).
- Windows'ta spawn ile gerçek grafın işçilere kopyalanma maliyeti (işçi başına bir kopya).

## Açık konular
- Eski ayrıştırıcıyla üretilmiş her çıktı (varsa) geçersiz: graf yanlış kurulmuş olabilir, başlığında
  `'` olan sayfalar bozuktu. Yeniden üretilmeli.
- Yönlendirme (redirect) sayfaları grafta ayrı düğüm; hedefine çözülmüyor (eski davranış, dokunulmadı).
- `data/` çıktıları wiki'ye göre ayrılmıyor, adımlar var olan çıktıyı atlıyor.
- Diğer 1000 tabanları duruyor (parse, build, check_graph_connectivity, aws); simplewiki aşar.
- Beam içinde aynı sayfa birden çok kez yer alabiliyor (eski davranış korundu).
- `core/fast_hybrid_scorer.py`, `core/wikipedia_fallback.py` kullanılmıyor; silinsin mi?

## Denendi, olmadı
- (Commit geçmişinden) KG üzerinden veri seti üretip ilerlemek rastgele çiftlerde beklentiyi
  karşılamadı; KG çalışması ve AWS verisi artık yok (kararlar.md).
- Uyarıyı stdout'a yazmak `find_path` çıktısının ilk satırını (yol) bozdu; uyarılar stderr'e gider.
