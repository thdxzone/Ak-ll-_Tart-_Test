# Akıllı Tartı

BLE yayını yapan akıllı tartıdan ölçümleri **pasif olarak** (bağlantı/eşleştirme yapmadan) okur.
Kişiler kendi hesaplarıyla girer, ailesi için profil açar, tartılır; geçmiş ve analizlerini görür.

- Backend: Python 3.11+, FastAPI, SQLAlchemy 2 (yerelde SQLite, sunucuda PostgreSQL)
- BLE: `bleak` ile reklam (advertising) paketleri dinlenir
- Arayüz: Jinja2 + vanilla JS, build adımı yok; grafikler Chart.js (CDN)
- Canlı ölçüm: Server-Sent Events (`/api/live`), hesaba özel

## Ekranlar

- **`/`**: Mobil görünüm (telefon çerçevesi). Giriş / hesap oluşturma, Tartı, Geçmiş, Profil.
- **`/panel`**: Masaüstü panel (giriş gerekir). Geçmiş tablosu, analiz, karşılaştırma, rapor, ayarlar.

## Hesaplar

- Hesap oluşturmak için **ad, doğum tarihi, kilo ve 4–6 haneli PIN** yeterli.
  Boy ve cinsiyet isteğe bağlıdır; girilirse VKİ ve vücut analizi hesaplanır.
- Girilen kilo ilk ölçüm olarak kaydedilir.
- Her hesabın profilleri, ölçümleri ve ayarları ayrıdır.
  Canlı ölçüm olayları da yalnızca ölçümü başlatan hesaba gider.
- Art arda 5 hatalı PIN girilirse o isimle giriş 5 dakika kilitlenir.
- Oturum imzalı çerezle tutulur (`SECRET_KEY`).

## Yerel kurulum

```bash
python -m venv .venv
.venv\Scripts\activate          # Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env           # Linux: cp .env.example .env
python -m akilli_tarti
```

Tarayıcıda <http://127.0.0.1:8000> adresini açıp hesap oluşturun.

- `SCALE_SOURCE=fake`: Tartı olmadan simülasyon. "Tartıyı başlat" denince sahte bir ölçüm gelir.
- `SCALE_SOURCE=ble`: Bilgisayarın Bluetooth'u gerçek tartıyı dinler.

Örnek veriyle hazır bir hesap oluşturmak için (sentetik veri):

```bash
python -m akilli_tarti.demo_data --name Deneme --pin 1234 --gender male \
    --birth-date 2000-01-01 --height 170 --current-kg 68 --weeks 8
```

Testler: `pytest`

## Coolify ile yerel sunucuda yayın

Senaryo: Ortak bir tartı sunucunun (veya Bluetooth'lu bir Linux makinenin) yanında durur.
Kullanıcılar telefonlarından siteye girer, "Tartıyı başlat"a basıp tartıya çıkar.
Aynı anda tek kişi tartılabilir; o sırada başlatmak isteyen kişi "Tartı şu an kullanılıyor" uyarısı alır.

1. **Kodu GitHub'a gönderin** (özel depo):
   ```bash
   git remote add origin git@github.com:<kullanıcı>/akilli-tarti.git
   git push -u origin main
   ```
2. **PostgreSQL:** Coolify → *New Resource → Database → PostgreSQL* ile veritabanı oluşturun.
   "Internal URL"i (`postgres://...`) kopyalayın. Uygulama bu adresi kendisi `postgresql+psycopg://` biçimine çevirir.
3. **Uygulama:** *New Resource → Private Repository (GitHub App)* ile depoyu seçin.
   Build pack olarak **Docker Compose** seçin (`docker-compose.yml` kökte).
4. **Ortam değişkenleri** (Coolify → Environment Variables):

   | Değişken | Değer |
   |---|---|
   | `DATABASE_URL` | 2. adımdaki PostgreSQL adresi |
   | `SECRET_KEY` | Uzun rastgele bir değer, örn. `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
   | `SCALE_SOURCE` | `remote` (köprü ile), `ble` (sunucuda Bluetooth) veya `fake` (deneme) |
   | `GATEWAY_TOKEN` | `remote` modunda köprü anahtarı |
   | `BLE_SCANNING_MODE` | `active` (önerilen; BlueZ pasif mod için deneysel özellik ister) |
   | `SESSION_COOKIE_SECURE` | Site HTTPS ile açılıyorsa `true` |

5. **Alan adı:** Coolify'da servise bir domain veya yerel adres atayıp *Deploy* deyin.
   Tablolar ilk açılışta otomatik oluşturulur.

### Tartı köprüsü (sunucuda Bluetooth yoksa)

Sunucuda Bluetooth donanımı yoksa tartıyı Bluetooth'u olan herhangi bir bilgisayar okur ve paketleri sunucuya iletir.
Birden fazla bilgisayarda köprü çalıştırılabilir; aynı paketi iki köprü iletirse sunucu tek kayıt yapar.

1. Coolify ortam değişkenleri: `SCALE_SOURCE=remote`, `GATEWAY_TOKEN=<uzun rastgele değer>`.
2. Köprü bilgisayarında projeyi kurun (`pip install -r requirements.txt`) ve `.env` dosyasına şunları yazın:
   ```env
   GATEWAY_SERVER_URL=http://10.21.41.219:8068
   GATEWAY_TOKEN=<sunucudakiyle aynı>
   ```
3. `kopru.bat` dosyasını çalıştırın (Linux: `python -m akilli_tarti.gateway`).

Sunucu, köprüden gelen paketleri yalnızca bir kullanıcı "Tartıyı başlat" dediğinde kabul eder ve ölçümü o kullanıcıya kaydeder.

### Sunucuda Bluetooth

- Sunucu Linux olmalı, Bluetooth adaptörü takılı olmalı ve `bluetoothd` çalışmalı (`systemctl status bluetooth`).
- Container, sunucunun BlueZ servisine `/var/run/dbus` bağlaması üzerinden erişir. Bu bağlama `docker-compose.yml` içinde hazır.
- "Tartıyı başlat" sonrası hata alınırsa sırayla kontrol edin:
  1. Adaptör açık mı: `bluetoothctl show` çıktısında `Powered: yes` olmalı.
  2. Container root olarak çalışıyor mu: BlueZ'nin D-Bus politikası root'a izin verir.
  3. AppArmor/SELinux D-Bus erişimini engelliyor olabilir.
- Tartıyı sunucudan en fazla birkaç metre uzağa koyun.
- Panel → Ayarlar → "Görülen tartılar" listesinden sadece kendi tartınızı seçin; komşu tartılar dinlenmez.

## Bluetooth notları (yerel)

### Windows (10/11)

- BLE destekli bir adaptör gerekir.
- Tartıyı Windows ayarlarından **eşleştirmeyin**.
- `BLE_SCANNING_MODE=passive` WinRT'de doğrudan çalışır. Paket gelmezse `active` deneyin.

### Linux (BlueZ)

- BlueZ 5.56+ önerilir.
- `passive` mod BlueZ AdvertisementMonitor (`bluetoothd --experimental`) gerektirir. Gerekmiyorsa `active` kullanın.

## Tartı protokolü ve kayıt kuralları

- 0xFF manufacturer data'da 15 bayt gelir. `bleak` ilk 2 baytı little-endian `company_id` olarak ayırdığı için paket şöyle geri birleştirilir:
  `raw = company_id.to_bytes(2, "little") + payload` (`scale/packet.py`).
- Yalnızca kilitli (Bit0 = 1) paketler kaydedilir. Kilitsiz paketler sadece ölçüm ekranında görünür.
- Aynı **MAC + sıra no**, `DEDUP_WINDOW_MINUTES` (10 dk) içinde tekrar gelirse yeni ölçüm sayılmaz.
  Sıra no 255'ten sonra başa döndüğü için kalıcı unique kısıt kullanılmaz.
- Ağırlık kg olarak saklanır; tartının gönderdiği değer ve birim ayrıca tutulur.

## Vücut analizi (tahmini)

Tartı sadece ağırlık ve tek frekanslı direnç (Ω) gönderir. Diğer değerler literatürdeki denklemlerle **tahmin** edilir:

| Değer | Kaynak | Gerekenler |
|---|---|---|
| VKİ | WHO | kilo, boy |
| Vücut yağı, yağsız kütle | Sun ve ark. 2003 (NHANES III) | direnç, boy, kilo, cinsiyet |
| Vücut suyu | Sun ve ark. 2003 | direnç, boy, kilo, cinsiyet |
| İskelet kası | Janssen ve ark. 2000 | direnç, boy, yaş, cinsiyet |
| Bazal metabolizma | Mifflin-St Jeor 1990 | kilo, boy, yaş, cinsiyet |

Kemik kütlesi, viseral yağ, protein ve metabolik yaş için tek dirençten güvenilir bir formül yoktur; bu değerler gösterilmez.
Üreticinin formülü gelirse `domain/body_composition/calculators/` altına yeni bir sınıf ekleyip `BODY_COMPOSITION_CALCULATOR` ile seçmek yeterlidir.

## Mimari

```
src/akilli_tarti/
├── config.py, container.py, main.py
├── scale/          packet.py (saf parser), source.py (ScaleSource), ble_source.py, fake_source.py
├── domain/         modeller, birimler, dedup, eşleştirme, BMI, enerji,
│                   body_composition/, analytics/, alerts/ (eklenti olarak genişler)
├── repositories/   hesap bazlı DB erişimi
├── services/       auth, accounts, ingest (tartı oturumu), recording, insights, export, settings_store, live_bus
├── api/            auth, profiles, measurements, analytics, exports, settings, live, pages
└── web/            templates/ + static/
```

Genişletme:
- **Uyarı kuralı:** `domain/alerts/rules/` altına `@register_rule` ile işaretli sınıf ekleyin.
- **Vücut analizi formülü:** `domain/body_composition/calculators/` altına `@register_calculator` ile işaretli sınıf ekleyin.

## Bilinen sınırlar

- Şema değişiklikleri için henüz Alembic yok. Tablolar `create_all` ile oluşturulur; mevcut tablolarda kolon değişikliği gerekirse migration eklenmelidir.
- PIN değiştirme ve şifre sıfırlama ekranı yok.
- Tartı (MAC filtresi) ayarları tüm hesaplar için ortaktır ve şu an her giriş yapan kullanıcı değiştirebilir. Ayrı bir yönetici rolü eklenmeli.
- Chart.js CDN'den yüklenir; internetsiz ağda grafikler görünmez.
