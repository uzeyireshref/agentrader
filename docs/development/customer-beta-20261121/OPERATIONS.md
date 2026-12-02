# Sunucu öncesi kabul ve işletim

## Tek kabul komutu

```powershell
python scripts/acceptance/run_beta_preflight.py
```

Frontend build, tam Python/frontend regresyonu, reliability, benchmark,
gerçek yerel TLS/WSS Chromium testi, Linux nginx/systemd doğrulaması, şifreleme
tur testi, restore tatbikatı ve rollback uyumluluk kontrolünü çalıştırır.
Hazırlanan paketi ayrıca ayrı, temiz bir Linux venv'e kilitli bağımlılıklarla
kurar; paket manifestini, gerçek API başlangıcını, giriş korumasını ve gömülü
frontend dosyalarını doğrular. Kaynak checkout'u bu temiz kurulumun import yolu değildir.
Windows'ta Ubuntu-24.04 WSL ve Playwright Chromium gerekir; Linux'ta openssl,
apt-get, dpkg-deb ve systemd-analyze gerekir. nginx/rclone yalnız geçici dizine
indirilip açılır, sistem servisi kurulmaz. Rapor:
`reports/customer-beta-20261121/preflight.json`.

İlk kullanımda Linux bağımlılık ortamı hazırlanır:

```powershell
wsl -d Ubuntu-24.04 --exec python3 scripts/acceptance/prepare_beta_linux_dependencies.py
```

Linux'ta aynı script `python3` ile çalıştırılır. Bu işlem sistem Python'una paket
kurmaz; `.tmp/beta-linux-dependencies/venv` oluşturur. Tekrarlanan kabul bağımlılık
sürümlerini yeniden seçmez; kilitle karşılaştırır. Güncelleme istendiğinde hazırlık
script'i yeniden çalıştırılıp ardından tüm kabul tekrarlanır.

Başarılıysa `releases/beta-<UTC>-<id>` oluşturulur. Paket yerel `.env`, çalışma
DB'leri, kullanıcı risk profili veya logları içermez. Paket manifesti bütünlüğü
kontrol eder; kriptografik bir yayıncı imzası değildir. Dağıtım güvenilir SSH
kanalından yapılır. Linux runtime ve build bağımlılıkları
`deploy/beta/requirements-linux.lock` ile sabitlenmiştir. Yeni sunucuda önce bu
dosya kurulur, sonra `pip install --no-build-isolation --no-deps -e .` ile uygulama
kurulur. Windows sürüm listesi bu Linux kilidinin yerine geçmez.

## Bakım komutları

WebSettings yalnız process ortam değişkenlerini okur. Üretim komutları servis
kullanıcısı, aynı `web.env`, aynı current sürüm ve aynı kalıcı `data` bağı ile çalışır.
Bu örneklerdeki BACKUP_PATH ve RESTORE_PATH gerçek, yeni dizinlerle değiştirilir.

```powershell
python scripts/maintenance/beta_ops.py backup --output BACKUP_PATH
python scripts/maintenance/beta_ops.py backup --online --output BACKUP_PATH
python scripts/maintenance/beta_ops.py verify-backup BACKUP_PATH
python scripts/maintenance/beta_ops.py restore-drill BACKUP_PATH --output RESTORE_PATH
python scripts/maintenance/beta_ops.py health --backup BACKUP_PATH
python scripts/maintenance/beta_ops.py verify-release RELEASE_PATH
python scripts/maintenance/beta_ops.py rollback-check RELEASE_PATH
```

- `backup`: CLI API, bot, application worker, approval worker ve execution
  kilitlerini alır. Servis çalışıyorsa reddeder; API'yi kendiliğinden durdurmaz.
  Var olan DB'lerde yazma bariyeri tutar ve SQLite backup API ile tutarlı set alır.
  Desteklenen servis başlatma yolu `python -m agentrader web ...` komutlarıdır.
  Doğrudan Python fonksiyon çağrıları/harici SQLite yazıcıları bakımda çalıştırılmaz.
- `backup --online`: servisleri durdurmaz. Her SQLite dosyası kendi içinde
  tutarlıdır; dosyaların aynı ana ait olduğu iddia edilmez. Restore öncesi
  uygulama/işlem deposu ve borsa birlikte uzlaştırılır. Bu, günlük timer'ın modudur.
- Manifest eksik veritabanlarını `NOT_INITIALIZED` olarak kaydeder; boş DB uydurmaz.
  API/worker kilit dosyaları veya WAL dosyaları yedekten geri yüklenmez.
- `restore-drill`: yalnız henüz var olmayan dizine yazar. Mevcut veri üzerine
  yazmaz; owner ve checksum doğrular. `RESTORE_REVIEW_REQUIRED.json` bırakır.
  Beta bot worker bu işaret varken `--execute-demo` ile başlamayı reddeder.
- Yedek dosyası manifestle doğrulanır. Manifest ve checksum tek başına kötü niyetli
  yerel dosya değişikliğine karşı imza değildir; dosya izinleri ve şifreli dış kopya gerekir.
- `health`: yalnız loopback API health çağrısı ve yerel DB okumaları yapar;
  Binance'e bağlanmaz. Eski worker, iş kuyruğu gecikmesi, belirsiz işlem,
  düşük disk, geçersiz/eski/başka owner'a ait yedek ve API kesintisini uyarıya çevirir.
  Kod 0 yerel engel görülmedi, 1 dikkat gerekli, 2 kontrol yapılamadı anlamındadır.
  Sağlıklı sonuç gerçek borsa erişimi veya emir yetkisi kanıtı değildir.

## Otomasyon

`deploy/beta` içindeki backup timer günlük 02:00 UTC'de çevrimiçi yedek alır.
Her yedek ayrı UTC/UUID dizinindedir; yalnız tamamlanan set `latest.json` ile seçilir.
Başarılı yedeğin ardından offsite servisi rclone crypt ile dosya içerikleri ve
isimlerini şifreleyerek özel bucket'a **copy** yapar; uzak dosyaları silen sync kullanılmaz.
Şifre parolaları server dışında parola yöneticisinde saklanır; kaybolursa yedek çözülemez.
Yerel backup dizini servis kullanıcısına ait 0700, dosyalar 0600 olmalı.

`offsite.env.example` kopyası hesap/bucket ve rclone obscure ile hazırlanmış crypt
parolalarıyla root sahipliğinde 0600 `/etc/agentrader/offsite.env` olarak oluşturulur.
Obscure bir secret kasası değildir; env dosyası erişimi korunur. rclone sistemde
kurulu olmalı. İlk offsite kopya ve geri indirme gerçek hesap hazır olunca denenir.
Otomatik eski yedek silme eklenmedi; disk ve kota izlenir, pilotta tutulacak
süre ayrıca belirlenir. Cloudflare ücretsiz kotası sınırsız saklama alanı değildir.

Health timer her 5 dakikada çalışır. Uyarı ve backup/offsite hataları
`agentrader-alert@.service` tetikler. İsteğe bağlı HTTPS webhook adresi
`/etc/agentrader/alerts.env` içindeki `AGENTRADER_ALERT_WEBHOOK` ile verilir.
Payload sabittir, hesap/token/DB kaydı taşımaz. Webhook yoksa teslim edildi denmez;
journal'da `ALERT_NOT_DELIVERED` görünür. Bu hazırlıkta dışarı bildirim gönderilmedi.
Gerçek uyarı teslimi sunucuda kabul edilmeden müşteri pilotu başlatılmaz.

## Sürüm geri dönüşü

1. Aktif bot durumunu ve UNKNOWN/kısmi işlemleri incele. Servis durdurmanın borsadaki
   pozisyonu kapatmadığını, bekleyen emirleri otomatik iptal etmediğini doğrula.
2. Bot, API ve diğer yazıcı servisleri durdur. Aynı veri dizinini kullanan CLI
   süreçleri kalmasın. Mevcut setin bakım yedeğini al ve doğrula.
3. Önceki paketin manifestini doğrula ve `rollback-check` çalıştır.
   Daha yeni/uyuşmayan application migration veya değişmiş storage/execution kodu
   varsa otomatik uyumluluk kararı verilmez; dur ve migration incelemesi yap.
4. Uyumluysa current bağlantısını önceki sürüme çevir; ortak data bağı korunur.
   Boş/uyumlu venv ve aynı risk/secret ortamıyla önce API ve salt okunur worker açılır.
5. Günlük, kuyruk ve Binance durumunu salt okunur uzlaştır; kullanıcı onayları ve
   zaman aşımı davranışını kontrol et. Ancak bundan sonra demo execution açılır.

DB geri yüklemek gerekiyorsa önce yeni, izole dizine `restore-drill` yapılır.
Eski borsa etkileri yedekle geri alınmaz. Risk rezervasyonları, UNKNOWN emirler,
kuyruktaki CONFIRM işleri ve eski yetkiler ayrı incelenir. İnceleme işaretini
kaldırmak veya restore dizinini canlı veri yapmak bu araç tarafından otomatik yapılmaz.

## Sunucuda kalan kabul

Gerçek DNS/sertifika, firewall ve nginx→loopback bağlantısı; servis sandbox ve
timer çalışması; webhook teslimi; şifreli bucket'tan geri indirme; Binance Demo
hesap/emir/iptal/kısmi gerçekleşme ve kayıp yanıt uzlaştırması; 48–72 saat gözetim.
Yerel tarayıcı testi kendinden imzalı sertifika ve sentetik fiyat kullanır;
gerçek borsa kabulü veya gerçek kullanıcı yük testi sayılmaz.

## Tarayıcı oturumunu yenileme

Terminal, grafik onay ekranı ve beta giriş formu her yeni girişte gizli olmayan `agentrader_pair_intent` işaretini değiştirir ve aynı değeri `X-Agentrader-Pair-Intent` başlığıyla `POST /api/session` çağrısında gönderir. İmzalı HttpOnly oturum cookie’si bu işarete bağlıdır. Korumalı tarayıcıda başlıksız yenileme 409 döndürür. Sunucu mevcut cookie’yi ve SQLite oturumunu korur. Daha önce yüklenmiş bir giriş ekranı 409 alırsa güncel ekranı yeniden yükle. İşaretsiz bağımsız istemcilerin mevcut giriş ve yenileme yolu sürer.

Gecikmiş yanıt eski cookie’yi geri yazarsa sonraki doğrulama bunu reddeder. Terminal hazır durumdan çıkar, finansal görünümü temizler ve manuel giriş ister. Doğrulanmış oturum tekrar öğrenilene kadar terminal aynı belge içinde otomatik girişi bir kez dener. Ayrı tarayıcı bağlamları kendi oturumlarını kullanır.

6.7.8 bağımsız yerel kabulünde, gecikmiş cookie sonrasında eski oturumun reddi ve tek manuel girişle erişimin geri gelmesi paketlenmiş arayüzde doğrulandı. Eski terminal sonucu veya hatası yeni doğrulanmış oturumun iş durumunu değiştiremez. P3 kapsamında eski GET sunucuda tamamlanabilir. Geçersiz neslin görünür duruma yazımı engellenir.
