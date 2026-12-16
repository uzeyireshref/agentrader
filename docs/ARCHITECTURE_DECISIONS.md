# Mimari kararlar ve mühendislik invariantları

## REST kota hesabı ve boşta izleme

Uygun GET okumasının yerel ağırlığı yalnız aynı havuzda ve dakikada kendisine ayrılan kayıtla düşülebilir. Bildirilen sayaç aralığı önceki bir okumayla kesişemez. Eşleşmeyen gözlem, bekleyen okumaların alt sınırını yükseltir. Dakika içinde gözlenen en yüksek değer geriye alınmaz.

[Kota veritabanı](../agentrader/shared/rate_budget.py) yeni okuma ayrılırken son iki dakikanın kayıtlarını tutar. Bir önceki dakikanın bekleyen REST okuması için tek geçerli HTTP Date, rezervin alındığı saniye ile o dakikanın sonu arasında olmalı. Pozitif başlangıç sayacından son gözleme kadar tüm artışı eşleşmiş okumalar açıklamalı. Son artış istek ağırlığıyla eşleşmeli. Ancak bu durumda gözlem eski dakikaya yazılır. HTTP saati yaklaşık olduğundan eksik veya çelişkili kanıtta güncel dakika korunur.

Yalnız giriş kilidi, izleme başarısızlığı anlamına gelmez. Kilit korunurken doğrulanmış durağan SINGLE oturumları aynı boşta bekleme süresini kullanabilir. Beklemeden sonra hesap genelinde tarama gerekir. Bu karar giriş yetkisi vermez.

## Risk kararlarının inceleme sırası

43. tur kararı uyarınca [risk motoru denetimi](ROADMAP.md#güncel-sıra) diğer emir sadeleştirme aşamalarından önce gelir. [Tek girişte altı çağrı](VERIFICATION_STATUS.md#risk-motoru-denetim-girdisi) gözlemi tek başına kontrolleri birleştirmeye yetmez. Önizleme, kalıcı rezerv ve gönderim sınırlarındaki veri tazeliği, hesap kapsamı ve hata davranışı ayrı doğrulanmalıdır.

## SINGLE web kararları · 13 Aralık 2026

* 16 Aralık ek kararı. İzleme duraklatıldığında başarılı risk kontrolü hizmeti başlatmaz. Giriş kilitliyken çoklu SINGLE kapanışı, yalnız hedef duraklatılmışsa ve inceleme dışında başka engel yoksa, bu turda hedef ve tüm eşler doğrulanmış olmak koşuluyla kalan izleme süresini kullanabilir. Hedefin yeniden doğrulanması ve gönderim sınırları korunur.

* Demo adaptörü aynı okuma aşamasında 10 saniyeden genç saat ölçümünü, duvar ve monoton saat farkı 50 ms altında kaldığında kullanabilir. Açık saat eşitlemesi her defasında borsayı sorgular. Hesap, fiyat ve koruma verileri bu yolla saklanmaz.

* Kesin NOT_SENT kanıtı kayıtlı SINGLE girişine bağlıysa kullanılmayan rezervi kapatmak için hedef sembolün iki pozisyon görünümünde ve iki açık emir listesinde boş olduğu taze verilerle doğrulanır. Diğer semboller için yeni risk kabulü çalıştırılmaz. Teslimi belirsiz girişlerde bu yol kullanılmaz. Yeni giriş yeni onay gerektirir.

* Bilinçli stopsuz SINGLE, MANAGING_WITHOUT_STOP kalır. Başka sembolde SINGLE girişi için tek varlık modu, doğrulanmış sahiplik, bitmiş giriş, dolumla eşleşen miktar ve tam COMMITTED rezerv gerekir. Otomatik teminat ekleme kapalı olmalı, değişiklik ve çıkış bulunmamalıdır. İki görünümde aynı izole cüzdan dolan miktara ayrılan teminatı aşamaz. Açık emir teminatı sıfır olmalı, cüzdan ve açık sonucun toplamı pozitif bakım teminatını aşmalıdır. Bakım teminatı başlangıç teminatından düşük olmalıdır. Cüzdan serbest bakiye sayılmaz. Yeni girişin başlangıç teminatı ve portföy limitleri ayrıca sınanır. Mevcut pozisyonu artırma yetkisi verilmez.
* Tek etkin SINGLE veya tamamı PROTECTED olan birden fazla SINGLE yanında onayın üst sınırı 8 saniyedir. İşçi hazır olmalı, bekleyen koruma veya zamanlayıcı işi bulunmamalıdır. Her giriş FILLED ve her oturum bu turda korumalı MANAGING olarak gözlenmişse 12 saniyelik pencere en erken başarılı izleme raporundan başlar. Eksik, kısmi veya duraklatılmış oturumda başlangıç izleme turunun başıdır. Önceki turun raporu süre kazandırmaz. Asgari iş bütçesi, yetki süresi ve fiziksel gönderim denetimi korunur.

* Yeni emir serbest USDT ile sınanır. Çapraz teminat mahsubunda tüm eşler değişmemiş CROSSED SINGLE olmalı, dolmuş miktarlar korunmalıdır. Her biri yalnız kendi COMMITTED rezervine kadar sayılır. LIMIT açıkken tam miktar ayrılır. Hiç dolmamış NEW girişte pozisyon teminatı ve açık sonuç sıfır, başlangıç teminatının tamamı açık emre ait olmalıdır. Açık emirlerin tamamı doğrulanmış kalan girişlerle eşleşmelidir. İptal veya süre bitiminde doğrulanmış dolum esas alınır. Geç dolum rezervi büyütür. Pozisyon ve emir teminatları ayrı ayrı USDT toplamlarına, serbest bakiye ve bağlı tutar toplamı cüzdan ve açık sonuç toplamına eşit olmalıdır. Her pozisyonun pozitif açık sonucu mahsuptan düşülür. Ek kapasite sıfırın altına inmez. Çoklu varlıkta veya kanıt eksikliğinde mahsup yoktur. Ücret, nominal ve kayıp sınırları korunur.
* Web SINGLE doğrudan açılışında onay kimliği, risk rezervi, giriş hakkının kullanımı ve ilk oturum tek SQLite işleminde kalıcılaşır. Onay kimliği sadece kayıtları eşleştirir. İlk yanıt kaybında otomatik tekrar yoktur. Oturum kurulamıyorsa sembol yeni bir yetkiyle kilitlenmez. Fiziksel gönderim ancak işlem tamamlanınca yapılır. Son denetimde gönderilemeyen emrin rezervi boşluk doğrulanana kadar korunur. Yalnız yetkilendirme ve toplu başlatma ayrı yollardır.

* Serbest bakiye ve bağlı izole teminat ayrı kaynaklardır. Tek varlıkta, açık normal emir yokken tam dolmuş korumalı SINGLE eşin bağlı ana teminatı yalnız kendi COMMITTED rezervine sayılır. Hesap ve pozisyon yanıtlarında sembol, taraf, miktar, izole cüzdan, başlangıç teminatı ve açık sonuç uyuşmalı, otomatik teminat kapalı olmalıdır. Azami örtüşme rezerv ana teminatı, broker başlangıç teminatı ve zararla azaltılmış cüzdanın en küçüğüdür. Her gönderim yeni kanıt ister.
* Yeni SINGLE emrinin farklı marjin türünde olması doğrulanmış eşleşmeyi bozmaz. Toplam teminat ve ücret kontrolü tüm rezervleri kapsar. Çapraz likidasyon payı hesaplanmadan önce izole teminatın tamamı ve tüm ücretler düşülür. Çapraz eşlerin toplu mutabakat koşulları korunur.
* Hesap modu bir sahiplik gözleminde bir kez okunur. Eşlerin sembol ayarları ayrı sınanır. Başka bir gözleme mod kanıtı taşınmaz.
* Miktar değişmeden giriş iptali veya kapanış sonuçlanabilir. Durum okuması sonlanan girişleri ve kullanıcının son 200 komutundaki sonuçlanmış azaltma kimliklerini yerel veritabanından bildirir. Bunlar yalnız yenileme tetikler. Gösterilen sonuç hesap kapsamı doğrulanan görüntüden gelir. Elle yenileme tercihi korunur.

* Günlük tavan yoksa web SINGLE giriş kararı gelir geçmişine ihtiyaç duymaz. Okunmayan günlük kayıp None kalır. Limit etkinse eksik kanıt kabul edilmez. Raporlama ve paket hazırlama tam veri sözleşmesini korur.
* Yeni SINGLE web önizlemesinde açık fiyatlı GTC, GTD ve GTX için Mark’ın altındaki alış veya üstündeki satış mesafesi fiyat kayması sayılmaz. Planın `resting_price` alanı kararı özete bağlar. Eski planlar bu yetkiyi edinmez. Teklifin onaylı referansa uzaklığı her durumda sınanır. Ters yöndeki sapma, stop, hedef, lot, borsa filtresi, portföy ve gönderim yetkisi kontrolleri sürer. Mark emir defterini göstermez. GTC ve GTD hemen eşleşebilir. Bu üç seçimden yalnız GTX deftere yazılma koşulu taşır.
* Eş oturumlu önizleme yerel rezervleri hesaba katar. Bu ön kontrol yeni bir eş basamak sorgusu eklemez. Atomik rezerv ve son aşamadaki güncel doğrulama yetkilidir.
* Duraklatılmış işçi güncel yenileme kimliğiyle koruma kanıtını yeniden okuyabilir. Teslimin uzlaştırılması için normal yönetimle aynı ana emir, liste ve gerektiğinde alt emir doğrulamaları gerekir. Bu okuma yeni bir emir veya rezerv bırakma yetkisi vermez.

## Hibrit hesap ve fiyat akışı · 13 Aralık 2026

Amaç, bilet açıkken form değişikliklerinin ve geçen sürenin Binance hesap sorgusu üretmemesi. Açık pozisyon izleme ve Guardian bağımsız çalışır.

1. Grafik ve işlem bileti aynı sunucudaki piyasa kanalını kullanır. USD-M Demo Mark akışı sembol başına paylaşılır. Mum kapanışı ve son işlem fiyatı Mark yerine kullanılamaz. Gizli sekme aboneliği bırakır. Otomatik referansta 15 saniyeyi aşan fiyat ön kontrole gidemez.
2. Terminal açılışında ve sözleşme seçiminde geçerli son kayıt varsa yaşı gösterilir. Yaş tek başına borsaya istek göndermez. Varsayılan modda kayıt bulunamazsa, onay tamamlanırsa veya izlenen oturum ya da miktar değişirse hesap görünümü yenilenir. Eksik miktar gözlemi ve eşdeğer ondalık gösterimler pozisyon değişikliği sayılmaz. Hesap bölümündeki “Hesabı yalnızca elle yenile” seçeneği bu tarayıcıda otomatik SNAPSHOT işlerini kapatır. Değişiklik bildirimi eski görünümü geçersiz kılar. Kullanıcı ön kontrolü, ayrıntılı hesaplama, bot izlemesi ve Guardian bağımsızdır. İşçi durumu ve iş günlüğü yerel veritabanından izlenir. Harici değişikliklerin anlık görülmesi garanti edilmez.
3. SINGLE taslağında teorik tutar, teminat ve brüt sonuç tarayıcıda hesaplanır. Ayrıntılı senaryo ve GRID hesabı kullanıcı düğmesiyle istenir. Bu tahminler emir yetkisi vermez.
4. Ön kontrol hesap ve sahiplik kanıtını yeniden toplar. Gönderim kendi mali kontrollerini korur. Aktif izleme turu sağlıklıysa ve koruma önceliği veya zamanlayıcı yoksa dört yürütmesiz okuma ve önizleme işi turdan kalan süreyi en fazla sekiz saniyeye kadar kullanabilir. Emir onayı ve yürütme süreleri bu değişikliğin dışındadır.
5. Yayın sonrası ölçülecek değerler boşta SNAPSHOT ve ANALYZE_PLAN sayıları, ön kontrol gecikmesi, yerel kota hataları, Mark akışının kopma sayısı ve izleme sağlığıdır. Önceki ve sonraki VPS maliyeti ayrıca karşılaştırılmalıdır.

## Dağıtım ve oturum devri

13 Aralık 2026 tarihli kısa Demo testinde kullanıcı açık pozisyonla kontrollü sürüm geçişine izin verdi. Bu izin o güncellemeye özeldir. Kilit altında otomatik aktarım yalnız paketi hazırlar. Aşağıdaki yollar gelecekte uygulanacak ve sınanacak.

1. Yalnız arayüz değiştiğinde API uyumunu doğrula ve botu yeniden başlatmadan arayüzü güncelle.
2. Bot değiştiğinde yeni girişleri duraklat. Borsada pozisyon ve emir, yerelde aktif oturum, bekleyen iş ve belirsiz gönderim yoksa kontrollü geçiş yap ve sağlığı doğrula.
3. Uzun süreli Demo veya gerçek hesapta açık pozisyon varsa tek yazıcıyı, emir kimliklerini, dolumları, rezervi ve korumaları devreden bir geçişi önce sentetik deneyle doğrula. Geçiş sırasında ek dolum ve kayıp yanıtı da sına. Güvenli devir sağlanamıyorsa çalışan yönetimi koru, bekleme nedenini göster ve koşulları yeniden değerlendir. Yeniden başlatma sonrası borsa mutabakatı tamamlanmadan yeni girişleri açma.

## İşlem bileti için veri ve koruma sözleşmesi

- Oturum izleme sağlığı backend'in mevcut `monitor_health` değerlendirmesinden beslenir. Hesap önbelleğinin yaşı, worker heartbeat'i ve operasyon projeksiyonu kendi anlamlarını korur.
- SINGLE işçi kapsamı yalnız planın seçtiği SL ve TP önerilerini içerir. Stop olmadan risk değerlendirmesi izole teminat ve masraf rezervini temel alır. İlk ön kontrol ve gönderim öncesi hesap kanıtı otomatik teminat eklemenin kapalı olduğunu doğrular.
- Stopsuz oturum `MANAGING_WITHOUT_STOP` olarak görünür. Seçili hedefler kendi broker ve alt emir kanıtına tabidir. Korunmuş eş oturum gerektiren giriş/artırma politikası ayrı uygulanır.

Kullanıcı tarafından belirlenen ürün çerçevesi tek kullanıcı, tek hesap ve hedefte tek VPS’tir. Aşağıdaki uygulama kararları kaynak ve kabul kayıtlarından belgelendi. Bunlar geçmişte her biri ayrı bir resmî karar metniyle onaylanmış sayılmaz.

| Kimlik ve bağlam | Uygulanan yaklaşım ve gerekçe | Alternatif, sınır ve korunacak özellik |
| --- | --- | --- |
| AT-01 · Yetkinin okuma ile gönderim arasında sona ermesi | Kalıcı deadline, monoton bütçe ve fiziksel REST/WS gönderiminde kontrol. Mantıksal onay ile teslim kanıtı ayrı. [Deadline](../agentrader/shared/mutation_deadline.py) · [Transport](../agentrader/shared/transport.py) · [WS](../agentrader/shared/ws_orders.py) | Yalnız ön kontrol yarışa açık. Brokerın kabul ettiği bayt geri çağrılamaz. Kesin yerel no-send ve belirsiz teslim farklı durumlar taşır. Etkin. |
| AT-02 · Fill ve iptal kapsamı | Hesap ve emir kimliğine bağlanan per-order fill, checkpoint, conditional child ve terminal gözlem. [History](../agentrader/bot/history_reconciliation.py) · [Sahiplik](../agentrader/bot/account_ownership.py) · [İptal](../agentrader/bot/cancel_commands.py) | Broker flat görünümüyle rezerv bırakma ya da belirsiz DELETE’i yineleme güvenli değildir. Broker history sınırları açık. Etkin, 4.2 koşullu. |
| AT-03 · Tek mutasyon sahibi | Fiziksel owner ve kalıcı generation/fence, API/worker ayrımı, bağımsız guardian ve offline restore sınırı. [Owner](../agentrader/shared/execution_owner.py) · [Restore](../agentrader/shared/restore_fence.py) · [Dağıtım](../deploy/beta/README.md) | Yalnız SQLite lease sahibi kesintili süreç yarışını çözmez. Linux VPS izolasyonu ayrıca ölçülür. Etkin. |
| AT-04 · Tek ortak koruma kanıtı | Mevcut `OrderEvidence` ayrıntı ve açık listeyi aynı emir üzerinde doğrular. Yeni çelişki ve zaman otoritesi kalıcıdır. Worker ve Hesap kanıtı aynı kaynak zincirinden tüketir. [Kanıt](../agentrader/bot/single_recovery.py) · [Kapanış görünümü](../agentrader/bot/close_status.py) | Yerel niyet veya tek açık emir satırı koruma doğrulaması için yetersiz. Eski ya da eşit kanıt yeni çelişkiyi temizleyemez. Etkin. |
| AT-05 · Grafikte doğrulanmış mum ve exact değerlendirme | REST/WS aynı kalıcı kümülatif OHLCV otoritesini paylaşır. Alarm karşılaştırması kesin işaret ve güvenilir önceki/şimdiki örneğe bağlıdır. Log projeksiyon çizim ve hit alanlarını aynı kesite bağlar. [Mum](../agentrader/shared/market_data.py) · [Alarm sayısı](../agentrader/chart/alarm_numbers.py) · [Grafik tarihçesi · 13813b4](DEVELOPMENT_HISTORY.md#önceki-teknik-kararlar) | Seyrek diske yazıp aradaki doğrulanmış veriyi yalnız bellekte tutmak yeniden açılışta tepeleri kaybettirdi. Fiziksel UI ve GPU ayrı kabul. Etkin. |
| AT-06 · Risk/kapanışın ortak hesabı | Ayrı giriş/stop ücretleri, likidasyon nominalinde bracket, piyasa lotuna uygun parçalar ve önce uzlaştırma. Risk artırıcı fiyatı sınırlanmayan `priceMatch` reddedilir. REVERSE önkoşulu ilk mutasyondan önce tekrar değerlendirilir. [Maliyet](../agentrader/bot/stop_costs.py) · [Lot](../agentrader/bot/lot_rules.py) · [Portföy](../agentrader/bot/portfolio.py) · [Emir kuralları](../agentrader/bot/order_rules.py) | Kapatma kapasitesi ve hedef açılış bağımsız şartlardır. Cross ve minimum lot altı gerçek broker kabulü açıktır. Etkin. |
| AT-07 · Stratejide taze mark ve recovery | Ortak mark doğrulaması, tekli/batch GRID son koruma kontrolü, bekleyen conditional child uzlaştırması ve commit anında güvenlik engelleri. [Mark](../agentrader/bot/strategy_market.py) · [GRID](../agentrader/bot/grid_runner.py) · [NEUTRAL](../agentrader/bot/neutral_runner.py) · [Arayüz işleri](../agentrader/application/bot_engine.py) | Eski watermark’ın varlığı tek başına yeterli değildir. Broker stop okumasıyla açıcı POST arasında atomiklik varsayılmaz. Etkin. |
| AT-08 · Kanonik yayın | Temiz Git arşivi, bağımlılık kilitleri, iki temiz build, offline wheel kurulumu, kaynak ve release manifestleri, binding/replay doğrulaması. [Üretici](../scripts/acceptance/run_hardening.py) · [Doğrulayıcı](../scripts/acceptance/verify_local_release.py) · [Sürüm testi](VERIFICATION_STATUS.md) | Geliştirici ağacı kanonik Git baytlarından CRLF/LF ile ayrılabilir. Epoch ve ZIP metadata, payload hash’lerinden ayrı incelenir. Etkin. |
| AT-09 · Claim’e bağlı iş sonuçlandırma | HTTP 202, uygulama işinin kuyruğa alındığını bildirir. Başarı, ret ve olağan exception aynı claim bağlı bitirme yoluna ulaşır. İş sonucu, timing ve outcome tek SQLite transaction ile yazılır. [Inbox](../agentrader/application/bot_inbox.py) · [Worker](../agentrader/application/bot_worker.py) | Geçici yazım arızasında owner yalnız sonucu yineler. Process interruption ve yitirilen sonuçta NEEDS_REVIEW, mevcut domain journal ve güvenlik engelleri korunur. 6.4 R.2 PASS. |
| AT-10 · Readiness kanıtının ayrı hata sınırı | Liveness, ilerleme, iş yürütme ve yeni finansal risk izni ayrı ölçülür. Finansal hazırlık otoritesi proof commit’inden sonra kurulur. [Readiness](../agentrader/application/worker_readiness.py) · [Terminal](../agentrader/application/bot_engine.py) | Yalnız proof yazımı kesilirse yeni risk kapatılır. Salt okunur işler ve izinli risk azaltıcı işlemler kendi guard, owner ve onaylarını uygular. Genel persistence veya restore arızası ayrı engeldir. 6.4 R.2 PASS. |

## Kalıcı mühendislik invariantları

SINGLE kapanışında giriş kilidi korunur. Yalnız bu çevrimde hedefin ve diğer SINGLE oturumlarının izlemesi doğrulandığında ve diğer oturumlar duraklatılmadığında incelenmiş kapanış kalan süreyi kullanabilir. Duraklatılmış hedefte tek kapanış emri girişin tamamını doldurmuşsa yalnız bu komutun UNKNOWN kaydı sıfır pozisyon mutabakatını engellemez. Diğer belirsizlikler ve rezerv bırakma koşulları korunur.

| Kural | Kaynak ve kabul bağlantısı |
| --- | --- |
| Eski veya eşit kanıt yeni geçerli otoriteyi geri alamaz. Recovery ilgili turda geçerli mark ve kalıcı çelişkiye göre yeni kanıt ister. | [Mark](../agentrader/bot/strategy_market.py) · [Koruma](../agentrader/bot/single_recovery.py) · 6.1 R.6, 6.2 R.10, 6.3 R.6 |
| Yerel niyet, emir teslimi, broker kabulü, gerçekleşme ve doğrulanmış aktif koruma farklı olgulardır. `PREPARED`, `SUBMITTING`, `NOT_SENT` ve `UNKNOWN` arasındaki farkı koru. Belirsiz gönderim kanıtsız tekrar edilemez. | [Journal](../agentrader/bot/order_journal.py) · [Belirsizlik](../agentrader/bot/uncertainty.py) · 4.1, 4.3, 4.4 ve 5.4 |
| Terminal emir durumu finansal uzlaştırmayı tek başına tamamlamaz. Child kimliğiyle birlikte doğru kapsam, terminal child ve gereken fill kanıtı aranır. Rezerv doğrulanmış kapanış ve uzlaştırmayla bırakılır. | [Kanıt](../agentrader/bot/single_recovery.py) · [Sahiplik](../agentrader/bot/account_ownership.py) · 4.2 ve 6.3 R.6 |
| Fiziksel gönderimde geçerli yetki, önceki onay ve ilk fiyat kontrolünden bağımsız olarak korunur. Brokerda olmayan atomiklik garanti edilmez. | [Deadline](../agentrader/shared/mutation_deadline.py) · [Transport](../agentrader/shared/transport.py) · 4.1 ve 6.3 R.2 |
| Geçici veri engeli manuel HALT kaydını veya finansal bariyeri kaldıramaz. Manuel ve otomatik recovery zorunlu kontrollerden geçer ve yalnız bağlı, giderilmiş engelleri temizler. Commit öncesi yeni engel kazanır. | [Worker](../agentrader/application/bot_worker.py) · [Terminal](../agentrader/application/bot_engine.py) · 6.3 R.6 |
| Salt okunur sorgu finansal mutasyon yapmaz. Snapshot yönetim yetkisi taşımaz. Heartbeat süreç canlılığını gösterir, finansal işlemin başarısı ayrı kayıttır. | [Sorgular](../agentrader/application/queries.py) · [Readiness](../agentrader/application/worker_readiness.py) · 4.5–4.6 ve 5.4 |
| Zorunlu koşum eksikse kabul açık kalır. Yerel regresyonlar, bağımsız kabul, kaynak sabitlemesi, Demo/VPS ve canlı kabul ayrı kanıt ister. | [Doğrulama](VERIFICATION_STATUS.md) · 5.5, 6.1 R.2, 6.2 R.8 |
| Claim zamanı ve owner, sonucu aynı iş kaydına bağlar. Bekleyen sonucu yazmak işi yinelemez. NEEDS_REVIEW kesin başarı veya kesin broker reddi bildirmez. Domain UNKNOWN, NOT_SENT ve manuel HALT kendi kanıtına bağlı kalır. | [Sonuçlandırma](../agentrader/application/bot_worker.py) · [Kalıcılık](../agentrader/application/bot_inbox.py) · [6.4 teknik geçmişi · 13813b4](DEVELOPMENT_HISTORY.md#önceki-teknik-kararlar) |
| Readiness proof kaybı eski proof’a yeni yetki vermez. Sağlıklı salt okunur iş ve izinli risk azaltma, kendi geçerli koşullarında ilerler. | [Readiness](../agentrader/application/worker_readiness.py) · [6.4 kabulü · 13813b4](VERIFICATION_STATUS.md#önceki-kabul-kanıtları) |
| Guardian, beklerken fiziksel depo ve sahiplik kanıtını salt okunur doğrular. Aktif recovery ve fiziksel gönderim mevcut özel yürütme ve otorite kilitlerini gerektirir. | [Guardian](../agentrader/bot/recovery_guardian.py) · [Otorite](../agentrader/shared/execution_owner.py) |

Revizyon, karşı örnek ve sonuçlar [teknik geçmişte](DEVELOPMENT_HISTORY.md).

## 6.7 mimari kararları

F3 runner sınırları KEEP. S2 G02 PASS / KEEP ve U2 G04 PASS / KEEP. S2.C1 boş execution deposunda şema, user_version ve execution kimliğini atomik kurar. U2.C1–C5 terminal işini doğrulanmış oturum ve istek nesline bağlar. F4 finansal okuyucu alternatifi CONDITIONAL PASS / DEFER. [Teknik geçmiş · 13813b4](DEVELOPMENT_HISTORY.md#önceki-teknik-kararlar) · [Açık koşullar](VERIFICATION_STATUS.md#67-sonrası-açık-koşullar)

## Salt okunur demo CI dağıtımı

main push'ta tam izole yerel kabul ve iki wheel eşliği sonrası OIDC/IAP ile paket aktarılır. Yerel onaylı root aracı manifesti, commit'i, migration eşliğini ve finansal/iş kuyruğu engellerini doğrular. Geçiş öncesi yedek ve kontrollü servis duruşu uygulanır. Aktivasyon sağlıksızsa servisler durur; eski finansal DB otomatik geri yüklenmez. Root aracının değişimi otomatik uygulama dağıtımından ayrıdır. İlk gerçek zincir 47151001547 PASS; bu karar finansal veya canlı broker kabulünü genişletmez. [Uygulama](../deploy/github/server_deploy.py).

## SINGLE MARKET onayı ve ilk koruma izleme fazı

Worker broker tarafından kabul edilen onaylı MARKET girişini özgün oturum ve intent üzerinden tamamlar. Koruma izleme fazı onay işinden ayrı HTTP süre sınırıyla aynı oturumu uzlaştırır. Fiziksel sahip ve son gönderim denetimleri geçerliliğini korur. Binance close-all SL/TP yanıtında `reduceOnly` türetilmiş bir alandır. Emir kapsamı, sıfır miktar, zaman ve iki görünüm kanıtı korunur. Fiziksel sahipliği almış guardian olağan SINGLE için tek yönetim turunda aynı kontrol zincirini kullanır. [VPS gözlemi ve kabul sınırı · 13813b4](VERIFICATION_STATUS.md#önceki-kabul-kanıtları).

Normal emir ve koşullu emirlerin ayrıntı, açık liste ve gönderim öncesi yeniden okuması `single_recovery.py` içindeki karar alanları eşliğine bağlanır. Ayrıştırma ve ham journal görünümü korunur. Etkisiz broker göstergesi, eksik mali kanıt ve gerçek değer çelişkisi farklı sonuçlar üretir. Koruma journal’ı, intent/child kapsamı ve broker zaman sırası üzerinde önceki kuralları uygular. [Dış ve yerel kabul · 13813b4](VERIFICATION_STATUS.md#önceki-kabul-kanıtları).

## SINGLE kademeli dolum

Yeni SINGLE web biletlerinde GTC, GTD ve GTX için kademeli dolum varsayılan olarak açıktır. Seçim önizlemeden önce yapılır ve onaylanan planın özetine `entry.partial_fill=KEEP` olarak girer. Bu alanı taşımayan planlar kısmi dolumda kalanı geri çeker. İlk gönderim izni, onaylı miktarı artırmaya veya yeni bir emir göndermeye yetki vermez. Bekleyen miktar ilk emrin kimliğiyle izlenir ve risk rezervi korunur.

Kademeli dolumda pozisyon, emir ve gerçekleşmeler aynı miktarı doğruladıkça seçilmiş tam pozisyon korumaları ek dolumları da kapsar. Plan süresi, girişin geri alınması, ilk çıkış hedefi, takip stopunun etkinleşmesi ve kapanış kalan girişi durdurur. İptal talebi ile borsanın nihai sonucu arasında ek dolum gelebilir. Belirsiz iptal ikinci kez gönderilmez. Sabit miktarlı hedefler giriş sonlandıktan sonra gerçekleşen miktar üzerinden hesaplanır.
