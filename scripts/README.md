# Geliştirme ve doğrulama komutları

| Dizin | Kapsam |
| --- | --- |
| [bot](bot/) | Demo kabulü, kontrollü kapanış, izleme ve görev hazırlığı |
| [chart](chart/) | Grafik ve arayüz doğrulamaları, fixture, replay, sürüm adayları |
| [integration](integration/) | Bot–grafik arayüzü ve uçtan uca kabul |
| [maintenance](maintenance/) | Proje yapısı, yerel API ve işletim araçları |
| [acceptance](acceptance/) | Geliştirme regresyonu, güvenilirlik ve paket doğrulaması |
| [research](research/) | Tarihli araştırma verilerini üreten ve sınayan araçlar |

Komut örnekleri proje kökünden çalışır. Testler için kilitli Ubuntu ortamını ve [derlemenin](../deploy/github/build.sh) ağ izolasyonunu kullan. Gerçek veritabanı veya kimlik bilgisi içermeyen geçici bir kaynak kopyasında çalış. Python testlerinde geçici yetkiyi [pytest ortamı](../tests/conftest.py) sağlar.

## Yerel kontrol seçimi

| Amaç | Komut ve sınır |
| --- | --- |
| Yerleşim | `python scripts/maintenance/check_project_layout.py` yerel Python importlarını, belge yollarını, taşıma kaydını ve tarayıcı paketlerindeki hedefleri denetler. |
| Hızlı API kontrolü | `python scripts/maintenance/check_local_api.py` geçici depolarda gerçek loopback istekleri ve yeniden başlatma kullanır. |
| Geliştirme regresyonu | [validate_development.py](acceptance/validate_development.py) Python testlerini ve çizimler dahil API kontrolünü çalıştırır. Eksik, atlanmış veya hatalı test ve değişen korumalı dosya kabulü engeller. Koşular ayrı raporlanır. |
| Yerel sürüm kanıtı | [run_hardening.py](acceptance/run_hardening.py) bağlama ve replay kanıtını, frontend derlemesini, testleri ve ölçümleri aynı kopyada doğrular. [verify_local_release.py](acceptance/verify_local_release.py) üretilmiş raporu kaynağa karşı denetler. |
| Ayrı güvenilirlik deneyi | [run_reliability.py](acceptance/run_reliability.py) seçilmiş testleri kaydedilen tohum ve adım sayısıyla çalıştırır. |

## Göreve göre kabul

| Değişiklik | İlk kontrol | Karşı örnek |
| --- | --- | --- |
| Belge ve taşıma | [Yerleşim kontrolü](maintenance/check_project_layout.py) ile temiz kopyada import ve yolları tara. Ajan rehberinin bağlantılarını ve başlıklarını ayrıca kontrol et. | Yerel raporlar olmadan başla. Eksik kaynak bağlantısı hata vermeli. |
| SINGLE web | [Terminal](../tests/test_bot_terminal.py), [çoklu oturum](../tests/test_multi_session.py) ve [tarayıcı](../tests/browser/single_web.py) senaryolarını seç. Tarayıcı dosyasını yalnız izole pytest koşucusunda açıkça hedefle. | Kayıp yanıtta aynı kimlikle sonucu yeniden bul. İkinci gönderim olmamalı. |
| Ortak yürütme | [SINGLE](../tests/test_v2_runner.py), [stop yenileme ve kapanış](../tests/protection/test_stop_recovery.py), [GRID](../tests/test_grid_runner.py) ve [NEUTRAL](../tests/test_neutral.py) yollarında etkilenen kararları izle. | Engelli tarafın yanında izinli eşin ilerlediğini ve kalan rezervi doğrula. |
| Paket ve dağıtım | [Yerel sürüm](acceptance/verify_local_release.py), [wheel](acceptance/check_beta_wheel.py) ve [dağıtım sınırı](../deploy/github/test_deploy.py) kontrollerini kapsamına göre seç. | Eksik veya değişmiş girdinin kabul edilmediğini doğrula. |

Finansal deneyleri kilitli Ubuntu 24.04 ortamında sentetik broker, geçici SQLite ve alt süreçleri kapsayan ağ izolasyonuyla çalıştır. Bağımsız incelemede aynı kaynakta farklı bir olay sırası kullan ve beklenen sonucu ayrı gözlemlerden çıkar.

## Test keşfi ve ayrı koşular

[Çevrimdışı kabul](acceptance/run_hardening.py) ağ izolasyonunu dışarıdan alır. Linux koşucusunu ve alt süreçlerini [derleme betiğindeki](../deploy/github/build.sh) gibi izole et. Linux derleme akışı ayrıca paket üretir. Yalnız keşif için izole ortamda `python -m pytest --collect-only -q tests` yeterlidir.

| Koşu | Kapsam ve sınır |
| --- | --- |
| Python regresyonu | Pytest `tests/` altında alt dizinler dahil test modüllerini keşfeder. [Koruma senaryoları](../tests/protection/) ayrıca tek grup olarak çalıştırılabilir. `conftest.py` ve `helpers/` ortak ortam sağlar. [Kapanış ve lot kuralları](../tests/helpers/protection_cases.py) ile [stop reddi](../tests/helpers/stop_rejection.py) ayrı kurulumlardır. [Güvenilirlik](acceptance/run_reliability.py) aynı modüllerden seçtiklerini farklı tohum ve adım ayarlarıyla yeniden çalıştırır. Sayıları toplama. |
| React regresyonu | Kökten `python scripts/chart/generate_indicator_reference.py` çalıştır. Kilitli bağımlılıklar kurulduktan sonra `frontend` içinde `npm test` doğrudan `tests/*.test.ts` ve `tests/*.test.tsx` dosyalarını seçer. Alt dizinler ve farklı son ekler için açık seçim gerekir. |
| Koruma kanıtı | Tam kabulde [Python üreticisi](../tests/protection/test_protection_snapshot.py) liste ve ayrıntı gözlemlerini aynı koşuya özel geçici dizine yazar. [React tüketicisi](../frontend/tests/integration/protectionSnapshot.tsx) npm komutuna ayrıca eklenir. Önceki koşunun dosyaları kullanılmaz. |
| Ayrı sınamalar | [SINGLE Chrome](../tests/browser/single_web.py) için izole pytest içinde dosya yolunu açıkça ver. [Grafik tarayıcı girdisi](../frontend/tests/browser/render-recovery.ts) Node testi değildir. [Dağıtım sınırı](../deploy/github/test_deploy.py) Linux üzerinde ayrı unittest keşfi kullanır. |

Test taşıdığında keşfedilen kimlikleri ve TAP sonuçlarını karşılaştır. [Linux kabulündeki](acceptance/check_beta_linux.py) doğrudan dosya adlarını, güvenilirlik listesini ve entegrasyon betiklerini de kontrol et. Mali senaryoları yalnız aynı test adına bakarak birleştirme.

[CLI yardımcısı](../tests/helpers/cli_result.py) verilen veritabanını komuta bağlar, çıkış kodunu doğrular ve standart çıktıyı JSON olarak okur. Yetki, hata sırası ve gönderim sayısı her senaryonun kendi sorumluluğudur.

## Yerel çıktılar

Kaynak aramasında önce `git grep` kullan. Aşağıdaki dizinler temiz checkout ile gelmez. Eksik kabul girdisini ilgili üreticiden veya aynı revizyonun arşivinden doğrula.

| Yol | Kullanan mekanizma ve saklama gerekçesi |
| --- | --- |
| `.tmp/beta-linux-dependencies`, `.tmp/beta-linux-wheelhouse` | [Linux hazırlığı](acceptance/prepare_beta_linux_dependencies.py) ve [kurulum](acceptance/check_beta_install.py) yolları konuma bağlıdır. |
| Tarihsel `.tmp/R` yolları | [Kabul kaydında](../docs/VERIFICATION_STATUS.md#kanıtların-konumu) belirtilen dış arşivde aranır. Git kopyalarını ve ilk hatalı koşuları içerir. |
| `reports/hardening-20261117` | [Yerel kabul](acceptance/run_hardening.py) raporu üretir. [Paketleme](../deploy/github/build.sh) aynı yoldan okur. |
| `reports/rea-chart`, `tools/rea` | Yerel grafik araştırmaları ve [tarayıcı kontrolü](chart/check_alert_channels.mts) için veri ve Playwright bağımlılığı. |
| `releases` | [Grafik geri yükleme deneyi](chart/check_chart_candidate_restore.py) belirli bir arşiv bekler. [Beta kabulü](acceptance/run_beta_preflight.py) yeni tarihli paket üretir. |

[Kasım araştırmasını](research/verify_research_closure.py) yeniden doğrularken `--installed-skill` ile ayrı kurulum dizinini açıkça seç. Dosyaları [depo becerisiyle](../.agents/skills/agentrader-exchange-development/SKILL.md) bayt düzeyinde karşılaştırır. Bu kıyas yalnız araştırma doğrulaması içindir. Geliştirme için kişisel kurulum gerekmez.

## Tarayıcı kabulü

[Tarayıcı paketlerinde](chart/run_chart_acceptance_packages.py) senaryolar betik yoluna göre seçilir. `--only` yalnız seçili kontrolün sonucunu verir. Kısmi koşuyu tam paket kabulü sayma. `--resume` yalnız aynı kaynak, yardımcılar ve derleme için kullanılabilir. Ana betiğin özeti değişince eski sonuç tekrar kullanılmaz. Yeni kabul için boş bir `--output-dir` seç.

- [Gösterge kontrolü](chart/check_chart_indicators.py) varsayılan olarak beş göstergeyi, `--core-only` ile iki EMA ve RSI’ı sınar. [Geleneksel kanal](chart/check_chart_legacy_channel.py) eski kayıtları okuma sözleşmesini, [kanal ailesi](chart/check_chart_channel_family.py) güncel geometriyi korur.
- [İzole tarayıcı koşucusu](chart/run_isolated_browser.py) derlenmiş web varlıklarını geçici bir portta sunar. TypeScript için `frontend/node_modules` altındaki tsx, yerel `tools/rea/runtime/node_modules/playwright-core` ve Chrome gerekir. Python Playwright senaryoları ayrıca kendi Python bağımlılığını ister.
- Alarm kabulü için önce [kanal](chart/create_channel_fixture.py), [sıklık](chart/create_intrabar_fixture.py), [bildirim](chart/create_notification_fixture.py) ve [takvim](chart/create_schedule_fixture.py) örneklerini aynı izole kopyada üret. Örnek seçim komutu `python scripts/chart/run_chart_acceptance_packages.py G10_UI --only alert-schedule --output-dir reports/calendar-check`.
- Canlı piyasa gözlemleri ve yetkili Demo komutları ayrı kapsamdadır. Bot ve entegrasyon betiklerini topluca çalıştırma.
