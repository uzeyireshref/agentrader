# Kullanıcı eylemleri için teşhis kayıtları

`agentrader.error/1` şemalı JSONL, başarısız bir kullanıcı eylemini tekrar incelemek için güvenli girdiyi, aşamayı ve eldeki hata kanıtını saklar. Bir ret kaydı doğrulamanın doğru çalıştığına dair hüküm vermez. `job_state`, `domain_state` ve varsa `exchange.delivery_status` birlikte okunur. `FAILED` ve `UNKNOWN` birleşimi işin başarısız raporlandığını ve broker tesliminin belirsiz kaldığını gösterir. Kayıtların finansal yürütme veya uzlaştırma yetkisi yoktur.

## Kapsama haritası

| Girdi ailesi | Yakalama noktası |
| --- | --- |
| Web eşleştirme, logout, host/origin, oturum ve özel API sınırı | `api/app.py`, `api/session.py` ve ortak HTTP hata kaydı. Kimlik doğrulaması için sabit güvenli kod kullanılır. |
| SINGLE/GRID/NEUTRAL plan, ön kontrol, risk/bütçe, bot açma/durdurma, hesap/pozisyon ayarı, emir ve batch, SL/TP, iptal, timer, uzlaştırma | `/api/bot/jobs` kabul reddi ve `BotJobCompletion` sonrası domain sonucu. `job_id`, `review_id` ve `command_id` mevcut kayıtlara bağlanır. Aynı işi paylaşan bağlı terminal girişimleri kendi sonuç sorgusu kimliğini kullanır. |
| Manuel hesap yenileme, iş ayrıntısı ve özel sorgu | Bağlı terminalde açık yenileme için sonuç sorgusu işaretlenir. Normal hesap ve senaryo polling’i mevcut kuyruk kaydını kullanır. |
| Grafik planı ve onay | Özel HTTP sınırı ve approval worker yeniden doğrulama sonucu. Review girişiminde yalnız izinli alanlar kayda girer. |
| Genel `runtime.inspect` komutu | HTTP kabul reddi ve uygulama worker’ının mevcut hata sonucu. |
| Çizim oluşturma/düzenleme/silme, işlem grubu, not, kopyalama/yapıştırma, profil, şablon, restore, gösterge ayarı, alarm | HTTP ortak JSON ve hata sınırı. Varsayılan FastAPI retleri HTTP durumu ve varsa izinli query bilgisi taşır. |
| Grafik ve gösterge hesaplama, binding, gölge takip ve sinyal önizleme | HTTP ve ilgili domain sonuç yakalama noktaları. HTTP 200 içindeki başarısız sorgu öğesi, indeks ve teknik kodla görünür. Başlatılan kural uygunluk sorgusu, replay ve yerel tarihçe okuması manuel GET işareti taşır. |
| Piyasa ve grafik okumaları | Manuel HTTP tüketicisi isteğe UUID biçiminde `X-Agentrader-User-Attempt` ekleyebilir. Piyasa WS ve feed yaşam döngüsü, otomatik UI session yayını ve rutin okumalar mevcut kayıtlarını kullanır. |
| Doğrudan tarayıcı retleri | Plan, hesap/emir komutu, alarm, çizim paketi, tarih, gösterge, kural, şablon, yerel tarihçe, grafik onayı ve doğrulaması olan prototip formları. Kimliği doğrulanmış aynı-origin tarayıcı `POST /api/diagnostics/client-errors` kullanır. |
| Operatör CLI’si | `python -m agentrader` girişinde açık kullanıcı eylemine bir kimlik verilir. İzinli `argparse` alanları, ilgili komut veya plan dosyasındaki güvenli değerler ve mevcut ret/sonuç sınırları kullanılır. Otomatik guardian ve strateji izleyicileri mevcut kayıtlarını kullanır. |

Oturum açılmadan tarayıcıda duran form, çevrimdışı tarayıcı, sunucuya erişemeyen istemci ve tarayıcının izlemeden kapandığı yinelenmiş kuyruk isteği için teşhis kapsamı sınırlıdır. Kabul edilmiş ana iş kendi kuyruk sonucunu korur. HTTP sonucu olmayan ağ kesintisi veya kapatılan izleme, broker reddi olarak çıkarımlanmaz. Programatik olarak API, worker veya CLI giriş sınırını atlayan doğrudan domain çağrıları mevcut domain kayıtlarını kullanır.

## Hesap ayarı karşılaştırması

`ACCOUNT_SETTINGS_MISMATCH` kaydında `input` veya onaya bağlanan `review_input`, formdaki güvenli kaldıraç ve teminat değerini taşır. `normalized` karşılaştırılan plan değerlerini, `observed` kullanılan hesap değerlerini ve ölçülmüş yaşı taşır. `observation_source=BINANCE_USDM_SYMBOL_CONFIG` yalnız bu snapshot toplayıcısının işaretlediği kaynak için yazılır. `observed_at` snapshot toplamanın başlangıcıdır. `checked_at`, `age_seconds` ve `max_age_seconds` kontrol sırasında kullanılan yerel freshness ölçüsüdür. Tanı için ek hesap sorgusu yapılmaz.

## SINGLE onayında ikinci ön kontrol

SINGLE onayı ikinci ön kontrolden sonra hata verirse `approved_preflight` onaylanan mark fiyatını, planın referans fiyatını ve lot miktarını taşır. `second_preflight` gönderim öncesi ikinci okumadaki mark fiyatını ve derleyicinin hesapladığı miktarı taşır. Miktar hesaplanmadan ret oluşmuşsa miktar alanı boş kalır. Önceden oluşturulmuş ve mark kaydı olmayan önizlemede referans ve miktar korunur. Tanı için ek broker sorgusu yapılmaz.

## Kalıcılık ve operatör kullanımı

Servis unit’leri `LogsDirectory` ile API ve worker’a sırasıyla `/var/log/agentrader-diagnostics/api` ve `/var/log/agentrader-diagnostics/worker` dizinlerini verir. Dizin modu `0700`, kayıt ve kilit dosyaları `0600`. Operatör CLI’si yetkili ve ayrı bir dizin için `AGENTRADER_ERROR_DIRECTORY` ile açılabilir. Her dizin 5 MiB aktif `errors.jsonl` ve en fazla üç eski dosya tutar. Her olay 8 KiB, her yazıcı kuyruğu 256 kayıtla sınırlıdır. Aktif dosyaya yazım ve rotasyon aynı kilit altında yapılır. Kuyruk kaybı, bozuk son satır ve disk arızası güvenli sayaçlarla `USER_ERROR_RECORDS_DROPPED` olarak süreç loguna gider. Ani sonlanmada henüz yazılmamış kayıtlar kaybolabilir. Satırın `release.commit` alanı, varsa çalışan release manifestinden gelir.

Yetkili operatör önce döndürülmüş dosyaları en eskiden başlayarak, ardından etkin `errors.jsonl` dosyasını alabilir. `event_id` ile aynı olay, `attempt_id` ile bağımsız kullanıcı girişimi, `job_id` ile mevcut BotInbox sonucu aranır. Dosyalar uygulama release dizini ve SQLite yedeği dışında tutulur. Sunucuya kurulum ve salt okunur restart/release tatbikatı ayrı kabul gerektirir. GitHub’ın mevcut wheel değişimi systemd unit’lerini tek başına kurmaz. [Dağıtım sözleşmesi](../deploy/github/README.md) · [systemd dizinleri](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html)

Otomatik oturum izlemesi de aynı JSONL akışını kullanır. Yakalanan bir REST hatası için `broker_request` izinli yöntem ve route, gözlenen aşama, deneme numarası, geçen süre, varsa kalan süre bütçesi ve yeniden denenebilirlik alanlarını taşır. Süre birimi milisaniyedir. Yanıt başlığı gelmeden kesilen ve daha dar aşaması kanıtlanamayan hatalar `connect_or_headers` olarak görünür. HTTP durumu, Binance kodu ve teslim sınıfı mevcut `exchange` alanında yer alır.
