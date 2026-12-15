# AgentTrader teknik gelişim geçmişi

## 15 Aralık 2026 · Risk denetimi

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
