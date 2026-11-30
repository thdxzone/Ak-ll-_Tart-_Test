# Akıllı Tartı

BLE yayını yapan akıllı tartıdan ölçümleri **pasif olarak** (bağlantı/eşleştirme yapmadan) okur,
kullanıcı profilleriyle eşleştirir, geçmiş, analiz ve rapor ekranlarında gösterir.

- Backend: Python 3.11+, FastAPI, SQLAlchemy 2 (SQLite varsayılan, PostgreSQL'e hazır)
- BLE: `bleak` ile reklam (advertising) paketleri dinlenir
- Arayüz: Jinja2 + vanilla JS (ES modülleri), build adımı yok; grafikler Chart.js (CDN)
- Canlı ölçüm: Server-Sent Events (`/api/live`)

## Kurulum

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux
source .venv/bin/activate

pip install -r requirements.txt     # projeyi de editable kurar (-e .)
copy .env.example .env              # Linux: cp .env.example .env
```

## Çalıştırma

### Fake modda (tartı olmadan)

`.env` içinde `SCALE_SOURCE=fake` (varsayılan) iken:

```bash
python -m akilli_tarti
```

Tarayıcıda <http://127.0.0.1:8000> adresini açın. `FakeScaleSource` her
`FAKE_MEASUREMENT_INTERVAL_SECONDS` saniyede bir ölçüm simüle eder: önce yükselen
kilitsiz paketler (“Ölçülüyor…”), sonra 4 kez tekrarlanan kilitli paket (“Kesinleşti”).
Tekrarlar tekrar kontrolüne takılır ve ölçüm yalnızca bir kez kaydedilir.

İlk iş olarak **Profiller** ekranından bir profil oluşturun. İlk profil otomatik olarak aktif olur.

### Gerçek tartıyla

```env
SCALE_SOURCE=ble
BLE_SCANNING_MODE=passive
```

```bash
python -m akilli_tarti
```

Tartıya çıkın. **Ayarlar → Görülen tartılar** listesinde tartının MAC adresi görünür.
Ortamda birden fazla tartı varsa yalnızca kendi tartınızı işaretleyip kaydedin.

### Testler

```bash
pytest
```

## Bluetooth notları

### Windows (10/11)

- Bilgisayarın Bluetooth LE destekli bir adaptörü olmalı ve Bluetooth açık olmalı.
- Tartıyı Windows'un “Bluetooth cihazı ekle” ekranından **eşleştirmeyin**. Uygulama yalnızca yayınları dinler.
- `BLE_SCANNING_MODE=passive` WinRT üzerinde doğrudan çalışır. Paket gelmiyorsa `active` deneyin;
  bu modda da cihaza bağlanılmaz, yalnızca tarama isteği (scan request) gönderilir.
- Bazı USB dongle'lar WinRT BLE API'si ile sorun çıkarabilir. Dahili adaptörü veya
  Windows'un tanıdığı bir BLE 4.0+ dongle'ı kullanın.

### Linux (BlueZ)

- BlueZ 5.56+ önerilir. Servisin çalıştığını `systemctl status bluetooth` ile kontrol edin.
- `passive` mod için BlueZ'nin AdvertisementMonitor özelliği gerekir. Bu özellik bazı dağıtımlarda deneyseldir:
  `/lib/systemd/system/bluetooth.service` içinde `ExecStart=.../bluetoothd --experimental`
  ekleyip `sudo systemctl daemon-reload && sudo systemctl restart bluetooth` çalıştırın.
  Uygulama, pasif taramada yalnızca `0xC0` ile başlayan üretici verisini süzen bir desen (or_pattern) kullanır.
- Pasif mod çalışmazsa `BLE_SCANNING_MODE=active` kullanın.
- Kullanıcının BlueZ'ye D-Bus erişimi olmalıdır; gerekirse kullanıcıyı `bluetooth` grubuna ekleyin.
- BlueZ, bir cihazın önceki yayınlarındaki üretici verisini biriktirir. `BleScaleSource` her cihaz için
  yalnızca yeni gelen paketleri işler.

## Tartı protokolü

Tartı, 0xFF (manufacturer specific data) alanında 15 bayt gönderir. `bleak` ilk 2 baytı
little-endian `company_id` olarak ayırdığı için paket şöyle geri birleştirilir:
`raw = company_id.to_bytes(2, "little") + payload` (`scale/packet.py::join_manufacturer_data`).
Ayrıştırıcı (`parse_packet`) saf bir fonksiyondur ve BLE'den bağımsız olarak test edilir.

Kayıt kuralları:

- Yalnızca kilitli (Bit0 = 1) paketler kaydedilir. Kilitsiz paketler sadece canlı ekranda gösterilir.
- Tekrar kontrolü: aynı **MAC + sıra no**, `DEDUP_WINDOW_MINUTES` (varsayılan 10 dk) içinde tekrar gelirse
  yeni ölçüm sayılmaz. Sıra no 1 bayttır ve 255'ten sonra başa döner, bu yüzden kontrol kalıcı bir
  unique kısıt yerine zaman penceresiyle yapılır. Pencere, yeniden başlatmada son kayıtlardan yüklenir.
- Ağırlık DB'de kg olarak saklanır; tartının gönderdiği değer ve birim ayrıca tutulur
  (`original_value`, `original_unit`; st:lb için toplam pound).

## Mimari

```
src/akilli_tarti/
├── config.py            ortam değişkenleri (pydantic-settings)
├── container.py         bağımlılıkların kurulduğu tek yer
├── main.py              FastAPI uygulaması + arka plan dinleme görevi
├── scale/               packet.py (saf parser), source.py (ScaleSource), ble_source.py, fake_source.py
├── domain/              ORM modelleri, birimler, dedup, eşleştirme, BMI
│   ├── body_composition/    BodyCompositionCalculator + calculators/
│   ├── analytics/           eğilim, hareketli ortalama, özet, hedef hesapları
│   └── alerts/              AlertRule + rules/
├── repositories/        DB erişimi
├── services/            ingest (paket → kayıt), recording, insights, export, settings_store, live_bus
├── api/                 FastAPI router'ları
└── web/                 templates/ + static/ (css, js)
```

### Genişletme noktaları

**Yeni uyarı kuralı:** `domain/alerts/rules/` altına bir dosya ekleyin. Başka bir koda dokunmanız
gerekmez; modül otomatik bulunur. Parametreler Ayarlar ekranında kendiliğinden görünür.

```python
from akilli_tarti.domain.alerts import Alert, AlertRule, AlertSeverity, RuleParameter, register_rule

@register_rule
class WeeklyGainRule(AlertRule):
    code = "weekly_gain"
    title = "Haftalık artış"
    parameters = (RuleParameter("threshold", "Eşik", 2.0, "kg"),)

    def evaluate(self, history, params, now):
        return []
```

**Yeni yağ oranı formülü** (örn. üretici formülü): `domain/body_composition/calculators/` altına
`@register_calculator` ile işaretli bir sınıf ekleyin, `.env` içinde
`BODY_COMPOSITION_CALCULATOR=<code>` ile seçin. Şu anki örnek: **Sun ve ark. 2003 (NHANES III)**.
Bu formül yalnızca direnç (R), boy, kilo ve cinsiyet kullanır. Sonuçlar arayüzde “tahmini” etiketiyle gösterilir.

**Yeni tartı kaynağı:** `ScaleSource` protokolünü (`name`, `advertisements()`) uygulayan bir sınıf
yazıp `container.create_scale_source` içinde seçin.

### PostgreSQL'e geçiş

```env
DATABASE_URL=postgresql+psycopg://kullanici:sifre@sunucu:5432/akilli_tarti
```

`pip install "psycopg[binary]"` gerekir. Tablolar ilk açılışta `create_all` ile oluşturulur.
Şema değişikliklerinin canlı ortamda yönetilmesi gerekecekse Alembic eklenmelidir.
Bağlantı bilgisini koda değil, ortam değişkenine yazın.

## Bilinen sınırlar

- Uygulamada kimlik doğrulama yok. Yalnızca `127.0.0.1` üzerinde, aynı makineden kullanım için tasarlandı.
- Chart.js ve eklentileri CDN'den yüklenir. İnternet erişimi olmayan ağlarda grafikler görünmez;
  gerekirse dosyaları `web/static/vendor/` altına indirip şablondaki adresleri değiştirin.
- Zaman damgaları sunucunun yerel saatiyle saklanır.
- Uyarı ve bildirim metinlerindeki ağırlıklar her zaman kg cinsindendir.
  Ekranlar ve grafikler Ayarlar'daki birimi (kg/lb) kullanır.
