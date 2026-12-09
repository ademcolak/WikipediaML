# Durum
Tarih: 2026-12-09 · Dal: main · Son commit: 224de6e · Yazan: Claude

## Şu an
Depo `C:\dev\WikipediaML` altına klonlandı ve statik olarak incelendi. Hiçbir betik çalıştırılmadı.
Yerelde veri, model ve benchmark sonucu yok; depoda yalnız kod var.
Python bağımlılıkları kurulmadı (sanal ortam Windows tarafında kurulmalı, bkz. Sıradaki 1).
Commit edilmemiş: `.beyin/`, `AGENTS.md`, `CLAUDE.md`.

## Yapılan
- Klon alındı, 66 commit, son commit 2026-01-22.
- Tüm `.py` dosyaları sözdizimi açısından ayrıştırıldı, hata yok.
- Bulgular ve aşamalı plan yazıldı: wiki/plan.md.

## Sıradaki
1. Windows'ta ortam: `py -m venv venv`, `venv\Scripts\activate`, `pip install -r requirements.txt`
   (torch ve sentence-transformers büyük indirir; veri indirmez).
2. Aşama 0: küçük sentetik graf fixture'ı ile pytest, README düzeltmesi, requirements temizliği.
3. Aşama 1: sabit çift setiyle benchmark ve baseline'lar. Bunun için veri gerekir; veri adımları
   kullanıcı açıkça istemeden çalıştırılmaz (bkz. kararlar.md).

## Açık konular
- Son commit mesajındaki "KG" (bilgi grafı) çalışması depoda yok. Başka makinede mi kaldı, bırakıldı mı?
- AWS'te üretilen veri ve model dosyaları duruyor mu? Durmuyorsa her şey baştan üretilecek.
- README'deki `download_wikipedia_dumps.py --limit 1000` çalışmaz: betik argüman almıyor, tam enwiki
  dökümünü indirir.

## Denendi, olmadı
- (Commit geçmişinden) KG üzerinden veri seti üretip ilerlemek rastgele çiftlerde beklentiyi karşılamadı.
