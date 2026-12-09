# Durum
Tarih: 2026-12-09 · Dal: main · Son commit: c2f488b (+ bu checkpoint) · Yazan: Claude

## Şu an
Üst ajan dalı bağımsız doğruladı (testleri yeniden koştu) ve `main`'e ileri sararak birleştirdi. `main` GitHub'ın önünde; push bekliyor (bu ortamdan push engelli, kullanıcı atacak). Aşağıdaki dal ve birleştirme notları birleştirme öncesine aittir.
`claude/test-zemini` dalında test zemini, arama düzeltmeleri, in-link, eğitim tarafı düzeltmeleri,
depo temizliği ve `find_path` komutu bitti. `pytest`: 84 geçti, atlanan yok (Linux VM, Python 3.10,
torch 1.12.1; CI Python 3.11 + güncel CPU torch ile koşacak, henüz GitHub'da koşmadı: push yapılmadı).
`main`'e dokunulmadı, birleştirme yok. Yerelde hâlâ gerçek veri/model yok; hiçbir veri adımı koşmadı.

## Yapılan
- Sentetik graf (`core/synthetic.py`) + `tests/` (84 test); HybridScorer hazır modelle kurulabiliyor.
- Beam search: tek `_search` gövdesi, toplu skorlama, ikili aramayla komşu kontrolü. Eski algoritmayla
  aynı yolları verdiği testle doğrulandı.
- Hedef in-link kümesi (1/2 adım) ile kesin tamamlama: `use_inlinks`, `inlink_hops` (varsayılan kapalı).
- `scripts/benchmark_synthetic.py`, `scripts/find_path.py`.
- Çift yönlü BFS hatası düzeltildi (etiketler olduğundan büyük çıkabiliyordu): wiki/tuzaklar.md.
- `split_data` çift düzeyinde; örnekleme karışımı argümanlı (varsayılan rastgele-rastgele %50).
- requirements temizliği, requirements-dev, CI, README, `.cursor/` takipten çıktı.

## Sıradaki
1. Dalı gözden geçir, push et, CI'ın yeşil olduğunu gör, `main`'e birleştirme kararını ver.
2. Aşama 1 (ölçüm): gerçek veri gerekir; veri adımları kullanıcı açıkça istemeden çalıştırılmaz.
   Önce küçük bir alt kümeyle (ör. simplewiki ya da enwiki'den örneklenmiş alt graf) hattı uçtan uca
   koşturmanın yolu tasarlanmalı: indirme betiği yalnız tam enwiki biliyor.
3. Gerçek veriyle: in-link kazancı, yeni örnekleme karışımı ve sıralama kaybı aynı benchmark'ta ölçülür.

## Açık konular
- In-link varsayılanı kapalı; gerçek grafta bellek (devrik matris) ve kazanç ölçülünce açılabilir.
- `graph_statistics.json` içinde `in_degrees` yok: hibrit skorun hub bileşeni gerçek hatta ölü
  (bkz. wiki/tuzaklar.md). Düzeltmek skorları değiştirir; ölçümle birlikte karar verilmeli.
- Beam içinde aynı sayfa birden çok kez yer alabiliyor (eski davranış korundu).
- `load_data` 1000'den az kenarlı grafı reddediyor; küçük veriyle hat denemesinde engel olur.
- Kayıp fonksiyonu (MSE) ve "başlangıç" girdisi bilerek değiştirilmedi: wiki/plan.md Aşama 3.
- `core/fast_hybrid_scorer.py`, `core/wikipedia_fallback.py` kullanılmıyor; silinsin mi?

## Denendi, olmadı
- (Commit geçmişinden) KG üzerinden veri seti üretip ilerlemek rastgele çiftlerde beklentiyi
  karşılamadı; KG çalışması ve AWS verisi artık yok (kararlar.md).
- Bu VM'de CPU torch tekeri indirilemedi (download.pytorch.org izin listesinde değil); güncel PyPI
  torch (CUDA, GB'larca) 180 sn sınırına sığmadı. torch 1.12.1 + numpy<2 ile koşuldu.
