# Müşteri demo betası — 21 Kasım 2026

> Kasım pilot taslağıdır. Güncel tek kullanıcı kapsamı [proje bağlamında](../../PROJECT_CONTEXT.md), etkin görevler [yol haritasında](../../ROADMAP.md).

## Hedef ve sınır

Tek davetli müşteri için ayrı sunucu, ayrı veri depoları ve ayrı Binance USD-M
demo hesabı ile internetten erişilebilir grafik ve bot. Gerçek para, çok kiracılı
kullanım ve yeni strateji bu teslimin kapsamında değil. Mevcut onay, risk,
tek-yazıcı kilidi ve belirsiz emirleri tekrar göndermeme kuralları korunur.

## Başlangıç bulguları

- React/Vite çıktısı Python API tarafından sunuluyor; ayrı frontend sunucusu gerekmiyor.
- API ve piyasa WebSocket'i yalnız localhost/HTTP kabul ediyor.
- Tarayıcı oturumu HttpOnly/SameSite cookie kullanıyor; mevcut cookie Secure değil.
- Yerel otomatik giriş ters proxy arkasında kapatılmalı.
- Bot worker HTTP yaşam döngüsünden ayrı ve açık demo yürütme seçeneğine bağlı.
- SQLite uygulama/işlem/piyasa depoları ayrılmış; bu sürüm tek sahipli.
- Yerel kabul komutları mevcut; gerçek tarayıcı ve Binance kabulü ayrıca gerekli.
- Çalışma ağacında kullanıcıya ait grafik değişiklikleri var; korunacak ve kabulde test edilecek.

## Uygulama sırası

| Paket | İş | Kabul ölçütü | Durum |
| --- | --- | --- | --- |
| B01 | Kod incelemesi ve bu plan | Mimari ve yayın engelleri kaynak koddan belirlenmiş | Tamamlandı |
| B02 | Açık HTTPS origin ayarı, HTTP/WS sınırı, tüm API erişim koruması, Secure cookie | Yerel davranış korunur; yanlış origin/host ve yetkisiz WS reddedilir | Uygulandı; 9 izole erişim testi geçti |
| B03 | Mevcut kaynaklardan build ve yerel kabul | Frontend/Python/reliability geçer; güncel hash doğrulanır | İlk tur geçti; güncel sunucu öncesi sonuç preflight.json'dan okunur |
| B04 | Linux dağıtım paketi | Loopback API, HTTPS proxy, ayrı worker, kalıcı veri ve secret dosyaları | Yerel nginx→HTTP→WSS ve 8 unit doğrulandı; gerçek sunucu kurulumu bekliyor |
| B05 | Geri bildirim ve işletim | Sürüm/bot/emir kimliği ile sorun kaydı, sağlık uyarısı, yedek/geri dönüş tatbikatı | Yerel araçlar/timer/şifreleme/tatbikat hazır; gerçek offsite ve uyarı teslimi bekliyor |
| B06 | Sunucuda tarayıcı ve demo kabulü | Grafik→önizleme→onay→emir→gerçekleşme→durdurma doğrulanır | Bekliyor |
| B07 | Gözetimli pilot | 48–72 saat ve aşağıdaki kesinti senaryoları; kritik açık hata yok | Bekliyor |

Durumlar kanıta göre güncellenir. Yerel test başarısı internet yayını veya Binance
kabulü olarak gösterilmez. Gerçek demo emirleri ayrı, açık test senaryosu ile yapılır.

## Altyapı kararı

Mevcut sunucu/alan adı yok (kullanıcı yanıtı). Başlangıç mimarisi önerisi:
Linux VPS, tek müşteri, tek API süreci ve ayrı tek bot-worker; aynı origin altında
HTTPS ve WebSocket destekli reverse proxy. İlk kapasite bütçesi 2 vCPU/4 GB RAM;
bu bir ölçüm sonucu değil, pilotta bellek/CPU/disk gözlemleriyle doğrulanacak.
Sunucu bölgesinden Binance Demo erişimi satın alma öncesi kontrol edilecek.
Sağlayıcı/fiyat ve alan adı seçimi henüz yapılmadı; ücretli kaynak oluşturulmadı.

Somut başlangıç adayı: DigitalOcean Basic Regular 2 vCPU / 4 GiB / 80 GiB,
21 Kasım 2026 kontrolünde aylık 24 USD listeleniyor; alan adı, vergi ve yedek
ayrıca bütçelenmeli. Fiyat ve bölge uygunluğu satın alma ekranında yeniden kontrol
edilmeli. Bu kapasite, uygulamaya özel yük testi sonucu değildir.
[Resmi fiyat](https://www.digitalocean.com/pricing/droplets).
Alternatif Hetzner Cloud; bölge ve seçili planın güncel fiyatı konsolda doğrulanacak.
[Resmi ürün bilgisi](https://www.hetzner.com/cloud/).

Teknik tercih: x86 Linux, Python >=3.12, nginx TLS proxy ve systemd. Docker
zorunlu değil; mevcut CLI ve tek-yazıcı modelini doğrudan koruyan ilk pilot kurulumu.
Sunucu hesabı/SSH ve DNS erişimi olmadan internette dağıtım tamamlanamaz.

## Yayın koşulları

- API yalnız loopback dinler; internetten sadece HTTPS proxy erişilir.
- Proxy Host/Origin değerlerini korur; istemciden gelen kimlik başlıklarına güvenilmez.
- Uzak modda yerel otomatik giriş yasak, tüm API ve piyasa WS kimlik doğrulamalı.
- Her beta kurulumu bir kullanıcı/hesaba ait; paylaşılan token çok kullanıcılı yetkilendirme değildir.
- Anahtarlar repo, tarayıcı, komut satırı ve loglara girmez; servis ortam dosyasında tutulur.
- Yeni makinede boş ve ayrı depolar; yerel kullanıcı verileri kopyalanmaz.
- DB yedeği SQLite backup yöntemiyle tutarlı alınır; tek dosya canlı kopyası kullanılmaz.
- Geri dönüş uygulama sürümü yanında DB migration uyumluluğunu da doğrular.
- Worker restart kör emir tekrarı veya otomatik yeni finansal onay üretmez.
- Durdurma semantiği testte açık: yeni iş, bekleyen emir, açık pozisyon ayrı gözlenir.

## Kabul senaryoları

| Senaryo | Beklenen kanıt |
| --- | --- |
| Mum ve işlem kaynağı | USD-M demo LAST_PRICE, sembol/aralık/zaman uyumu |
| Grafik→bot | Aynı sinyal/istek kimliği tekrarlandığında tek iş/emir |
| Emir sonucu | Kabul/ret/kısmi gerçekleşme/iptal/UNKNOWN ayrı; borsa kimlikleriyle eşleştirme |
| Yanıt kaybı | Önce kimlikle sorgulama; belirsiz mutasyonu kör tekrar yok |
| WS kopması | Yeniden bağlanma, eski callback'in etkisizliği, eksik durum uzlaştırması |
| Worker/API restart | Tek yazıcı, kayıt korunması, inceleme gereken durumu sağlıklı göstermeme |
| Tarayıcı kapanması | Worker devam eder; tekrar girişte doğru durum görünür |
| Erişim | Yanlış host/origin/token reddi, Secure cookie, otomatik giriş kapalı |
| İşletim | Sağlık uyarısı, yedekten geri yükleme, önceki sürüme dönüş |

Pilot geri bildiriminde beklenen/görülen davranış, UTC zaman, uygulama sürümü,
bot/iş/sinyal/emir kimliği ve gerekirse ekran görüntüsü alınır; secret alınmaz.
Öncelik: işlem doğruluğu ve veri kaybı → erişim/kesinti → kullanım → özellik.

[Sorun kayıt şablonu](FEEDBACK.md) · [Dağıtım adımları](../../../deploy/beta/README.md)

## İlk uygulama sonucu (önceki tur)

- Uzak mod yalnız `AGENTRADER_PUBLIC_ORIGIN=https://...` açık ayarıyla etkin.
- API loopback dinlemeyi korur; HTTP ve WS aynı Host/Origin kuralını kullanır.
- Uzak mod tüm API verisini ve piyasa WS'ini doğrulanmış oturuma bağlar.
- İlk sayfa giriş ekranıdır; giriş anahtarı kalıcı JS depolarına yazılmaz.
- Uzak cookie Secure/HttpOnly/SameSite=strict ve `/` kapsamlıdır; çıkış aynı kapsamı siler.
- Yerel modun mevcut `/api` cookie kapsamı ve erişim davranışı korunur.
- Web bağımlılıklarına Uvicorn için `wsproto` eklendi.
- 9 yeni izole test dahil tam kabul: 1731 Python, 514 frontend, build,
  reliability, veri erişimi ve gösterge benchmark komutları başarılı.
- Kaynak doğrulaması: 620 dosya; `LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING`.
  Kanıt: `reports/hardening-20261117/release-validation.json`.
- Proje yapısı ve belge bağlantı kontrolü başarılı.
- Linux/nginx/systemd şablonları henüz gerçek sunucuda doğrulanmadı.
- Gerçek tarayıcı/HTTPS/WSS, Binance hesabı/emir kabulü ve 48–72 saat pilot bekliyor.
- Sunucu oluşturulmadı, müşteri erişimi açılmadı ve finansal emir gönderilmedi.

Yerel kabul boyunca giriş ekranı tamamlanınca kaynaklar değiştiği için ilk tur
hash kapısında reddedildi; sonuç başarılı diye kaydedilmedi. Yukarıdaki sonuç,
kaynaklar sabit tutularak baştan çalıştırılan ikinci tam kabul turuna aittir.

## Sunucu öncesi işletim hazırlığı

- SQLite bakım ve canlı yedekleri, checksum/bütünlük kontrolü ve ayrı dizine restore aracı.
- Beta API/worker başlangıcında bakım kilitleri; restore inceleme işaretinde demo worker yürütme reddi.
- API, worker/kuyruk, execution belirsizliği, disk ve yedek tazeliği için sağlık komutu.
- Günlük backup, şifreli offsite copy, health timer ve sabit gövdeli HTTPS uyarı şablonları.
- Linux runtime/build bağımlılık kilidi; checksum'lı, kullanıcı verisi taşımayan release paketi.
- Application migration ve storage/execution kodu uyuşmazlığında rollback reddi.
- Normal HTTP önizleme/onay/runner akışı, çift onay, yanıt kaybı ve restart testleri.
- Gerçek Chromium'da yerel TLS/WSS, 300 sentetik mum, Secure cookie, giriş/çıkış,
  mobil taşma ve oturum anahtarının kalıcı JS deposuna yazılmaması kontrolü.
- Yerel Ubuntu'da gerçek nginx→loopback API→WSS testi ve rclone crypt şifreleme/çözme turu.

Tek komut: `python scripts/acceptance/run_beta_preflight.py`.
Sonuç: `reports/customer-beta-20261121/preflight.json`.
Bu raporda `passed=true` ve güncel hashler olmadan teslim tamamlandı sayılmaz.
Sunucu, DNS, güvenilir TLS sertifikası, gerçek uyarı/offsite teslimi, Binance Demo
hesap/emir kabulü ve gözetimli pilot ayrı dış kabul işleridir.

[Bakım ve geri dönüş kılavuzu](OPERATIONS.md)
