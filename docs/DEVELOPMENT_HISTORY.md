# AgentTrader teknik gelişim geçmişi

## 18 Aralık 2026 · İstek üzerine hesap yenileme

e552740 görünür pozisyonlar için sabit aralıklı hesap okuması başlatıyordu. Bu yol kaldırıldı. Hesap ve pozisyon düğmeleri aynı okumayı kullanır. Son kayıt zamanıyla görünür kalır. Tekrarlanan sonuç bildirimi yeni okuma başlatmaz. [Kabul kapsamı](VERIFICATION_STATUS.md#hesap-önbelleği).

## 18 Aralık 2026 · Hesap görünümünde otomatik yenileme

Pozisyon miktarı sabitken işçi durumu güncellense de hesap görüntüsü yenilenmiyordu. Hesap sekmesi artık tabloda gösterdiği açık pozisyonlar için aynı durum döngüsünde yeni görüntü istiyor. Elle yenileme tercihi ve 15 saniyelik güvenlik sınırı korunuyor. [Doğrulama](VERIFICATION_STATUS.md#açık-pozisyonların-otomatik-yenilenmesi).

## 18 Aralık 2026 · Terminal paketinin sabitlenmesi

Sekiz aşamanın 71 dosyalık kapsamı 77f0872 içinde sabitlendi. İlk deneyin kaynak baytları doğrulandı ve Git arşivinden yerel kabul tekrarlandı. İki temiz kurulumda paket içeriği, bağımlılıklar ve kurulu grafik doğrulaması geçti. [Paket özetleri ve sınırlar](VERIFICATION_STATUS.md#terminal-kaynak-ve-paket-doğrulaması). Demo dağıtımı ve finansal yürütme yapılmadı.

## 18 Aralık 2026 · Terminalin birleşik kabulü

Yanlış ortam ve ürün bilgisi taşıyan hesap yanıtları Demo etiketiyle gösterilebiliyordu. Önbellek ve iş yanıtları artık aynı doğrulamadan geçiyor. Eski kayıtlarda iki alanın birlikte bulunmaması destekleniyor. Hücreleri olmayan grid analizinde teminat özeti korunuyor.

Tarayıcı deneyi oturumun stop kaydını ve sentetik borsadaki stopu ayrı doğruluyor. Tarayıcı kurulumu sırasında eskiyen sabit hesap verisi yalnız yeni okuma isteyen deneylerde yenileniyor. Taşıma bütçesi için değiştirilen saat artık sentetik borsanın zamanını geriye almıyor. Üretim zaman sınırları değişmedi. [Kabul kanıtı](VERIFICATION_STATUS.md#terminalin-birleşik-kabulü).

## 18 Aralık 2026 · Hesap geçmişi ve gezinme

Gelir hareketleri yalnız gelişmiş sorgu ve teknik kayıtlar üzerinden incelenebiliyordu. Bağlı terminalde Geçmiş mevcut hesap sorgusunu kullanıyor. Hesap ve Emirler aynı yönetim formunu ilgili kategorilerle açıyor. Geri bildirim Kayıtlar altına alındı. Yinelenen sekme listesi ve yalnız iki sekmede gösterilen başlıktaki erişilemeyen dallar kaldırıldı. Eski bağlantılar ve belirsiz sonuç makbuzları korundu. [Yerel kabul](VERIFICATION_STATUS.md#geçmiş-ve-gezinme).

## 18 Aralık 2026 · Grid ekranları

Yönlü ve nötr oturumların izleme sonuçlarında gerçekleşen kâr ve komisyon eksikti. İki yürütücünün zaten uzlaştırdığı gerçekleşmeleri kullanan ortak özet eklendi. Hesaplama, ön kontrol ve izleme hücre miktarlarını aynı derlenmiş plandan okuyor. Yinelenen durdurma düğmesi kodu birleştirildi. Kapatma tercihi ve ayrı onay akışı korundu. [Yerel kabul](VERIFICATION_STATUS.md#grid-kurulumu-ve-izleme).

## 18 Aralık 2026 · Tek işlem formu

İlk hedef iki ayrı alanda düzenlenebiliyordu. Fiyat silinince kademeli hedef listesi eski değeri tutabiliyordu. İlk fiyat artık ana alandan güncelleniyor. Hesap farklarının işlemleri ve teknik ayarlar ayrıntılara taşındı. Mevcut taslak ve ondalık hesap yardımcılarıyla bakiye payı ve sabit Limit miktarı USDT bütçesine bağlandı. Hesaptan güncel sonuç gelince tahmini yerel miktarın yerini plan miktarı alıyor. [Kabul sonuçları](VERIFICATION_STATUS.md#tek-işlem-formu).

## 18 Aralık 2026 · Ara hedef sonrası koruma

İlk karşı örnekte satırda tamamlanan hedef bilgisi yoktu. Giriş ile açık miktarın eşitliği aranıyordu. Motor da hedefleri ilk giriş miktarına göre bölüyordu. Artık önceki hedef emirleri gerçekleşme kayıtlarıyla eşleştiriliyor. Yeni dağılım kalan miktarı ve tamamlanan hedeflerin kimliğini koruyor. İlk takip testinde ikinci ara hedef sonrasında beklenen izleme yerine miktar güncellemesi görüldü. Yeni stopun fiyatını ve küçülen miktarını doğrulayan kontrol eklendi. [Yerel kabul](VERIFICATION_STATUS.md#kalan-pozisyon-koruması).

## 18 Aralık 2026 · Açık pozisyonda giriş stopu ve takip

Hesap ekranında maliyete çekme ve otomatik stop ayarları ayrı onaylara bağlandı. İlk denemede yeni işlemler kuyrukta reddedildi. Ardından ayar onayı, ön kontrolde eksik hedef miktarları nedeniyle başarısız oldu. Aynı lot dağılımı ön kontrol ve onayda doğrulanıyor. Farklı yazılan eşit mesafelerin yeni ayar sayılması sayısal karşılaştırmayla giderildi. Mevcut stop geçişleri, hedef sürüm kaydı ve tek kullanımlık onay mekanizması yeniden kullanıldı. [Yerel doğrulama](VERIFICATION_STATUS.md#açık-stop-politikası).

## 18 Aralık 2026 · SINGLE hedef devri

Sabit korumalı oturumlarda hedef fiyatı ve pay değişikliği için ayrı onay eklendi. Ara hedefler mevcut lot bölümü ve çıkış yürütücüsünü kullanıyor. Stop iptalinin terminal kaydı TP ile ortaklaştırıldı. Yeni TP'nin yanıtı kaybolduğunda ve bu sırada pozisyon kapandığında temizliğin her iki hedefi de kapsaması [yerel senaryolarda](VERIFICATION_STATUS.md#hedef-devri) denetlendi.

## 18 Aralık 2026 · Manuel stop sıkılaştırma

[SINGLE stop devri](VERIFICATION_STATUS.md#manuel-stop-devri) karşılaştırmadan ayrı onaya bağlandı. Mevcut emir gönderimi, kanıt günlüğü, iptal ve yeniden başlatma yolları kullanılıyor. İlk plan, TP ve rezerv korunuyor. Kayıp iptal testi yanlış sebeple durabildiği için beklenen kimlik hatası açıkça sınanıyor. Ortak test saati stop reddi yardımcısından bütün SINGLE V2 testlerinin kurulumuna taşındı.

## 18 Aralık 2026 · Açık pozisyonun koruma taslağı

Tam dolmuş SINGLE pozisyonunun iki doğrulanmış koruması için Hesap sekmesine [salt okunur karşılaştırma](VERIFICATION_STATUS.md#açık-koruma-taslağı) eklendi. Aynı plan doğrulaması, fiyat adımı ve hedef lot bölümü kullanılıyor. Kuyruktaki okuma işlemi filtre sorgusundan sonra miktarı yeniden doğruluyor. Mevcut korumaların yönetimi, GRID ve NEUTRAL yürütmesi değişmedi. Stop kurtarma deneylerinde ortak sentetik saat kullanılıyor.

## 18 Aralık 2026 · Açık emir yönetimi

Emirler sekmesindeki eski listeyi [OpenOrders](../frontend/src/trading/OpenOrders.tsx) devraldı. Normal ve koşullu emirler ayrı gösteriliyor. Satırdan düzenleme ve iptal mevcut komut incelemesini kullanıyor. Sahiplik için iptal akışındaki oturum emirleri ve kayıtlı emir koşulları ortaklaştırıldı. Satırdan düzenlemede sonradan gelen dolum yeniden inceleme gerektiriyor. Doğrudan düzenlemenin birikimli dolum davranışı korundu. [Karşı örnekler ve yerel kontroller](VERIFICATION_STATUS.md#açık-emirler).

## 18 Aralık 2026 · Hesap satırından azaltma ve kapatma

Doğrulanmış SINGLE pozisyonu Yönetim sekmesindeki komut hazırlığını ve mevcut onay sürecini kullanıyor. Satır seçimi ayrı bir emir gönderim yolu oluşturmaz. Kayıtlı komut ayrıntısında dolum miktarı ve kalan pozisyon, komut sonucundan ayrı gösteriliyor. [Yerel kabul](VERIFICATION_STATUS.md#pozisyon-satırından-ön-kontrol).

## 18 Aralık 2026 · Sentetik terminal saatleri

BotEngine, BotInbox ve ReservationBook varsayılan saati modül yüklenirken bağlıyordu. Testin daha sonra kurduğu saati kaçırıyorlardı. Varsayılan artık nesne oluşturulurken belirleniyor. Açık saat girdisi korunuyor. Terminal, grid ve koruma deneyleri aynı sentetik saat yardımcısını kullanıyor. İstek bütçesi deneyleri broker zamanını bağımsız tutuyor. Boşta bekleme deneyi kesirli başlangıçtan doğan sanal adım hatasını tam saniye başlangıcıyla önlüyor. Önceki 242/244 bulgusunun [yerel kapanışı](VERIFICATION_STATUS.md#terminal-test-saatleri).

## 18 Aralık 2026 · Pozisyon sahipliği ve koruma

`aa456e4` tabanındaki yerel terminal çalışmasının ikinci aşamasında açık pozisyon satırına nominal, başlangıç teminatı, sembol ayarları ve izleme bilgileri eklendi. Normal SINGLE izlemesi her zaman kapanış kaydı oluşturmadığı için sahiplik son başarılı izleme miktarıyla eşleştirildi. Gridin tek yönlü ve nötr izleme miktarları mevcut sağlık kaydında saklanıyor. Geçiş ve duraklama kayıtlarında eşleşme yapılmıyor.

Birden fazla sembol açıkken aynı ayar sorgusu tüm sembolleri kapsar. Çift kaydı olan sembolde ayar gösterilmez. [Görünümün kapsamı](PROJECT_CONTEXT.md#web-işlem-alanı) ve [yerel kontroller](VERIFICATION_STATUS.md#pozisyon-sahipliği-ve-koruma).

## 17 Aralık 2026 · Bağlı terminalde açık pozisyonlar

`aa456e4` tabanında negatif BOTH miktarı yön sütununda BOTH görünüyordu. Mobilde 356 piksel alana 756 piksel genişliğinde tablo geliyordu. [AccountPositions](../frontend/src/trading/AccountPositions.tsx) yönü miktarla karşılaştırır ve aynı satırı dar alanda kart olarak düzenler. Sayım, boş durum ve satırlar artık aynı filtreyi kullanır. Grafik bağlantısı ile kesin değerlerin başlıkları korundu.

Eski görüntüde Mark ve toplam açık sonuç kalıyordu. Ayrıca 15 saniye sınırı geçilince sonraki sorguya kadar değerler görünüyordu. BotConnected tek seferlik zamanlayıcıyla yeni hesap sorgusu yapmadan gösterimi günceller. [Yerel kontroller](VERIFICATION_STATUS.md#bağlı-terminalde-açık-pozisyonlar).

## 17 Aralık 2026 · 76. tur Demo doğrulaması

`aa456e4` sürümünde aynı iptal yolu ilk kez iki kimlik kaydını müdahalesiz sonuçlandırdı. [Kabul ve kapsam](VERIFICATION_STATUS.md#76-tur--iptal-günlüğü).

## 16 Aralık 2026 · 76. tur iptal günlüğü

[İptal mutabakatı](../agentrader/bot/cancel_commands.py) yanıt kaybında kimlik kayıtlarını kapatıyor, normal yanıtta aynı kesin borsa sonucuna rağmen açık bırakıyordu. Yerel düzeltme mevcut koşula RESPONSE_RECEIVED ekledi. Sağlık denetimi ve sahiplik kontrolleri korundu. [Yayın sınırı ve karşı örnekler](VERIFICATION_STATUS.md#76-tur--iptal-günlüğü).

## 16 Aralık 2026 · 75. tur çevrimdışı kapanış kanıtı

İşçi durduğunda hesap görüntüsü yenilenemiyor, eski onay uyarısı doğrulanmış kapanışı örtüyordu. [Durum okuması](../agentrader/application/queries.py) onay ve önizlemeyi aynı hesapta kapalı SINGLE oturumu, tam dolum ve bırakılmış rezervle eşleştiriyor. [Ekran](../frontend/src/trading/BotRecords.tsx) ilk yanıtı koruyup son doğrulanmış sonucu ayrıca gösteriyor. [Kabul](VERIFICATION_STATUS.md#75-tur--işçi-durduğunda-kapanış-kaydı).

## 16 Aralık 2026 · 74. tur işçi devri

[Chrome ve süreç kabulünde](VERIFICATION_STATUS.md#74-tur--işçi-devri) satıştan sonra kesilen işçinin iki korumasını yeni süreç temizledi. Aynı kapanış tarayıcıya yansıdı. Tek çevrimden sonra işçi kapalı kalırsa ekranda inceleme uyarısı sürüyor.

## 16 Aralık 2026 · 73. tur manuel kapanış testleri

Normal ve yanıtı kayıp kapanış aynı satış ve temizlik kontrollerini kullanıyor. [Yeni senaryoda](VERIFICATION_STATUS.md#73-tur--manuel-kapanış-testleri) 0,0007 BTC satışı dolduktan sonra iki koruma hâlâ açıkken aynı komut tekrar sunuldu. Ek yazım olmadı. İzleme iki korumayı iptal edince aynı alt emirle APPLIED doğrulandı.

## 16 Aralık 2026 · 72. tur stop testleri

Zaman aşımından sonraki yazım sayısını referans almak, ilk denemedeki tekrarları gizliyordu. [Beş yenileme senaryosu](../tests/protection/test_stop_recovery.py) artık ilk gönderimden önce başlayan aynı yazım günlüğünü kontrol ediyor. Alt emir dolumuna geciken hedef iptali eklendi. [Deney sonuçları](VERIFICATION_STATUS.md#72-tur--stop-testleri).

## 16 Aralık 2026 · 71. tur stop yenilemesi

[Doğrulanmış kapanış](../agentrader/bot/single_runner.py) iptal kaydı olmayan korumalarda yalnız NEW durumunu güncelliyordu. Yanıtı kayıp stop hemen dolduğunda kapalı oturumda UNKNOWN kalıyordu. Aynı işlem içinde doğrulanmış terminal sonuç SUBMITTING ve UNKNOWN kayıtlarına da yazılıyor. [Kabul](VERIFICATION_STATUS.md#71-tur--stop-yenilemesi).

## 16 Aralık 2026 · 70. tur giriş kilidinde geç dolum

Duraklama ACTIVE fazını değiştirmediğinden [sahiplik denetimi](../agentrader/bot/account_ownership.py) geç dolumda bozuk eşin stopunu da arıyordu. Giriş kilidi ve hedefin duraklama kaydı birlikte mevcutken aynı oturum doğrulaması kullanılabiliyor. [İzleme kaydı](../agentrader/shared/state.py) kapanış bildirimi ve kalıcı kapalı oturum eşleşince önceki koruma uyarısının güncel sonucu örtmesini engelliyor. [Yerel sonuçlar](VERIFICATION_STATUS.md#70-tur--kilitte-geç-dolum).

## 16 Aralık 2026 · 69. tur karma oturumlar

[Sahiplik denetiminde](../agentrader/bot/account_ownership.py) oturumların tamamının SINGLE olması koşulu, farklı semboldeki grid hatasını azaltma komutuna taşıyordu. Aynı doğrulama şimdi kimliği ve hesabı eşleşen ayrı sembolleri yönetim sırasında ayırıyor. Gridler giriş durdurma ve kapanışta aynı kontrolü kullanıyor. Hesap kilidi DRAINING aşamasını doğrudan satışa çevirdiği için iki yürütücünün geçiş koşulu düzeltildi. [Kabul ve sınırlar](VERIFICATION_STATUS.md#69-tur--karma-oturumlar).

## 16 Aralık 2026 · 68. tur çoklu SINGLE izlemesi

Her sembolü yönetirken diğerlerinin emir ve dolumlarını yeniden doğrulamak, tek stop kaybını sağlıklı oturumun incelemesine taşıyordu. [İşçi](../agentrader/application/bot_worker.py) ve operatör azaltmaları artık aynı [sahiplik kontrolünü](../agentrader/bot/account_ownership.py) ilgili oturum için çalıştırıyor. Tekrarlı emir listesi çağrısı kaldırıldı. Kritik eş, kapanmış oturumun komut kaydını süresiz bekletiyordu. Mevcut uzlaştırma sırası yalnız kapanmış ve rezervi çözülmüş kayıtlar için bu durumda da çalışıyor. [Deney ve sınırlar](VERIFICATION_STATUS.md#68-tur--eş-oturumlar).

## 16 Aralık 2026 · 67. tur gönderim öncesi ret

[SINGLE girişinde](../agentrader/bot/single_runner.py) kesin ret sınıflandırması hazırlıktan sonra bitiyordu. Rezerv reddi genel işçi yoluna düşüyordu. Mevcut hata işleyicisi artık geri alınan rezerv işlemini de kapsıyor. Emir kaydı ve gönderim bu sınırın dışında kaldı. [Kuyruk ve tarayıcı kabulü](VERIFICATION_STATUS.md#67-tur--rezerv-reddi) geçti.

## 16 Aralık 2026 · 66. tur risk rezervi

Önizleme güncel basamakları seçiyor, rezerv eski oranı okuyordu. [Rezerv defteri](../agentrader/bot/reservations.py) iki kararda aynı seçimi kullanıyor. Açık eş varken mevcut basamak sorgusu portföyü getiriyor. Veritabanı işlemi içinde yeni ağ çağrısı yok. [İki yönlü karşı örnek](VERIFICATION_STATUS.md#66-tur--portföy-basamakları) izinli giriş ve erken ret ayrımını gösteriyor.

## 16 Aralık 2026 · 65. tur Chrome GTC iptali

`ecaf123` ile uzak GTC gönderimi ve seçilen emrin iptali [Demo'da doğrulandı](VERIFICATION_STATUS.md#65-tur--gtc-ve-iptal). Günlük sıfır dolumu doğru gösterdi. Seçili iptal komutu ile otomatik iptal gerekçesi farklı kayıtlarda olduğundan kullanıcı talebi görünmedi. Yerel düzeltme, kapanmış girişin mevcut gerekçesi yoksa bağlantılı komutun hesap, sahip, sembol, emir kimliği ve kesin sonucunu denetliyor. Borsa çağrısı eklenmedi.

## 16 Aralık 2026 · 64. tur SINGLE LIMIT fiyatı

`1cd166c` tabanında [web planı](../agentrader/application/bot_engine.py) bekleyen fiyat iznini yalnız GTX için üretiyordu. Mark 80.000 ve tolerans 50 baz puanken 79.000 alış ve 81.000 satış, varsayılan LIMIT, GTC ve GTD için önizlemede reddedildi. [Plan doğrulamasıyla](../agentrader/bot/plan_v2.py) üretim aynı uygunluk kuralını kullanıyor. [Ön kontrol](../agentrader/bot/v2_preflight.py) onaylı limit fiyatını koruyor. [Yerel karşı örnekler](VERIFICATION_STATUS.md#64-tur--limit-fiyatı) dış kabulden ayrı tutuluyor.

## 16 Aralık 2026 · 63. tur yönetim kapsamı

[Chrome deneyinde](VERIFICATION_STATUS.md#63-tur--chrome-ve-oturum-seçimi) ETH oturumu seçiliyken işlem kapsamı BTC görünüyordu. Komut oturumu, etiket yeni işlem taslağını kullanıyordu. Yanlış sembole emir gönderildiğine dair kanıt yok. [Yönetim formunda](../frontend/src/trading/BotLiveCommands.tsx) altı komutun oturum seçimini ve uygunluk kontrolünü birleştirdik. Hesap yenileme koşulu değişmedi.

## 16 Aralık 2026 · 62. tur SINGLE kota kabulü

`1cd166c` ile paralel okumaların geç yanıtı Demo'da doğru dakikaya yazıldı. [İki kapanışta](VERIFICATION_STATUS.md#62-tur--paralel-okumalar-ve-kapanış) ilk makbuz, tam dolum sonrası [işçiye bırakılan oturum kontrolünü](../agentrader/bot/position_commands.py) bekliyordu. Komut geçmişinde her ikisi de UNKNOWN ardından APPLIED olarak kaydedildi.

## 16 Aralık 2026 · 61. tur eşzamanlı sayaçlar

`5cae386` tek geç okumayı Demo'da doğru dakikaya bağladı. Ancak ilk ve son sayaç eşitliği, arada tamamlanan okumalar varsa yerel deneyde yanlış ret üretti. [Kota hesabı](../agentrader/shared/rate_budget.py) aradaki artışı mevcut eşleşmiş okumalardan doğruluyor. [Yayın ve yerel düzeltmenin ayrı sonuçları](VERIFICATION_STATUS.md#61-tur--demo-ve-eşzamanlı-okumalar).

## 16 Aralık 2026 · 60. tur dakika geçişi

Geciken bir REST okuması yeni dakikanın başlangıç değerini yükseltiyor, sonraki düşük sayaçlar yerel rezervlerle eşleşemiyordu. [Mevcut eşleştirme](ARCHITECTURE_DECISIONS.md#rest-kota-hesabı-ve-boşta-izleme) önceki dakika için de sınırlandı. [Yerel deney](VERIFICATION_STATUS.md#60-tur--dakika-geçişi) yanlış reddi yeniden üretti. 59. turdaki VPS yanıtının tarihi bilinmiyor.

## 16 Aralık 2026 · 59. tur VPS bakımı

56. tur kilidini kaldırırken işçi tek başına durdu. [Guardian](../agentrader/bot/recovery_guardian.py) aynı saniye yürütmeyi devraldı ve yeni girişleri kilitledi. İşçinin yeniden başlatılması yürütme kilidiyle çakıştı. İşçi önce başlatılınca BTC izlemesi ve Guardian normale döndü. [Bakım sırası](../deploy/github/README.md) düzeltildi. [Ölçümler](VERIFICATION_STATUS.md#59-tur--demo).

Bakım kilidi kaldırıldıktan sonra iki ETH kapanışı uzlaştı. İkinci korumanın bağımsız kontrolü ortak kotaya takıldı. [Kota hesabı](../agentrader/shared/rate_budget.py) geç gelen sayacı yanıtın alındığı dakikaya yazabiliyor. [Geç yanıt testi](../tests/test_shared_rate_ws.py) belirsiz durumda yeni rezervi koruyor. Eski dakikaya ait olduğu doğrulanabilen yanıt ayrıca sınanmalı.

## 16 Aralık 2026 · 58. tur kota ve boşta izleme

[57. turun karşı örneği](VERIFICATION_STATUS.md#57-tur--koruma-ve-kota) iki istek aynı anda sürerken son gelen düşük sayacın önceki yüksek sayaca göre değerlendirilmesinden kaynaklandı. [Kota hesabı](../agentrader/shared/rate_budget.py) şimdi isteğin başındaki sayaç ve aynı dakikada kullanılmış aralıklarla karşılaştırıyor. Ayrıca yalnız giriş kilidi varken sağlıklı oturumlar boşta beklemeyi atlıyordu. [İşçi](../agentrader/application/bot_worker.py) tam hesap kontrolleri arasında mevcut uyandırma mekanizmasını kullanıyor. [Yerel sonuçlar](VERIFICATION_STATUS.md#58-tur--kota-ve-izleme).

## 16 Aralık 2026 · 57. tur ilk koruma okuması

[İşçi deneyi](VERIFICATION_STATUS.md#57-tur--koruma-ve-kota) iki kimlikle sonuçsuz kalan ilk okumayı aynı emrin sonraki izlemesine bıraktı. İşçi bu arada giriş kabul etmiyor. Doğrudan tek seferlik çağrının sonraki izleme güvencesi yok ve mevcut duruşu koruyor. Ayrı deneyde eşzamanlı iki başarılı GET yanıtının sırası yerel kota kararını değiştirdi.

## 16 Aralık 2026 · 56. tur iki kimlikle okuma

[Demo çağrı kayıtları](VERIFICATION_STATUS.md#56-tur--demo) 54. turdaki belirsiz çağrı noktasını da açıkladı. İki kimliğin de bulunamadığı ilk okuma, gönderim sonrası bütçe ertelemesinden farklı olarak genel yönetim hatasına düşüyor. Aynı turda yazma olduğundan güvenli salt okuma sayılmıyor ve hesap girişlerini durduruyor. Daha sonra korumaların görülmesi ve kapanışın kesinleşmesi bu kilidi kaldırmadı.

## 16 Aralık 2026 · 55. tur stop doğrulaması

[Yerel deneyde](VERIFICATION_STATUS.md#55-tur--single-stop) hedef öncesi yenileme, ilk okumada kullanılabilen borsa kimliğini yok sayıyordu. Kısmi LIMIT kalan miktarı iptal ettiğinde ilk stop okuması izleme yoluna düşüyor ve henüz oluşmamış bir etkinlik kaydı bekliyordu. İki yol [aynı okuma kararını](../agentrader/bot/execution_runner.py) kullanıyor. Yalnız uygun onay kaydında HTTP 400 / -2013 okuma hatası için borsa kimliğiyle bir sorgu yapılır. Ayrıntı ve güncel liste doğrulaması korunur. Demo'daki hatanın tam çağrı noktası belirsiz.

## 16 Aralık 2026 · 54. tur yayını ve kalan giriş engeli

[Demo kabulü](VERIFICATION_STATUS.md#54-tur--demo-kabulü) sırasında stop ve hedefin oluşturulması arasında -2013 gözlendi. [İlk okuma](../agentrader/bot/single_runner.py) kayıtlı borsa kimliğini kullanabiliyor. [Hedef öncesi yenileme](../agentrader/bot/execution_runner.py) aynı korumayı yalnız istemci kimliğiyle sorguluyor. Yerel deney iki yolu ayırdı. Dış olayın kesin çağrı noktası açık. Mevcut kilidin son tanısı yerel kota hatası içerdiğinden ilk olay için zaman sıralı işçi kayıtlarına bakılmalı.

## 16 Aralık 2026 · Duraklatılmış izleme ve onay takibi

[53. turda](VERIFICATION_STATUS.md#53-tur--izleme-ve-onay) duraklama sırasında olumlu risk okumasının inceleme kaydını ezmesi önlendi. İşçi risk kontrolüne devam eder. Başarı zamanını hesaplarken açıkça boş kayıt korunur. Özet sorgusu NEEDS_REVIEW durumundaki doğrulanmış borsa tanısını da okur. İstemci ilk işin kimliği ve eylemi uyuşmadan yeni sonucu göstermez. Eksik alanlarla başarılı yanıt üreten testler API sözleşmesine uyarlandı.

## 16 Aralık 2026 · SINGLE izleme

[52. turda](VERIFICATION_STATUS.md#52-tur--etkin-koruma) ilk gönderim ve sonraki etkin koruma okuması aynı yöntemde birleştirildi. Önceden izleme ilk -2013 yanıtında korumayı kayıp sayabiliyordu. HTTP 400 ve READ_FAILED eşleştiğinde kayıtlı, onaylanmış borsa kimliğiyle bir ayrıntı okuması yapılır. Kimlik, emir içeriği ve açık liste doğrulaması korunur. Yeni emir, otomatik kilit kaldırma veya süre değişikliği yok.

## 16 Aralık 2026 · Demo kabulü, grafik, alarm ve piyasa testleri

15–18. gruplarda 85 örnek değişti. Önizleme miktarı gerçek sentetik dolumla karşılaştırıldı. Yeniden başlatma ayrı süreçte doğrulandı. Gözlemi bozuk 36 grafik sonucunun tümü başarı etiketi değişmeden yakalandı. Bildirim makbuzu, mum kimliği ve kota hata kodu kontrol edildi. Üretim kodu değişmedi.

## 16 Aralık 2026 · Terminal ve geçmiş sonuçları

İşlem sayısı aynı kalırken kimlik kaybını, reddedilmiş girişin başarı görünmesini ve uygulanmayan kaldıracı sınadık. Bozuk önizleme worker tarafından reddedildi.

## 16 Aralık 2026 · Frontend denetimi

Kayıp POST kontrolünü tek yerde topladık. Plan özeti, fiyat adımı, teslimat, süre ve bağımsız sekme kontrollerini güçlendirdik. 25 seçili örnekte bozulmayı kaçıran 10 test düzeltildi. Üç runBotJob doğrulama hatası sürüyor.

## 16 Aralık 2026 · SINGLE tarayıcı testleri

Hesap görünümündeki işlem sonucunu sentetik emirlerin net miktarı, açık stop ve risk rezervi ile karşılaştırdık.

## 16 Aralık 2026 · API ve akış testleri

Kota yarışını ayrı süreçlere genişlettik. İkinci geçmiş isteği bitmeden durabilen GAP testi artık sağlıklı veriyle LIVE geçişini doğruluyor.

## 16 Aralık 2026 · Worker ve Guardian testleri

Yanıtı kaybolmuş uygulamayı, okunamayan hesabı ve yeniden başlatma sonrası gerçek koruma çiftini sınadık. İşin tamamlanması ile finansal sonucu ayrı kontrol ettik. Sentetik iptal yarışında dolan giriş artık FILLED kalıyor.

## 16 Aralık 2026 · Yetki ve süre testleri

İş kuyruğu ve emir yetkisi ayrımını, ilk LIMIT girişini ve kısmi IOC korumasını sınadık. Açık ürün bulgusu olarak DurableExchange.request yeniden açılan depoda BTC sorgusuna dönen yabancı ETH yanıtını FILLED kaydetti. Kapanış için yanlış kimlik ve sembolde dolum yazılmamalı, eşleşen emir kurtarılmalı ve yeni POST olmamalı.

## 16 Aralık 2026 · Emir ve pozisyon testleri

Toplu iptal, dolum, zaman politikası ve geçmiş tutarlarını sınadık. Açık ürün bulgusu var. İzole order_cycle deneyinde son sorgu başka kimlikli, sıfır dolumlu iptal döndürünce sonuç passed oldu. Kapanış için emir kimliği uyuşmazlığında başarı engellenmeli ve doğru kimlik kabul edilmeli. Demo ile bağlantısı doğrulanmadı.

## 16 Aralık 2026 · Risk ve hesap testleri

Nominal sınırın işlem kaybı testini maskelemesini düzelttik. Hesap geri okumasını, teminat geçmişini, serbest bakiyeyi, eş cüzdanları ve GRID giriş durdurmayı ayrı sınadık. [Kapsam](VERIFICATION_STATUS.md#davranış-incelemesi) yerel sentetik testlerle sınırlıdır.

## 16 Aralık 2026 · NEUTRAL testleri ve kısmi iptal

Hücre ve koruma fiyatlarını sabit örnekten bağımsız beklentilerle denetledik. Kısmi azaltmada eski emir kimliğini yeniden seçebilen bekleme yardımcısını düzelttik. Brüt bacaklar, koruma değişim sırası, yeniden başlatma ve geçici -2013 sınandı. Kısmi toplu iptalde açık kalan girişleri [doğrulama durumuna](VERIFICATION_STATUS.md#davranış-incelemesi) kaydettik. Üretim kodu değişmedi.

## 16 Aralık 2026 · GRID emir ve kapanış testleri

Giriş, kısmi dolum ve kapanışta durum kodlarını sentetik açık emirlerle, pozisyonla ve kalıcı rezervle karşılaştırdık. İptal yarışında tamamen dolan emri iptal edilmiş gösteren test brokerını düzelttik. Kaldıraç geri okuması, rezerv bırakma koşulları ve bekleyen emre yapılacak işlem için bellek içi mutasyonlar kullandık. Kapanış ve hücre beklentilerini ortaklaştırdık. Üretim kodu değişmedi. [Davranış incelemesi](VERIFICATION_STATUS.md#davranış-incelemesi) yerel kapsamı ve açık kabulleri gösterir.

## 16 Aralık 2026 · SINGLE, planlar ve ön kontrol testleri

[Önizleme](../tests/test_preview_preflight.py) alt metot çağrılarını izlemiyordu. [Teminat testi](../tests/test_v2_preflight.py) kur ve izin kararlarından önce eksik veri nedeniyle hata verebiliyordu. [Kurtarmada](../tests/test_single_recovery_delivery.py) tek teslimden sonra miktar ve özgün kimlik, [yürütücüde](../tests/test_v2_runner.py) kayıp yanıt sonrası açık koruma ve rezerv doğrulandı. Plan iptali artık gerçek depo açılışından da geçiyor. [Grup 4 kabulü](VERIFICATION_STATUS.md#davranış-incelemesi) yerel sentetik kapsamla sınırlıdır.

## 16 Aralık 2026 · Koruma davranış incelemesinin tamamlanması

[Parçalı kapanışta](../tests/protection/test_market_close_limits.py) boş bir koruma kümesi durum kontrolünü geçebiliyordu. Artık iki orijinal kimlik, kalan miktar ve rezerv birlikte doğrulanıyor. [İzleme](../tests/protection/test_protection_recovery_ordering.py) devam yanıtından sonra kayıtlı giriş kilidini de okuyor. [Yokluk çelişkisinde](../tests/protection/test_protection_authority.py) ilk karar yerel NOT_SENT bilgisini saklıyor. Borsa gözlemi yokluk yetkisini kaldırıyor. Eski kanıt tekrar geldiğinde UNKNOWN doğrulandı. [Denetim sonuçları](VERIFICATION_STATUS.md#davranış-incelemesi).

## 16 Aralık 2026 · Koruma testlerinde davranış incelemesi

[Liste kesintisi testi](../tests/protection/test_canonical_order_evidence.py) çelişkili ayrıntıda erken duruyordu. İlk erişim kontrolü başarısız oldu. Çelişkiyi kaydettikten sonra daha yeni, uyumlu ayrıntıda liste kesintisi üretildi. Önceki kayıt eski kanıtla aşılamadı. [Stop kurtarma](../tests/protection/test_stop_recovery.py) ikinci okumada istisnayı yutmuyor ve yeniden açılışta iki aktif korumanın kimliğini doğruluyor. [Alan kontrolleri](../tests/protection/test_single_evidence_fields.py) geçerli girdiyi de sınar. [Kapsam](VERIFICATION_STATUS.md#davranış-incelemesi).

## 16 Aralık 2026 · Worker ve onay sonucunun izlenmesi

Bağlantı kaybı testi kayıtlı işin kimliğinde bitiyordu. Aynı işin işleniyor durumundan kesin redde geçişi ve yeniden gönderimin kapalı kalması doğrulandı. Koruma testinde hatalı izleme devam talebinden sonra da duraklatma, giriş kilidi, son başarı ve rezerv kontrol edildi. İki eski test grubu bu alanlardaki seçili mutasyonları kaçırdı. [Üçüncü geçiş](VERIFICATION_STATUS.md#bot-test-denetimi-üçüncü-geçiş) ürün sorunlarını açık bıraktı.

## 16 Aralık 2026 · Test denetiminin ikinci geçişi

[İkinci geçişte](VERIFICATION_STATUS.md#bot-test-denetimi-ikinci-geçiş) aynı NEUTRAL testi iki adla keşfedildi. Eski varsayılan sınır adı kaldırıldı. Worker onayı ile doğrudan onayın korumaları farklı zamanda oluşturduğu doğrulandı. GRID ve NEUTRAL başlangıçları artık beklenen faza ulaşamadığında başarısız olur. 17 saniyelik gecikmede kayan nokta farkı üreten sentetik saatin başlangıcı tam saniyeye yuvarlandı. Eşitlikler korundu. İstemcinin hatalı iş kimliklerini başarı olarak kabul etmesi üç yeni karşı örnekle açık tutuldu.

## 15 Aralık 2026 · Bot testlerinin bağımsız denetimi

[Denetimde](VERIFICATION_STATUS.md#bot-test-denetimi) 49. turdaki kısa süre sınırı deney kopyasına geri kondu. İzleme sırasında eklenen gecikme hatayı kaçırdı. Onayın hesap ayarı okumasında aynı gecikme gönderimi durdurdu. 51. tur için ilk koruma onayı ile etkin korumanın sonraki okuması ayrıldı. Tek ayrıntı kaybından sonra yeniden başlatma tek başına izlemeyi düzeltmedi. Demo sorgusunun kimliği bilinmiyor. Ürün ve kilit değiştirilmedi.

## 15 Aralık 2026 · Risk denetimi

[51. turda](VERIFICATION_STATUS.md#51-tur--iki-demo-kapanışı) `273f5bd` VPS üzerinde iki ETH kapanışını tek gönderimle tamamladı. İkinci ETH izleme kaydı -2013 ile durakladı. Kapanış bu kez kilit altında kesinleşti. Yeni girişlerin kendiliğinden devam etmesi hâlâ açık.

[50. turda](VERIFICATION_STATUS.md#50-tur--kilitli-kapanış) ETH kapanışı giriş kilidi nedeniyle kısa süre alıyordu. Tam dolan satışın belirsiz komutu, duraklatılmış oturumun sıfır pozisyonu doğrulamasını da engelliyordu. Eş izleme ve kesin dolum koşullarıyla iki engel yerelde giderildi. İlk koruma okumasında ikinci sorgu için borsanın onayladığı kimlik kullanılıyor.

[49. turda](VERIFICATION_STATUS.md#49-tur--demo-kapanışı) yayımlanan `8c8909e` üzerinde iki ETH Demo girişi gerçekleşti. İkinci kapanışın iki web işi de SUCCEEDED döndü fakat mali sonuç NOT_SENT kaldı. Tek yazıcıyla kontrollü CLOSE_POSITION tamamlandı. Normal kapanış kabulü açık.

[43. tur deneyinde](VERIFICATION_STATUS.md#43-tur--risk-kararları-ve-gelir-geçmişi) günlük sınır kapalıyken GRID ve NEUTRAL emirlerini durdurabilen gelir geçmişi bağımlılığı yeniden üretildi. Tekil ve birleşik portföy hesapları her iki yönde farklı karar verebildi. Deney kopyası ürün değişikliği değildir.

[44. turda](VERIFICATION_STATUS.md#44-tur--emir-kararında-gelir-geçmişi) yürütücüler günlük sınır kapalıyken gelir geçmişini okumayı bıraktı. GRID ve NEUTRAL kademe hesabı ortak yürütücüye taşındı. Çoklu önizleme kullanılmayan günlük kaybı boş bırakır. Tam hesap incelemesinin geçmiş denetimi korunur.

[45. turda](VERIFICATION_STATUS.md#45-tur--single-teminat-mahsubu) korumalı SINGLE eşin bağlı teminatı web dışındaki girişlerde de aynı kanıtla değerlendirildi. Toplu önizleme yalnız tüm görünümlerde aynı kalan sahiplik ve mahsup kanıtını taşır. Karışık marjin ve stopsuz eş politikası değişmedi.

[46. turda](VERIFICATION_STATUS.md#46-tur--karışık-marjin) rezerv defterinin farklı marjin türündeki yeni giriş yüzünden geçerli teminat eşleşmesini atması düzeltildi. Çapraz likidasyon payından izole teminat ve ücretler düşülmeye devam eder.

[47. turda](VERIFICATION_STATUS.md#47-tur--basamak-sorguları-ve-grid-yenilemesi) SINGLE önizlemesi açık eşin güncel kaldıraç basamağını aynı yanıttan doğrulamaya başladı. Rezerv defteri eksik basamakları tek istekte alıyor. GRID yenilemesindeki ikinci basamak hesabı kaldırıldı. Farklı risk girdileri ayrı sınanıyor.

[48. turda](VERIFICATION_STATUS.md#48-tur--yerel-kabul) risk değişiklikleri kaynak ve paket üzerinden sınandı. SINGLE oturumu sona erdiğinde işçi artık bekleyen kapanışın mutabakatını ilk uygun çevrimde kontrol ediyor. Önceki taramada sonuç belirsiz kaldığında komut 12 saniyelik boşta tarama aralığına takılıyordu.

## 15 Aralık 2026 · Konsolidasyon kapanışı

Sekiz teslim ve backend düzenlemesi [bağımsız yerel kabulden](VERIFICATION_STATUS.md#konsolidasyon-kabulü) geçti. `60e788b6cf0662946ebc46c91001c9cf4f437b65` incelenen 1.043 dosyayı sabitler. Kapanış kaydı ayrı bir belge değişikliğidir. Ürün kabulü açık.

**Kalan teknik borçlar**

- SINGLE pozisyon yönetimi (477 satır) ve hesap sahipliği doğrulaması (436 satır) hâlâ büyük. Ortak yürütücüde SINGLE kanıt dalları, kapalı oturum mutabakatında BotEngine nesnesine geniş erişim sürüyor. Aşağıdaki bağımlılık ölçümleri bu sınırları izlemek için başlangıç değerleridir.
- Python bağımlılık listesi sürümleri sabitliyor. Dosya özetleri ayrı paket kanıtında tutuluyor. Kurulum komutları hash doğrulamasını zorunlu kılmıyor.
- Altı tarihsel grafik belgesinde eski frontend yolları ve `test_v2_runner.py` adında eski sınıfın izi kaldı. Güncel konumlar için [bileşen haritasını](PROJECT_CONTEXT.md#bileşenler-ve-durum-sahipliği) kullan.

## 15 Aralık 2026 · Backend konsolidasyonu

Teslim 8 sonrasındaki çalışma kopyasıyla karşılaştırma. Python ölçümü `agentrader/` içindeki kaynakları kapsar. Bağlantılar fonksiyon içindeki importlar dahil benzersiz yönlü modül çiftleridir. Dinamik çağrı sayısını ölçmez.

| Ölçü | Önce | Sonra |
| --- | ---: | ---: |
| Python dosyası | 205 | 208 |
| Python satırı | 35.252 | 35.288 |
| Sınıf ve fonksiyon tanımı | 1.845 | 1.843 |
| En büyük modül | 2.587 | 2.040 |
| En uzun fonksiyon | 562 | 477 |
| BotEngine modülü | 941 | 718 |
| Karşılıklı paket çifti | 5 | 3 |
| Karşılıklı modül çifti | 21 | 17 |
| En büyük karşılıklı erişilebilir modül grubu | 44 | 32 |
| Birden çok modüllü döngü grubu | 4 | 5 |
| İç import bağlantısı | 1.115 | 1.178 |
| Paketler arası bağlantı | 528 | 609 |

`V2Runner` içindeki 60 metodun 21’i ortak yürütücüye, 39’u SINGLE’a geçti. Düz pozisyon mutabakatı ayrı bir metoda çıktı. GRID ve NEUTRAL artık SINGLE yönetimini miras almıyor. Ortak yazma yolunda stratejiye özel kanıt denetimleri sürüyor. Şema sürümleri, emir kimlikleri ve eski kalıcı kayıtların doğrulanması korundu.

Kapalı oturum teslimleri uygulama katmanında ayrıldı. Demo araçları kabul paketine, yalnız testte kullanılan dizi üretimi ve küçültme ilgili güvenilirlik testine alındı. Ortak kayıt, alan doğrulama ve ilk yazma kontrollerine doğrudan erişim import sayısını artırdı. Bot ile uygulama ve bot ile grafik paketleri arasındaki doğrudan çift yönlü bağımlılıklar kalktı. Bot ile entegrasyon, bot ile ortak paket ve grafik ile ortak paket arasında karşılıklı bağımlılık sürüyor.

[Ölçüm ve açık kabuller](VERIFICATION_STATUS.md#backend-kabulü) özellikle risk denetimi ve worker zamanlaması için geçerlidir.

## 15 Aralık 2026 · Bütünsel konsolidasyon

Karşılaştırma tabanı `13813b4` Git arşividir. Sayılara Git dışı çalışma ağaçları, bağımlılıklar ve deney çıktıları dahil değildir.

| Kapsam | Başlangıç | Teslim 8 |
| --- | ---: | ---: |
| Kaynak ağacındaki dosyalar | 1.166 | 1.040 |
| `docs/` dosyaları | 281 | 159 |
| `frontend/src/` kökünde doğrudan dosya | 157 | 37 |
| `tests/` kökünde doğrudan dosya | 173 | 162 |
| `scripts/` dosyaları | 180 | 167 |
| Depodaki beceri ve kaynak haritası | 0 | 2 |

1–3. teslimlerde tek ürün çalışma alanı, depo becerisi ve güncel belge girişleri oluşturuldu. 4–7. teslimlerde testler, web arayüzü, doğrulama betikleri ve paketleme düzenlendi. Önceki teslimlerin sayıları kendi başlangıç anlarına aittir.

Son incelemede 113 tarihsel kayıt aktif ağaçtan çıkarıldı. Eski görevler ve teslim raporları [Git geçmişinden](README.md#tarihsel-kayıtlar) alınabilir. 38. tur raporundaki açık aşama 2 kararı daha sonraki kabulle geçersizdi. [Emir planı](EMIR_SADELESTIRME.md) kalan dış doğrulamayı gösterir. Yerleşim eşlemesinden yalnız kaldırılmış belgelerin 48 satırı çıktı. Paket girdileri, araştırma dayanakları, servis şablonları ve dağıtılan lisanslar korundu.

Arayüz ve derleme artık npm sürümünü [aynı tanımdan](../frontend/package.json) alıyor. [Yerleşim kontrolü](../scripts/maintenance/check_project_layout.py) dağıtım modüllerini de kapsıyor. Dört grafik testinin taşınan import yolları sekiz çizim kaydında eski dosya özetleri bırakmıştı. Tam kabul ilk adımda kanıtı yeniden ürettiği için fark temiz arşivde ayrıca incelendi. Binding ve ona bağlı replay birlikte yenilendi. [Kabul kapsamı](VERIFICATION_STATUS.md#teslim-8-bütünsel-kabul)

## 15 Aralık 2026 · Paketleme ve dağıtım hazırlığı

Windows kopyasındaki CRLF, Bash sözdizimi kontrolünü 7. satırda durdurdu. GitHub dağıtım dizininde LF sabitlendi. Teslim 5’ten kalan `chartMarketSession.test.ts` için depodaki CRLF baytları korunarak satır sonu kuralı diğer grafik testleriyle eşleştirildi.

Eski paketleyici sentetik bir `stale.log` dosyasını manifestte geçerli saydı. İki derleme aynı çalışma dizinini kullanıyordu. [Derleme](../deploy/github/build.sh) şimdi tek geçici ortam ve tek bağımlılık indirmesi kullanıyor. [Paketleyici](../deploy/github/package.py) yerel kabul raporuna bağlı girdileri iki ayrı boş dizine kopyalıyor. Uygulama wheel’leri eşleşmeden veya paket içeriği doğrulanmadan arşiv üretilmiyor. Sunucu protokolü, servisler ve ürün kodu değişmedi.

Eski GitHub koşusunun arşivi, iki günlüğü ve o koşuya özel özet betiği proje dışına alındı. Beş boş tünel günlüğü silindi. Konuma bağlı Linux bağımlılıkları, geri yükleme arşivleri ve kurulum dosyaları korundu. [Yerel kabul](VERIFICATION_STATUS.md#teslim-7-yerel-kabul)

## 15 Aralık 2026 · Doğrulama araçları

[Kontrol seçimi](../scripts/README.md#yerel-kontrol-seçimi) görev ve gözlenen sonuç üzerinden yapılır. Geliştirme, W1 ve W2/W3 koşularını [tek komutta](../scripts/acceptance/validate_development.py) topladık. Çizimler, yeniden başlatma ve korumalı dosya karşılaştırması korunuyor. Sabit kapsam beyanları ve eski test sayıları kaldırıldı. Eksik veya atlanmış test başarı sayılmaz.

35 grafik ve entegrasyon betiği işlevine göre adlandırıldı. Paketler açık dosya yolları kullanıyor. Eski bir yönlendirme betiği, geçersiz tasarım örnekleri ve tekrarlanan 42 import yolu eklemesi kaldırıldı. Gösterge kontrolleri ortak sentetik mum kaynağı kullanıyor. T09 ve T10 aynı [gösterge sınamasında](../scripts/chart/check_chart_indicators.py) üç ve beş göstergeli ayrı koşular olarak korunuyor. Eski kanal kayıtları, yeni kanal ailesi, canlı veri gözlemleri ve sentetik deneyler farklı sözleşmeleri sınar.

[Alarm](../scripts/chart/alert_browser_fixture.mts) ve [çizim](../scripts/chart/demo_browser_fixture.mts) kurulumları kendi API ve saklama davranışlarını paylaşıyor. Alarm testlerinde geçersiz girdi tanılaması ve sembol tercihi yazımı yalnız sentetik ortamda karşılanır. İzole koşucunun tanımsız betik arama çağrısı giderildi.

Tam regresyonda NEUTRAL teminat deneyinin sentetik borsası ile komut nesnesi iki ayrı saat kullanıyordu. Gönderim anında 250 ms farkla eski test düzeneği kendi geçmiş satırını reddetti. [Ortak test kurulumu](../tests/test_multi_margin.py) etkin saati geçiriyor. Aynı deneyde SHORT 19, LONG 20 kaldı. Gelecek zamanlı kayıt hâlâ gönderim öncesi reddediliyor. Ürün doğrulama pencereleri değişmedi.

Betik ağacı 171 dosya ve 15.125 satırdan 167 dosya ve 14.805 satıra indi. Yerel raporlardan 1.179 aynı kopya ve 100 önbellek dosyası kaldırıldı. 40 tarihsel kayıt, 6 Aralık koordinasyon hafızası ve iki eski tanılama ortamı proje dışına ayrıldı. Araştırma girdileri, süreklilik kanıtları, kurulum bağımlılıkları ve kullanımdaki tarayıcı araçları korundu.

## 15 Aralık 2026 · Grafik ve alarm düzeni

[Grafik arayüzü](PROJECT_CONTEXT.md#grafik-arayüzü) dört sorumluluğa ayrıldı. Piyasa listesi ve alarm kaynak seçimi kendi bileşenlerine geçti. Çizimlerde ikinci mum süresi tablosu, alarmlarda ikinci varsayılan Fibonacci listesi kaldırıldı. Çizim ve alarm modülleri ortak değerleri kullanıyor. Eski çizim ayarları ve kayıtlı alarm kopyaları korunuyor.

Teslim 5 boyunca `frontend/src` kökündeki doğrudan dosya sayısı 157 → 123 → 37 oldu. Alt dizinlerle birlikte toplam 161 → 164. `App.tsx` 2649 → 2383, `Alerts.tsx` 1105 → 963, `BotConnected.tsx` 1431 → 1339 satır. Erişim taramasında kalan üç veri dosyası üçüncü taraf lisans, bildirim ve köken kayıtları.

QA01, grafik araçları ve G6–G11 için Kasım tarihli sekiz rapor oluşturucu sabit sonuçlar içeriyordu. Etkin çağıranları yoktu. Bu betikler ve yalnız koşul testini çağıran `check_alerts.mts` kaldırıldı. Özgün kaynaklar `13813b4` içinde. [Koşul sınaması](../scripts/chart/check_alert_conditions.mts) ve bağımsız denetim kayıtları korundu.

## 15 Aralık 2026 · Web işlem alanı

[İşlem alanı](PROJECT_CONTEXT.md#web-işlem-alanı) önceden grafik kökünde dağınıktı. `frontend/src` kökündeki doğrudan dosyalar 157’den 123’e düştü. `trading/` altında 29 ortak veya bağlı ekran dosyası ve `preview/` altında altı örnek ekran dosyası var. `App.tsx` 2649 satırdan 2525’e indi. Oturum işlerini kayıt sunumundan ayırdık.

`botPrototype` ve `botLiveDraft` yerine tek taslak modülü var. Form hatası aynı doğrulama sonucundan okunuyor. Grafik ve botun eşleştirme çerezi üretimi tek işlevde birleşti. Önizleme ve bağlı formdaki yön düğmeleri farklı görünürlük ve erişilebilirlik kuralları kullandığı için ayrı kaldı.

## 15 Aralık 2026 · Sorumluluklara göre test yerleşimi

Tur kodlarıyla adlandırılan kapanış ve koruma testleri artık [koruma dizininde](../tests/protection/). Paylaşılan kurulumu test modülleri üzerinden dolaylı aktarmak yerine [yardımcılardan](../tests/helpers/) alırlar. Lot filtresinin her okumada değişebilmesi ve test sonunda kaynakların kapatılması korunur. Chrome ve React entegrasyon girdileri kendi dizinlerinde açıkça çağrılır.

Sekiz modüldeki dokuz CLI yardımcısı aynı veritabanı argümanını, çıkış kodunu ve JSON yanıtını kontrol ediyordu. Tek [yardımcı](../tests/helpers/cli_result.py) bu işi üstlendi. Süreç kesintisi ve koruma zamanlaması deneyleri farklı hata noktalarını gözledikleri için ayrı tutuldu.

9 Kasım taslakları ile eski yol haritası ve günlüklerin özgün metinleri `13813b4` içinde doğrulandı. Güncel belgeler yalnız etkin planı, açık takipleri ve son kabulü taşır. Araştırma doğrulayıcısı kişisel bilgisayara sabitlenmiş yol yerine seçilen ayrı kurulum ile depo becerisini karşılaştırır.

## 15 Aralık 2026 · Test keşfi

42. turun geçici kapanış deneyi mevcut terminal yardımcılarıyla kalıcı teste alındı. Yalnız aynı onaya ait güncel kapanış sonucu ilk makbuzun yerini alabilir. Standart npm deseni dışında kalan iki koruma deneyi, aynı Python regresyonunun ürettiği gözlemlerle tam kabule eklendi. Güvenilirlik ayarları artık üst sürecin ortamını değiştirip geri yüklemek yerine pytest alt sürecine verilir.

## 15 Aralık 2026 · Yerel çıktılar

Eski deney kopyaları kaynak aramalarını büyütüyordu. Bağımlılığı olmayan tarihli gruplar aynı diskte proje dışına alındı. Mutlak bağlantılar ve bağlı Git kayıtları olan deneyler, [sonraki doğrulamadan](VERIFICATION_STATUS.md#kanıtların-konumu) sonra ayrıldı. [Yol sahipleri](../scripts/README.md#yerel-çıktılar) ve [araştırma girdileri](research/crypto-bot-20261115/README.md) ayrı izlenir.

## 15 Aralık 2026 · Çalışma alanı ve ajan başlangıcı

Eski ana kopyadaki yerel değişiklikler saklandı. Dört bağlı çalışma ağacı ürün dizininden çıkarıldı. Kişisel kurulumdan bağımsız çalışmak için `product/single-web` üzerindeki `d9a769e` becerisi ve kaynak haritası alındı. Özgün komut kimliğiyle mutabakat ve belirsizlikte rezervin korunması rehberde kaldı. Tarihli planlar ve yerel kanıt yolları artık güncel teslimden ayrılıyor.

## Önceki teknik kararlar

İlgili bileşen veya olay için `git show 13813b4:docs/DEVELOPMENT_HISTORY.md` içinde ara. Güncel kurallar [mimari kararlarda](ARCHITECTURE_DECISIONS.md), doğrulama koşulları [kabul kaydında](VERIFICATION_STATUS.md).
