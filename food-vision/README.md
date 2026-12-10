# food-vision

THDX Sağlık için yerel FastAPI servisi. Aşama 1, öğün görüntüsüne 100 Türk yemeği arasından bir etiket veya çekimser sonuç verir. Etiket eşleme, kalori hesabı ve diyetisyen onayı ana uygulamaya aittir.

## Kurulum

Python 3.12 ile proje klasöründe çalıştırın. Yaklaşık 1,54 GB ağırlık ve işlemci dosyası ilk kurulumda indirilir. Kurulum betiği sabit revizyondaki her dosyayı SHA-256 ile doğrular. İnternetsiz sunucuya imajı ve model klasörünü kopyalayabilirsiniz.

```sh
python scripts/fetch_model.py models/siglip2
chmod -R a+rX models
docker build -t food-vision .
docker network create --internal diet-internal
docker volume create food-feedback
docker run -d --name food-vision --network diet-internal \
  --mount type=bind,src="$(pwd)/models",dst=/models,readonly \
  --mount type=volume,src=food-feedback,dst=/data food-vision
```

Ana uygulama aynı iç Docker ağına bağlandığında servise `http://food-vision:8090` ile ulaşır. İlk açılışta metin vektörleri hazırlanır. İnternetsiz çalışma testi için aynı imajı `--network none` ile çalıştırıp konteyner içinde `/healthz` çağırabilirsiniz. CUDA kurulumu için NVIDIA sürücüsü ve NVIDIA Container Toolkit bulunan makinede `docker build --build-arg TORCH_INDEX=https://download.pytorch.org/whl/cu128 -t food-vision:cuda .` kullanın. Çalıştırırken `--gpus all -e DEVICE=auto` ekleyin.

Yerel geliştirme ve test:

```sh
python3.12 -m venv .venv
. .venv/bin/activate
pip install --index-url https://download.pytorch.org/whl/cpu torch==2.8.0
pip install -r requirements-dev.txt
export MODEL_DIR="$(pwd)/models/siglip2" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python -m pytest -q
python -m uvicorn app.main:app --host 127.0.0.1 --port 8090 --no-access-log --limit-concurrency 8
```

| Değişken | Varsayılan | İşlev |
|---|---|---|
| DEVICE | auto | CUDA varsa kullanır. `cpu` ve `cuda` açıkça seçilebilir. Kullanılamayan CUDA seçimi başlangıcı durdurur. |
| CPU_THREADS | 2 | PyTorch CPU iş parçacığı sayısı |
| MODEL_DIR | models/siglip2 | Yerel model dizini. İmajda /models/siglip2. |
| MIN_CONFIDENCE | 0.25 | Kalem kabul eşiği |
| MIN_FOOD_SCORE | 0.5 | Yemek ve yemek dışı metinler arasındaki görsel eşleşme eşiği |
| RECOGNIZER | app.siglip:SiglipRecognizer | Güvenilen kurulumda seçilen sınıfın Python yolu |
| FEEDBACK_DB | data/feedback.sqlite3 | SQLite dosyası. İmajda /data/feedback.sqlite3. |

## API

`GET /healthz` model ve veri deposu hazır olduğunda 200 döner. `GET /v1/labels` etiket anahtarlarını, Türkçe adları, takma adları ve sözlük birimlerini listeler. `labels/foods_tr.csv` içindeki anahtarlar ASCII ve küçük harflidir. İlk 30 satır doğrulama kapsamıdır. Sayım sırası için kurumdan sıklık verisi sağlanmadığından yaygın yemeklerden bir başlangıç sıralaması kullanılmıştır.

```sh
curl -F 'image=@eval/commons/01.jpg;type=image/jpeg' \
  -F 'hint=1 tabak mercimek çorbası' http://127.0.0.1:8090/v1/recognize
```

`POST /v1/recognize` JPEG/PNG kabul eder. Dosya sınırı 8 MiB, çözünürlük sınırı 16 megapikseldir. Piksel kutusu EXIF yönü düzeltildikten sonraki görüntüde sol/üst dâhil, sağ/alt hariçtir. Aşama 1 kutusu tam görüntüdür. Sayılabilir yemeklerde miktar 1 adet, diğerlerinde 1 tabak varsayılır. Bu başlangıç değeri ölçülmüş gramaj değildir.

Model, yemek adlarının İngilizce görsel tariflerini kullanarak sıfır-atış çıkarım yapar. Negatif metinler ve genel öğün metinleri yemek dışı görüntüleri ayırır. Güven skoru, yemek etiketlerine ait ölçeklenmiş benzerliklerin softmax değeridir. Klinik olarak kalibre edilmiş olasılık anlamına gelmez. Eşiği geçen birinci aday ve varsa sonraki iki aday gösterilir. İpucu yalnızca eşiği zaten geçmiş adayların sırasına sınırlı etki eder. Gıda algılanıp aday eşiği geçemediğinde bölge bilinmeyen sayılır. `FoodRecognizer` protokolünü sağlayan sınıf, aynı sözlükte normalize skorlar ve yemek skoru döndürerek eklenebilir.

## Geri bildirim ve gizlilik

`POST /v1/feedback` gövdesi örneği:

```json
{"request_id":"d3f2c73e-a199-4f3b-87ad-dede659303d0","label_key_true":"mercimek corbasi","quantity":1,"unit":"tabak"}
```

Gerçek bir tanıma yanıtının istek kimliğini kullanın. SQLite yalnızca istek kimliğini, dönen etiket anahtarlarını ve düzeltilen etiket anahtarlarını saklar. Miktar ve birim doğrulanır. Aynı düzeltme tekrar gönderilebilir. Bir istek birden fazla farklı doğru etiket alabilir. Bölge kimliği bulunmadığı için çoklu yemek düzeltmeleri istek düzeyindedir. Bu kayıtlarla sık karışan sınıfları sayıp yeni, ayrıca izinli eğitim fotoğrafları toplama önceliği belirlenebilir. Görüntü içermeyen düzeltmeler tek başına görsel ince ayar örneği oluşturmaz.

Fotoğraf RAM içinde işlenir. Servisin istek günlüğü UUID, milisaniye ve sonuç etiketlerini içerir. Uvicorn erişim günlüğü kapalıdır. Önündeki ters vekilde de gövde, URL sorgusu, form veya dosya adı günlüğünü ve istek gövdesinin diske tamponlanmasını kapatın. Veri diski erişimini hastanenin servis hesabına sınırlayın. Servis özel ağda kullanılmak üzere tasarlanmıştır.

## Lisanslar

| Ad | Kaynak | Lisans | Ticari kullanım |
|---|---|---|---|
| SigLIP 2 Base Patch16 224, ağırlıklar | [Google model kartı](https://huggingface.co/google/siglip2-base-patch16-224/tree/75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2) | Apache-2.0 | Evet, lisans ve bildirim koşullarıyla |
| WebLI, üreticinin ön eğitim kaynağı | [SigLIP 2 model kartı](https://huggingface.co/google/siglip2-base-patch16-224) | Görseller için toplu ticari lisans beyanı yok | İçeriği bu projede edinilmez, dağıtılmaz veya eğitim/doğrulamada kullanılmaz |
| Türkçe sözlük ve İngilizce görsel tarifler | labels/ | CC0-1.0 | Evet |
| Sentetik sözleşme test girdileri | tests/ içinde programatik üretim | CC0-1.0 | Evet |
| Commons doğrulama görselleri | eval/manifest.csv içinde her dosyanın Commons sayfası ve eser sahibi | Dosya bazında CC BY, CC BY-SA, CC0 veya kamu malı | Evet, her dosyanın atıf ve varsa aynı lisans koşuluyla |

Sözlük, tarifler ve özgün sentetik test girdileri [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/) ile sunulur. Doğrulama görselleri küçültülmüş, yönleri düzeltilmiş ve JPEG olarak kodlanmıştır. Her türev özgün görselle aynı lisanstadır. Dosya başına lisans sürümü, atıf, kaynak ve özet [manifestte](eval/manifest.csv) bulunur. Kamu malı beyanı kaynak sayfasında görülebilir. TürKomp kullanılmamıştır.

## Değerlendirme

```sh
python -m eval.benchmark --device cpu
python -m eval.benchmark --device cuda
```

Araç, ana süreçte FastAPI üzerinden multipart yükleme, çözme, sınıflandırma, SQLite yazımı ve yanıt süresini ölçer. Açılış süresi ve harici ağ aktarımı hariçtir. İpucu gönderilmez. Reddedilen görüntüler top-1 ve top-3 için yanlış sayılır. Tüm 100 etiket adaydır. Karışıklık matrisi satırda gerçek, sütunda tahmin edilen sınıfı gösterir. Son sütun çekimser sonuçları içerir.

| Aygıt | Küme | Top-1 | Top-3 | Ortalama süre |
|---|---|---:|---:|---:|
| CPU, AMD EPYC 9V74, 2 vCPU kotası, 2 PyTorch iş parçacığı | Commons, ilk 30 yemek, sınıf başına 1 fotoğraf | %73,3 (22/30) | %93,3 (28/30) | 0,414 sn |
| CUDA | GPU bulunmayan test ortamı | — | — | — |

Ölçülen küçük sette top-3 ≥ %85 ve CPU ≤ 2 sn eşikleri geçildi. Sınıf başına tek örnek, hastane çekimlerindeki hatayı tahmin etmek için yetersizdir. Ön eğitim verisiyle olası örtüşme bilinmiyor. Çıktılar [ölçüm özetinde](eval/results/summary-cpu.json) ve [karışıklık matrisinde](eval/results/confusion-cpu.csv) yer alır.

## Aşama 2 · Çoklu yemek

`python scripts/fetch_model.py models/owlv2 --model owlv2` ile dedektörün yaklaşık 620 MB ağırlığını hazırlayın. `STAGE=2`, `DETECTOR_DIR=/models/owlv2` ve SigLIP2 diziniyle başlatın. OWLv2 yemek tarifleriyle bölge önerir, çakışan kutular elenir, her kırpım yerel sınıflandırıcıdan geçer. Bulunamayan bölgeler tespit performansına bağlıdır. Hiç aday yoksa tek görüntü sınıflandırması uygulanır. Bir tepside en fazla 32 aday işlenir. `DETECTION_THRESHOLD` varsayılanı 0.20'dir. `STAGE=1` varsayılan tek yemek yoludur.

Birden çok tanıyıcı için `RECOGNIZER` değişkeninde `modül:Sınıf` yollarını virgülle ayırın. Her sınıf `labels` ve `device` ile oluşturulur. Aynı anahtarlara ait normalize skorlar ve yemek skorları eşit ağırlıkla ortalanır. Ek tanıyıcı kurulumundaki ağırlıkların ve lisanslarının yönetimi kuruluşa aittir.

| Ek model | Kaynak | Lisans | Ticari kullanım |
|---|---|---|---|
| OWLv2 Base Patch16 Ensemble, tespit ağırlıkları | [Google model kartı](https://huggingface.co/google/owlv2-base-patch16-ensemble/tree/cfd3195ba4ea9592eec887ded089f4c08eff231d) | Apache-2.0 | Evet, lisans ve bildirim koşullarıyla |

## Aşama 3 · Kalibre edilmiş porsiyon

`STAGE=3` ile aşama 2 modellerini kullanın. Kurumdaki servis kabını üstten ve çemberi tam görünecek şekilde çekin. Her kurulum profili tek tip ve bilinen çapta tabak veya kase içindir. Farklı çaplar kullanıldığında ilgili servis istasyonuna uygun profili yükleyin. Çıkarım sırasında servis çapı fotoğraftan öğrenilemez.

`CALIBRATION_FILE` bir yerel JSON dosyasının yoludur. Konteynere salt okunur bağlayın. Kurumun dolduracağı alanlar:

| Alan | Nasıl ölçülür |
|---|---|
| diameter_cm | Görüntüde izlenecek çemberin çapı. Renkli referans çizgisi tanımlıysa onun dış kenarını, düz tabakta en dış kenarı ölçün. |
| rim_rgb, rim_tolerance | İsteğe bağlı çember rengi ve kanal başına tolerans (1–90). Renk verilmezse elips fotoğraf kenarlarından bulunur. |
| surface_rgb, surface_tolerance | Boş kabın iç yüzey rengini kurumdaki çekim ışığında ölçün. RGB kanal toleransı 1–90. |
| foods | Anahtarı sözlükteki label_key olan ölçüm kayıtları |
| thickness_cm | Aynı tarif ve servis biçimi için ölçülen ortalama etkin kalınlık. Tartılı denemelerle doğrulayın. |
| density_g_ml | Gram çıktısı için ölçülen yoğunluk |
| portion_ml, unit | Porsiyon çıktısı için bir standart tabak veya kasenin ölçülen hacmi ve birimi |

Aşağıdaki sayılar yalnızca sentetik geometri testindendir. Klinik kurulum bu dosyayı kendi ölçümleriyle oluşturur.

```json
{
  "diameter_cm": 20,
  "rim_rgb": [0, 0, 190],
  "rim_tolerance": 15,
  "surface_rgb": [255, 255, 255],
  "surface_tolerance": 25,
  "foods": {"mercimek corbasi": {"thickness_cm": 2, "density_g_ml": 1, "unit": "g"}}
}
```

Ölçek, doğrulanan referans elipsinin eksenleriyle hesaplanır. Yemek kutusunun içindeki boş tabak pikselleri çıkarılır. Görünür alan × kalibre edilmiş kalınlık yaklaşık hacmi verir. Hacim, yoğunlukla çarpılarak grama veya ölçülmüş standart hacme bölünerek tabak/kaseye çevrilir. Piksel sınıflandırması ve alan toplamı seçilen CPU/CUDA aygıtında çalışır. Derinlik, üst üste binme, gölge ve tabakla benzer renk hataya yol açabilir. Özellikle sıvı yemeklerde aynı yüzey alanı farklı doluluklara karşılık gelebilir. Kurum verisinde hata ölçümü bekleniyor.

Kalibrasyon, tek ve tam görünen referans veya yeterli görünür alan bulunmadığında yanıt uyarısı varsayılan 1 tabak/adet miktarını bildirir. Sentetik geometri testi 20 cm referansla 50 g ve 0,5 kase dönüşümünü, ayrıca kesilmiş çemberde çekimserliği denetler.

### İsteğe bağlı yerel hakem

`USE_VLM=false` varsayılandır. `python scripts/fetch_model.py models/smolvlm --model smolvlm` ile ağırlıkları kurduktan sonra `STAGE=3 USE_VLM=true` ve `VLM_DIR` kullanın. İmajda bu yol `/models/smolvlm` değerindedir. Hakem her kabul edilmiş kırpımda önerilen etiketi görsel olarak kontrol eder. Kesin bir “yes” vermediği aday bilinmeyen bölgeye dönüşür. Hakem yeni bir etiket, miktar veya gram üretemez.

| Ek model | Kaynak | Lisans | Ticari kullanım |
|---|---|---|---|
| SmolVLM-256M-Instruct, isteğe bağlı hakem ağırlıkları | [Hugging Face model kartı](https://huggingface.co/HuggingFaceTB/SmolVLM-256M-Instruct/tree/d039ab0d4b9311b617e8ffec1d06c8464364aeb3) | Apache-2.0 | Evet, lisans ve bildirim koşullarıyla |

Aşama 2 için tespit doğruluğu, aşama 3 için grama göre mutlak hata ve hakemin katkısı bu küçük tek-yemek kümesinden çıkarılamaz.

Çoklu yemek yolunun gerçek ağırlıklarla CPU kontrolünde haşlanmış yumurta ve simit kutuları bulundu. Aynı birleşik görselde bazı simit parçalarına poğaça, badem ve tam buğday ekmeği de dendi. Kırpım sınırları, üst üste binen yemekler ve sınıflandırma hataları diyetisyen kontrolü gerektirir.

## Teslim dalları

Hedef deponun `main` dalından başlayan üç inceleme dalı vardır. PR tabanları sırayla `main`, `food-vision/stage-1-single` ve `food-vision/stage-2-multiple` olmalıdır. Çevrimdışı teslim ZIP'indeki Git bundle, mevcut hedef deponun klonunda şu komutla alınabilir:

```sh
git fetch /dosya/yolu/food-vision-prs.bundle 'refs/heads/food-vision/*:refs/heads/food-vision/*'
```
