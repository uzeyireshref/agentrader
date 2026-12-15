# Doğrulama durumu

## Açık kabuller

15 Aralık 2026 itibarıyla son kayıtlar aşağıdadır. Yeni gözlemde bu özeti güncelle. Çalışılan revizyonu Git üzerinden doğrula.

| Kapsam | Kanıt ve sınırı |
| --- | --- |
| Öncelikli denetim | [50. tur](#50-tur--kilitli-kapanış) yerel kabulü geçti. 49. tur Demo kilidi ve dış doğrulama açık. |
| SINGLE worker | [Çevrimdışı kapanış](#single-çevrimdışı-kapanış-gecikmesi) yerel Chrome deneylerinde 10 saniye içinde kesinleşti. |
| Geliştirme | [Konsolidasyon kabulü](#konsolidasyon-kabulü) PASS. Yerel kaynak sabitlendi. Tam ürün kabulü açık. |
| Paket ve dağıtım hazırlığı | [GitHub](https://github.com/uzeyireshref/agentrader/actions/runs/49604801316) ilk Python kabulü başarısız, test adı bilinmiyor. Aynı kaynakla ikinci koşum geçti. Paket ve VPS kurulumu doğrulandı. |
| Betik ve doğrulama araçları | [Teslim 6](#teslim-6-yerel-kabul) yerel regresyon ve seçili tarayıcı kontrolleri. Dış kabul açık. |
| Web işlem alanı | [48. tur](#48-tur--yerel-kabul) Chrome tekrarı 29/29. Aralıklı önizleme reddi izleniyor. |
| SINGLE | İki Demo kapanış makbuzu tarayıcıda doğrulandı. Müdahalesiz tekrar açık. [Ürün sırası](ROADMAP.md) |
| Demo VPS | 49. turda `8c8909e` etkin. Yalnız eski BTC, izleme FRESH, Guardian ARMED. Yeni girişler durdurulmuş. |
| 674-delivery | Açık. SINGLE deneyleri bu hükmü değiştirmez. Kendi kapanış koşullarıyla yeni kaynakta bağımsız nihai kabul ve kaynak sabitlemesi gerekir. |

## Konsolidasyon kabulü

15 Aralık 2026 · **Bağımsız yerel kabul PASS.** Sekiz teslim ve backend için `60e788b6cf0662946ebc46c91001c9cf4f437b65` commit’inin Git ağacı `bec5285ea76425dd0dcdabb85dba5ddd1edad2b2`. Git arşivindeki 1.043 dosya [dış kanıt dizinindeki](#kanıtların-konumu) `.tmp/R/backend-consolidation-20261215/checked.json` ile eşleşti. Windows kopyasındaki 757 fark yalnızca CRLF/LF dönüşümüydü. 33 kanıt dosyasının özeti doğrulandı.

Ağsız bağımsız koşumda seçilen 685 test geçti. `13813b4` ile oluşturulan üç sentetik SQLite oturumu SINGLE, GRID ve NEUTRAL yürütücülerinde ek gönderim ve rezerv değişikliği olmadan sürdü. Bilinmeyen motor reddedildi. [Backend regresyonu](#backend-kabulü) ve [Teslim 8](#teslim-8-bütünsel-kabul) sonuçları kendi koşumlarına aittir.

**Konsolidasyon sırasındaki tam ürün kabulü FAIL.** [SINGLE çevrimdışı kapanışı](#single-çevrimdışı-kapanış-gecikmesi) 48. turda yerelde düzeltildi. [Teknik borçlar](DEVELOPMENT_HISTORY.md#15-aralık-2026--konsolidasyon-kapanışı) ve dış kabuller sürüyor. Yerel sabitleme yayın veya finansal yürütme yetkisi vermez.

## 50. tur · Kilitli kapanış

Taban `8c8909e`. Altı ürün ve test dosyasının LF yaması SHA-256 `e41d0d2e264633861a44ab6392e4194a68de2d43f0ca6a38e9a87eeb8d5034e1`. Ağsız Ubuntu, geçici SQLite ve sentetik broker. İlk gecikme deneyi taşıma süresinin dolmasını uygulamadığı için hatayı kaçırdı. Süreyi uygulayan deney 9,06 sn izleme payında 3 sn ve NOT_SENT üretti. Duraklatılmış hedefte yalnız süre düzeltmesi UNKNOWN ve COMMITTED bıraktı. Son deneyde aynı koşullarda iki APPLIED, iki RELEASED, BTC korundu ve giriş kilidi kaldı. Başka belirsiz niyet, başka belirsiz komut ve SUBMITTING durumunda rezerv kaldı.

İlk onaylı koruma sorgusu -2013 verince ikinci okumada algoId kullanıldı. On kimlik ve liste deneyi geçti. İlk ek deneyde üç stop çelişkisinde istisna beklenmişti. Gerçek CRITICAL_UNPROTECTED, operatör ve mutabakat gereksinimi ayrıca doğrulandı. 49. turdaki sorgunun kimliği bilinmiyor. Dış neden kesinleşmedi.

2.735 Python, 614 arayüz, 36 grafik tekrarı, 754 dosya kontrolü, seçili 9 Chrome senaryosu ve kanonik kaynakta 243 odaklı test geçti. İlk test kurulumunda eksik iş tablosu uygulama başlatılarak düzeltildi. Derlemenin ürettiği replay kaydının kimlik ve zaman alanları değişti. İlk koşum ve sonuçlar yerel `.tmp/R/acceptance50` altında. Yayın, kilit kaldırma ve Demo işlemi yapılmadı.

## 49. tur · Demo kapanışı

15 Aralık 2026, `8c8909e`. Web iş kuyruğundan iki ETH SINGLE MARKET girişi, iki ENTRY_SUBMITTED. Dolumdan stop ve hedef oluşumuna kadar Binance Demo zamanları sırasıyla 6,038 / 8,182 sn ve 6,174 / 9,063 sn. İlk ölçüm OPENING sırasında korumaları doğrulayamadı. Geçmişte iki kimlik eşleşti. İkinci işlemde açık emirlerle de eşleşti.

İlk CLOSE_POSITION, UNKNOWN / FULL_FILL sonrasında aynı komutta yaklaşık 9 sn içinde APPLIED oldu. İkinci işlemde 18:03:17 UTC izleme kaydında GET algoOrder, HTTP 400, -2013, READ_FAILED, retryable=false ve 2.463 ms bütçe kaldı. Hangi kimliğin sorgulandığı ve ilk kilidi hangi çağrının yazdığı kesinleşmedi. Daha sonraki yerel kota engeli ayrı. İki kapanış onayı 6,92 / 6,77 sn kuyrukta bekledi, ikisi de 3,04 sn çalıştı. GET order ve GET accountConfig sırasında bütçe tükendi. İki SUCCEEDED işin sonucu NOT_SENT / REQUEST_BUDGET_PRE_DISPATCH, ikisinde de position_actions boştu. [İşçi](../agentrader/application/bot_worker.py) eş oturumla hazır olmayan durumda kapanışı da 3 sn ile sınırlıyor.

Ayrı onayla işçi durduruldu, Guardian açık kaldı. Miktar, oturum ve korumalar doğrulandı. Aynı ürünün tek yazıcılı CLOSE_POSITION komutu APPLIED / FULL_FILL oldu. İşçi yeniden başladı. İki oturum CLOSED, rezervler RELEASED. Borsada ETH ve açık emir yok. Önceki BTC kimliği ve miktarı değişmedi. Hesap ekranında iki makbuz elle yenileme ve sayfa yüklemesi sonrası eşleşti. Giriş kilidi kaldırılmadı. Müdahalesiz kabul başarısız.

## 48. tur · Yerel kabul

WSL Ubuntu, ağsız ortam, geçici SQLite ve sentetik broker. Taban `86e5264`, belge güncellemesinden önce sınanan geçici Git ağacı `792e0ee762a964c21a3ad3b17e096d9d9ac829a5`. Kesilen koşumlar hariç tam kabulde 2.733 Python, 614 frontend, 36 grafik tekrarı ve 754 dosyanın doğrulaması geçti. Ayrı dağıtım testleri 34/34. İki wheel aynı çıktı. 28 paket dosyası ve 244 RECORD girdisi doğrulandı. Yerel release.tgz SHA-256 `6f19c6a4752afdeb44cae5ef87cc74d7f6760c152abf17158e9af7159b3d135c`.

Kaynak ve wheel üzerinde dört marjin birleşimi, son anda kaybolan eş kanıtı, kısmi LIMIT, rezerv yarışı ve basamak kontrolleri aynı sonuçları verdi. Kanıt kaybında ETH gönderilmedi. İki ardışık ETH giriş ve kapanışında komutlar APPLIED, rezervler RELEASED oldu. BTC korundu, giriş kilidi oluşmadı. Kaynakta GRID ve NEUTRAL günlük sınır kapalıyken gelir sorgusu yapmadı. Sınır açık ve gelir baştan erişilemezken emir gönderilmedi. VPS ve Binance Demo bu kabulün dışında.

Chrome SINGLE ilk tam koşum 28/29. Çevrimdışı kapanış geçti, `overlap_gap` onay öncesinde PREVIEW_PLAN aşamasında BOT_VALIDATION_OR_PREFLIGHT_REJECTED aldı. İlk tekil koşumlarda iş günlüğü ve giriş ekranı beklemeleri de başarısız oldu. Ürün ve süreler değişmeden iki odaklı tekrarda 2/2, baştan tam koşumda 29/29 geçti. Önizleme reddinin kök nedeni doğrulanmadı.

## Risk motoru denetim girdisi

43. turun önceliği kullanıcı tarafından yeniden bildirildi. Özgün ölçüm [dış arşivdeki](#kanıtların-konumu) `.tmp/R/emir-engelleri-20261213/r42-riskcounts.log` dosyasında (SHA-256 `0938714d298f3c3c1b55f2252ff021a5e84b74c0f3bf706ab0f12164cda57862`). Karar metni ile ölçümün tur numaraları farklıdır.

Sentetik koşuda ilk giriş öncesi 20–25, ikinci giriş öncesi 30–35. satırlarda çağıranlar sırasıyla `prepare_single`, `evaluate`, `prepare_single`, `reserve`, `prepare_single`, `evaluate`. Her iki girişte de üç tekil ve üç birleşik portföy değerlendirmesi var. 26–29 ve 36–39. satırlar her döngüde bir giriş, iki koruma ve bir kapanış gösteriyor. 44. satırda iki kapanış APPLIED ve iki rezerv RELEASED. Bu gözlem altı borsa isteği veya altı gereksiz hesaplama anlamına gelmez. Süre, eşdeğerlik ve hangi kontrollerin kaldırılabileceği henüz doğrulanmadı.

Özgün 43. tur karar metni incelenen Git ve arşiv kayıtlarında bulunamadı. 42. turun `cycles42.py` deneyinde 20 numaralı senaryoyu gözlemciyle hem konsolidasyon öncesinde hem sonrasında ağsız yeniden çalıştırdık. Her iki sürümde iki giriş için aynı 6 + 6 çağrı, iki APPLIED kapanış ve iki RELEASED rezerv gözlendi. Risk motoru denetimi açık.

### 43. tur · Risk kararları ve gelir geçmişi

15 Aralık 2026 · `86e5264` Git arşivi, ağsız Ubuntu WSL, Python 3.12.3, geçici SQLite ve sentetik borsa. Çoklu oturum, terminal, portföy, GRID, NEUTRAL, pozisyon komutları ve v2 ön kontrolde 319 test geçti. Ayrı gözlemde tek oturumlu terminal girişinde 5, GRID başlangıcı ve kademe kurulumunda 6, NEUTRAL başlangıcı ve dört emirde 6 portföy hesabı görüldü. Bunlar farklı işlem aralıkları. Tekil ve birleşik girdiler boş hesapta sayısal olarak eşleşse bile zaman ve rezerv sahipliği değişebiliyor.

CROSSED modelinde birer birim LONG, giriş 100, bakım oranı 0,005 ile iki karşı örnek elde edildi. 25 teminatta 10x ve stop 85 tek başına geçti. 10x ve stop 95 ikinci sembolle aynı kapasitede LIQUIDATION_BUFFER döndü. 15 teminatta 10x ve stop 80 tek başına reddedildi. 2x ve stop 95 eşle 65 birleşik kapasitede geçti. İkinci deney kapasiteyi doğrudan verir, eş teminatı kanıtlamaz. Tekil veya birleşik denetimi koşulsuz silme. Yaş 15 saniyede geçti, 16'da SNAPSHOT_STALE döndü.

Günlük sınır kapalıyken `/income` zaman aşımı NEUTRAL başlangıcını sıfır emirle durdurdu. Sağlıklı koşuda ilk görünümde bir ve dört emir öncesinde dört okuma vardı. GRID testinde ilk görünüm sabit. Yalnız kademe kurulumunda gözlenen tek okuma kesilince ilk emir ve iki koruma kaldı, oturum OPENING durumunda gözlendi. Bu kalıcı kilit kanıtı değildir.

Geçici kopyada geçmişi genel olarak atlamak önce `prepare_many` içinde boş günlük kayıp dönüşümünü, sonra tam hesap incelemesinde eksik geçmiş reddini bozdu. Karar amaçlı okumayı ayırınca GRID testinin sabit görünümü yeni parametreyi kabul etmedi (37 hata). Deneyde bu parametreyi kabul eden test kopyasıyla sınır kapalıyken gelir okuması sıfıra indi. Servis kesintisinde GRID beş emir ve iki korumaya, NEUTRAL dört emre ulaştı. Sınır açıkken kesinti hâlâ ilgili gönderimi durdurdu. Ürün koduna taşınmadı.

Son deney kopyasında çoklu oturum, v2 ön kontrol, NEUTRAL ve GRID yürütücüsü için 168 test geçti. Bunlar kaynak koşumuyla örtüşür. Sabit ilk GRID görünümü ve değiştirilen test bağımlılığı nedeniyle bağımsız ürün kabulü açık.

### 44. tur · Emir kararında gelir geçmişi

15 Aralık 2026 · `86e5264` ile yerel aday ağsız Ubuntu 24.04 WSL, Python 3.12.3, özeti doğrulanmış bağımlılıklar, sentetik borsa ve geçici SQLite üzerinde karşılaştırıldı. Yeni iki test önce başarısız oldu. Düzeltme sonrası 13 dosyada 517 test geçti. Tam ürün ve dış kabul yapılmadı.

İlk görünüm dahil günlük sınır kapalıyken GRID gelir okuması 3 → 0, NEUTRAL 5 → 0. GET READ_FAILED ile eski kaynak her ikisinde sıfır emirle durdu. Adayda GRID üç emir ve iki koruma, NEUTRAL dört emir ve her ikisi COMMITTED. Sınır açıkken sağlıklı okuma sayıları değişmedi. İlk okumada hata sıfır emirle sonuçlandı. İlk emirden sonraki hatada izleyen yönetim adımları her iki sürümde GRID pozisyonunu kapattı, NEUTRAL emrini iptal etti ve rezervleri çözdü.

Ortak kademe hesabı borsa saat farkını kullanır. Sınır açıkken eksik USDT gerçekleşmemiş sonucu ve okuma sırasında UTC gün değişimi reddedildi. Ham TimeoutError enjekte edilen ayrı deneyde NEUTRAL gönderilmemiş emri sorguladı. Ürün taşıyıcısı bu hatayı dönüştürdüğünden bu gözlem READ_FAILED sonucu ile karıştırılmamalı.

### 45. tur · SINGLE teminat mahsubu

15 Aralık 2026 · `86e5264` ve yerel 44. tur üzerine ağsız WSL, sentetik borsa ve geçici SQLite. Standart SINGLE, web önizlemesinin kullandığı bağlı teminatı atlıyordu. Toplu önizleme de hesapları birleştirirken kanıtı kaybediyordu. İki tekil ve bir toplu karşı örnek düzeltme öncesi başarısız oldu. İlk değişiklikte 552 ve ayrı 53 test, toplu düzeltme sonrası örtüşen 184 odaklı test geçti. Dış kabul açık.

100 toplam, 40 bağlı, 60 serbest ve 25 yeni teminat deneyinde aynı modda doğrulanmış COMMITTED eşle rezerv alındı. İki modda da ücretler dahil 26,30 serbest tutar geçti, 26,29999999 reddedildi. Eksik kanıt, karışık mod, henüz gönderilmemiş eş ve önizleme sonrası kapasiteyi tüketen rakip rezerv reddedildi. BTC açıkken ETH için web önizlemesi, standart plan ve toplu önizleme altı durumda aynı kararı verdi. İki hedefli önizlemede ikinci görünüm değişince mahsup yapılmadı.

43. turdaki 25 serbest ve stop 85 örneği, bağlı 10 hesaba katılınca iki kontrolde de geçti. 15 serbest, 10 bağlı ve stop 86 ile tekil geçti, birleşik reddetti. 15 serbest, 50 bağlı ve stop 80 ile tekil reddetti, birleşik hesap geçti. İkinci örnekte doğrudan rezerv katmanı denendi, tekil reddi aşan ürün gönderimi yok. İki kontrol de korunuyor.

### 46. tur · Karışık marjin

15 Aralık 2026 · `86e5264` ve yerel 43–45. tur üzerine ağsız Ubuntu WSL, geçici SQLite ve sentetik broker. Önce iki karışık yönde hatalı teminat reddi üretildi. İlk düzeltmede test pozisyon sırasına bağımlıydı. Sembol bazında denetimle 17 dosyada 606 test geçti. Demo, tarayıcı ve dış kabul açık.

100/40/25 örneğinde iki yönde de 26,30 serbest bakiye ücretlerle yeterli, 26,29999999 yetersiz. 30 rezerv senaryosunda zarar, kâr, fazla bağlı tutar, eksik kanıt, limitler, rakip rezerv ve likidasyon tamponu sınandı. Yedi ek çapraz eş senaryosu bekleyen, kısmi ve iptal edilmiş girişlerle son kanıt kaybını kapsadı.

Web motoru önizlemesi, toplu önizleme ve standart yürütmede dört marjin eşleşmesi sınandı. ETH açılıp kapandı, ETH rezervi çözüldü ve BTC korumaları ile yönetimi sürdü. İki karışık yönde son okumada kanıt kaybı sıfır ETH gönderimiyle sonuçlandı. İzleyen yönetim adımında rezerv çözüldü, giriş kilidi oluşmadı. Önceden birden fazla marjin türünde açık eş varsa çapraz mahsup için tüm eşlerin çapraz olması koşulu sürüyor.

### 47. tur · Basamak sorguları ve GRID yenilemesi

15 Aralık 2026 · `86e5264` ve yerel 43–46. tur üzerine ağsız Ubuntu WSL, geçici SQLite ve sentetik broker. İlk karşı örneklerde web önizlemesi eş kaldıraç düşüşünü kaçırdı ve iki plan dört basamak sorgusu yaptı. İlk geniş koşuda 605 geçti, grafik testinin yardımcısı yeni parametreyi iletemedi. Yardımcı düzeltildikten sonra 17 dosyada 606 test geçti. Kaynak süresinin dolması yine sıfır gönderimle sonuçlandı.

Standart SINGLE önizlemesinde eş varken basamak sorgusu 2 → 1. Web önizlemesi tek sorguda kaldı ve güncel eş basamağını da doğruladı. 20 planlık önizlemede basamak sorgusu 40 → 21, sentetik GET toplamı 200 → 181. Bunlar ağ süresi ölçümü değildir. GRID tek oturumda yenileme başına portföy hesabı 2 → 1. Ayrı rezerv veya kapasite farkında iki karar korunuyor. SINGLE ve NEUTRAL gözleminde altışar hesap sürdü.

Üç önizleme yolunda 18 basamak deneyi ve altı rezerv deneyi geçti. Dört marjin eşleşmesinde ETH açılıp kapandı, BTC yönetimi sürdü. Önizleme kanıtı onay veya gönderime taşınmadı. Demo ve tarayıcı kabulü açık.

## Backend kabulü

[Organizasyon karşılaştırması](DEVELOPMENT_HISTORY.md#15-aralık-2026--backend-konsolidasyonu) ve dış arşivde `.tmp/R/backend-consolidation-20261215/inventory.json` dosya düzeyindeki kapsamı gösterir. SQLite ve sentetik broker ile yerel kabul yürütüldü. Finansal yürütme kapalı.

Ağsız Ubuntu 24.04 ortamında Python 2.729, frontend 614, güvenilirlik alt kümesi 316, grafik tekrarı 36 ve ayrı dağıtım testleri 34 geçti. 754 girdi doğrulandı. Geçici Git ağacı `2c589e7439b2c4e663b5494210d9f0a6a3d077b1` üzerinden iki derlemede wheel SHA-256 `21ab4898015e59d9aa3459c00c7daabc5db77d4f0d0a532cbff66e9d04914c47`. RECORD 244 üye, manifest 28 dosya. İki temiz kurulumda 239 dosya ve 24 paket doğrulandı. Paket deneyi son belge ve Git satır sonu denetimi güncellemesinden önceki ağaca aittir. Yayın revizyonu sabitlenmedi.

Chrome SINGLE 28/29. Yalnız [çevrimdışı kapanış](#single-çevrimdışı-kapanış-gecikmesi) özgün 10 saniyelik sınırda kaldı. Bu hata önceki kaynakta da kayıtlı. Ara koşumda iki NEUTRAL testi PLAN_TIME_INVALID verdi. Üç saniyelik yapay saat sıçraması test düzeneğindeki iki zaman kaynağının ayrışabildiğini gösterdi. Örnek plan ve doğrulama aynı sentetik saate bağlandığında iki test geçti. Ürün zamanı ve kabul sınırları değişmedi.

## Teslim 8 bütünsel kabul

15 Aralık 2026, `main` üzerinde `13813b4` tabanı. Önceki ürün kopyasıyla 1.166 dosya eşleşmişti. Yeni adayı ayrı bir Git index’inden satır sonu dönüşümü kapalı arşiv olarak çıkardık. Kabul için Ubuntu 24.04, Python 3.12, Node 24.21.0, npm 11.19.0, sentetik broker, geçici SQLite ve yalnız yerel döngüye izin veren ağ alanı kullanıldı.

İlk arşiv ve sürüm tanımı düzeltilen aday aynı 25 web çıktısını üretti. İlkinde alarm, kanal ve çizim için 70 Chrome kontrolü geçti. SINGLE 28/29. [Çevrimdışı kapanış](#single-çevrimdışı-kapanış-gecikmesi) her iki adayda da özgün 10 saniye sınırında başarısız oldu. Bu koşular makbuzun sonradan ne zaman kesinleştiğini ölçmedi. SINGLE tam kabulü ve mali yürütme kapalı.

Dağıtım sınırı 34/34. Ürün kodunu değiştirmeden grafik kanıtı yenilendi. Önceki kaynakta dört testin özeti eskiydi. Aynı lisans ve bildirim metinleri farklı dağıtım yolları için gerekli. Süreklilik makbuzunun kaynak özetlerine bağlı iki betik ve replay girdisi olan `run_chart_p7.py` korunuyor. [Dış arşiv](#kanıtların-konumu) altında `.tmp/R/consolidation-20261215` yerel deney ve dosya karşılaştırma kayıtlarını içerir.

İki ayrı kabul koşusunda 2.729 Python, 614 frontend, 316 güvenilirlik alt kümesi ve 36/36 grafik tekrarı geçti. Son raporun 751 girdisi temiz ağaçta tekrar doğrulandı. Yeniden üretim öncesinde 61 binding kaynağı ve 14 replay girdisi eşleşti. Değiştirilmiş binding replay’i engelledi. Eksik dağıtım modülü ve bozuk belge bağlantısı reddedildi. 545 Python dosyası, 3.095 yerel import, 237 taşıma hedefi, 566 yerel belge bağlantısı, 44 bölüm bağlantısı ve 305 JSON yol referansı doğrulandı.

Paket deneyi geçici Git deposunda `7d0e69f92b050c7ea9c60f4ecef1c62a334af549` ağacını kullandı. Sonraki değişiklik yalnız bu kabul kaydıdır. Windows kopyası ile Git arşivindeki 768 dosyada yalnız satır sonu farkı vardı. İki wheel özdeş çıktı. SHA-256 `1c1e3eccb2ce2de8a94b2d26cdcc7239961a432ffe6d57c6c85046c763de9d17`. RECORD 241 üye, manifest 28 dosya, iki çevrimdışı kurulumun her birinde 236 dosya ve 24 paket doğrulandı. Sonuç `LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING`. Bu deney kaynak sabitlemesi veya yayın değildir.

## Teslim 7 yerel kabul

15 Aralık 2026, `13813b4` üzerine çalışma ağacının ayrı Ubuntu 24.04 kopyası. Ağ izolasyonunda 31 eski ve 3 yeni dağıtım sınırı testi geçti. On servis ve zamanlayıcı tanımının sekiz yerel birim bağlantısı doğrulandı. Eksik, yanlış sürümlü, yinelenmiş ve sembolik bağlı bağımlılıklar ile eski günlük reddedildi. Windows kopyasındaki Bash sözdizimi hatası giderildi.

Eski ve yeni yöntem aynı girdilerle ve `1797283462` epoch değeriyle 241 üyeli, baytları özdeş wheel üretti. SHA-256 `e698dd3469603f8879f283bc96f05cb149a31473b6bc9e0a042bf91bb9c6be93`. İki temiz çevrimdışı kurulumda 236 dosya, 24 paket, CLI ve grafik tekrarı doğrulandı.

Tam koşuda 2.729 Python, 614 frontend, 316 güvenilirlik alt kümesi ve 36/36 grafik tekrarı geçti. 751 kaynak doğrulandı. Yanlış commit, finansal eylem, eksik kabul kapsamı ve atlanan frontend testi reddedildi.

Paketleme deneyinde geçici Git kimliği kullanıldı. Bu deneyin `1797299183` epoch değeriyle iki temiz derleme aynı SHA-256 değerini verdi (`776f0ab85af0b094d2f85e0f43503a2685fe15c7884e9e4ddc5648424f0041a6`). ZIP zamanları ilk karşılaştırmadan farklı, 241 üyenin içerikleri aynı. RECORD, 28 dosyalık manifest, sunucu arşiv okuyucusu, veri sözleşmesi ve bu wheel ile iki temiz kurulum geçti. Bu deney yayın revizyonunu sabitlemez.

İlk çevrimdışı npm kurulum denemesinde paket önbellekte yoktu. Kurulu 11.19.0 ile denetim geçti. Ağdan kurulum, GitHub Actions ve VPS çalıştırılmadı. [Dış arşivde](#kanıtların-konumu) `.tmp/github-deploy` eski koşunun dört dosyasını, `.tmp/R/package-acceptance-20261215` yerel deney kayıtlarını içerir.

## Teslim 6 yerel kabul

15 Aralık 2026, `13813b4` üzerine çalışma ağacı. Ayrı Ubuntu kopyasında alt süreçleri kapsayan ağ izolasyonu, sahte borsa ve geçici SQLite kullanıldı. 2726 eski pytest kimliği korundu. Yeni üç testle 2729 Python ve 614 frontend testi geçti. Dağıtım sınırı 31 yerel testle denetlendi. Geliştirme koşucusu boş, atlanmış ve başarısız deneyleri reddetti. Geçerli deneyde HTTP ve yeniden başlatma kontrolleri geçti.

[Yerel sürüm doğrulayıcısı](../scripts/acceptance/verify_local_release.py) 751 dosyayı doğruladı. Güvenilirlik alt kümesi 316 test, grafik tekrarı 36/36. Eksik betik, değiştirilmiş kaynak özeti ve atlanmış test içeren ayrı raporların üçü de reddedildi. Sürüm raporunun kapsamadığı tarayıcı araçları için ayrıca dosya özetleri saklandı. Sonuç `LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING`. Mali yürütme yetkisi vermez.

Beş alarm, kanal ailesi ve çizim etkileşimi senaryolarında toplam 70 Chrome kontrolü geçti. İlk alarm denemelerinde tanılama ve tercih kaydı eksikti. Çizim senaryosu ondalık kanıt olmadan canlı durumu bekliyordu. Sentetik girdiler düzeltildi. 3600 sentetik mum önceki üreticilerle eşleşti. Python Playwright paketlerinin tümü koşulmadı. SINGLE kapanış takibi bu kabulün dışında açık kaldı.

İlk yerleşim hatası, NEUTRAL saat farkı, başarısız tarayıcı deneyleri ve sonraki sonuçlar proje dışındaki `.tmp/R/scripts-acceptance-20261215` altında. [Önceki arşiv](#kanıtların-konumu) içinde `history/.ai_context`, `history/.tmp/local-run-e1715272` ve `history/.tmp/market-data-diagnostic` tarihsel kayıtlardır. Kaldırılan birebir rapor kopyalarının eşleri `history/.tmp/audit-447/reports` altında. `scripts-cleanup-20261215.json` dosya kararlarını ve özgün yolları içerir.

## Teslim 5 yerel kabul

15 Aralık 2026, `13813b4` üzerine sabitlenmemiş çalışma ağacı. İki ayrı kaynak kopyasında çevrimdışı bağımlılık kurulumu ve TypeScript/Vite derlemesi yapıldı. 25 web çıktısı bayt düzeyinde eşleşti. Önceki 613 test adı korundu. Silinmiş çizim, farklı sembol ve kayıtlı alarm kopyası kontrolüyle 614 frontend testi geçti. Python keşfi 2726, seçilen grafik, çizim, alarm, gösterge, koruma ve sınır testleri 465/465.

Ağsız Chrome’da altı mum ve hacim kurtarma senaryosu ile piyasa panelinin sayfalama, favori, seçim, gizleme ve yeniden deneme adımları geçti. İlk panel deneyi React modülünü yanlış yükledi. Deney düzeltildi, uygulama kodu değişmedi. SINGLE 28/29. Yalnız [çevrimdışı kapanış](#single-çevrimdışı-kapanış-gecikmesi) kaldı. Tam ürün kabulü, kaynak sabitlemesi ve Demo açık. Proje dışı kayıt dizini `.tmp/R/frontend-acceptance-20261215`.

## Web işlem alanı

15 Aralık 2026, `13813b4` üzerine çalışma ağacı. Ağsız Ubuntu’da sentetik broker ve geçici SQLite kullanıldı. TypeScript ve Vite derlemesi geçti. Önceki 609 test adı korundu. Kesintiye uğramış onay ve eşleştirme için iki yeni test, liste ve ayrıntı için iki entegrasyon testiyle 613 frontend testi geçti. Koruma görüntüsü, sağlamlaştırma ve oturum sınırı için 42 Python testi geçti.

### SINGLE çevrimdışı kapanış gecikmesi

15 Aralık kontrolü, değişiklik öncesi arayüzde de aynı hatayı verdi (`control.log`). [Chrome](../tests/browser/single_web.py) ilk çalışma alanı düzenlemesinde 28/29. `pending_close` ilk koşuda ve değişiklik öncesi karşılaştırmada kaldı, tekrarda ve son derlemede geçti. `pending_close_offline` önceki ve yeni kaynakta 10 saniyede `APPLIED` olamadı. Ayrı gözlemde 10. saniyede giriş iptal edilmiş, rezerv bırakılmış, komut `UNKNOWN` idi. 15. saniyede komut `APPLIED` oldu. 40. saniyeye kadar emir sayısı ikide kaldı. Ayrı 30 saniye bütçeli deneyde yeniden yükleme ve makbuz kontrolleri geçti. Özgün sınır ve başarısızlık korunuyor.

48. turda [işçi](../agentrader/application/bot_worker.py) ilk kontrolde UNKNOWN aldı ve taramayı 12 saniye erteledi. Oturum 11,101. saniyede sona erdiği halde 20,408. saniyede sonuç hâlâ UNKNOWN idi. Artık etkin SINGLE kümesinden bir oturum çıktığında mevcut kontrol ilk uygun çevrimde çalışıyor. Aynı komut ilk UNKNOWN sonrasında 2,200 saniyede APPLIED oldu. İki tekrarda 2,115 ve 2,113 saniye ölçüldü. Yeniden yükleme ve Kayıtlar, rezervin çözülmesi ve tek gönderim doğrulandı. İlk kayıtlar `.tmp/R/frontend-consolidation-20261215` altında.

## Kanıtların konumu

Tarihsel `.tmp/…` yolları geliştirme makinesinde proje dışındaki `../agentrader-archive/2026-12-15/artifacts/history/.tmp/…` altındadır. `moves.json` özgün yolları kaydeder. Önceki adımların dizin sayıları ve dosya yolları kendi ölçüm anına aittir. İlk kaynaklar, kişisel veriler ve açık kabul kayıtları yayın paketine eklenmez.

Üç tarihsel Git deposunda yedi bağlı ağaç onarıldı. Erişilebilen 18 kopyanın HEAD, çalışma durumu ve index girdileri eşleşti. Önceden eksik iki Linux hedefi hâlâ açıktır. İlk 7.624 kaydın karşılaştırmasında aşağıda açıklanan index metaverisi dışında fark bulunmadı. `R/test-layout-20261215/paths.json` önceki test adlarını yeni yollarla eşler.

447 ve 449 denetimlerinin dört kopyasında her sette 4.982 rapor ve 17.165 araç dosyası aynı göreli yol ve SHA-256 değerlerine sahipti. Ortak set dış arşivde `.tmp/audit-447` altında tutuldu. Diğer üç kopya kaldırıldı. Tarihli raporları geri bulmak için arşivdeki `report-locations.json` kaydını kullan.

### 15 Aralık · Test yerleşimi ve ortak yardımcılar

`13813b4` üzerine çalışma adayı, ağsız Ubuntu 24.04. Taşınan koruma grubunun 252 testi tek başına geçti. Nihai tam koşuda 2.726 Python ve 611 React/TypeScript testi geçti. Önceki test adları ve tekrar sayıları yol eşlemesinden sonra aynıydı. Ayrı 29 Chrome senaryosu yalnız keşfedildi. Koruma girdileri silindiğinde iki entegrasyon testi de beklenen eksik dosya hatasını verdi.

Güvenilirlik alt kümesi 316, replay 36/36 geçti. Derleme, iki performans kontrolü ve 747 kaynak doğrulandı. Test ve kabul kapsamındaki 311 dosyanın 31’i aynı baytlarda, 280’i yalnız satır sonu farkıyla eşleşti. `R/test-layout-20261215/final-release-validation.json` Linux adayına aittir. Bu turda bağımsız kabul ve kaynak sabitlemesi yapılmadı.

Araştırma verisi ayrı kopyada üretildi. Değerlendirme JSON’u üretim zamanı dışında eşleşti. Uyumlu beceri kopyası kabul edildi, eski kopya ve kaynağın kendisi reddedildi. Kişisel kurulum değiştirilmedi.

### 15 Aralık · Test keşfi ve kabul adayı

`13813b4` üzerine dört test ve koşucu dosyası, Ubuntu 24.04, Python 3.12, pytest 8.4.2, Node 24.21.0, npm 11.19.0. Ağ alanı izole, geçici veritabanları ve sentetik broker kullanıldı. İlk npm koşusunda gösterge referansı eksik olduğu için iki dosya hata verdi. Üretim adımı sonrası temel 608 test geçti. Önceki TAP adları ve tekrar sayıları korundu. Standart npm 609, tam koşu 611 geçti. Zaman kontrolü çıkarılınca yeni kapanış testi eski görüntüde hata verdi. Boş dizinle iki koruma testi de başarısız oldu.

Python keşfinin sıralı 2.726 kimliği değişmedi. Tümü geçti. Güvenilirlik alt kümesi hem varsayılan ayarlarla hem 314159 tohumu ve 3 × 5 deneyle 316 geçti. Replay 36/36, derleme, iki performans kontrolü ve 744 kaynak doğrulaması geçti. Chrome için ayrıca 29 senaryo keşfedildi, çalıştırılmadı. Bu turda bağımsız kabul ve dış ortam kontrolleri yapılmadı. İlk koşu ve karşı örnekler dahil yerel kayıtlar `.tmp/R/test-discovery-20261215/` altında.

### 15 Aralık · Yerel çıktı ayrımı

`13813b4` ve belge adayı üzerinde 127 deney dizini ve iki beta paketi arşivlendi. 173.089 girdide dizin kimlikleri, göreli yollar, boyut ve son yazma zamanları karşılaştırıldı. Bu bir içerik özeti veya paket kabulü değildir. 674 ve emir deneyleri ilk turda yerinde kaldı, sonraki turda aynı dizin yapısıyla dışarı alındı. Yerel arşivdeki `artifacts/moves.json` özgün yolları, `nested/manifest.json` ise 20 tarihsel Git kaydını gösterir. İki eksik Linux Git hedefi (`grid-claim-recovery/src`, `single-fd035bec-terminal/src`) için kaynak kopyaları saklandı. Revizyonları doğrulanamadı. Boş görünen iki başka ağacın index farkları geçici index içinde uygulanıp nesne kimlikleriyle karşılaştırıldı.

İlk arşivdeki 7.624 girdiden 7.623 tanesinin SHA-256 değeri eşleşti. `674-redesign/src/.git/index` baytları ve debug metaverisi farklıydı. Arşiv index’iyle güncel index’in 1.164 girişinde `git ls-files -s` ve `-v` aynı çıktı. Özgün index ayrı saklandı. 2.485 bağlantının hedef metinleri değişmedi. Temiz Git arşivi üzerine belge adayıyla yerleşim denetimi geçti.

### 15 Aralık · Belge ve beceri adayı

`13813b4` Git arşivinde yerleşim denetimi 146 eksik yerel çıktı bağlantısı buldu. Adayda 142 rapor, üç deney ve bir ilerleme dosyasının yolları metin olarak korundu. Temiz arşiv üzerine yalnız belge değişiklikleri eklenince yerleşim denetimi sıfır hatayla geçti. Bu sonuç rapor içeriklerini veya ürün davranışını doğrulamaz.

## Tarihli kabul kayıtları

Aşağıdaki her kayıt kendi kaynağı ve ortamıyla sınırlıdır. Yerel çıktı yolları temiz checkout ile gelmez.

## 15 Aralık 2026 · 42. tur, SINGLE onayı ve kapanış makbuzu

e1b9a8d tabanında yerel aday. Ağsız Ubuntu 24.04, geçici SQLite ve sentetik borsa. İlk tekrarda eş pozisyonun miktar farkı genel doğrulama hatasına düştü. PositionQuantityMismatch artık ön kontrol gerekçesi taşıyor. NEUTRAL aynı istisnayı yakalayıp kanıtını yenileyebiliyor. İlk odaklı deney gerekçeyi yalnız diagnostic içinde aradı. Gönderilmediği kanıtlanan emrin reason alanı ve iş özeti birlikte doğrulandı. Rezervden önceki okuma ve hazırlıkta açık bir ön kontrol reddi de artık web SINGLE için NOT_SENT dönüyor.

Eksik ve farklı miktar iki aşamada da sıfır gönderim ve sıfır hesap kilidiyle durdu. Son kontroldeki geçici uyuşmazlık sonrasında boş pozisyon doğrulandı, rezerv çözüldü ve yeni onay tek girişle iki koruma üretti. Dolumdan sonraki hata ise NEEDS_REVIEW oldu, rezerv ve kilit korundu. 430 odaklı kontrol, iki ek karşı örnek ve ikişer tam işlemli 60 başlangıç geçti. En yüksek dakika 2096/2400. Her iki kapanışın ilk UNKNOWN / FULL_FILL özetiyle son APPLIED ve RELEASED sonucu ayrı sınandı.

Tam yerel kabulde 744 kaynak dosyası, 2726 Python testi, ön yüz, güvenilirlik, grafik tekrarı ve performans kontrolleri geçti. Ardından yalnız arayüzde onaydan eski hesap görüntüsünün yeni makbuzu gizlemesi düzeltildi. Son derleme ve 608 proje testi geçti. İlk ayrı koşuda dosya adı nedeniyle atlanan geçici React deneyi de dahil edilince 609/609 geçti (verifiedui). Aynı deney zaman kontrolü kaldırıldığında başarısız oldu (stale-baseline). Özeti bozulmuş makbuzdan dolum bilgisi alınmıyor. Geçici senaryolar ve ilk başarısız çalışmalar .tmp/R/emir-engelleri-20261213/r42-* altında. Bu turda yayın ve Demo işlemi yapılmadı. Gerçek tarayıcıda kesintisiz kabul açık.

## 14 Aralık 2026 · 41. tur, VPS ve Binance Demo

[GitHub kabulü](https://github.com/uzeyireshref/agentrader/actions/runs/49321237960) geçti. O turda main ve etkin Demo VPS `e1b9a8d`. Arşiv ve wheel SHA-256 eşleşti. Geçişten önce ve sonra aynı BTC oturumu, aynı miktar ve açık emir yok.

### bookTicker maliyeti

41. turda gerçek VPS üzerinde geçiş öncesi eski sürümle deney hazırlanırken `bookTicker` okuması 934 yerel + 1.460 bildirilen birimde durdu. [Yerel maliyet hesabı](../agentrader/shared/rate_budget.py) bu yol için 100 birim varsayıyordu. Bu sayı borsanın ölçülmüş tarifesi değildir. İki deneyde referans fiyatını SINGLE ön kontrolünün de kullandığı `premiumIndex` sağladı. Özgün gözlem `git show 13813b4:docs/VERIFICATION_STATUS.md` içinde 41. turda kayıtlıdır. CI koşusu paket kabulünü gösterir.

Web iş kuyruğunda iki ETH MARKET açma ve kapatma, sekiz başarılı iş, sıfır emir tekrarı ve sıfır kilit müdahalesi. İki seferde de stop ve hedef kimlikleri açık Demo emirleriyle eşleşti. Giriş onayları 10,83 ve 10,58 sn, kapanış onayları 12,84 ve 14,38 sn. İki ilk kapanış yanıtı UNKNOWN / FULL_FILL, ardından kendi komutlarında APPLIED / FULL_FILL, CLOSED ve RELEASED. İlk deneyin gözlem betiği güncellenen BTC satırını da yeni saydı. Giriş tekrarlanmadı, oturum kimliğiyle devam edildi. İlk pozisyon bu yüzden daha uzun açık kaldı. İkinci döngünün başladığı dakika 174 yerel + 1164 bildirilen birimle tamamlandı. Bu örnek tüm dakika başlangıçlarını kanıtlamaz.

Son durumda yalnız BTC, açık emir ve giriş kilidi yok, işçi READY, izleme FRESH. Chrome Hesap ekranı elle yenilendi ve sayfa yeniden yüklendi. İki yeni kapanış makbuzu da VPS oturum ve rezervleriyle eşleşti. İki eski inceleme kaydı duruyor. Deneyler tarayıcıdan başlatılmadı. Aşama 2'nin bu SINGLE kabulü geçti. Kesintisiz otomasyon ve diğer stratejiler ayrıca sınanmalı.

## Açık takipler

| Kayıt ve durum | Eksik kanıt ve ele alınacağı yer | Kabul etkisi |
| --- | --- | --- |
| 4.2 / FILL-01 | `.tmp/54d`. ±1 ms sınır, yerel güvenli engel ve operatör incelemesi geçti. Altı günlük pencere dışı fill için yetkili eski broker kanıtı ve güvenli kapanış yolu Demo’da doğrulanmalı. | 4.2 koşullu kalır. |
| FILL-02 · Yerel kapalı | `.tmp/52`, `.tmp/54d`. Eski checkpoint v1→v2, yedi günlük aktif oturum, kapsama boşluğu reddi ve reverse sahipliği yerelde doğrulandı. Uzun gerçek oturum ve history sağlayıcısı FILL-04’e bağlı. | Yerel bulgu kapalı. Dış history kabulü ayrı. |
| FILL-03 / CANCEL-02 · Tarihsel iz açık | `.tmp/52`, `.tmp/54d`. Güncel yerel sahiplik ve donmuş iptal kapsamı kabul edildi. Özgün 4.2 ve 4.3 önce/sonra kaynak sınırları bulunursa assertion eşlemesi yapılır. | Kanıt kökeni açığı, güncel yerel davranış kararı korunur. |
| FILL-04 | `.tmp/52`. Demo’da gerçek ID/zaman sırası, fromId, geciken veya dolu sayfa, eski kayıt ve kesinti sonrası yeniden okuma. | Broker uzlaştırma kabulünü etkiler. |
| CANCEL-01 · Yerel kapalı | `.tmp/52`, `.tmp/54d`. Üç gerçek OS kesintisi ve yeni süreçte sıfır ek DELETE kanıtlandı. Demo’da kayıp yanıt ve geç terminal görünürlüğü ayrıca ölçülür. | Dış iptal kabulü açık. |
| AUTH-01 | `.tmp/54d`. Yerel hesap eşlemesi tek başına eski ve yeni API anahtarının gerçek Binance hesabını kanıtlamaz. Demo’da kontrollü rotasyon, aynı hesap ve yabancı hesabın reddi. | Kimlik rotasyonu için dış kabul. |
| LOCK-01 | `.tmp/54d`. VPS systemd UID/GID, ortak inbox, SQLite WAL/SHM, fiziksel sahiplik, restore/restart ve devir. | VPS dağıtım kabulü. |
| Cross margin, MARKET minimum altı ve fiyat kökeni | 6.2 R.10 ve 6.2.3 R.1. Cross tahsisi ve likidasyon broker paritesi, gerçek dust/close-all kapanışı ve sıfır olmayan fiyat kökeni Demo’da doğrulanır. Risk artırıcı sınırsız priceMatch yerelde kapalıdır. Ürün bazında gerçek priceMatch davranışı ayrı dış takipte. Yerel güvenli engel ve kalan rezerv korunur. | Canlı finansal kapsamı sınırlar. |
| Stratejiler ve gecikmeli broker kanıtı | 6.3 R.6 ve 6.3.3. Demo’da kısmi fill, conditional child görünürlüğü, kayıp yanıt, mark akış kesintisi, tekli/batch davranışı ve mutasyon tekrarı ölçülür. | 6.3 yerel PASS geçerli, dış kabul açık. |
| Fiziksel tarayıcı ve gerçek GPU | 6.1 R.6 ve eski B5 kayıtları. Gerçek tarayıcı, fiziksel trackpad/gesture ve GPU ile ölç. | Grafik dış ortam kabulü. |
| Tarihsel Windows ve WSL anomalileri | 5.5 R.1–R.4, 5.6, 6.1 R.4/R.6, 6.2 R.2/R.10 ve 6.3 R.6. Erken WSS 1008, Windows WinError 32/5 ve reliability fixture, WSL batch/guardian ve grafik saat/zamanlama ilk koşumlarını ilgili loglarıyla koru. Tekrar koşusunun geçtiği yerlerde sonuç ve ilk anomali ayrı kayıttır. | Gözlenen tarihsel kayıtlar, güncel koşum kanıtı ve gerçek ortam izlemesi ayrı. |
| B64-03 · Grafik risk profili | Grafik önizlemesi ve terminal profil yolu aynı ayarda ayrışabiliyor. Ayrı tüketici takibi sürüyor. Hash ve onay sınırı korunuyor. | 6.4 yerel kabulü geçerli. |
| B64-05 · Sağlık API kabiliyet etiketi | Eski strateji etiketi için API uyumluluğu takibi açık. Yürütme hazırlığı bot status üzerinden belirlenir. | 6.4 yerel kabulü geçerli. |
| AI entegrasyonu | [Yol haritası](ROADMAP.md). Tasarım hazırlığı 6.8, gerçek entegrasyon 7. | Mevcut yürütme yetkisini genişletmez. |

### 6.7 sonrası açık koşullar

| Kayıt | Durum ve kalan kapsam |
| --- | --- |
| F4.P2 | CONDITIONAL PASS / DEFER. Mevcut finansal okuyucu korunur. Yeni okuyucu için G03, SQLite ve recovery eşliği gerekir. |
| P3-672-01 / X1 | Açık. Eski GET tamamlanabilir. Eski görünür bakiye engellenir. Transport iptali ayrı doğrulama ister. |
| Batch/V2 sentinel | Açık. Yapay caller transaction’da erken commit. Caller yolu değişirse sınır ve normal girişler tekrar sınanır. |
| X2-RISK / X2-HEALTH | Açık. Grafik risk profili ve eski sağlık etiketi için yukarıdaki B64-03 / B64-05 kayıtları geçerli. |
| 6.7.2 / 6.7.3.A / G01 | Tarihsel CONDITIONAL PASS korunur. Etkilenen yerel yollar geçti. Geniş fiziksel finansal WS teslimi ile süreç kesintisinin birleşik kanıtı açık. |
| G02 legacy execution / G04 geniş UI | Dar kapılar PASS. Tüm eski depo ve çağrı kombinasyonları ile geniş arayüz yaşam döngüsü matrisi ayrı. |
| G03 / FILL-03 / CANCEL-02 ve 4.2 | Tarihsel köken açık. 4.2 CONDITIONAL PASS ve yukarıdaki eski fill/broker koşulları geçerli. |
| G05 / B-DEP-01 | DEFER. Dinamik kullanım ve bağımlılık kaldırma kanıtı gerektiğinde ayrıca ele alınır. |
| G06 | 24 saatlik çalışma, VPS, fiziksel tarayıcı/GPU, Binance Demo ve gerçek Binance ayrı kabul bekler. |

Yukarıdaki açık takipler, 6.7.8 taşıma matrisi ve önceki finansal kabul kapsamı birlikte geçerlidir.

## Önceki kabul kanıtları

Önceki deneylerin revizyonlarını, ilk başarısız koşularını ve kapanış koşullarını `git show 13813b4:docs/VERIFICATION_STATUS.md` ile incele. Tarihsel ortamda kaydedilen sonuçlar yeni kaynakta otomatik kabul sağlamaz.
