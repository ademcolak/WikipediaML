# WikipediaML

ML-based system for finding short paths between Wikipedia pages using a neural heuristic and beam search.

---

## Türkçe

### Amaç
Wikipedia sayfaları arasında kısa bir yol bulmak için MLP tabanlı sezgisel + beam search kullanır.

> **Durum:** Depoda yalnız kod var. Eğitilmiş model ve işlenmiş veri depoda yok; ikisi de
> aşağıdaki hatla baştan üretilmelidir. Depoda kayıtlı gerçek bir başarı ölçümü de yok.

### Kurulum (Yerel)
```bash
python3 -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt     # torch, sentence-transformers, faiss dahil (büyük indirme)
```
Yalnız testleri ve sentetik karşılaştırmayı koşmak için daha hafif kurulum:
```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -c requirements.txt numpy scipy tqdm
pip install -r requirements-dev.txt
```

### Testler (veri gerekmez)
```bash
python -m pytest
```
Testler gerçek Wikipedia verisine, ağa ya da eğitilmiş modele ihtiyaç duymaz: birkaç yüz
düğümlü, seed'li sentetik bir graf, rastgele embedding'ler ve eğitilmemiş küçük bir MLP
kullanır (`core/synthetic.py`, `tests/`). GitHub Actions her push'ta aynı testleri koşar
(`.github/workflows/test.yml`).

### Sentetik karşılaştırma (veri gerekmez)
```bash
python scripts/benchmark_synthetic.py
python scripts/benchmark_synthetic.py --n-pages 1000 --n-pairs 500 --beam-width 5
```
Aynı sabit çift setinde BFS optimum, kosinüs-greedy, hub-greedy, beam ve in-link'li beam için
gerçek benchmark ile aynı sütunları basar (ortak kod: `core/benchmark.py`).

> **Uyarı:** Graf yapay, embedding'ler rastgele, MLP eğitilmemiştir. Bu sayılar **gerçek
> Wikipedia performansını göstermez**; yalnız arama mantığının göreli davranışını gösterir.
> Küçük grafta hedefin 2 adımlık gelen-bağlantı kümesi grafın büyük kısmını kapsadığı için
> in-link kazancı gerçekte olacağından büyük görünür.

### Yol bulma komutu
```bash
python -m wikipediaml path "Albert Einstein" "Banana"
python scripts/find_path.py "Albert Einstein" "Banana"      # aynı komut / same command
python scripts/find_path.py "Albert Einstein" "Banana" --beam-width 50 --inlinks 1
```
Yalnız yerelde üretilmiş dosyalarla çalışır (`data/graph/`, `data/embeddings/`,
`models/checkpoints/mlp_scorer_best.pt`); hiçbir şey indirmez. Dosyalar yoksa hangilerinin
eksik olduğunu ve nasıl üretileceğini yazıp çıkar (çıkış kodu 2).

`--inlinks 1|2`: hedefe 1 (ya da 2) adım uzaktaki sayfa kümesi grafın devriğinden kesin
olarak bilinir; beam bu kümeden bir sayfaya komşu olduğu anda yol kesin olarak tamamlanır.
Varsayılan kapalıdır (devrik graf belleği kabaca ikiye katlar; gerçek veride ölçülmedi).

### Temel Hat (Yerel)

> **DİKKAT — 1. adım çok büyük indirme yapar.** `download_wikipedia_dumps.py` varsayılan
> olarak **tam İngilizce Wikipedia (enwiki) SQL dökümlerini** indirir: sıkıştırılmış hâli
> **onlarca GB**, işlenmiş hâli daha da büyük; sonraki adımlar onlarca GB RAM ve saatler
> ister. Hattı küçük veriyle denemek için indirme ve ayrıştırma adımlarına aynı
> `--wiki simplewiki` seçeneğini verin (AWS betiğinde `WIKI=simplewiki`). `data/` altındaki
> çıktılar wiki'ye göre ayrılmaz ve var olan çıktı atlanır: wiki değiştirirken temiz bir
> `data/` ile başlayın. Veri olmadan denemek için yukarıdaki sentetik karşılaştırmayı kullanın.
>
> Üç döküm iner: `page`, `pagelinks`, `linktarget`. Güncel dökümlerde (MediaWiki 1.43+)
> `pagelinks` hedefi başlık yerine `pl_target_id` olarak tutar; ayrıştırıcı sütun sırasını
> dökümün `CREATE TABLE` bölümünden okur ve hedefi `linktarget` üzerinden çözer. Bu düzeltmeden
> önce üretilmiş `data/cleaned` ve ondan türeyen her şey (graf, embedding, eğitim verisi, model)
> silinip yeniden üretilmelidir.

```bash
# 1) Döküm indir (TAM enwiki, onlarca GB — yukarıdaki uyarıyı okuyun)
python3 scripts/download_wikipedia_dumps.py

# 2) Ayrıştır ve graf kur
python3 scripts/parse_wikipedia_dumps.py
python3 scripts/build_adjacency_map.py

# 3) Embedding'ler (sentence-transformers modeli indirir)
python3 scripts/build_embedding_index.py

# 4) Eğitim verisi
python3 scripts/generate_training_data.py

# 5) MLP eğitimi
python3 scripts/train_mlp_scorer.py --epochs 20

# 6) Doğrulama + benchmark
python3 scripts/validate_mlp_scorer.py
python3 scripts/benchmark_navigator.py
```

Eğitim verisi örnekleme karışımı (`generate_training_data.py`): başlangıç/hedef çiftleri
hub (çıkış derecesi en yüksek sayfalar) ve rastgele sayfalardan dört türde çekilir.
Varsayılan: `--mix-hub-random 0.2 --mix-hub-hub 0.1 --mix-random-hub 0.2 --mix-random-random 0.5`
(hedef dağılım rastgele çiftler olduğu için rastgele-rastgele payı yükseltildi; gerçek veriyle
henüz ölçülmedi). Eski hub ağırlıklı karışım için `--legacy-mix`.

Eğitimde train/doğrulama ayrımı (başlangıç, hedef) çifti düzeyinde yapılır
(`train_mlp_scorer.py --train-ratio 0.8 --seed 42`); aynı çiftin adayları iki tarafa dağılmaz.

### AWS (Tek Betik, Sıralı Çalışır)
```bash
curl -O https://raw.githubusercontent.com/ademcolak/WikipediaML/main/aws/ec2_setup.sh
chmod +x ec2_setup.sh && ./ec2_setup.sh

cd ~/WikipediaML
nohup ./aws/run_training_pipeline.sh > logs/training.log 2>&1 &
```

Gerekirse hat parametreleri (ENV):
```bash
TRAINING_NUM_SAMPLES=100000 \
TRAINING_CANDIDATES=10 \
MLP_EPOCHS=30 \
nohup ./aws/run_training_pipeline.sh > logs/training.log 2>&1 &
```

### Tanı
```bash
python3 scripts/validate_artifacts.py --check-paths
python3 scripts/check_graph_connectivity.py
```

### Benchmark (gerçek veri gerekir)
```bash
python scripts/benchmark_navigator.py
python scripts/benchmark_navigator.py --inlinks 2 --beam-width 50     # in-link'li beam satırları da
```
Aynı sabit çift setinde BFS optimum (üst sınır), kosinüs-greedy, hub-greedy ve MLP'li beam için
başarı oranı, ortalama yol uzunluğu, yol/optimum, genişletilen düğüm ve süre tablosunu
`results/benchmark_<tarih>_<saat>.md` dosyasına yazar. Çift seti ilk koşuda seed ile üretilip
`results/pairs_seed0_n200.json` dosyasına yazılır, sonraki koşular aynı dosyayı okur.
Rastgele-rastgele çiftler ve eğitim verisindeki çiftler ayrı tablolardır. Wiki ya da graf
değişince çift dosyası uyuşmaz; betik açık hata verir, yeni `--pairs-file` verin.

### Proje Yapısı
```
core/       arama ve skorlama (beam_search, advanced_navigator, hybrid_scorer, synthetic)
models/     MLP skorlayıcı
scripts/    veri hattı, eğitim, benchmark, find_path
wikipediaml/  `python -m wikipediaml path` girişi (find_path sarmalayıcısı)
tests/      pytest (sentetik graf)
aws/        EC2 kurulum ve hat betikleri
data/       üretilen büyük dosyalar (git ile takip edilmez)
```

---

## English

### Goal
Find short paths between Wikipedia pages using an MLP-based heuristic and beam search.

> **Status:** The repository contains code only. No trained model, processed data or recorded
> benchmark result ships with it; everything has to be produced with the pipeline below.

### Local Setup
```bash
python3 -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt     # includes torch, sentence-transformers, faiss (large)
```
Lighter setup for tests and the synthetic benchmark only:
```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -c requirements.txt numpy scipy tqdm
pip install -r requirements-dev.txt
```

### Tests (no data needed)
```bash
python -m pytest
```
Tests use a small seeded synthetic graph, random embeddings and an untrained MLP
(`core/synthetic.py`, `tests/`). They never touch Wikipedia, the network or real artifacts.
GitHub Actions runs them on every push.

### Synthetic benchmark (no data needed)
```bash
python scripts/benchmark_synthetic.py
```
Compares BFS optimum, cosine-greedy, hub-greedy, beam search and beam search with target in-links on a
fixed pair set.

> **Warning:** synthetic graph, random embeddings, untrained MLP. These numbers **do not
> reflect real Wikipedia performance**; they only show the relative behaviour of the search
> logic. In-link gains are exaggerated on such a small graph.

### Path command
```bash
python -m wikipediaml path "Albert Einstein" "Banana"
python scripts/find_path.py "Albert Einstein" "Banana"      # aynı komut / same command
python scripts/find_path.py "Albert Einstein" "Banana" --beam-width 50 --inlinks 1
```
Works only with locally generated files and downloads nothing. If files are missing it lists
them with the command that produces each one and exits with code 2. `--inlinks 1|2` finishes
paths exactly through the target's incoming links (off by default; not yet measured on real
data, roughly doubles graph memory).

### Local Pipeline

> **WARNING — step 1 is a very large download.** By default `download_wikipedia_dumps.py`
> downloads the **full English Wikipedia (enwiki) SQL dumps**: **tens of GB** compressed,
> more once processed; later steps need tens of GB of RAM and hours. To try the pipeline on
> small data pass the same `--wiki simplewiki` to the download and parse steps
> (`WIKI=simplewiki` for the AWS script). Outputs under `data/` are not per-wiki and existing
> outputs are skipped, so start from a clean `data/` when switching wikis.
>
> Three dumps are downloaded: `page`, `pagelinks`, `linktarget`. Current dumps (MediaWiki
> 1.43+) store the link target as `pl_target_id` instead of a title; the parser reads the
> column order from the dump's own `CREATE TABLE` and resolves targets through `linktarget`.
> Anything under `data/cleaned` produced before this fix, and everything built from it, must
> be deleted and regenerated.

```bash
python3 scripts/download_wikipedia_dumps.py   # FULL enwiki dumps, tens of GB
python3 scripts/parse_wikipedia_dumps.py
python3 scripts/build_adjacency_map.py
python3 scripts/build_embedding_index.py      # downloads a sentence-transformers model
python3 scripts/generate_training_data.py
python3 scripts/train_mlp_scorer.py --epochs 20
python3 scripts/validate_mlp_scorer.py
python3 scripts/benchmark_navigator.py
```

`generate_training_data.py` draws start/target pairs from hub and random pages; the mix is
configurable (`--mix-hub-random`, `--mix-hub-hub`, `--mix-random-hub`, `--mix-random-random`,
default 0.2/0.1/0.2/0.5; `--legacy-mix` restores the old 0.4/0.3/0.2/0.1).
`train_mlp_scorer.py` splits train/validation at the (start, target) pair level
(`--train-ratio`, `--seed`).

### AWS (Single Script, Sequential)
```bash
curl -O https://raw.githubusercontent.com/ademcolak/WikipediaML/main/aws/ec2_setup.sh
chmod +x ec2_setup.sh && ./ec2_setup.sh

cd ~/WikipediaML
nohup ./aws/run_training_pipeline.sh > logs/training.log 2>&1 &
```

Optional ENV overrides:
```bash
TRAINING_NUM_SAMPLES=100000 \
TRAINING_CANDIDATES=10 \
MLP_EPOCHS=30 \
nohup ./aws/run_training_pipeline.sh > logs/training.log 2>&1 &
```

### Diagnostics
```bash
python3 scripts/validate_artifacts.py --check-paths
python3 scripts/check_graph_connectivity.py
```

### Benchmark (needs real data)
```bash
python scripts/benchmark_navigator.py
```
Compares BFS optimum (upper bound), cosine-greedy, hub-greedy and the MLP beam search on a
fixed, seeded pair set (written to `results/pairs_seed0_n200.json` on the first run and reused
afterwards) and writes the table to `results/benchmark_<date>_<time>.md`. Random-random pairs
and pairs taken from the training data are reported separately.

### Project Structure
```
core/    models/    scripts/    tests/    aws/    data/    README.md
```

Note: `data/` contains large artifacts and is not tracked in git.
