# Tek müşterilik beta dağıtım taslağı

Bu dosyalar sunucuda uygulanmadı. Linux nginx/systemd sözdizimi ve yerel TLS/WSS
tarayıcı testleri için tekrarlanabilir kabul araçları hazır.
[Plan](../../docs/development/customer-beta-20261121/PLAN.md) ·
[Bakım komutları ve geri dönüş](../../docs/development/customer-beta-20261121/OPERATIONS.md).

## Yerleşim

- `/opt/agentrader/releases/<version>`: aynı kaynak revizyonundan kod, frontend build ve venv.
- `/opt/agentrader/current`: seçilen sürüme sembolik bağlantı.
- `/var/lib/agentrader` finansal kullanıcının kalıcı alanıdır. API finansal DB ve WAL/SHM üzerinde grup okuması ve üst dizinde yalnız geçiş izni alır.
- Her sürümün `data` dizini `/var/lib/agentrader` konumuna sembolik bağ olmalı:
  CLI, worker, guardian ve bakım aynı mutlak `AGENTRADER_EXECUTION_DATABASE`
  yolunu kullanır. Kilit aynı dizindeki `<veritabanı>.execution.lock` dosyasıdır.
  Finansal worker kilidi süreç boyunca tutar. Eski sürümün `runtime.lock`
  dosyasını veya önceki yürütme sözleşmesini kullanan süreçleri yükseltmeden önce durdur.
  Tüm finansal servisler ve bakım CLI aynı işletim sistemi kullanıcı hesabıyla
  çalışmalı. Linux servis kullanıcısının passwd kaydındaki home dizinini
  /var/lib/agentrader olarak ayarla. Tek etkin depo, işletim sistemi hesabının
  home dizinindeki .agentrader/execution-domain/domain.sqlite3 dosyasında tutulur.
  AGENTRADER_AUTHORITY_DIRECTORY ilk kurulumda owner.sqlite3 konumunu belirler.
  Sonraki işlemler sabitlenen yolu kullanır. Depo, çalışma dizini, HOME veya
  API anahtarı yürütme alanını değiştirmez. Windows ve WSL ayrı kurulumlardır.
- `/etc/agentrader/web.env`: `web.env.example` üzerinden, gerçek origin ve rastgele token.
- `/etc/agentrader/binance-demo.env`: yalnız `AGENTRADER_ENV=demo`,
  `BINANCE_DEMO_API_KEY`, `BINANCE_DEMO_API_SECRET`; sadece bot servisi okur.
- `/etc/agentrader/risk-demo.json`: müşteri pilotu için incelenen risk profili.

Secret dosyaları root sahipliğinde, 0600 olmalı; systemd yükler. Risk dosyası
servis kullanıcısı tarafından okunabilmeli. Kod salt okunur, veri servis
kullanıcısına ait olmalı. Yerel `.env`, data, logs ve reports sunucuya kopyalanmaz.

Dağıtım ve finansal yürütme `/run/lock/agentrader-deploy.lock` dosyasını paylaşır.
Kurulumda systemd-tmpfiles tanımına `f /run/lock/agentrader-deploy.lock 0640 root agentrader -`
satırını ekle. Bu tanım yeniden başlatmadan sonra aynı yolu hazırlar. Root,
ortam dosyası ve yürütme drop-in değişikliklerini `flock --exclusive --nonblock`
ile bu dosyayı tutarak yapar ve `systemctl daemon-reload` komutunu aynı kilit
altında çalıştırır. Finansal servisi başlatmadan önce root kilidi bırakır.
Finansal süreç kendi paylaşımlı kilidini alır. Kilit çakışırsa komut durur.

## 4.5.2-A kimlikleri ve kontrollü geçiş

| Alan | Sahip ve izin | Kullanım |
|---|---|---|
| Finansal home ve execution DB | `agentrader:agentrader-web`, dizin `2710`, DB `0640` | Worker yazar. API bilinen DB yolunu SQLite `mode=ro` ile açar. SQLite WAL/SHM aynı grup ve okuma bitiyle oluşmalı. |
| Home altındaki `.agentrader`, sabit descriptor dizini | Finansal UID, dizinler `0700`, içerik `0600` | Ledger, nesil, güncellik kaydı ve descriptor. Fiziksel kilit ve restore işareti finansal dizinde `0600`. |
| API passwd home | `/var/empty/agentrader-api`, root sahipliğinde `0555`, üst dizinler root denetiminde | API UID burada ikinci bir yürütme alanı kaydedemez. Finansal home yolu ve UID mevcut değerlerini korur. |
| Ortak dizin | `/var/lib/agentrader-web`, `agentrader:agentrader-web`, `3770` | Kalıcı, yerel Linux dosya sisteminde ayrı `nosymfollow,nodev,nosuid,noexec` mount veya aynı seçeneklere sahip bind mount. Sticky bit ve worker sahipliği sabit adları korur. |
| Ortak dosyalar | `agentrader:agentrader-web`, `0660` | Uygulama/inbox, chart, request-governor DB ve uygulama DB adına eklenen `.api.lock`, `.worker.lock`, `.bot-worker.lock`, `.approval.lock`. İki süreç SQLite yan dosyalarını ortak dizinde kullanır. |
| Ortam dosyaları | `/etc/agentrader` root denetiminde, secret dosyaları `root:root 0600` | systemd Binance anahtarını yalnız finansal worker ortamına yükler. Guardian gerektiğinde aynı finansal kimlik ve kontrollü credential yüklemesiyle çalışır. |

1. Mevcut finansal hesabın sayısal UID/GID, passwd home, yürütme DB gerçek yolu ve device/inode, ledger'daki etkin yol ve nesil, descriptor konumu ve mantıksal plan sahibini kaydet. Bekleyen işleri ve rezervasyonları incele. Yeni girişleri durdur, açık riskin korumasını doğrula ve kontrollü duruş için uygun zamanı seç.
2. API girişini ve yeni iş kabulünü durdur. Worker/guardian'ın devam eden işlerini güvenle bitir, sonra worker, guardian, diğer tüketiciler, bakım zamanlayıcıları ve varsa status-reader'ı durdur. Yedek ve restore talimatlarına göre tutarlı çevrimdışı kopyaları doğrula. Kapanmış bağlantıların son WAL içeriğini checkpoint ettiğini kontrol et. Belirsiz durumda operatör incelemesi gerekir.
3. Mevcut finansal hesabı doğruladıktan sonra `agentrader-isolation.sysusers` tanımını sysusers.d için `.conf` olarak kur. Mevcut finansal hesabı ek grup olarak `agentrader-web` grubuna al ve bakım oturumlarını yenile. Oluşturulan API UID'sinin farklı olduğunu, finansal gruba dahil olmadığını ve home dizininin tabloda belirtilen izinlere sahip olduğunu doğrula. Root, üst dizinleri ve servis tanımlarını yönetir. Ortak dizinin mount seçeneklerini tüm tüketicilerin görünümünde, `fs.protected_hardlinks=1` değerini hostta doğrula.
4. **Yalnız çevrimdışı ortak verileri taşı.** Uygulama, chart ve governor DB'lerini tutarlı kopyalarından ortak alanda aynı içerikle kur. Kaynak/sonuç bütünlüğünü ve iş sayılarını doğrula. Finansal dizindeki eski governor yolunu root/finansal kullanıcı tarafından kurulan, ortak governor'a yönelen sabit sembolik bağ olarak bırak. Dört sabit kilit dosyasını servisler kapalıyken hazırla. Mevcut finansal DB ve yetki dosyalarının yalnız gereken sahiplik/grup ve izinlerini dosya bazında ayarla. Finansal DB'nin inode'unu, yolunu, ledger'ı veya neslini değiştiren bir kopyalama/yeniden kayıt bu geçiş kapsamında değildir.
5. `web.env.example` yollarını ve mevcut kalıcı mantıksal sahibin birebir değerini (`AGENTRADER_WEB_OWNER`) her iki servise uygula. Finansal DB önceden başlatılmış ve WAL modunda olmalı. Yeni unit'leri yükle. API'nin bağımlı status-reader'ı önce başlar, SQLite bağlantısı hazır olunca systemd'ye bildirir. Açık okuma transaction'ı tutmadan WAL/SHM ömrünü uzatır. Offline restore veya DB değişiminden önce bu bağlantıyı kapat.
6. API ve salt okunur worker ile inbox gidiş-dönüşünü, worker kapandığında ve tekrar yazdığında durum okumalarını, UID'leri, yan dosya izinlerini, guardian'ın etkin grant'ini ve eski depoya erişim reddini kontrol et. Önceki sürümden kalan terminal önizlemelerini yeniden üret. Yürütme ancak ayrı operatör onayıyla açılır. Bir kontrol başarısızsa servisleri güvenli duruşta tut. Geri dönüşte aynı fiziksel finansal depoyu ve güncel nesli doğrula. Farklı inode veya restore hedefi için mevcut açık yetki devri prosedürü gerekir.

**AUTH-01 manuel anahtar geçişi.** Yeni risk ve yeni onay kabulünü durdur. Eski anahtarla SUBMITTING/UNKNOWN teslimatları özgün kimlikleriyle uzlaştır. Açık emir ve pozisyonları, koruyucu stopları ve rezervasyonları hesap ile karşılaştır. Basit geçiş için hesap düz, emirler terminal ve rezervasyonlar kanıtla çözülmüş olmalı. Worker ve guardian'ı kontrollü durdur, kayıtlı fiziksel grant'i doğrula. Yeni anahtarı yalnız salt okunur bağlantı, izin ve hesap doğrulamasında kullan. Aynı hesap teyidi ve açık operatör onayından sonra worker/guardian'ı yeniden başlat. Geçmiş account_ref, niyet ve onaylar eski anahtara bağlı kalır. Eski anahtar kayıpken açık pozisyon veya belirsiz teslimat varsa finansal yeniden başlatmayı engelle ve ayrı hesap kurtarma incelemesine geç. Gerçek hesap eşleşmesi Demo kabulüne aittir.

B iş paketi mevcut `status` ve `operations` çıktılarındaki yerel depolama durumu, gözlem zamanı, durdurma biti, aktif oturum/monitor durumu, niyet sayıları ve worker heartbeat bilgisini kullanabilir. Eksik veya eski gözlem readiness vermez. Ham ledger, anahtar ve broker cevabı bu çıktı sınırının dışındadır. Ubuntu yerel izin deneyi kaynak checkout'ta root ile özel mount namespace içinde `unshare --mount --propagation private <venv>/bin/python scripts/acceptance/check_beta_uid_isolation.py` komutuyla çalışır.

## Kurulum ve kabul sırası

API ve bot unit’lerindeki kullanıcı eylemi teşhis dizinleri için [saklama ve erişim sözleşmesine](../../docs/ERROR_RECORDS.md) bakın. Kurulu özel VPS unit’lerinin değişimi ayrı dağıtım adımıdır.

1. Bölgeden Binance Demo erişimini doğrula; alan adı/DNS ve TLS sertifikası hazırla.
2. Linux üzerinde Python >=3.12 ve frontend packageManager'a uygun Node/npm kur.
   Kaynaktan hazırlıkta önce repo kökünde `python scripts/chart/generate_indicator_reference.py` çalıştırılır. Ardından frontend içinde `npm ci` ve `npm run build` kullanılır. `npm test` de aynı üretilmiş referansı kullanır.
   Hazır beta paketi derlenmiş frontend içerir; sunucuda Node gerekli değildir.
   Paket dizininde `python -m venv .venv`, venv ile
   `python -m pip install -r deploy/beta/requirements-linux.lock`, ardından
   `python -m pip install --no-build-isolation --no-deps -e .` çalıştırılır.
   Python Linux bağımlılıkları lock, Node kaynak bağımlılıkları package-lock üzerinden kurulur.
3. Kaynak checkout'ta sunucu öncesi kabul paketini çalıştır. Hazır pakette kuruluma
   başlamadan `python scripts/maintenance/beta_ops.py verify-release PAKET_DIZINI`
   ile bütünlüğü doğrula; yerel kabul özeti `acceptance/local-validation.json` içindedir.
   Web/web-test bağımlılıklarına `wsproto` eklendi; sunucuda gerçek WS bağlantısı
   ayrıca doğrulanmalı.
4. Kullanıcı/kalıcı dizin/secret/risk dosyalarını oluştur. Token boşken veya
   otomatik giriş açıkken uzak yapılandırma başlamayı reddeder.
5. `nginx.conf` alan adı/sertifika yollarını düzenle; `nginx -t` ile kontrol et.
   Varsayılan sanal sunucu bilinmeyen hostları reddetmeli. Firewall yalnız
   yönetim erişimi, 80 ve 443 açar; 8765 dışarı kapalıdır.
6. Servis dosyalarını `systemd-analyze verify` ile kontrol et ve yükle. Önce API,
   sonra salt okunur worker başlat. Hiçbir dosya tek başına demo emir yetkisi vermez.
7. HTTPS giriş, yetkisiz API reddi, Secure cookie ve WSS veri akışını gerçek
   tarayıcıda doğrula. Sahte Origin/Host ve yanlış token denemelerini tekrarla.
8. Worker heartbeat ve demo hesap salt okunur sorgularını doğrula. Sağlık API'si
   uzak modda kimlik doğrulaması ister; anahtarları URL veya monitor loguna koyma.
9. Demo yürütme kabulü için ayrı test planı, incelenmiş risk profili ve açık onay
   sonrası bot unit override ile `ExecStart=` temizlenip aynı komuta
   `--execute-demo` eklenir. Ardından kullanıcı arayüzündeki mevcut inceleme/onay
   aşamaları da gereklidir. Bu hazırlık sırasında finansal komut çalıştırılmadı.
10. Worker/API restart, kayıp yanıt, iptal yarışı, yedekten dönüş ve sürüm geri alma
    tatbikatından sonra müşteriye giriş bilgisi güvenli kanaldan verilir.

Sunucu öncesi kabul (kaynak checkout'ta): `python scripts/acceptance/run_beta_preflight.py`.
Hazırlanan release dizini kurulumdan önce `beta_ops.py verify-release` ile doğrulanır.

Piyasa WSS kapanışları API servis günlüğünde `market_stream_closed` veya `market_stream_ended` olarak görünür. Sabit neden kodları oturum reddini, SQLite erişimini, doğrulama zaman aşımını ve bağlantı/akış sonlanmasını ayırır. Restore işareti, eksik oturum satırına bağlam sağlar.

### Linux wheel kaynağı ve yeniden üretim

Yayın wheel'inin kaynak otoritesi onaylanmış Git commit'idir. Commit'i boş bir dizine `git -c core.autocrlf=false archive --format=tar <revizyon>` ile dışa aktar. Windows çalışma ağacındaki satır sonu dönüşümleriyle üretilen dosyalar export'un yerine kullanılmaz. `.gitattributes` içindeki byte koruma kuralları replay ve binding kanıtı için geçerlidir.

Gösterge referansını ve frontend çıktısını temiz kaynakta, kilitli npm bağımlılıklarıyla üret. Nihai kaynak ve üretilmiş girdi SHA-256 kayıtlarını wheel derlemesinden önce al. Kaynak commit'ini, Node/npm sürümlerini, onaylı Linux lock ve wheelhouse SHA-256 kayıtlarını, CPython ABI'sini, setuptools/wheel sürümlerini ve sabit `SOURCE_DATE_EPOCH` değerini birlikte kaydet. Yeni yayınlarda epoch olarak commit'in `git show -s --format=%ct <revizyon>` çıktısını kullan.

Aynı girdileri Ubuntu 24.04 x86_64 üzerinde iki ayrı temiz dizinde, ağsız ve kilitli build ortamında derle. İki wheel SHA-256 değerini ve ZIP üye listesini karşılaştır. Hash ayrışırsa üye byte'larını, zaman damgasını ve ZIP niteliklerini incele. İki temiz kurulumda kurulu dosyaları o wheel'in RECORD kaydına bağla. Gerçek VPS ve Binance Demo kanıtları ayrı kabul edilir.

### Linux wheel kabulü

Ubuntu 24.04 x86_64, CPython 3.12 ve mevcut `requirements-linux.lock` ile
`scripts/acceptance/check_beta_wheel.py` aracını çalıştır. Aracı pip bulunan bir
Linux kurulum ortamından çağır. Sırayla onaylı wheel, wheelhouse, lock, kaynak
hash kaydı, çıktı dizini ve henüz var olmayan yerel Linux ortam dizinini ver.
Araç iki bağımsız venv'i ağsız kurar, paket envanterlerini ve kurulu dosya
hash'lerini çıkarır, CLI ile replay kanıtı kontrollerini çalıştırır.

Her venv için root ile özel mount ve ağ namespace'inde loopback'i açarak
`<venv>/bin/python -I scripts/acceptance/check_beta_uid_isolation.py --installed-wheel`
çalıştır. Bu deney kurulu wheel'i, sahte credential'ları ve geçici Linux
kullanıcıları ile SQLite dosyalarını kullanır. Normal çalışma zamanı kilidi
test araçlarından ayrıdır. Tam kaynak regresyonu temiz venv'in kilitli
bağımlılıklarını ve yalnız test koşucusu için ayrı bir araç dizinini kullanır.

### 4.6.2-A sorgu indeksleri

Uygulama DB'sinde migration 17 snapshot arama ve geçersizleştirme indekslerini
ekler. Onaylanmış migration ifadeleri ve checksum kayıtları korunur.

Execution DB'deki niyet durumu, aktif oturum ve plan durumu indeksleri
mevcut `StateStore` açılışında finansal kullanıcı tarafından aynı dosyada
oluşturulur. Yükseltmede API'yi açmadan önce mevcut finansal DB'yi finansal
kimlik altında açarak indekslerin kurulduğunu doğrula. Bu adım fiziksel
depoyu değiştirmeden mevcut authority ve restore sözleşmesini korur.

### 4.6.2-B tarayıcı oturumu ve uygulama DB yükseltmesi

Migration 18 tarayıcı oturumlarının kimlik özetini, süresini ve iptal durumunu
uygulama DB'sinde tutar. Yükseltme sonrasında eski stateless cookie'ler için
tarayıcı yeniden eşleştirilmelidir. Aynı web token'ıyla bearer erişimi sürer.
Logout sonraki korumalı HTTP isteklerini ve yeni korumalı WSS bağlantılarını
engeller. Cookie ile açılmış piyasa akışı yetkiyi saniyede bir yeniden denetler.
Desteklenen çevrimdışı restore'da API'yi durdur. Restore hedefi yayımlanmadan
önce hedef uygulama veritabanındaki tarayıcı oturumları geçersizleştirilir.
Servis açılınca tarayıcıları yeniden eşleştir. Bu çözüm servis dışından
yapılan keyfi dosya geri almalarını kapsamaz. Böyle bir işlem yapıldıysa
API'yi açmadan web token'ını değiştir ve tarayıcıları yeniden eşleştir.

Mevcut sürümlü uygulama DB'sinin her yükseltme denemesinde, ilk bekleyen
migration öncesinde tek bir SQLite kopyası yayınlanır. Örneğin
`application-demo.sqlite3.before-v17-from-v16-….bak` v16 içeriğini taşır.
Yedek tamamlanamazsa migration durur. Yedek tamamlandıktan sonra DDL veya
migration kaydı başarısız olursa transaction geri alınır ve yedek saklanır.
Backup/offsite/health servis ve timer'larını ayrıca kur; `/var/lib/agentrader-backups`
servis kullanıcısına ait 0700 olmalı. `offsite.env.example` ve isteğe bağlı
`alerts.env` hesap bilgileriyle doldurulmadan timer'lar etkinleştirilmez.
Hesap/env/sandbox hazır olduğunda servisler elle test edilir, ardından timer'lar açılır.
Finansal worker günlük yedek için durdurulmaz; online mod per-database tutarlılık
sunar ve tüm restore işlemlerinde uzlaştırma gerektirir.

## Yürütme yetkisinin kurulması ve kurtarılması

Servis kullanıcı hesabıyla, tüm finansal süreçler duruyorken ve borsa hesabı
boşken `beta_ops.py initialize-execution-authority --account-ref BEKLENEN_SHA256`
çalıştır. Mevcut 4.4.3 kaydını devralmak için ayrıca `--adopt-legacy` kullan.
Eski yetki dosyası doğrulanmış aynı etkin depoyu göstermeli ve belirsiz gönderim
kaydından arınmış olmalı. Önceki sürümün finansal süreçleri durdurulmalı.

`domain.sqlite3`, `initialized` mührü ve `owner.sqlite3` aynı yetki neslini
ve fiziksel yürütme deposunu doğrular. Kayıtlar uyuşmadığında finansal
gönderimler durur. Güncel ana kayıt ve mühür eşleşiyorsa
`beta_ops.py recover-execution-descriptor` kayıp, bozuk veya önceki nesildeki
descriptor'ı yeniden yazar. Kesintiye uğramış devirde aynı komut mühürde
kayıtlı hedefe doğru ilerler ve gönderim günlüğünü korur. Sonrasında restore
komutunu yeniden çalıştır. Hedefin restore bariyeri uzlaştırma boyunca sürer.

`RESTORE_HANDOVER_RECOVERY_REQUIRED` yetkinin hedefe geçtiğini ve listelenen
SINGLE oturumlarının stop kurtarması beklediğini gösterir. Hedef, yeni girişler
kapalıyken güncel pozisyon sahipliğini doğrulayarak korumayı kurabilir.

Ana kayıt ya da mühür kayıpsa veya nesiller çelişiyorsa finansal süreçleri
durdur ve dosyaları inceleme için sakla. Aynı işletim sistemi kullanıcısı
altında bütün yetki dosyalarının birlikte eski bir sete dönmesi yerel
kayıtlardan anlaşılamaz. Bu kayıtları sıradan restore işleminin dışında tut.
Güncel setin kaynağı doğrulanamıyorsa borsa pozisyonlarını, açık emirleri ve
belirsiz teslimatları uzlaştır. Ancak hesap boş, yerel yürütme kayıtları
uzlaştırılmış ve seçilen fiziksel depo doğrulanmışsa, mevcut yetki dosyalarını
çevrimdışı arşivleyip açık ilk yetkilendirme yap. Aynı prosedür yalnız kurulum
kimliği içeren 4.4.5 yetki setinin geçişi için gereklidir.

## Yedek ve geri dönüş

Migration öncesi API/worker durdurularak üç DB'nin tutarlı SQLite backup'ı alınır.
Günlük yedek aracı SQLite backup API kullanır; canlı WAL veritabanının yalnız
ana dosyası kopyalanmaz. Yedekler şifreli ve sunucu dışında tutulmalı; geri yükleme
`restore-drill` ile yeni, izole veri dizininde denenmeli. Önceki kod sürümü DB migration'ını
desteklemiyorsa yalnız sembolik bağlantıyı geri almak yeterli değildir.
Günlük yedek her yeni seti doğrular ve latest.json işaretçisini yayınlar. Aynı
uygulama/yürütme kaynaklarına ait en yeni yedi geçerli otomatik set 2 GiB hedefiyle
saklanır. Geçerli iki kurtarma noktası varsa bu iki set kapasite hedefinden
önceliklidir. Komut bu durumda retention.over_budget alanını bildirir.
Önceden yedeklenmiş bir veritabanı eksikse yeni set yayınlanmaz.
Mevcut latest.json işaretçisi ve işaret ettiği set doğrulanmadan günlük araç
yeni set yayınlamaz veya saklama temizliği yapmaz. Geçici okuma sorunu
giderilince komutu tekrar çalıştır. Kalıcı bozulmada işaretçi değişmeden kalır.
Operatör mevcut setleri doğrulayıp kurtarma noktasını belirledikten sonra
yedeklemeyi yeniden başlatır.
Sınır yalnız yönetilen yerel setleri kapsar. Büyük yeni kopya, korunacak iki set
ve restore için ayrıca boş alan ayır. Geçerli eski setin boş WAL ve SHM dosyaları saklama hesabına katılır.
Hash ile doğrulanamayan journal içeriği operatör incelemesine kalır.
Manuel veya bozuk setleri operatör inceler.
Silinmesini istemediğin bir sette .keep oluştur veya seti yedek kökü dışında
sakla. .scheduled dizini geçici kopyalama ve kilitleme için ayrılmıştır.
Otomatik bir setten restore-drill aynı yerel kilidi alır. Uzak kopyanın saklama
politikası ayrıca yönetilir.

Restore dizinini kullanırken hem uygulama hem yürütme veritabanını bu dizine
yönlendir. Eski onaylar sona erer. Kaynak ve hedef servisleri durdur. Yeni yedekler
kaynak depo yollarını kaydeder. Kaynağı ve yetki dizinini devir bitene kadar koru.

- Açık pozisyonla devir için `beta_ops.py begin-restore-handover --account-ref BEKLENEN_SHA256`
  kullan. Kaynak ile hedefin yürütme kayıtları eşleşmeli ve belirsiz gönderimler
  önce kaynakta uzlaştırılmalı. Eski sürümden kalan, terminal kanıtı kaydedilmemiş
  APPLIED SINGLE stop geçişi varsa kaynakta salt okunur plan yönetimiyle
  terminal kanıtı kaydet, ardından güncel yedek al. Hedef restore kurtarma
  işlemlerine izin verir.
- SINGLE koruması, CLI yönetimi veya uygun guardian ile güncel sahiplik kanıtına
  dayanarak kurulabilir. GRID ve NEUTRAL için operatörün borsada kapattığı
  oturumu `beta_ops.py reconcile-restore-close --account-ref BEKLENEN_SHA256 --session-id OTURUM --order-id BORSA_EMIR_ID`
  ile uzlaştır. Gerekirse her kapanış emri için `--order-id` ekle. İşlem emir ve
  gerçekleşme kimliklerini borsadan okur ve terminal kanıtla rezervi bırakır.
- Borsa hesabı boş, açık emirler kapalı ve yerel kayıtlar uzlaştırılmışsa
  `beta_ops.py complete-restore-review --account-ref BEKLENEN_SHA256` çalıştır.
  Bu komut boş bir hesabın devrini de tamamlayabilir. Yeni emirler yeni onay gerektirir.

`--account-ref` mevcut demo kimlik bilgisinin özetidir. Tek etkin depo yetkisi
kurulumun kalıcı yetki kaydına dayanır.

Yerel `preflight-preview`/`review-preview` HTTP yardımcıları localhost Host kullanır;
uzak origin modunda reddedilir. Müşteri akışında web Bot inceleme/onay yolu kullanılacak.
Bu kurulum tek sahipli; birden fazla bağımsız müşteriye ortak DB/token verilmez.

Proxy şablonunda WebSocket Upgrade/Connection aktarımı
[nginx resmi belgesine](https://nginx.org/en/docs/http/websocket.html) dayanır.
Uvicorn forwarded başlık güveni açılmaz; uygulama dış origin'i açık ayardan doğrular.
