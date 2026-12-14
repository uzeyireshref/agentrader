# Doğrulama durumu

## 15 Aralık 2026 · 42. tur, SINGLE onayı ve kapanış makbuzu

e1b9a8d tabanında yerel aday. Ağsız Ubuntu 24.04, geçici SQLite ve sentetik borsa. İlk tekrarda eş pozisyonun miktar farkı genel doğrulama hatasına düştü. PositionQuantityMismatch artık ön kontrol gerekçesi taşıyor. NEUTRAL aynı istisnayı yakalayıp kanıtını yenileyebiliyor. İlk odaklı deney gerekçeyi yalnız diagnostic içinde aradı. Gönderilmediği kanıtlanan emrin reason alanı ve iş özeti birlikte doğrulandı. Rezervden önceki okuma ve hazırlıkta açık bir ön kontrol reddi de artık web SINGLE için NOT_SENT dönüyor.

Eksik ve farklı miktar iki aşamada da sıfır gönderim ve sıfır hesap kilidiyle durdu. Son kontroldeki geçici uyuşmazlık sonrasında boş pozisyon doğrulandı, rezerv çözüldü ve yeni onay tek girişle iki koruma üretti. Dolumdan sonraki hata ise NEEDS_REVIEW oldu, rezerv ve kilit korundu. 430 odaklı kontrol, iki ek karşı örnek ve ikişer tam işlemli 60 başlangıç geçti. En yüksek dakika 2096/2400. Her iki kapanışın ilk UNKNOWN / FULL_FILL özetiyle son APPLIED ve RELEASED sonucu ayrı sınandı.

Tam yerel kabulde 744 kaynak dosyası, 2726 Python testi, ön yüz, güvenilirlik, grafik tekrarı ve performans kontrolleri geçti. Ardından yalnız arayüzde onaydan eski hesap görüntüsünün yeni makbuzu gizlemesi düzeltildi. Son derleme ve 608 proje testi geçti. İlk ayrı koşuda dosya adı nedeniyle atlanan geçici React deneyi de dahil edilince 609/609 geçti (verifiedui). Aynı deney zaman kontrolü kaldırıldığında başarısız oldu (stale-baseline). Özeti bozulmuş makbuzdan dolum bilgisi alınmıyor. Geçici senaryolar ve ilk başarısız çalışmalar .tmp/R/emir-engelleri-20261213/r42-* altında. Bu turda yayın ve Demo işlemi yapılmadı. Gerçek tarayıcıda kesintisiz kabul açık.

## 14 Aralık 2026 · 41. tur, VPS ve Binance Demo

[GitHub kabulü](https://github.com/uzeyireshref/agentrader/actions/runs/49321237960) geçti. main ve etkin Demo VPS e1b9a8d. Arşiv ve wheel SHA-256 eşleşti. Geçişten önce ve sonra aynı BTC oturumu, aynı miktar ve açık emir yok. Eski sürümde deney hazırlığı sırasında bookTicker okuması 934 yerel + 1460 bildirilen birimde durdu. Bu yol 100 birim varsayıyor. İki deneyde referans fiyatı SINGLE ön kontrolünün de kullandığı premiumIndex sağladı.

Web iş kuyruğunda iki ETH MARKET açma ve kapatma, sekiz başarılı iş, sıfır emir tekrarı ve sıfır kilit müdahalesi. İki seferde de stop ve hedef kimlikleri açık Demo emirleriyle eşleşti. Giriş onayları 10,83 ve 10,58 sn, kapanış onayları 12,84 ve 14,38 sn. İki ilk kapanış yanıtı UNKNOWN / FULL_FILL, ardından kendi komutlarında APPLIED / FULL_FILL, CLOSED ve RELEASED. İlk deneyin gözlem betiği güncellenen BTC satırını da yeni saydı. Giriş tekrarlanmadı, oturum kimliğiyle devam edildi. İlk pozisyon bu yüzden daha uzun açık kaldı. İkinci döngünün başladığı dakika 174 yerel + 1164 bildirilen birimle tamamlandı. Bu örnek tüm dakika başlangıçlarını kanıtlamaz.

Son durumda yalnız BTC, açık emir ve giriş kilidi yok, işçi READY, izleme FRESH. Chrome Hesap ekranı elle yenilendi ve sayfa yeniden yüklendi. İki yeni kapanış makbuzu da VPS oturum ve rezervleriyle eşleşti. İki eski inceleme kaydı duruyor. Deneyler tarayıcıdan başlatılmadı. Aşama 2'nin bu SINGLE kabulü geçti. Kesintisiz otomasyon ve diğer stratejiler ayrıca sınanmalı.

## 14 Aralık 2026 · 40. tur, boşta SINGLE stop kaybı

Tam yerel kabul geçti (r40-full.log). 744 kaynak dosyası doğrulandı, 2725 Python testi, ön yüz derlemesi ve testleri, grafik tekrarı, güvenilirlik ve iki performans kontrolü geçti. Dış kabul bekliyor.

8f03f49 üzerindeki yerel aday, ağsız Ubuntu 24.04 ve geçici SQLite. İşçi iş kuyruğuna bakarken korumalı SINGLE stoplarını da okuyor. Değişiklik veya okuma hatası normal mutabakatı uyandırıyor. Okuma tek başına yazım yetkisi vermiyor. Tek ve iki oturumda gerçek kayıp ilk kontrolde birer yenileme üretti. Beş yanıltıcı yanıt veya hata türünde 10/10 sıfır yazım ve kilitsiz sonuç.

Her GET'e 125 ms ekleyen sanal saatle, ilk beklemenin 100 ms sonrasında kayıptan POST başlangıcına kadar geçen süre ölçüldü. Aynı kaynağın geçici kopyasında ara okumayı devre dışı bırakan karşılaştırmaya göre tek BTC 6,025 → 3,525 sn, BTC ve ETH birlikteyken ETH kaybı 9,900 → 4,525 sn, BTC kaybı 11,400 → 6,275 sn. Bunlar borsa kabul süresi değil. Gecikmesiz boşta iki korumalı oturumda dakika başına 169 → 277 çağrı ve 967 → 1075 birim. İki giriş ve kapanış 60/60, en yüksek dakika 2096/2400, ek yükte 16/16 geçti. .tmp/R/emir-engelleri-20261213/r40-{before,focus,wake,pair,bypass,wide,load}.log. İlk noprobe deneyi okumayı devreden çıkarmadığı için karşılaştırmada kullanılmadı. VPS, Demo ve tarayıcı doğrulaması açık.

## 14 Aralık 2026 · 39. tur, SINGLE izleme ve emir kapasitesi

8f03f49 üzerindeki yerel aday. Ağsız Ubuntu 24.04, geçici SQLite, sentetik borsa, çağrı başına 125 ms ve yerel kota defteri. [38. turdaki](EMIR_MIMARI_INCELEME.md) 12 başlangıçta önce 11 hata tekrarlandı. Son kaynakta 12/12, aynı deneyi kapsayan saniyelik taramada 60/60 geçti. En yüksek dakika 2096/2400 birim. Sekiz seçili başlangıçta her pencereye 100 ve 240 birim ek kullanım işlendiğinde 16/16 geçti. BTC açık kaldı, iki ETH girişinde stop ve hedef gözlendi, iki kapanış APPLIED ve rezervler RELEASED oldu. 20 saniye farkta ikinci girişten stop isteğine 21,25 → 2,50 sanal saniye. İlk kapanış 670 → 440 birim.

İşçi ara izlemede aktif SINGLE sembollerinin listelerini taze alıyor. Tam tarama zamanı geldiğinde son oturum hesabı kontrol ediyor. Öncelikli kapanışın son kanıtı hesabı zaten doğruladıysa kalan semboller güncel okunuyor. İlk çalıştırma, giriş ve satış öncesi kontroller, iptal sonrası rezerv çözümü ve karma stratejilerde tam doğrulama korundu. Önceki sonuçlar gönderim yetkisi vermiyor. Boşta iki korumalı pozisyonda gecikmesiz bir dakikada 1347 → 967 birim, 159 → 169 çağrı. Etkin olmayan sembolde yabancı emir sonraki tam taramaya kadar görünmeyebilir. Önizleme sonrası eklenen yabancı normal ve koşullu emirler sıfır yeni gönderimle sonuçlandı.

İlk ortak test sürecinde sanal saatler çakıştı. Zamanlama grupları ayrı süreçlerde tekrarlandı. Ara adayda 20/60 hata, sonraki adayın ek yükünde 2/16 hata kaydedildi. Son koşuda 111 odaklı kontrol ve 3 ek ölçüm/sınır deneyi geçti. Kayıtlar .tmp/R/emir-engelleri-20261213/r39-* altında. Dış stop kaybında tek ve iki oturumda 4 ve 9 saniye ek gecikme sürüyor. Üçüncü taraf yükü için garanti verilmedi. VPS, Demo ve tarayıcı çalıştırılmadı.

Tam kabulün ilk koşularında izleme testinin yardımcısı inventory parametresini tanımadı. Zamanlayıcı varken tam hesap kapsamını da doğrulayacak şekilde düzeltildi. 174 karma kontrol ve ardından tam yerel kabul geçti. 2725 Python testi, 744 kaynak, arayüz derleme ve testleri, grafik tekrarı, güvenilirlik ve performans kontrolleri doğrulandı. Son kayıt r39-accepted.log. Dış kabul açık.

## 14 Aralık 2026 · 38. tur, mimari inceleme

8f03f49 ve 37. tur yerel adayı. Ürün ve test kodu değişmedi. [Çağrı dökümü ve 12 kota başlangıcı](EMIR_MIMARI_INCELEME.md) için ağsız Ubuntu'da 9 odaklı kontrol geçti. Sıfır ret ve iki tam döngü ölçütünde 11 koşu başarısız, 1 başarılı. İki OPENING durumunu ayıran ek gözlemler doğrulandı. Birinde dolum sonrası stop gecikti, diğerinde giriş gönderilmedi. Yayın ve dış kabul yapılmadı.

## 14 Aralık 2026 · 37. tur, aşama 2

8f03f49 üzerindeki 36. tur kaynağında yalnız işçi ve kuyruk kodunu değiştirerek karşılaştırdık. Ağsız Ubuntu 24.04, sentetik broker, sanal saat, geçici SQLite. ETH onayında iş öncesi BTC, rezerv, son gönderim kontrolü, ardından ETH ve BTC için beş ayrı hesap taraması var. Listeler paylaşılınca oturumlar arasında gelen yabancı emir kaçtı. Güncel okumalar korundu.

Boş kuyruğun ilk 60 saniyesinde GET başına 125 ms ile hesaplanan talep, tek korumalı SINGLE için 2787 → 1263, iki korumalı için 3124 → 1347, bilerek stopsuz BTC ve korumalı ETH için 3508 → 1323 birim. Bunlar limit uygulanmadan sayılan talepler. Yeni aday yalnız sağlıklı, terminal girişli, sabit yönetimli SINGLE oturumlarında tarama başlangıçlarını tek oturumda 5, birden fazla oturumda 10 saniye aralıyor. Varsayılan kuyruk yoklaması bir saniye. Yeni iş geldiğinde yeniden izliyor.

Ayrı kuyruk deneyinde BTC açıldıktan sonra yeni dakika başlatıldı. Her istek yerel kota defterine işlendi. Gecikmesiz eski işçi 22. saniyede kotaya takıldı, 56. saniyede önizleme başarısız oldu. Yeni işçi 2053/2400 ile önizlemeyi ve onayı tamamladı. 125 ms senaryosunda 42. saniyeden sonraki ilk yoklamada istek verildi. Eski işçide önizleme geçti ama onayda 2370 birimde sonraki istek reddedildi. Yeni işçide 1741 birimle 56,5. saniyede iki korumalı oturum ve toplam altı yazım görüldü. 48. saniyeden sonraki istekte yeni işçi başarıyla bitirdi ancak 62,5 saniyede ikinci pencereye geçti. İlk pencere kabulü sayılmadı.

İlk saniyede dışarıdan kaldırılan stop önceki işçide aynı turda, adayda tek oturumda 5. ve iki oturumda 10. saniyede bir kez yenilendi. Bu gecikme yayın öncesi açık. İlk deney kayıtları saklandı. Eski kapanış betiğinde saat başlangıcı ve gönderilmeyen iş için hatalı rezerv beklentisi, yeni testte saat başlangıcı ve stop deneyinde eksik emir yanıtı düzeltildi. 16 kapanış senaryosu dahil 28 odaklı kontrol geçti. VPS, tarayıcı ve Demo sınanmadı.

Ek deneyde aynı işçide BTC korunarak iki ETH açma ve kapatma tamamlandı. İlk betikte senaryo adı hatası düzeltildi. Hızlı ve aralıklı koşuda ilk UNKNOWN makbuzları için iki APPLIED komut, iki RELEASED rezerv ve tek korumalı BTC doğrulandı. Hızlı koşuda sıfır kota reddi beklentisi başarısız kaldı. İkinci dakikanın 2400 biriminden 1686'sı normal ve koşullu açık emir listelerine gitti. İkinci kapanışın sonunda 103,75. saniyede openOrders ile başlayan 13 okuma reddi görüldü. 134,375. saniyede BTC yeniden MANAGING idi. İşler ayrı dakikalara yayıldığında ret yoktu. Deney kayıtları yerel r37-cycles2–5 günlüklerinde. Sonraki inceleme kapanış sırasında ve hemen ardından yapılan hesap taramaları.

Kesilen tam kabul, geçici Python ortamı kilitli paketlerle çevrimdışı yeniden kurulduktan sonra baştan geçti. 2725 Python testi, 744 kaynak dosyası, arayüz derlemesi ve testleri, grafik tekrarı, güvenilirlik ve performans kontrolleri doğrulandı. Yerel kabul, hızlı döngüdeki kota reddini veya stop gecikmesini kapatmıyor.

## 14 Aralık 2026 · 36. tur, aşama 2

8f03f49 üzerindeki yerel değişiklikler, ağsız Ubuntu 24.04 ve sentetik borsa. Çağrı sayısı ve yerel ağırlık birlikte ölçüldü. İşçinin izleme adımı dahil BTC onayı 49/342 → 47/340, BTC açıkken ETH onayı 85/582 → 83/580. Önizlemeler 10/108 ve 24/220 kaldı. İki pozisyonda boşta izleme sıraya göre 23–24/223–224 iken iki sırada da 23/223. ETH kapanışı 17/114 sabit, izleme 63/561 → 59/549. Stop çıkışı 21/118, temizlik dahil 43/328 kaldı. Bunlar VPS kota sayacı ölçümü değil.

İlk koşuda aynı terminal giriş iki kez, kapanan sembolün işlem geçmişi dört kez okundu. Son koşuda giriş bir kez, geçmiş temizlik öncesi ve sonrası birer kez okundu. Ek deneyde ilk veri eski zaman damgasıyla sıralama kontrolünde durdu. Zamanı düzeltilen ikinci okumada neti sıfır olan iki yabancı gerçekleşme yakalandı, rezerv korundu ve tek satış kaldı. MARKET aynı fiyatta bir kez denetleniyor, farklı LIMIT fiyatları ayrı denetleniyor.

Tam yerel kabul geçti. 2.724 Python testi ve 744 kaynak dosyası doğrulandı. Arayüz derlemesi ve testleri, grafik tekrarı, güvenilirlik ve performans kontrolleri geçti. GitHub, VPS, Demo ve fiziksel tarayıcı doğrulaması bu turda yapılmadı.

## 14 Aralık 2026 · 35. tur, aşama 2

Ürün tabanı 8f03f49. Yalnız ağsız Ubuntu ve sentetik borsa. SINGLE stop çıkışında hesap sahipliği için ilk iki liste tüm hesabı denetlemeye devam ediyor. Aynı çıkışın koruma ve normal emir son kontrolleri hedef sembolü sorguluyor. [USD-M emir listesi ağırlıkları](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/trade) ile satışa kadar 21 çağrı sabit, 196 → 118 birim. Temizlik dahil 43 çağrı ve 406 → 328 birim. Aynı oturumun dolmuş pozisyon emri aynı sahiplik kontrolünde tekrar okunmuyor. Temizlik öncesi ve sonrası bağımsız okumalar korunuyor. İlk koşularda ikinci listeler sembolsüzdü ve satış dört kez okunuyordu. Son koşuda iki kez okundu.

BTC açıkken ETH web emri için sürekli işçi yolunda önizleme 24 çağrı / 220 birim, onay ve izleme 85 / 582. Tek seferlik işçinin fazladan izleme yaptığı önizleme 34 / 324. Onayda iş öncesi BTC, rezerv öncesi hesap, fiziksel gönderim öncesi hesap, ardından iki oturumun izlemesi beş çift liste kullandı. Son kontrolde yeni yabancı normal emir, yabancı koşullu emir ve farklı pozisyon miktarı ayrı ayrı sıfır gönderimle sonuçlandı. Miktar uyuşmazlığında genel BOT_VALIDATION_OR_PREFLIGHT_REJECTED mesajı kaldı. Aşama 1 dönüşüne kaydet.

Boşta tek stopsuz BTC 8 / 102, iki oturum örneği 24 / 224. Aynı sırada onay ve izleme dahil manuel kapanış 8f03f49 üzerinde 82 / 677, 34. turda 81 / 676, 35. turda 79 / 674. İşçi giriş ve boşta izleme maliyeti düşmedi. Sıradaki inceleme, aynı işçi turundaki sahiplik ve gerçekleşme hesaplarının tekrarları. Değişen pozisyon ve yabancı emir kontrolleri korunmalı.

İki oturum arasında eklenen yabancı normal ve koşullu emirler ayrı ayrı denendi. İlk listenin deney amaçlı tekrar kullanılması iki durumda da engeli kaçırdı. Ürün her iki değişikliği de yakaladı. Bu nedenle oturumlar arası liste paylaşılmadı.

766 odaklı kontrol geçti. İlk tam koşuda koruma testi eski çağrı biçimiyle ve intrabar gösterge testi başarısız oldu. Koruma testinin yeni sembol parametresini gerçek sorguya iletmesi sağlandı. Gösterge hatası tekrar üretilemedi, nedeni açık. Son tam kabulde 2.724 Python testi, arayüz, güvenilirlik ve performans kontrolleri geçti. Yayın ve Demo deneyi yapılmadı.

## 14 Aralık 2026 · 34. tur, aşama 2 yerel başlangıç

Ürün tabanı 8f03f49 ve 33. turun yerel değişiklikleri. [Aşama 1 dönüş koşulları](EMIR_SADELESTIRME.md) saklandı. Ağsız Ubuntu 24.04'te geçici SQLite ile 667 odaklı kontrol, 2.724 Python testi, arayüz, güvenilirlik ve performans kontrolleri geçti. Bu turda yayın ve dış işlem yapılmadı.

İlk koşuda beş GET yanıtı için artan sayaçta görünen 38 birim yerel borçta da kaldı. 2.349 gözlenen ve 10 yanıtsız birim varken sonraki 40 birimlik istek reddedildi. Mevcut eşleştirme exchangeInfo, sembol fiyatı, kaldıraç kademeleri, hesap ve pozisyon modu okumalarına genişletildi. Aynı koşuda 2.399'a ve ardından 2.400'e izin verildi, fazlası reddedildi. Önceki Demo reddinde kaç birimin örtüştüğü bilinmiyor.

Aynı oturum sırasıyla sentetik kapanış onayı 18 çağrıdan 17'ye, REST ağırlığı 115'ten 114'e indi. Onay öncesi ve sonrası izleme dahil 83 çağrıdan 82'ye, 678 birimden 677'ye indi. Tek satış, ETH kapanışı ve rezerv çözümü doğrulandı. İlk boşta izleme ölçümünde kapanış sayacı sıfırlanmadığı için kapanış sonrası örnek ayrı tekrarlandı. Tek BTC izleme turu 8 çağrı ve 102 birim, BTC ve ETH birlikte 23–24 çağrı ve 223–224 birim. Açık emir listeleri sırasıyla 80 ve 160 birim. Bunlar yerel maliyet modeliyle hesaplandı. Sıradaki iş giriş akışını da ölçmek ve yabancı emir tespitini koruyarak hesap genelindeki okumaları azaltmak.

## 14 Aralık 2026 · 33. tur Demo ve yerel kota düzeltmesi

[GitHub kabulü](https://github.com/uzeyireshref/agentrader/actions/runs/49162012881) ve 2.723 testlik yerel kabul geçti. VPS 8f03f49. İki ETH girişi ve korumaları doğrulandı. İki satış onayı 6,38 ve 6,24 saniyede UNKNOWN / FULL_FILL verdi. Bunlar nihai süreler değil. İkisi de kendi komutunda APPLIED / FULL_FILL, CLOSED ve RELEASED oldu. İkinci kapanışta kota dolduğunda güncel komut geçici olarak UNRESOLVED_CHILD durumuna döndü. Son kontrolde BTC değişmedi, işçi READY, izleme FRESH, açık emir ve belirsiz komut yok. Web iş kuyruğu ve durum yanıtı kontrol edildi. Tarayıcı kabulü açık.

Kesintisiz iki döngü geçmedi. İlk kapatmada gönderimden önce kota doldu. İkinci girişin ilk denemesinde kota reddi REJECTED / NOT_SENT iken gerekçe kayboldu ve hesap kilitlendi. Her iki reddin ardından gönderilmediği doğrulanarak yeni önizleme kullanıldı. Önceki tur kilidi ve ikinci giriş kilidi ayrı izinlerle kaldırıldı. Kapanışların kendisi kilit üretmedi.

Yalnız yerelde SINGLE kota reddinin gerekçesini koruyan değişiklik aynı hatanın tekrarını geçti. İlk tam koşuda NEUTRAL testinin ikinci planı sentetik saate göre gelecekteydi. Testte aynı zaman aralığı kullanıldı. Son tam kabul 2.724 Python testi ve arayüz kontrolleriyle geçti. Ortak kota hesabı değişmedi. Sıradaki inceleme, yerel pencere ile borsa sayacının hangi çağrılarda ayrıştığı ve izleme payının neden tükendiği.

## 14 Aralık 2026 · 33. tur kapanış devri

Yerel Ubuntu deneyinde 57917ed üzerinde sıfır pozisyondaki koruma iptalinin yetkisi gönderimden önce sona erince komut APPLIED ve rezerv RELEASED olmasına rağmen yönetim kilidi kaldı. Bu yol kanıtlandı. Önceki VPS kaydı istisna türünü kesinleştirmiyor. İlk geniş koşuda eski test sarmalayıcısı yeni parametreyi kabul etmedi. Parametreyi ileterek 34 saniyelik tek oturum beklentisini koruduk.

Çoklu oturumda sade, tam dolan web kapanışında ilk makbuz UNKNOWN / FULL_FILL. Kapanış onayındaki sentetik çağrı sayısı 51’den 18’e indi. Temizliği ve rezerv çözümünü aynı işçinin izleme turu, nihai sonucu özgün komutun mutabakatı üstleniyor. Gönderilmediği kesin süre aşımında temizlik bekliyor. Onaylı RESUME_MONITOR tek stopsuz izole eş için mevcut hesap sahipliği ve rezerv kanıtını kullanıyor. Uyuşmayan cüzdan ve operatör kilidi örnekleri engelli kaldı. 637 odaklı kontrol geçti.

## 14 Aralık 2026 · 32. tur Demo sonucu

İşçinin durum yanıtında aynı komut settled_reductions listesinde görüldü. İlk iş makbuzu değişmedi. Tarayıcıdaki güncel sonuç görünümü ayrıca doğrulanmadı. BTC FRESH iken yeni giriş engeli ENTRY_HALTED olarak doğrulandı.

[GitHub doğrulaması](https://github.com/uzeyireshref/agentrader/actions/runs/49157862240) geçti. Yerel tam kabulde 2.723 Python testi geçti. Etkin VPS `57917ed`. BTC açıkken ETH girişi doldu ve iki koruma eşleşti. Web işçisinin ilk kapanış onayında makbuz UNKNOWN kaldı. Aynı komut bakım veya ikinci satış olmadan APPLIED / FULL_FILL oldu. Gerçekleşen miktar istenene eşit. ETH CLOSED, rezerv RELEASED. Borsada yalnız önceki BTC ve sıfır açık emir doğrulandı. BTC izlemesi FRESH, belirsiz komut sayısı sıfır olduğu halde işçi yönetim kilidi nedeniyle NOT_READY kaldı. İlk makbuzdan güncel komut durumuna geçiş ve sonraki girişe otomatik hazırlık açık.

## 14 Aralık 2026 · 32. tur yerel kabul

Önceki ağsız deneydeki aynı stopsuz BTC ve korumalı ETH ile izleme 27 okumadan 23–24’e, ilk kapanış POST öncesi 20 okumadan 16’ya indi. 310 ms ilk adayda NOT_SENT kaldı. Aynı turda yönetimi doğrulanan, giriş kalanı terminal ve stopu bilinçli kapalı eşin doğrulama zamanını kapanışta dikkate alınca beş gecikme koşusu da tek POST ile APPLIED oldu. İlk makbuz UNKNOWN, nihai durum iki ek izlemeye kadar ölçüldü. 15 özel senaryoyu içeren 636 kontrol geçti. Bu sonuç süre sınırlarını değiştirmez ve VPS kabulünün yerine geçmez.

## 13 Aralık 2026 · 31. tur Demo sonucu

Son durum · 31. turda oluşan giriş kilidi ayrı kullanıcı onayıyla tek seferlik kaldırıldı. Tek yazıcı altında aynı BTC oturumu, miktar, izole teminat, ETH dolumu, rezervler ve belirsizlik kontrolleri geçti. Ardından yalnız BTC, sıfır açık emir, READY, FRESH ve Guardian ARMED doğrulandı. Kalıcı otomatik kilit çözümü açık.

Genişletilmiş ağsız deney önceki izlemeyi de geciktirdi. 27 izleme okumasından sonra aynı 20 kapanış okumasına 260 ms senaryosunda 4,98 sn kaldı. Emir gönderilmedi. 310 ms’de de NOT_SENT, 230 ms’de ilk tur sonunda RELEASED ve UNKNOWN görüldü. İki ek izlemede 230 ms senaryosu APPLIED oldu. 260 ve 310 ms’de yeni gönderim olmadı. Bu seri sentetik ölçüm paralel VPS gecikmesini bire bir temsil etmez. Sıradaki inceleme, izleme ile kapanışın ortak hesap kanıtını hangi koşullarda tekrar kullandığına odaklanmalı.

[GitHub Actions](https://github.com/uzeyireshref/agentrader/actions/runs/49151375226) geçti. VPS `e9a4d58`, yerel tam kabul 2.723 Python testi. BTC değişmeden ETH girişi doldu ve iki koruma eşleşti. **Normal kapanış FAIL**. Üç onay 5,97 / 4,70 / 4,26 saniyede REQUEST_BUDGET_PRE_DISPATCH ve NOT_SENT verdi. İki farklı okuma noktasında iş bütçesi tükenmişti.

Tek yazıcılı bakım kapanışı 13,87 sn sonunda UNKNOWN / FULL_FILL döndü. İşçi aynı komutu APPLIED / FULL_FILL olarak uzlaştırdı, ETH CLOSED ve rezerv RELEASED oldu. Binance’te yalnız önceki BTC ve sıfır açık emir doğrulandı. Geçici STALE sonrasında BTC FRESH oldu ancak hesapta yönetim durdurması kaldı. İzlemede openOrders süresinin tükenmesi görüldü, kilidi oluşturan çağrı kesinleşmedi. Yerel gecikme deneyi yalnız komut içindeki okumaları geciktirdi. Önceki izleme turunun tükettiği süreyi de içeren deney gerekli.

## 13 Aralık 2026 · 31. tur bakım

VPS `cf4c800` üzerinde ETH kapanışı, çözülmüş rezerv, BTC sahipliği ve izole teminat yeniden doğrulandı. Guardian yazıcı kilidini bıraktığında işçi devri tamamlandı. Kullanıcı onayıyla yalnız önceki yönetim durdurması kaldırıldı. BTC değişmedi, başka pozisyon veya açık emir yok. İşçi READY, izleme FRESH, Guardian ARMED.

Yerel adayda stopsuz izole BTC yanında ETH kapanışının ilk POST öncesi okumaları 30’dan 20’ye indi. İlk denemede koruma iptali sırasında süre dolunca rezerv çözülse de hesap kilitli kaldı. Düzeltilmiş koşuda beş gecikme, yerel kota ve gönderim öncesi iptal kesintileri dahil 15 senaryo 635 odaklı kontrol içinde geçti. Belirsiz ilk makbuzda aynı komut izlenerek ikinci satış olmadan APPLIED doğrulandı. Ölçüm sentetik, dış kabul ayrıdır.

## 13 Aralık 2026 · 30. tur VPS ve Binance Demo

`cf4c800` GitHub main ve VPS’te etkin. Yerel tam koşu ve kabul betiği 2.721 testi geçti. [İlk GitHub koşusu](https://github.com/uzeyireshref/agentrader/actions/runs/49145163304/attempts/1) PYTHON_ACCEPTANCE_INCOMPLETE ile durdu, alt test belirlenemedi. Aynı kaynak ikinci koşuda geçti.

BTC korunurken ETH girişi doldu, stop ve hedef eşleşti. Normal kapanış **açık FAIL**. İlk deneme LOCAL_RATE_LIMIT, sonraki ikisi yaklaşık 5,9 sn sonunda sıfır okuma bütçesiyle NOT_SENT oldu. Son iki neden makbuza taşınmadı. Bakımda FULL_FILL sonrası komut UNKNOWN kaldı. İki oturumun izlemesi durdu. Borsada yalnız BTC ve sıfır açık emir doğrulandı. ETH oturumu salt okunur yönetimle CLOSED, özgün komut mutabakatıyla APPLIED ve rezerv RELEASED. BTC izleme RESUME_MONITOR ile FRESH oldu. Bilinçli stopsuz oturum iki koruma koşulunu sağlayamadığından otomatik giriş kilidi kalkmadı.

### Yerel kabul

İki oturum ve aynı dört saniyelik gecikmede `de2819e` kapanışı NOT_SENT ile durdurdu. Adayda izleme turundan kalan süreyle FULL_FILL alındı. Kota ve süre reddinde rezerv korundu, neden iş özetine taşındı. Stopsuz izole eşin işlem geçmişi iki yerine bir kez okundu. Yanıtı gelen okumaların ağırlığı aynı pencerede eşleşti, bekleyen ve önceki pencereye ait okumalar ayrı sınandı. Ağsız Ubuntu’da 463 odaklı deney, arayüzde 608 test geçti. Bu koşular Demo kabulünü kapatmaz.

## 13 Aralık 2026 · 29. tur VPS ve Binance Demo

GitHub main ve etkin VPS sürümü `de2819e`. Yedekli geçişte BTC oturumu ve miktarı korundu. Web iş kuyruğundan ETH MARKET girişi doldu, iki koruma kimliği borsayla eşleşti. Üç kapanışta iş SUCCEEDED görünse de mali sonuç NOT_SENT oldu. İlk ikisinde 429, üçüncüde emir okumasında süre tükendi. Tek yazıcı kilidiyle bakım sırasında aynı komut motoru FULL_FILL verdi. ETH CLOSED, rezerv RELEASED. Yalnız önceki BTC kaldı, açık emir yok.

Normal kapanış ve sürekli izleme kabulü açık. İki oturumda CLOSE_POSITION üç saniyeye düşüyor. Yerel kota izlemeyi de durdurdu, STALE sonrasında READY ve FRESH yeniden görüldü. Guardian ARMED. Sonraki deneyde yerel ve borsadan gözlenen ağırlığın örtüşmesini ve izleme devam ederken kapanışı ayrı ayrı doğrula.

### Yerel kabul

6d3aa16 üzerindeki uygulama, test ve arayüz farkı SHA-256 `83515b159e56ede731462ea98d58facea3ba6a32496d349b88e950aa7d8cc653`. Bağımsız ağsız Ubuntu kabulü 11 farklı olay dizisi dahil 296 testi geçti. İki dolum, kalan iptali ve depo yeniden açılışı sonrasında eski rezerv korundu. Son kontrolde otomatik teminat açılırsa SESSION_STOP_DISABLED döndü. Odaklı 372 test geçti. Önizleme zamanı reddi 18 tekrarda görülmedi. Saat farkında kayma gözlendi, ilk olayın sebebi kesinleşmedi. Bu kayıt dış Demo veya 674 kabulünü kapatmaz.

## 13 Aralık 2026 · 28. tur

6d3aa16 üzerinde uygulama, test ve arayüz farkı SHA-256 `9a5bea279cc4283ca6dab738a81236801a15476841149a44682d3d9e16b49e40`. VPS etkin oturumu Demo yön, miktar, giriş kimliği ve rezerviyle eşleşti. Bellek kopyasında eski koşul SESSION_STOP_DISABLED verdi. Yalnız yeni koşulla seri GET denemesi süreyi aştı. Paralel GET ve VPS risk profiliyle başka sembolün sahiplik ve boşluk kontrolü 4,81 sn’de geçti. VPS değişmedi, Demo emri gönderilmedi.

Yerel r28-before aynı reddi üretti. after tek giriş, stop ve hedefi doğruladı. late deneyinde iki geçerli ve altı bozuk son kontrol senaryosu geçti. normal ilk koşuda plan zamanında bir önizleme reddetti. Nedeni açık. Tekrar 17/17, zorlanmış iki zaman hatası PLAN_TIME_INVALID. Zaman kodu öncesi 2.719 Python testi geçti. Son kaynakta 398 Python, 607 arayüz ve 5 Chromium senaryosu geçti.

## 13 Aralık 2026 · 27. tur

2.719 Python testi geçti. Tek uyarı Starlette TestClient httpx kullanımından geldi.

6d3aa16 üzerinde uygulama, test ve arayüz farkı SHA-256 `23716ecb5f5c768a8e2d42a38f7d8c705191801aeefa894756801b3f855c2f4c`. Demo salt okunur deneyde toplu kaldıraç sorgusu 26,89 sn sürdü. Gzip ve bağlantı paylaşımıyla başka bir koşuda 1,16 sn ölçüldü. Ağ koşulları eşitlenmedi. Üç sembolün tekil ve toplu basamakları eşleşti. Geçici kayıtla ETH ön kontrolü POSITION_OWNERSHIP_UNVERIFIED verdi. Demo yazımı yok.

Yerel ağsız Ubuntu’da r27-control ve follow yalnız iki izleme kararında ayrıldı. Tek eşte giriş, stop ve hedef gönderimi 12,08 / 20,56 / 46,37 sn ve 12,09 / 19,34 / 23,51 sn. first ilk turda OPENING kaldı. follow iki takip turunda tekrar yazmadan PROTECTED oldu. İki eşte ilk turda üç emir ve PROTECTED doğrulandı. Ters sıralı büyük yanıtlar, 17 işlem, 5 basamak ve 4 gerçekleşme veya fiyat karşı örneği sınandı.

## 13 Aralık 2026 · Yerel 26. tur

6d3aa16 üzerinde uygulama, test ve arayüz farkı SHA-256 `e5ab424c68ff4ff250fbb60d6ed6c05a88a9f6dfb94fdca58452039b8bcecf4e`. Ağsız Ubuntu 24.04, geçici DB, sentetik broker. `.tmp/R/emir-engelleri-20261213/r26-before.log` iki NOT_SENT kaydını koruyor. Onay işinde saat sorgusundan girişe kadar iki eşte 41 GET 39’a, tek eşte 34 GET 31’e indi.

ab deneyinde yalnız toplu basamak okumasını kapatmak her iki girişte REQUEST_BUDGET_PRE_DISPATCH üretti. Açıkken onaydan giriş, stop ve hedefe süreler iki eşte 15,50 / 22,80 / 25,92 sn, tek eşte 12,10 / 20,57 / 46,39 sn. after ilk turda tek eşin hedefini bulamadı. follow ve ab iki takip turunda tek hedef ve tüm oturumlarda PROTECTED gördü. Sonuçlar VPS ölçümü değildir.

2.719 Python testi geçti. Tek uyarı Starlette TestClient httpx kullanımından geldi. 17 işlem, 5 bozuk veya daralan basamak ve yaklaşık 800 KB yanıtlı 2 yerel TLS deneyi geçti. Demo ve bağımsız kabul açık.

## 13 Aralık 2026 · Yerel 25. tur

6d3aa16 üzerindeki uygulama, test ve arayüz farkı SHA-256 `cac11defe8fa3b51fcac32d97b03967f9b642c1b2146d4cb85e2d6880d8d571b`. Ağsız Ubuntu 24.04, sentetik broker. İlk 11 ret gerekçesizdi. Son 12 deneyde onay ve kayıt özeti eşleşti, hedefe emir gönderilmedi. Chromium’da kapalı sözleşme ve eksik basamak gerekçeleri yenilemeden sonra Kayıtlar’da da görüldü.

Son iki sınıflandırma öncesi 2.718 Python testi ve 17 işlem senaryosu geçti. Son kaynakta 367 Python, 607 arayüz testi ve 5 seçili tarayıcı senaryosu geçti. Ek Chromium deneyinde stopsuz uyarı önizlemeden önce göründü. İşçi giriş sonrası durunca yenilemede tek onay ve tek emir kaldı. Deneyler `.tmp/R/emir-engelleri-20261213/r25-*` altında. Demo ve VPS değişmedi.

## 13 Aralık 2026 · Yerel 24. tur

Son sıra düzeltmesini içeren complete koşusunda 2.718 Python testi geçti. Tek uyarı Starlette TestClient için httpx kullanımından geldi. Arayüz kodu bu turda değişmedi. VPS 6d3aa16 üzerinde kaldı.

rotation aynı ilk oturum sırası ve 254 GET ile yalnız sonraki oturum seçimini değiştirdi. Eski seçimle BTCUSDT için son başarılı rapor 3,37 sn, ertelenme 23,59 sn ve sonraki başarı 31,55 sn oldu. Yeni seçimle 3,38, 23,60 ve 27,26 sn ölçüldü. Başarılı rapor aralığı 28,18 sn’den 23,88 sn’ye indi. İki koşuda da MARKET, stop ve hedef birer kez yazıldı ve üç oturum PROTECTED kaldı. Yeni sırada giriş ve stop arasındaki 5,52 sn içinde 24 GET sayıldı. Birinci fiyat okuması strateji kararını, ikincisi gönderim öncesi kontrolü besliyor. Tek bir koşuyla dış ağda hız veya kesintisiz izleme garantisi verilmez.

Son kaynakta izleme sırası da düzeltildi. Uygulama ve test farkı SHA-256 `f97409181bce9b73876cc373993957b78aaf78165356351559076c19e777fbdc`. cursorbefore üç ve dört oturumda önce 0, 1, 1 sırasını yakaladı. Düzeltmeden sonra cursor 217 odaklı testi geçti. fair kontrollü saatle 2–8 oturum arasında 25 örnekte herkese sıra geldiğini doğruladı. Bu, yük altında kısa izleme aralığı garantisi vermez. cursorrace tek iptal ve iki korumalı oturumla tamamlandı. İlk koruma sırasında ertelenme sürüyor. Aşağıdaki ölçümler sıra değişikliğinden önceki sorgu sadeleştirmesine aittir.

network deneyi yerel TLS sunucusunda bağlantıya 475 ms, GET yanıtına 237 ms, sentetik yazıma 712 ms uyguladı. Paylaşım kapalı ve açık sırasıyla 271 ve 254 GET, giriş 11,84 ve 11,59 sn, ilk stop 17,41 ve 17,10 sn. İki koşuda da bir eş ertelendi. Geçen süreye göre izleme kesildiği için toplamlar compare deneyinden farklı. Bu VPS ölçümü veya borsa kabulü değildir.

* Taban 6d3aa16. agentrader, tests ve frontend farkı SHA-256 `59d3bb3bd1a712acd2318260f15f0d9e9d0069d68145dfeaac90f967f4254d43`. Dış ağa kapalı Ubuntu 24.04, geçici SQLite, sentetik borsa. Kayıtlar `../R/emir-engelleri-20261213/r24-*.log`. before aynı turda iki sembolün her biri için iki giriş okuması gösterdi. İlk release koşusunda engine alanı olmayan kayıtlar 13 KeyError üretti. Alan yoksa paylaşım yapılmayacak şekilde düzeltildi.
* compare üçüncü SINGLE onayından iki takip turu sonuna kadar yalnızca paylaşımı kapatarak karşılaştırdı. Paylaşım kapalı ve açık sırasıyla 274 ve 257 GET, 37 ve 20 normal emir sorgusu. İki koşuda da 20 TLS bağlantısı, 91 koşullu emir ve 36 gerçekleşme okuması. MARKET, stop ve hedef birer kez gönderildi. matrix 17 onay deneyi geçti.
* between iki tam dolmuş girişte iki sorgu, arada yazım sayacı değiştiğinde dört sorgu gördü. partial bekleyen, kısmi, iptal edilmiş ve ilerleyen LIMIT emirlerinin yeniden okunduğunu gösterdi. Geç stop değişimi CRITICAL_UNPROTECTED, yabancı gerçekleşme, yabancı emir, kaldıraç veya pozisyon modu değişimi SESSION_REVIEW_REQUIRED üretti. stale karşı deneyinde açık emir ve hesap ayarları ilk oturumdan taşınınca son üç sorun MANAGING göründü. Bu veriler paylaşılmıyor.
* wall ve wallbefore aynı 360 ms tabanlı sentetik gecikmede gerçek beklemeler kullandı. Paylaşım açıkken giriş 12,79 sn, stop 18,64 sn, hedef 21,13 sn. İki eski oturumun ilk korumada izlemesi ertelendi. Sonraki iki turda üçü de yönetildi. En uzun başarılı rapor aralığı 29,56 sn, paylaşım kapalıyken 33,30 sn. Oturum sırası değiştiğinden süre farkı yalnızca sorgu azalmasına bağlanamaz. race eski stop gerçekleşince tek iptal, kapanan rezervin çözülmesi ve iki korumalı oturum gösterdi. Kuyrukta ertelenen izlemeler devam ediyor.

## 13 Aralık 2026 · Etkin Demo 6d3aa16 ve yerel 23. tur

race deneyinde yeni giriş sırasında eski stop doldu. Bir iptalden sonra kapanan rezerv RELEASED, kalan iki oturum PROTECTED, hesap durdurulmadı. Son turda bir izleme MONITOR_BUDGET_DEFERRED oldu. Bu deney koruma ve kapanış sonucunu doğrular. Kesintisiz izleme hâlâ açık.

* Kullanıcının etkinleştirme onayından sonra bakım aracı yedek aldı ve sürümü seçti. İlk sağlık kontrolü NOT_READY ve STALE ile kaldı. API yeniden başlatıldı. post, finish ve sonraki post geçti. Etkin bağlantı ve deployed.json 6d3aa16, sağlık sonucu success, API ve işçi etkin, READY, FRESH, Guardian ARMED. Aynı Demo oturumu ve rezervi korundu. Bu aktivasyon 22 ve 23. turları içermiyor.
* Yerel agentrader, tests ve frontend farkı SHA-256 `7d5ed38ce06052ecb46a3460ba194b03e4c2ff1eedb5aaa20b6afea0fb6237bb`. Ağsız Ubuntu 24.04, geçici SQLite, sentetik borsa. `../R/emir-engelleri-20261213/r23-*.log` içinde before aynı sembol için beklenen tek userTrades yerine iki okuma gösterdi. final 354 odaklı test geçti, Starlette uyarısı sürüyor. Aynı net miktarı veren yabancı alış ve satış yakalandı. late 17 onay senaryosu ve geç stop değişimi, yabancı gerçekleşme, yanlış kaldıraç ve yabancı açık emir deneyi geçti.
* compare aynı kaynakta yalnız ilk gerçekleşme okumasını geri açarak üçüncü SINGLE ve sonraki iki işçi turunu karşılaştırdı. Önce ve sonra GET 284 ve 274, userTrades 46 ve 36, TLS bağlantısı iki koşuda da 20. Giriş, stop, hedef birer kez gönderildi, üç oturum da PROTECTED. Bu tek deneyden VPS gecikme garantisi çıkarılamaz. replay deneyinde pozisyon okuması sonrasında değişen stopa eski yanıt verilince CRITICAL_UNPROTECTED yerine MANAGING görüldü. İkinci koşullu emir okuması korunuyor.

## 13 Aralık 2026 · 21. tur yayını ve yerel 22. tur

Son kaynakta release 2.718 Python testi geçti. Tek uyarı Starlette TestClient için httpx desteğinin gelecekte kaldırılacak olması. Test istemcisi dışında emir iletiminde kullanılmıyor. Mevcut kilit değiştirilmedi. finalfocus 65 testte bağlantı kopması, bütçe sonu, ilk yazım yetkisi, eksik ve çift sembol ayarları sınandı.

* GitHub main `6d3aa16d3724fdf892108cbbf2b7800b8f3799cf`. [Derleme ve aktarım](https://github.com/uzeyireshref/agentrader/actions/runs/49121888069) geçti. VPS makbuzu STAGED_NOT_ACTIVE. Arşiv ve wheel özetleri eşleşti, ayrı dizinde kurulum ve pip check geçti. Son gözlenen etkin sürüm aafa52f, tek Demo oturumu, READY, FRESH, Guardian ARMED. Otomatik onay incelemesi yeniden başlatmayı durdurdu. Etkinleştirme ve son kontrol açık.
* 22. tur yerel uygulama, test ve arayüz farkı SHA-256 `698a9dd637a027e6536a1b284cd09ee72bee635913945fda7061cc14c005f0aa`. Kayıtlar `../R/emir-engelleri-20261213/r22-*.log`. Ubuntu 24.04, dış ağa kapalı süreçler, geçici SQLite ve sentetik broker. matrix ilk koşusunda eksik ve çift ayar satırı genel hata verdi. result 17 senaryoda üçüncü girişte bu iki nedenin NOT_SENT ile SYMBOL_SETTINGS_UNVERIFIED, değişen kaldıracın ACCOUNT_SETTINGS_MISMATCH verdiğini ve iki eski oturumun korunduğunu doğruladı. ui 607 arayüz ve seçili 5 Chromium deneyi geçti.
* VPS üzerinde yalnız okuma ile Demo saat uç noktasına 12 istek. Yeni bağlantı 469–477 ms, açık bağlantı üzerinden yanıt 234–239 ms. Tek örnekte hesap geneli kaldıraç yanıtı yaklaşık 900 KB ve 2,416 sn, tek sembol 1,4 KB ve 0,733 sn. Bunlar emir süreleri değildir.
* parallel deneyinde 32 imzalı GET ve 32 kota kontrolü için 32 yerine 8 bağlantı. end ilk koşusunda sentetik sunucu sayısal sorgu alanlarını metin bıraktı. Deney düzeltilince endb ve endold aynı 284 GET ile üç korumalı oturuma ulaştı. Yalnız taşıma kodu geri alındı. Yerel sunucunun varsayılan TCP ayarında yeni yol daha yavaştı (onay işi 4,297 sn, eski 1,390). Sunucuda TCP_NODELAY ile nodelay 1,166 ve 1,403 sn. compare ek olarak bağlantıya 47,5 ms ve GET yanıtına 23,7 ms gecikme verdi. Yeni ve eski sırayla giriş 1,36 ve 2,99 sn, stop 1,90 ve 4,15 sn, hedef 2,06 ve 4,61 sn. İki ek işçi turu dahil 20 ve 284 bağlantı. Yazımlar sentetik. Tekil ölçümler VPS hız garantisi vermez. 34,75 sn izleme aralığı ve tek yazıcı üzerinden gerçek Demo kabulü açık.

## 13 Aralık 2026 · 21. tur

* Kapanış düzeltmeli uygulama ve test farkı SHA-256 `2bda56e0a2d866587868dd579bcc67d7795ee71f02147c541fcda8352495422e`. release 2.718 Python testi (bir bağımlılık uyarısı), releaseui 607 arayüz ve 5 seçili tarayıcı deneyi geçti. Yalnız mevcut kapanış testi güçlendirildikten sonra fark `4f7b13c63436f8a19c87cc8655ce1bef5fb64586201306218c1bdf6fda527b3b`, releasefocus 216 geçti. Aşağıdaki ilk kaynak ölçümleri kapanış düzeltmesinden öncedir.

* race ilk koşusunda 320 ms’de üçüncü girişten hemen sonra eski stop gerçekleşti. Hedef iptalinden sonraki son pozisyon kontrolüne süre yetmeyince SESSION_REVIEW_REQUIRED, HALT ve COMMITTED kaldı. Son düzeltmeden sonra race2 iki 320 ms ve bir düşük gecikmeli koşuda aynı girişi veya iptali tekrarlamadan eski oturumu kapattı. cursor özellikle diğer oturumu önce izlettirdi. 36,51 sn’de CLEANUP_REQUIRED ve COMMITTED doğrulandı. Sonraki turda eski rezerv çözüldü, kalan iki pozisyon korumalıydı. forced son okumada doğrudan süre aşımı üretti. det kayıp iptal yanıtında duruşun, geç pozisyon çelişkisinde rezervin korunduğunu gösterdi.

* release/single-gradual-757ca8e, f2ffa5c üzerine agentrader, tests ve frontend ikili Git farkı SHA-256 `c1b7095d1e9120c7051f52782e5ce91e54bbd6f60e5aa26d05802b3cac4d6233`. Yalıtılmış Ubuntu 24.04, geçici SQLite ve sentetik broker. Kayıtlar `../R/emir-engelleri-20261213/r21-*.log`. Demo ve bağımsız kabul açık.
* before ve ablate 320 ms tabanda eski süre hesabıyla 5,44 sn onay bütçesi ve sıfır gönderim gösterdi. ab sabit 8 sn ile üçüncü emri açtı ancak 360 ve 400 ms’de üç oturumun izlenmesini tamamlayamadı. measured değişken pencereyle, group ortak ayar okumasıyla 360 ms’de aynı eksik izlemeyi gösterdi. batch emir ayrıntılarını grupladıktan sonra 320 ve 360 ms’de üç oturum da yönetildi. İlk full koşusunda yalnız ilk satırı ayarlayan veya tek sembol parametresi bekleyen iki sentetik izole teminat örneği kaldı. Örnekler satırları sembole göre işliyor.
* finaltiming pozisyon ve gerçekleşme okumalarına 30 ms ekledi, diğer GET sürelerinden 15 ms çıkardı. 320 / 360 ms tabanda onaydan giriş POST isteğine 12,42 / 13,93 sn, stopa 17,63 / 19,78 sn, hedefe 19,84 / 22,27 sn geçti. 450 ms’de 7,43 sn bütçe tükendi. NOT_SENT, sıfır emir ve boş hedef doğrulamasından sonra iki eski oturum kaldı. 12 sn işçinin tek izleme penceresi, onaydan sonuca kadar geçen toplam süreyi sınırlamıyor.
* wall 360 ms ve gerçek birer saniyelik beklemelerle yeni oturumdan sonraki iki tam turda üç MANAGING kaydetti. İlk koruma turunda eski oturumların ikisi ertelendi. Birinde iki başarılı rapor arasında 34,75 sn geçti. Öteki zaman deneylerinde boş bekleme çağrıları kaydedildi ve atlandı. mixed bekleyen LIMIT ve GRID ile 3 sn sınırını korudu. finallate geç stop değişimi, yabancı gerçekleşme, yanlış kaldıraç ve yabancı açık emirde yeni yazım yapılmadığını doğruladı.

## 13 Aralık 2026 · 20. tur

* Son kaynakta 2.717 Python testi (bir bağımlılık uyarısı), 607 arayüz testi ve 5 seçili tarayıcı deneyi geçti. Gecikme deneylerinde beklenen süre aşımının doğrulanması işlem açma başarısı sayılmadı.

* release/single-gradual-757ca8e, f2ffa5c üzerine agentrader, tests ve frontend ikili Git farkı SHA-256 `87ad67f130718f1e32d836e8a446099b768a4c061a662411db293bb277cd10e9`. Ağdan yalıtılmış Ubuntu 24.04, geçici SQLite ve sentetik broker. Kayıtlar `../R/emir-engelleri-20261213/twenty-*.log`. Bağımsız kabul ve Demo açık.
* step1 üçüncü giriş öncesi 8,47 sn, step2 6,68 sn bekledi ve ikisinde de süre doldu. step2 ayrıca henüz izlenmemiş yeni oturumun sağlık kaydını beklerken hata verdi. step2 ve sonraki deneylerde işçinin her aşamasında yeni adaptör kullanıldı. Önizlemeden sonra GET ve en çok 8 sn kalan bağlantıda POST gecikmesi uygulandı. İşçi uyku çağrıları kaydedildi, gerçek bekleme yapılmadı. Süreler onaydan gönderim isteğine kadardır.
* finalthird üç pozisyona izin verilen deneyde 300 ms gecikmede kuyruk 6,10 sn, giriş 11,58 sn, stop 16,74 sn, hedef 18,86 sn. İzleme ve hazırlık toplamı 40 yerine 38 GET. Sonraki turda üç MANAGING. 450 ms’de READ_BUDGET_EXPIRED ile sıfır yazım. jitter pozisyon ve gerçekleşme okumalarına 30 ms ekledi, diğer GET sürelerinden 15 ms çıkardı. 300 ms tabanda ilk POST 11,65 sn, 320 ms tabanda NOT_SENT ve iki eski oturum kaldı.
* finalsecond ikinci giriş 150 / 300 / 360 / 450 ms gecikmede sırasıyla 3,28 / 6,42 / 7,67 / 9,57 sn. 600 ms’de NOT_SENT. finalmatrix 14 senaryo geçti. İlk matrix bozuk listeyi engelledi ama neden geneldi. Son koşuda ORDER_COUNT_UNVERIFIED, yeni veya daralan kotada SYMBOL_ORDER_LIMIT, eski fiyatta SNAPSHOT_STALE ve sıfır yazım doğrulandı.
* late doğrudan istisna beklerken CRITICAL_UNPROTECTED döndü. late2 kalıcı durumu doğruladı. Geç stop değişimi, yabancı gerçekleşme, değişen eş kaldıracı ve yabancı açık emirde iki rezerv korundu ve yazım olmadı. clock eski saat, saat sıçraması ve başarısız yenileme sonrası yeniden ölçümü sınadı.

## 13 Aralık 2026 · 19. tur

* Son kaynakta final 2.716 Python testi (bir bağımlılık uyarısı), finalui 607 arayüz ve 5 seçili tarayıcı deneyi, finalmatrix 10 işlem senaryosu geçti.

* admission tekrarında 150 ms’de işçiden kalan 7,15 sn kullanıma açıldı ve sonraki turda üç oturum da MANAGING oldu. 300 ms’de kalan 2,35 sn, asgari bütçe 3 sn, sonuç READ_BUDGET_EXPIRED. 450 ms’de MONITOR_BUDGET_DEFERRED. Zamanı ölçerken ilk kısa GET yerine işçi kararındaki bütçe esas alındı. Sürekli işçi deneyleri uyku çağrısını kaydeder ve beklemeden devam eder.

* release/single-gradual-757ca8e, f2ffa5c üzerine agentrader, tests ve frontend ikili Git farkı SHA-256 `99977740473daa63da36e5b6be2f2247f0ffe4ffd2416db84a2ac51c8738ac69`. Yalıtılmış Ubuntu 24.04, geçici SQLite ve sentetik broker. Kayıtlar `../R/emir-engelleri-20261213/nineteen-*.log`. Demo ve bağımsız kabul açık.
* finaldelay sürekli işçide önizlemeden sonra GET ve kalan bütçesi en çok 8 sn olan gönderim bağlantısına gecikme ekledi. 150, 300, 360 ve 450 ms için ikinci giriş POST zamanı 3,97 / 7,88 / 9,44 / 11,78 sn. 450 ms’de stop 18,55 ve hedef 21,71 sn. İlk oturumun sırası korundu. Önceki loaded ve fair koşularında ilk POST 11,99 sn. 600 ms’de NOT_SENT ve sıfır yazım. Bunlar ekran ve gerçekleşme sürelerini ölçmüyor.
* matrix ve trace son kontrolde eksik veya değişen stop ayrıntısının yeni girişi OPENING ve RESERVED bıraktığını gösterdi. matrix2 ve receipt aynı deneyde SESSION_PROTECTION_UNVERIFIED ve NOT_SENT döndürdü. Yalnız koruması doğrulanamayan eski oturum kaldı. Boş hesapta MARKET ve bekleyen LIMIT, açık veya kısmi LIMIT yanında yeni giriş, üç sembol, yetersiz teminat ve kayıp yanıt da sınandı. Kayıp yanıtta ilk makbuz UNKNOWN kaldı, izleme tek giriş ve iki korumayı buldu.
* third ilk koşusunda 150 / 300 / 450 ms üçüncü girişlerin üçü de başarısız. ab geçici kopyada 150 ms’yi ayırdı. third2 iki korumalı SINGLE yanında 150 ms’de 4,86 sn kuyruk ve 3,81 sn onayla üç PROTECTED oturum gösterdi. 300 ms’de 9,66 sn kuyruk sonrası okuma süresi doldu. 450 ms’de izleme tamamlanmadı. İki başarısız girişte sıfır yazım doğrulandı, işlem açma kabulü açık. mixed hazır iki SINGLE için 8 sn, bekleyen LIMIT veya GRID içeren çift için 3 sn ölçtü. Üçüncü sembol için yalnız deneyde pozisyon sınırı üçe, toplam nominal sınır 300’e ayarlandı.

## 13 Aralık 2026 · 18. tur

* release/single-gradual-757ca8e, f2ffa5c üzerine agentrader, tests ve frontend ikili Git farkı SHA-256 `d0376b142a35c398676cafc695942fb56832f2f3279f7055e8e3ace425973ae6`. Ağdan yalıtılmış Ubuntu 24.04, geçici SQLite, sentetik broker. Python 2715 geçti (1 uyarı), arayüz 607, seçili tarayıcı 5 geçti. Kayıtlar `../R/emir-engelleri-20261213/eighteen-*.log`.
* İlk sayaç yanlış fonksiyonu izledi. tls-before ve after koşularında 12 × 4 okuma için ek TLS bağlamı 48’den sıfıra, ağ hariç grup ortancası 57,22’den 4,67 ms’ye indi. İlk HTTPS deneyi genel hatadan sertifika nedenini çıkaramadı. tls-check2 el sıkışmasında güvensiz sertifika ve ad uyuşmazlığı için dörder ret, geçerli ad için dört başarı ölçtü.
* pending kısmi dolumda sıfır yazım beklediği için kaldı. trace ve verified ikinci okumada ters yön görünce NEW için yazım olmadığını, kısmi dolumda yeniden okuyup yalnız aynı girişin kalanını iptal ettiğini ve iki rezervi koruduğunu doğruladı.
* loaded sürekli işçi deneyinde 300 ve 360 ms gecikmede girişten stop isteğine 5,13 ve 6,16 sn, hedefe 7,25 ve 8,69 sn geçti. peer tekrarında 360 ms’de eski oturum MANAGING ve iki oturum PROTECTED. 450 ms’de kuyruk 4,53 sn, iş 7,48 sn, REQUEST_BUDGET_PRE_DISPATCH ile sıfır yazım. Bağımsız kabul ve Demo açık.

## 13 Aralık 2026 · 17. tur

release/single-gradual-757ca8e f2ffa5c ve yerel değişiklikler. HEAD’e göre agentrader, tests ve frontend ikili farkı SHA-256 f0d9881de20e5f45508999c990bcb277fd67bfe6073a4a031b4ea623c9525f07. Ana klonda .tmp/R/emir-engelleri-20261213/seventeen-*.log.

* before ve priority koşularında ağsız Ubuntu 24.04 ve geçici SQLite kullanıldı. İlk sembol korumalıyken ikinci sembolde MARKET onayından itibaren sentetik GET işlemlerine 300 ms gecikme verildi. POST öncesi bağlantı gecikmesi sekiz saniye veya altında kalan istek bütçesinde uygulandı. Giriş POST ile stop POST arası 10,42 sn iken 5,56 sn oldu. Hedef ilk turda gönderildi. Bu süreler borsa gerçekleşme veya ekran süreleri değildir.
* cycle sürekli işçi deneyinde 300 ve 360 ms gecikmede girişten stopa 5,54 ve 6,61 sn, hedefe 7,73 ve 9,21 sn ölçüldü. Her iki durumda üç yazım ve iki PROTECTED oturum gözlendi. timed koşusunda başka testlerle birlikte 360 ms senaryosu gönderim öncesi süreye takıldı. 450 ms koşusunda yazım olmadı. continuous deneyi ilk uykuda rezervin çözülmesini beklediği için başarısızdı. cycle sıfır beklemeden sonra izlemeyi sürdürdü ve hedefteki boşluk doğrulandığında yalnız ilk oturum kaldı.
* İlk multi testi doğrudan açılışın web işçisi gibi korumayı erteleyeceğini varsaydı. İki sembol testi gerçek izleme sırasını sınayacak şekilde düzeltildi. multi2 44 test geçti. mutation2 koşusunda öncelik kaldırılınca sıra kontrolü bozuldu. Odaklı koşu 302, arayüz 607 ve Chrome 5 geçti. Güncel VPS aktivasyonu, Demo gerçekleşmesi, bağımsız kabul ve 674-delivery açık.

* full koşusunda 2715 Python testi geçti. Sonrasında yalnız çoklu oturum testi değişti ve dosyanın tamamı multi2 ile doğrulandı. fair deneyinde 300 ve 360 ms için ilk korumadan sonraki tur eski sembolle başladı, eski oturum MANAGING durumuna geldi ve ek emir gönderilmedi. Deneyin uyku kancası gerçek bekleme yapmadı.

## 13 Aralık 2026 · 16. tur

release/single-gradual-757ca8e f2ffa5c ve yerel değişiklikler. HEAD’e göre agentrader, tests ve frontend ikili farkı SHA-256 a301ebfb590299721041b15d7d9a073fe090e9008093841be89de928fcbc7059. Ana klonda .tmp/R/emir-engelleri-20261213/sixteen-*.log.

* Ağsız Ubuntu 24.04, geçici SQLite ve sentetik broker. Önceki geçici Python ortamı silindiği için ilk deneme başlamadı. Kilitli bağımlılıklar yerel paketlerden özetleri doğrulanarak yeniden kuruldu. Tek etkin SINGLE yanında ikinci sembol için gerçek işçi ile PREVIEW_PLAN ve CONFIRM çalıştırıldı. Süreler tekil deneylerdir.
* slow-before koşusunda onay okumalarına 360 ms gecikme eklendi. Son fiyat sorgusuna 150 ms kaldı ve iş SUCCEEDED iken mali sonuç NOT_SENT oldu. slow-after aynı bütçede 7,52 sn sürdü. clock deneyine saat ve yazım öncesi gecikme eklenince süre tekrar doldu. clock2 eş sembol ayarını hesap moduyla birlikte okuyunca 300 ms ve 360 ms senaryolarında 6,40 ve 7,64 sn içinde giriş gönderildi. 450 ms senaryosunda sıfır yazımla süre doldu.
* late koşusunda son fiyat, sembol kısıtlaması ve eş oturum modu hatalarında sıfır yazıma rağmen hesap durdu. peer koşusunda bunlara kaldıraç, emir sayısı ve süre reddi eklendi. Altı ret doğru NOT_SENT nedeni verdi. Hedef boşken yeni onayla bir giriş ve iki koruma oluştu. İlk makbuz değişmedi. uncertain deneyinde yanıt kaybında tek giriş ve COMMITTED, hedefte yabancı emir varsa sıfır giriş ve RESERVED görüldü. İki belirsiz durumda da durdurma korundu.
* end-to-end koşusunda önizleme sonrası izleme okumaları da geciktirildi. 360 ms ile izleme sonrası kalan 7,31 sn yetmedi, giriş gönderilmedi. 300 ms ile ilk turda iki koruma bekleyen deney başarısız oldu. turns koşusunda ilk turda giriş ve stop, sonraki turda kâr hedefi ve iki PROTECTED oturum görüldü. Bu ölçümler VPS veya Binance gerçekleşme kanıtı değildir.

* sequence tekrarında yazım sayacı da ilerletildi. İlk turda tek giriş ve stop, ikincide tek hedef ve iki PROTECTED oturum doğrulandı. Son kaynakta complete 2715 Python testi geçti. ui2 607 arayüz ve 5 Chrome geçti. ui2 son eş ayarı gruplamasından önce çalıştı. Bağımsız kabul, güncel Demo gerçekleşmesi ve 674-delivery açık.

## 13 Aralık 2026 · 15. tur

release/single-gradual-757ca8e f2ffa5c ve yerel değişiklikler. HEAD’e göre agentrader, tests ve frontend ikili farkı SHA-256 60f398fc784118503e37b5e42d4259fc81d4d81e0f25166d4ccd585d5896e46a. Ana klonda .tmp/R/emir-engelleri-20261213/fifteen-*.log.

* VPS aafa52f üzerinde 18,66 sn bekleyen analizden önce bir önizleme çalıştı. İlk 7,88 sn, önizleme için 3,35 sn ve sonraki 7,42 sn ayrı ölçüldü. Yuvarlanmış aralıklar toplamdan farklı olabilir. Eski CLI işçinin ürettiği izleme süresini atıyordu. Yeni CLI iş kaydına yalnız monitor_before_seconds ekliyor. Bu süre son izleme turuna aittir, kuyruğun tamamını açıklamaz.
* Ağsız Ubuntu 24.04, geçici SQLite ve GET başına 80 ms sentetik gecikme ile üçer koşunun ortancası alındı. before ve after deneylerinde tek oturum 750→667 ms, iki oturumdan birini izleme 1587→1497 ms ve 20→19 GET. delay-original ve delay deneylerinde analiz önce kuyruğa alınsa da önizleme önce çalıştı. Önizleme beklemesi 846→748 ms, analiz beklemesi 3490→3319 ms. Saat eşitlemesi benzetildi. VPS için hız vaadi yok.
* İlk queue ve inbox denemeleri yalıtılmış yetki kaydı olmadan çalışmadı. Projenin pytest ortamı kullanıldı. timing deneyinde boş süreyi yuvarlayan ölçüm kodu düzeltildi. late deneyinde kendi veya eş sembolde eksik, çift ve değişmiş ayarların altısı da yazımı durdurdu ve iki rezerv korundu. retry deneyinde eksik hesap modu iki noktada da sıfır yazımla sonuçlandı. Yeni onayda bir giriş ve iki koruma oluştu.

* focus 354, full 2715 Python testi, ui 607 arayüz testi ve 5 Chrome geçti. Tam koşu izleme değişikliğini içerir. Sonradan düzenlenen CLI için cli koşusunda 20 kontrol geçti. VPS etkinleştirmesi, güncel Demo gerçekleşmesi, bağımsız kabul ve 674-delivery açık.

## 13 Aralık 2026 · 14. tur

release/single-gradual-757ca8e f2ffa5c ve yerel değişiklikler. HEAD’e göre agentrader, tests ve frontend ikili farkı SHA-256 d7b4349bfea6422afc5ff586de112757fee057212e6c3f2b59af97b659349c49. Ana klonda .tmp/R/emir-engelleri-20261213/fourteen-*.log.

* VPS aafa52f, tek etkin oturum ve EXECUTE_DEMO işçisi salt okunur incelendi. Son 24 saatte ortalama kuyruk ve işçi süreleri dokuz başarılı analizde 4,18 ve 2,69 sn, 65 başarılı hesap okumasında 2,54 ve 3,42 sn, iki başarılı önizlemede 1,83 ve 5,53 sn. Borsa erişim hatası alan iki önizlemede 1,22 ve 3,41 sn. İşçi süresi tüm işi içerir. Üç yerel kota reddi, iki önizleme hatasının da kota kaynaklı olduğunu göstermez.
* [Binance hesap API’si](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/account) ve iki salt okunur Demo yanıtında dualSidePosition doğrulandı. before ve after aynı sentetik girdilerle yerel GET ağırlığını ölçtü. Analiz 48→18, eşsiz ve tek eşli önizleme 133→103 ve 146→116, bir ve iki oturumda SINGLE izleme 129→104 ve 185→130. Saat eşitlemesi ölçüm dışında. VPS hızlanması ölçülmedi.
* typed deneyinde ayrı mod sorgusu engelliyken normal giriş ve iki koruma oluştu. Son okumada değişen, eksik ve sayısal modda sıfır yazım. İlk worker deneyinde hazırlık okumasına hata enjekte edildi ve olmayan sütun sorgulandı. Düzeltilen worker-checked iki ayrı denetimde eksik mod ile sıfır yazımı, ilk rezervin korunmasını, hedefin serbest kalmasını ve yeni onayda tek giriş ile iki korumayı doğruladı. Erken ret NEEDS_REVIEW, son denetim NOT_SENT döndürdü.
* İlk focus koşusunda sekiz eksik hesap yanıtı ve bir test verisi sızıntısı vardı. recheck 453 geçti. full, final ve verified koşuları koruma testinin eksik hesap yanıtı nedeniyle son grupta döngüye girince durduruldu. Testte araya giren yanıt kaldırıldı. complete 2715 Python testi, screen 607 arayüz ve 5 Chrome geçti. Tam koşu başladıktan sonra yalnız test döngüsüne süre sınırı getirildi. bounded ile bu dosyadaki 18 test yeniden geçti. mutation eski eksik yanıtı geri yükleyince beklenen hata 0,82 sn içinde yakalandı. Gerçek ağda güncel sürümle emir, bağımsız kabul ve 674-delivery açık.

## 13 Aralık 2026 · 13. tur

release/single-gradual-757ca8e f2ffa5c ve yerel değişiklikler. HEAD’e göre agentrader, tests ve frontend ikili farkı SHA-256 b287a3e41ab385e866d963d3cd7802a0201bdc31e963c01d9aa36060796a94e2. Ana klonda .tmp/R/emir-engelleri-20261213/thirteen-*.log.

* VPS aafa52f salt okunur incelendi. API, işçi ve guardian etkin, işçi EXECUTE_DEMO. Aktif SINGLE ve COMMITTED rezerv var. Son iki farklı sembol önizlemesinin ikisi de sahiplik okunurken READ_FAILED verdi. Biri RequestBudgetExpired, diğeri ExchangeError. Yakındaki analiz ve hesap işlerinde LOCAL_RATE_LIMIT görüldü. İkinci okuma hatasının nedeni kesinleşmedi. Boş yerel depodaki sahiplik reddi VPS sonucu sayılamaz.
* before koşusunda izole cüzdan tarihsel giriş teminatı eşiğinde durdu. journey koşusunda önceden onaylı plan genel hata verdi. journey-final aynı çakışmada SYMBOL_PLAN_ACTIVE, geçerli onayda tek giriş ve iki koruma gösterdi. outcome deneyi önceki 3 saniyelik bütçede iki gecikmeyle REQUEST_BUDGET_PRE_DISPATCH verdi. Kuyrukta SUCCEEDED teslim kanıtı sayılmadı.
* release-verified ve recovery koşularında NOT_SENT rezervi kilitlendi. retry-checked deneyinde son okumada çelişkiyle sıfır yazım, ilk rezerv COMMITTED, hedef rezerv RELEASED ve yeni onayla bir giriş ve iki koruma doğrulandı. target-conflict koşusunda hedefte normal veya koşullu emir varsa iki rezerv de korundu. Deneyler geçici SQLite ve sentetik broker üzerinde gerçek işçiyle yapıldı.
* İlk arayüz koşusunda eski koşulsuz yasak beklentisi düzeltildi. final-ui 607 arayüz testi ve 5 Chrome geçti. verified ara çözümde dört çağrı uyumsuzluğu, fast üç eksik hesap yanıtı, all koşusunda eksik sentetik bakiye nedeniyle bir süreç zaman aşımı görüldü. Ortak test hesabıyla restart 200 geçti. Bağımsız kabul, gerçek ağda güncel sürümle Demo gerçekleşmesi ve 674-delivery açık.

Son complete koşusunda 2.714 Python testi 234 saniyede geçti. Starlette eskime uyarısı sürüyor. VPS sürümü değişmedi.

## 13 Aralık 2026 · 12. tur

release/single-gradual-757ca8e f2ffa5c ve yerel değişiklikler. HEAD’e göre agentrader, tests ve frontend ikili farkı SHA-256 e7b98395e8372f7f312c9bc0dea134e5a2820ea73874642df95a274c452fe0f2. Ana klonda .tmp/R/emir-engelleri-20261213/twelve-*.log.

* before koşusunda sentetik 5,8677528 USDT gereksinimi, 3,0677528 serbest ve 2,8 bağlı emir teminatıyla COLLATERAL_INSUFFICIENT verdi. Düzeltme sonrası ilk LIMIT sıfır dolumla NEW ve rezerv COMMITTED kaldı. İkinci MARKET korumalı açıldı. Birim altındaki bakiye ve nominal limit aşımı reddedildi. checked 65, full 2.714 Python ve browser 4 Chrome geçti. Starlette eskime uyarısı sürüyor.
* Geçici web ve edge koşularında BotEngine önizlemesi tutarlı veride READY verdi. Eksik hesap veya risk satırı, cüzdan farkı, başka teminat varlığı, sıfır miktarda pozisyon teminatı veya açık zarar mahsup sağlamadı. Son doğrulama kanıtı kaybedilince ikinci emir çıkmadı. Chrome senaryoları bu hesabın bağımsız kanıtı değildir.
* Salt okunur Demo gözleminde mevcut pozisyon izole teminatlıydı. Çapraz senaryo yalnız ağsız sentetik ortamda doğrulandı. Etkin yazıcıdaki sahiplik, Demo eşleşmesi, bağımsız kabul ve 674-delivery açık.

## 13 Aralık 2026 · 11. tur

release/single-gradual-757ca8e f2ffa5c ve yerel değişiklikler. HEAD’e göre agentrader, tests ve frontend ikili farkı SHA-256 885b3e89aa716e3d580c0b06c4498ec33fe97331f97c0e1c06131317acc19a0f. Ana klonda .tmp/R/emir-engelleri-20261213/eleven-*.log.

* before koşusunda iki ACCOUNT_NOT_FLAT ve bir genel ValueError beklentiyi bozdu. after 64, python 2.713 geçti. Starlette eskime uyarısı sürüyor. İlk derlemede eksik virgül düzeltildi. ui-fixed 607 arayüz ve 5 Chrome geçti.
* ticket ve ticket-fixed deneylerinde hazır hesap görünümü gerçek ön kontrolü atladı. ticket-collector geçici kopyada ret anında gerçek collect_flat_snapshot fonksiyonuna sentetik borsa verisi verdi. Chrome önizlemede eşleştirilemeyen pozisyon, normal ve koşullu emri ayırdı. Yalnız onay sırasında beliren pozisyon da doğru gösterildi. Dört senaryoda sıfır emir. Bu ek deneyler kalıcı tarayıcı paketine dahil değil.
* Ayrı Demo okumasında boş geçici depoyla V2Runner aynı sembolde TARGET_SYMBOL_OCCUPIED, farklı sembolde POSITION_OWNERSHIP_UNVERIFIED verdi. Yazım ve yeni oturum yok. Etkin yazıcıdaki sahiplik, eşleşme, bağımsız kabul ve 674-delivery açık.

## 13 Aralık 2026 · Onuncu tur

release/single-gradual-757ca8e f2ffa5c ve yerel değişiklikler. HEAD’e göre agentrader, tests ve frontend ikili farkı SHA-256 1d7fe1402e9fb52adb7f780f8ceed76e141f92868bdb8d0b35bb8c1d4ce63234. Ana klonda .tmp/R/emir-engelleri-20261213/ten-*.log.

* Ağsız Ubuntu 24.04 üzerinde 243 hedefli test, tam pakette 2.713 Python testi ve 6 Chrome senaryosu geçti. Starlette eskime uyarısı sürüyor.
* Geçici kopyada sentetik doğrulanmış stop reddi kullanıldı. İlk late deneyi satır sonu yüzünden geçersizdi. late-pair koşusunda normal yolda bir onarım, eski stop son anda listelenince sıfır ek yazım, UNKNOWN ve COMMITTED görüldü. Son kontrol çıkarılınca iki beklenti de bozuldu. Normal onarım çıkmadı ve çelişki REJECTED kaldı.
* Ayrı ağ deneyinde imzalı Binance Demo POST /fapi/v1/order/test LIMIT ve MARKET için HTTP 200 verdi. İstekler bağımsız istemciden yapıldı. Boş geçici SQLite ile V2Runner ön kontrolü mevcut pozisyon nedeniyle ACCOUNT_NOT_FLAT verdi. Sıfır yazım ve sıfır oturum. Demo eşleşmesi, çalışan sistemde sahiplik, bağımsız kabul ve 674-delivery açık.

## 13 Aralık 2026 · Dokuzuncu tur

release/single-gradual-757ca8e f2ffa5c ve yerel değişiklikler. HEAD’e göre agentrader, tests ve frontend ikili farkı SHA-256 666d2dae15cef1ef6d442ab043378020d0bc0ec85741d3f4fe441ae7f30d64f8. Kanıtlar ana klonda .tmp/R/emir-engelleri-20261213/nine-*.log altında.

* before ve before-storage koşularında kısmi girişin miktarı ilk onay kaydında görünmedi. Yeni web SINGLE girişlerinde kesinti, sonuç kaybı ve sıfır dolumlu iptal sınandı. Tek giriş, tam dolumda COMMITTED ve dolmadan iptalde RELEASED doğrulandı. Kimliği bulunmayan eski kayıtlar tahminle eşleştirilmedi.
* browser-2 koşusunda kapanış ekranı eski kaldı. stale-before otomatik yenileme eksiğini ayrı gösterdi. ui-final mesaj beklentisi düzeltildi. ui-verified 607 arayüz testi ve 5 Chrome, verified-0/1/2 toplam 24 Chrome geçti. repeat-0/1 aynı dört kritik senaryoyu yeniden doğruladı.
* verified koşusunda iki oturumlu teminat testi SNAPSHOT_STALE verdi. clock-before ile 250 ms farkta aynı ret üretildi. Varsayılan saat çağrı anında alındı. Tazelik sınırı korunarak clock-after 181, checked-browser 4 ve checked 2.713 Python testi geçti. Bir Starlette eskime uyarısı var. Süreç devri aynı uygulamada işçi yeniden başlatılarak sınandı. Bağımsız kabul, gerçek VPS kesintisi ve 674-delivery açık.

## 13 Aralık 2026 · Sekizinci tur

release/single-gradual-757ca8e f2ffa5c ve yerel değişiklikler. HEAD’e göre agentrader, tests ve frontend ikili Git farkının SHA-256 özeti 67ad01d530104ece3aa4c0476f89f50ae899e89a838644584b206eef25160e7a. Kanıtlar ana klonda .tmp/R/emir-engelleri-20261213/eight-*.log altında.

* İlk hatalar before, profit-before, peer-before. 0,0003 BTC dolu, 0,0004 BTC açıkken 1,2 pozisyon ve 1,6 emir teminatı doğrulandı. 0,0007 ETH için birleşik nominal 112,8414 ve masraf dahil ihtiyaç 5,8677528 USDT. 0,01 açık kârda kullanılabilir tutar 3,0777528 iken tek giriş ve iki koruma, 0,00000001 aşağıda sıfır gönderim. 100 nominal sınırı korunuyor. Eski açık emir ret beklentisi old koşusunda saklandı. Çelişkili giriş, sağlıklı eşin yönetimini durdurmuyor.
* Son kaynakta verified 2.713 Python testi ve bir Starlette uyarısı, ui-verified 607 arayüz testi ve 5 Chrome, browser-0/1/2 toplam 21 Chrome geçti. İlk ui betiği çalışma sırasında değiştiği için kapanışta hata verdi. Sabit betikle tekrarlandı. final-* 70 hedefli deney, web-final 8 işçi senaryosu geçti. Yeni kısmi emir akışı sentetik işçide sınandı. Bağımsız kabul ve 674-delivery değişmedi.

## 13 Aralık 2026 · Yedinci tur

release/single-gradual-757ca8e f2ffa5c ve yerel değişiklikler. Ana klonda .tmp/R/emir-engelleri-20261213/YEDINCI_TUR.md. Kısmi LIMIT, geç dolum ve iki çapraz eş için 70 hedefli senaryo geçti. Aynı 39 testin ikinci kez toplanması giderildi. Son koşuda 2.709 Python testi ve üç grupta toplam 26 Chrome senaryosu geçti. Bağımsız kabul ve 674-delivery değişmedi.

## 13 Aralık 2026 · Altıncı tur

release/single-gradual-757ca8e f2ffa5c ve yerel değişiklikler. Ana klonda .tmp/R/emir-engelleri-20261213/ALTINCI_TUR.md. Önceki yamada 17 test hazırlığı hatası ve bir gereksiz özet okuması yeniden üretildi. Son kaynakta six-verified 2.746, six-browser-0/1/2 toplam 26 başarılı. İptal edilen kısmi varsayılan GTC emrinde gereksiz teminat reddi eski kaynakta görüldü. Dört yeniden açma ve dört rezerv karşı örneği geçti. Bağımsız kabul ve 674-delivery değişmedi.

## 13 Aralık 2026 · Onay nedenleri

release/single-gradual-757ca8e f2ffa5c ve yerel değişiklikler. Ana klonda .tmp/R/emir-engelleri-20261213 altında fifth-back-final 324, fifth-web 4, fifth-ui 607 arayüz ve 5 Chrome, fifth-chrome-final 3 Chrome geçti. İlk fifth-chrome koşusu kayıp yanıtta ham durum metni bekledi. Yeni denetim Türkçe uyarıyı ve işçi durumunu ayrı doğruladı. İki teminat reddinde yenileme sonrası aynı neden bulundu. Ön kontrol nedeni teslimat kanıtı sayılmadı. Tam Python grubu ve bağımsız kabul tekrarlanmadı.

## 13 Aralık 2026 · Dördüncü yerel sadeleştirme turu

release/single-gradual-757ca8e f2ffa5c ve yerel değişiklikler. Ana klonda .tmp/R/emir-engelleri-20261213/DORDUNCU_TUR.md. Ubuntu 24.04 ağ izolasyonunda fourth-final 2746 başarılı ve bir Starlette uyarısı. fourth-chrome 4, fourth-events-final 8, fourth-isolated-final 12 ve fourth-after-detail 4 başarılı. Beş kasıtlı bozulma yakalandı. Önceki yama aynı web deneyinde ikinci önizlemeyi reddetti. Yeni kaynakta tek çapraz eşle giriş ve üç ret sonrasında yeni onayla tekrar giriş doğrulandı. İlk oturum kurulamazsa onayın geri alındığı sınandı. Bağımsız kabul, 674-delivery ve yayın kararı değişmedi.

## 13 Aralık 2026 · Üçüncü yerel sadeleştirme turu

release/single-gradual-757ca8e f2ffa5c ve yerel değişiklikler. Ana klonda .tmp/R/emir-engelleri-20261213/UCUNCU_TUR.md. Ubuntu 24.04 ağ izolasyonunda third-focused 240, third-final 12 ve third-browser-final 4 başarılı. Ön kontrolle örtüşen 28 plan ve ön kontrol testi geçti. Geçici kopyalarda yanlış SHORT fiyatı ve eksik portföy tavanı yeni testi ayrı ayrı kırdı. Tam regresyon tekrarlanmadı. Bağımsız kabul ve yayın durumu değişmedi.

## 13 Aralık 2026 · İkinci yerel sadeleştirme turu

release/single-gradual-757ca8e f2ffa5c ve yerel değişiklikler. [Plan ve kapsam](EMIR_SADELESTIRME.md). Ana klonda .tmp/R/emir-engelleri-20261213/IKINCI_TUR.md ve günlükler. Ubuntu 24.04 ağ izolasyonu, sentetik broker ve geçici SQLite. İlk statik tarama çalışma ağacındaki önceki Python değişikliklerini ezdi. Önceki yamalardan geri kuruldu. Dosya bazında fark sayıları eşleşti ve restored428 koşusu geçti. Olay öncesi bayt eşitliği doğrulanamadı.

İlk tam koşuda 129 başarısızlık ve 36 hata. Temiz f2ffa5c üzerinde aynı 165 kimlikte tekrarlandı. Sekiz kaynak özeti, 36 grafik senaryosu ve temiz dizin düzeltmesi sonrası 190 grafik testi geçti. İlk Chrome grubunda 18 geçti, 7 başarısız oldu. İki beklemede aynı komutun yerel sonucu ekrandan daha ilerideydi. Durum değişiminin hesap okumasına bağlanması ve tetiklenme açıklamasının korunması sonrası üç ayrık grupta 9 + 7 + 9 Chrome senaryosu geçti. İki ek kayıp yanıt deneyi de geçti. İlk arayüz denemesinde sıfır zamanlı görüntü reddedildi. Test saati ve görüntü doğrulaması düzeltildi.

Nihai receipt-full.log 2740 başarılı ve bir Starlette uyarısı. settled-ui.log derleme ve 606 arayüz testi başarılı. receipt-browser0/1/2 ve settled-ack tarayıcı kanıtlarıdır. Ek 10 teminat sırası ve beş ret testi için dört kasıtlı hata kodu deneyi beklenen sonuçları verdi. Bağımsız kabul, 674-delivery, kaynak sabitlemesi ve dış yayın kararları değişmedi.

## 13 Aralık 2026 · Yerel SINGLE sadeleştirme adayı

release/single-gradual-757ca8e üzerinde f2ffa5c tabanı ve yerel değişiklikler. [Kabul matrisi ve açık işler](EMIR_SADELESTIRME.md). Ana klonda .tmp/R/emir-engelleri-20261213/ altında final.sh ve final-py, final-ui, final-ack günlükleri. Ubuntu 24.04 ağ ad alanında yalnız loopback, geçici dosyalar, sentetik broker. Son kaynakta 428 seçili Python testi (bir Starlette uyarısı), frontend derlemesi, 605 arayüz testi ve 5 + 2 Chrome deneyi geçti. GRID, NEUTRAL, çoklu oturum ve teslim grupları seçili koşuya dahil.

İlk iki ön kontrol hatası before2.log içinde. İlki henüz olmayan karar parametresini, ikincisi GTX fiyat reddini gösterdi. recovery-before.log içinde onaylı girişin ardından kayıp yenileme yanıtı çözülmedi. ui.log içinde çevrimdışı dolum sonrası eski hesap görünümü kaldı. Açık hesap yenilemesiyle aynı mali beklentiler geçti. İlk WSL çalışma ağacı yolu, eski deneyin kod yerleştirme noktası ve çalışırken değişen kabuk betiği hataları saklandı. Nihai üç koşu sabit final.sh ile sıfır çıkış verdi.

Önceki bağımsız d9a769e deneyinin ack, retry ve twice araçları güncel tarayıcı senaryosuna uyarlandı. İlk tekrarın kapanış ekranı yalnız dolmayan çocuğu gösterdi. Son tekrarda broker yenilemeyi kabul ettikten sonra yanıt kaybedildi. Bir sırada tek yeni stop etkin ve rezerv COMMITTED kaldı. Diğerinde yeni stopun alt satışı pozisyonu kapattı, açık hedef iptal edildi, rezerv RELEASED ve bilette iki ayrı stop sonucu görüldü. Bu uygulayıcı tekrarı önceki bağımsız FAIL kararını kapatmaz.

Tarayıcı deneylerinde hesap ön kontrolü sentetik görüntü kullanır. Canlı istek süresi, gerçek hesap profili ve tam depo doğrulanmadı. Bağımsız kabul, kaynak sabitleme, yayın ve VPS aktivasyonu yapılmadı. 674-delivery hükmü değişmedi.

## 13 Aralık 2026 · aafa52f Demo VPS’de etkin

[GitHub Actions](https://github.com/uzeyireshref/agentrader/actions/runs/49028523580) paketi doğrulayıp VPS’ye aktardı. Çalışan servislerin kilidi nedeniyle STAGED_NOT_ACTIVE sonrasında elle etkinleştirildi. İlk kontrolde EXECUTION_REVIEW_REQUIRED ve NOT_READY görüldü, kurucu API’yi durdurdu. API yeniden başlatıldı. İlk okumadaki LocalRateLimit sonrasında post ve finish geçti. Sürüm kaydı aafa52f, işçi READY, izleme FRESH, Guardian ARMED. Mevcut oturum ve pozisyon korundu. Sunucunun yerel WebSocket bağlantısında art arda iki güncel Mark iletisi doğrulandı. Dış tarayıcı bağlantısı sınanmadı.

Ağdan yalıtılmış Ubuntu 24.04 üzerinde 19 plan ve portföy testi geçti. Ek SINGLE nominal taslak denemesinde ilk örnekte para birimi eksikti. USDT ile Cross stoplu ve Isolated stopsuz taslak kabul edildi, Cross stopsuz taslak reddedildi. Bu kontrol yalnızca plan doğrulamasını kapsar.

## 13 Aralık 2026 · Hesap yenileme tercihi (yerel)

Otomatik yenileme varsayılanında eski ama doğrulanmış görünümle tekrar açılışın yeni bir istek üretmesini bekleyen eski test güncellendi. Elle yenileme testinde yeniden açma, sözleşme seçimi, sekme ve pozisyon değişiklikleri otomatik SNAPSHOT üretmedi. Kullanıcı düğmesi bir okuma üretti. Eksik miktar ve aynı miktarın farklı ondalık gösterimleri ek sorgu üretmedi. 604 arayüz testi, derleme ve üç izole Chromium senaryosu geçti. Gerçek sunucudaki geçmiş okumaların tetikleyicisi kayıtlardan belirlenemedi. Elle yenileme tercihi aafa52f ile VPS’de kullanılabilir.

## 13 Aralık 2026 · Mark saat farkı ve izleme uyarısı (yerel)

2e9c4cb üzerinde hesap görünümü eskidiğinde FRESH izlemeye uyarı veren ve 1,2 saniye gerideki istemcide Mark verisini reddeden iki durum önce başarısız oldu. Bağlantı başına sunucu başlangıç zamanı ve istemcinin isteği başlattığı an kullanılarak fiyat yaşı hesaplandı. 15 saniyelik sınır korunuyor. İzleme uyarısı duraklatma ve izleme sağlığını esas alıyor. İzole ortamda 602 arayüz ve seçili 470 Python testi geçti. Tarayıcının gerçek ağ koşullarındaki doğrulaması açık.

## 13 Aralık 2026 · Hibrit sürüm Demo VPS’de etkin

[GitHub Actions 49026484054](https://github.com/uzeyireshref/agentrader/actions/runs/49026484054) test ve aktarım adımlarını tamamladı. Bot ve Guardian çalışırken araç paketi otomatik doğrulayıp bekletti (`STAGED_NOT_ACTIVE`). SHA-256 eşleşti. Yedek ve manuel bakım sonrasında etkin sürüm 6a514b5'ten 8186c3a'ya geçti. Aynı oturum ve pozisyon miktarı korundu. Yeni emir gönderilmedi. Son kontrolde işçi READY, izleme FRESH, Guardian ARMED. VPS içinden uygulamanın kimlik doğrulamalı Mark kanalında zaman damgası ilerleyen iki güncel veri alındı. Kullanıcının tarayıcısından bağlantı, gerçek yükte ön kontrol gecikmesi ve maliyet değişimi ölçülmedi.

## 13 Aralık 2026 · Hibrit veri akışı (yerel)

[Uygulama planı ve kararlar](ARCHITECTURE_DECISIONS.md#hibrit-hesap-ve-fiyat-akışı--13-aralık-2026). 762a963 tabanında önceki periyodik analiz kaldırıldı. Ubuntu 24.04 ağ izolasyonunda seçili 470 Python testi, 602 arayüz testi, arayüz derlemesi ve üç Chromium senaryosu geçti (gradual_manual, gradual_no_stop, no_fill). Bir dakikalık sanal beklemede ek hesap okuması oluşmadı. Pozisyon miktarı değişikliği ve elle yenileme birer okuma üretti. Eski periyodik okuma beklentisi güncellendi. Onay süresi ve finansal gönderim kontrolleri korunuyor. Demo Mark kanalından doğrudan bir olay okundu. Uygulamanın yeni sürümü VPS üzerinde etkinleştirilmedi. Canlı maliyet ve gecikme ölçümü yapılmadı.

## 13 Aralık 2026 · Market referansı ve okuma süresi (yerel)

Demo işçi kaydında plan ön kontrolü eş oturumun ayarlarını okurken RequestBudgetExpired ile durdu. İki ayrı arka plan sorgusu yerel istek sınırına takıldı. Güncel Mark aynı sözleşmenin hesap ve analiz çıktılarından alınır. Sonuçların hesap yetkisi paylaşılmaz. Otomatik referans 15 saniyeyi aşarsa ön kontrol yeni fiyatı bekler. İzole ortamda seçili 450 Python ve 601 arayüz testi ile arayüz derlemesi geçti. VPS gecikmesi ve kota altında kesintisiz güncelleme doğrulanmadı.

## 13 Aralık 2026 · Stopsuz oturum açıklaması (yerel)

762a963 tabanlı ürün ağacında izole sentetik test, planında stop kapalı BTC pozisyonu varken ETH girişinin yanlış gerekçeyle reddedildiğini gösterdi. Yeni ret kodu `SESSION_STOP_DISABLED`. İptal edilmiş stop ve eski zaman damgalı kanıt ayrı sınandı. İkinci giriş engeli ve ilk oturumun rezervi korunuyor. Seçili 449 Python ve 600 arayüz testi ile arayüz derlemesi geçti. Bu düzeltme VPS'de sınanmadı.

## 13 Aralık 2026 · Demo VPS

GitHub Actions 49017464027 paketi kilit altında hazırladı. Kullanıcı onaylı manuel geçişle 757ca8e yerine 6a514b5 etkinleşti. İlk yerel HTTP denetimi INVALID_HOST döndürdü. Yapılandırılmış alan adıyla tekrarlandı. Geçiş sonrası aynı aktif oturum, rezerv ve Demo pozisyonu doğrulandı. İzleme FRESH, işçi READY ve Guardian ARMED. Yeni emirle kademeli dolum bu geçişte sınanmadı. Uzun süreli Demo ve gerçek hesap için [oturum devri kararı](ARCHITECTURE_DECISIONS.md#dağıtım-ve-oturum-devri) geçerlidir.

## Mimari denetim başlangıcı · 11 Aralık 2026

Kullanıcı onaylı Demo kapanışı borsa gerçekleşmeleriyle mutabık. Kapanış işi ilk turda SUCCEEDED ve komut UNKNOWN verdi. Aynı komut, oturumun yürütmesiz mutabakatı ardından APPLIED / FULL_FILL oldu. Oturum ve plan CLOSED, rezerv RELEASED. Hesap genelinde pozisyon, normal veya koşullu açık emir ve bekleyen iş kalmadı. Yerleşik recover kontrolü sıfır sorun ve sıfır borsa yazımıyla giriş kilidini kaldırdı.

Kabul edilen 2a127ce439c92c9ea1bad6a03b89253dc7ffa8d2 yedekten sonra etkinleştirildi. Wheel SHA-256 c932e494b34ee7829f2635ce68b64a10fb53de98f6eab1485e78d7b8d75d737e, kurulu dosya özeti b955d3792ad78e93b04ae30c774905e6e15fe6c5ce588982fdac3b5d1ad782ec. Yeniden hesaplanan kurulu özet manifestle eşleşti. Saat 22.42 Bakü gözleminde worker READY, yeni risk kabulü etkin, engel listesi boş, guardian girişe hazır, API ve durum okuyucu etkin. Yedek ve sağlık servislerinin son koşumu başarılı. Hazırlıkta yeni giriş denenmedi.

Kapanış onayında kuyruk 4,48 s ve worker süresi 25,60 s. Oturum kapanmadan önceki komut mutabakatı 4,79 s, kapanış sonrasındaki mutabakat 1,93 s. Önceki olayda giriş onayı toplam 24,02 s, onay sonrası analizlerin her biri 9,28 s, kullanıcının gördüğü hesap yaşı 59 s. Denetim bu farklı zaman ölçülerini, iş ile komut sonucunun ayrımını, guardian devir sırasını ve kapalı mali işlemin yerelde sonlanma koşullarını incelemeli.

## SINGLE Limit onayı ve ilerleyen dolum · 11 Aralık 2026

Kaynak `2a127ce`. Ağsız Ubuntu kabulünde 2.678 backend, 595 frontend, 26 dağıtım testi ve 36 replay geçti. Release verifier 741 kaynağı doğruladı. Git arşivindeki 1.161 dosyanın çıkarılmış baytları eşleşti. İki wheel özdeşti, 205 Python kaynağı ve 239 RECORD girdisi doğrulandı. Wheel SHA-256 `c932e494b34ee7829f2635ce68b64a10fb53de98f6eab1485e78d7b8d75d737e`.

VPS sorgusunda özgün girişin tamamlandığı, yerel oturumun izlendiği ve rezervin tutulduğu doğrulandı. Gerçek gerçekleşmelerle yapılan kısmi gözlem karşılaştırmasında aday kod tekrar okumaya geçti ve tam geçmişi doğruladı. Oturumlu Edge aday arayüzünü etkin VPS API’siyle kullandı ve aralarında 22,1 saniye olan iki sunucu sonucu gözledi. Adayın finansal yürütmesi denenmedi. Etkin VPS sürümü `521edb8`.

## 521edb8 VPS dağıtımı ve oturumlu kabul · 11 Aralık 2026

Kullanıcının yeni izniyle 521edb8, d14e346 yerine etkinleştirildi. Bakım ön kontrolü ve servis geçişinde broker pozisyonları, normal ve koşullu emirler boştu. Yedek alındı. Kurulumda bağımlılık kontrolü geçti ve paket üyeleri wheel ile bayt düzeyinde eşleşti. Etkin sürüm manifestindeki wheel SHA-256 değeri 81e3e157fe00fea879eea5387b16e6d18969ad1c24c491d2f41843a876a076c3. Servis geçişinden sonra API, worker ilerlemesi ve guardian hazır durumu doğrulandı.

Oturumlu Edge doğrudan VPS tarafından sunulan dosyaları kullandı. HTML ve 19 JavaScript/CSS dosyası kabul paketine eşleşti. 80× Cross senaryosunda canlı hesaplama tamamlandı. Ayar farkı ve yetersiz teminat retlerinde teorik nominal görünür kaldı. Kaldıraç, marjin ve ortak pozisyon modu önizlemeleri tek tek açılıp kapatıldı. 59 USDT nominal, 3× Isolated Hedge BTCUSDT Long Limit ön kontrolü READY döndürdü ve 0,0012 BTC hesapladı. Tarayıcı CONFIRM isteğine izin vermedi. Borsa emri veya hesap ayarı yazımı yapılmadı.

## Hesap ayarları ve canlı hesaplama · 11 Aralık 2026

Kaynak `521edb8`. Kilitli Ubuntu 24.04 üzerinde ağsız Git blob arşiviyle 2.674 backend, 595 frontend, 26 dağıtım testi ve 36 replay geçti. Release verifier 740 kaynağı eşledi. İki wheel aynı SHA-256 değerini verdi (`81e3e157fe00fea879eea5387b16e6d18969ad1c24c491d2f41843a876a076c3`). 239 RECORD girdisi doğrulandı. İlk geniş koşumlarda açık emir hata metni ve eksik sentetik kaldıraç basamağı okuması düzeltildi. Önceki assertion’lar korundu.

Oturumlu Edge’de aday varlıkları ve gerçek VPS API’siyle 80× Cross / 3× Isolated farkı, zorunlu stop geçişi, yetersiz teminat ön kontrol reddi ve mobil koruma tercihleri doğrulandı. Üç hesap ayarında yazım ve onay doğrulaması sentetik brokerda yapıldı. Kullanıcı çalışan VPS’in `d14e346` sürümünde kalmasını seçti. Bu kabul canlı emir veya yeni Demo işlem yetkisi içermez.

## İki sütunlu bilet ve worker saat izolasyonu · 11 Aralık 2026

Kilitli, ağdan izole WSL koşumunda `d14e346` arşivi 2.674 backend, 593 frontend, 26 dağıtım testi ve 36 replay ile geçti. Release verifier 739 kaynağı doğruladı. İki ayrı dizinde üretilen wheel dosyaları bayt düzeyinde eşleşti. VPS etkinleştirmesinden sonra oturumlu Edge, doğrudan sunucunun sunduğu bilette altı görünümü doğruladı.

Tek BTCUSDT SINGLE Long Limit Demo döngüsünde bağımsız sorgu giriş ve kapanış dolumlarını oturumun kayıtlı emirleriyle eşleştirdi. Borsa dolumları arasında 41,032 saniye vardı. Take Profit terminal durumu EXPIRED, oturum CLOSED ve rezerv RELEASED olarak doğrulandı. Hesapta pozisyon, açık normal emir veya koşullu emir kalmadı. [Kanıt raporu](../.tmp/R/terminal-ux/REPORT.md)

## İşlem bileti · 11 Aralık 2026

Etkin Demo VPS çalışma kaynağı `26d69fc7672190172ed171825a46786adef56763`, kurulan wheel SHA-256 `54808abd0c571fc0767c5e9966c80ba0a9364533e4631a90c339c7ebb9c5831b`. Kanonik kabulde 2.672 backend, 593 frontend, 26 dağıtım testi ve 36 replay geçti. Ek tmpfs koşumunda 11 worker testi başarısız oldu. Aynı arşivde standart geçici dosya sistemiyle worker modülü 18/18 geçti. Oturumlu Chrome’da otomatik sözleşme fiyatı, hesap ve plan ayarları, bağımsız koruma seçimi ve VPS ön kontrolü doğrulandı. Demo emir yaşam döngüsü açık.

**10 Aralık 2026 · İşlem bileti.** Etkin Demo VPS `f69becd1` üzerinde yerel operasyon sağlığı dokuz tanınmayan algo kaydı nedeniyle inceleme istiyor. Çalışan worker güncel ve ilerliyor. Salt okunur aday projeksiyonu aynı kayıtları terminal `FINISHED` olarak sınıflandırıyor. Son başarılı snapshot ölçümde yaklaşık bir saat eskiydi. İşlem bileti kaynağı `4bd8901`. Geniş backend çalıştırması 665 PASS ve yayımlanmış tabanda aynı şekilde üretilen dört GRID FAIL verdi. [Teknik geçmiş](DEVELOPMENT_HISTORY.md#işlem-bileti-ve-izleme-durumu--10-aralık-2026). VPS üzerindeki yeni UI ve gerçek Demo emir döngüsü için kabul açık.

10 Aralık 2026. GRID son güvenlik okumasında bütçe tükenmesi sentetik worker yolunda yeniden üretildi. Kesin gönderilmeyen SEED ve önceki sürümün sıfır dolum projeksiyonu ayrı web kurtarma kontrolleriyle sınandı. İş sonucu kalıcı oturumu gösterdi. Manuel pause için on bir salt okunur GET gözlemi hem 277a8a10 hem adayda önceki tek assertion ile çelişiyor. [Kabul raporu](../.tmp/R/grid-claim-recovery/REPORT.md)

9 Aralık 2026 NEUTRAL Demo kabulü açık. `8a23d0d` üzerinde iki koşu terminal uzlaştırmaya ulaştı. İlkinde açıcı gönderilemedi, ikincisinde kabul edilen açıcı dolmadan iptal edildi. Bu iki koşu dolum sonrası koruma ve hücre yenilemesi için kanıt sağlamıyor.

Finansal yürütme yetkisi kapalıdır. Resmî yerel yayın `LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING` durumundadır. Yerel bağımsız kabul, kilitli çalışma ortamı ve sentetik deneylerle ilgili karardır. Linux VPS, Binance Demo ve ayrı gerçek Binance kabulü izleyen kapılardır.

## Sabit zincir ve kabul kökeni

Aşağıdaki satırlar doğrudan ebeveyn zincirinde sıralıdır. Kanıt yolları eldeki yerel arşivi gösterir. `.tmp/` yeni klonda bulunmayabilir.

| Aşama | Karar ve sabit Git revizyonu | Kanonik kaynak / wheel SHA-256 | Kanıt |
| --- | --- | --- | --- |
| 4.2 | CONDITIONAL PASS. Yerel davranış doğrulandı, eski fill ve broker geçmişi koşulları açık. | 4.1–4.6 birleşik ebeveyn `351a8b600d69b44783c78feee878aca83f737a34` | `.tmp/52/5.2-dogrulama.md`, `.tmp/54d/5.4-D-uygulama.md` |
| 5 | Bağımsız yerel PASS. `11afab2b29484e79d8546cbdff5a755d67c56f21` | 1107 / `c76a17b21c07e4f22bf7ce4ca1167a016bcfdb4821412e4d23f5a43ae79b285c` | `.tmp/55r4/5.5-R4-nihai-kapanis.md`, `.tmp/55freeze/commit-ve-temiz-wheel-raporu.md` |
| 5.6 | Yerel yayın altyapısı ve kaynak sabitlemesi PASS. `c587a303eae4ad3282635992b583ffc28a1be065` | 1107 / `2f506aa113d793a586d6c3632b64ebbf9c84bd76ce5cd2c732995e6316d4f45a` | `.tmp/56freeze/5.6-sabit-revizyon-raporu.md` |
| 6.1 / 6.1.3 | Bağımsız yerel ve kaynak sabitlemesi PASS. `e5e739c24d64fed9b33a01ddb1544032e7a0607a` | 1109 / `4ece5a1af13608cdbcaefd3a7e9ee262c7fe882a4b616f1f18ef2545c285f144` | `.tmp/612r6/6.1.2-R6-bagimsiz-kapanis.md`, `.tmp/613/6.1.3-sabit-revizyon-raporu.md` |
| 6.2 / 6.2.3 R.1 | Bağımsız yerel ve kaynak sabitlemesi PASS. `6b7b59064c5f4808842776db2252d53aad27dfd1` | 1119 / `65d8654f39ac3d1731a03fd84ac2b27d5791accc9e717323d69d51ea56b12cc1` | `.tmp/finance-6.2.2-r10/6.2.2-r10-nihai-bagimsiz-kapanis.md`, `.tmp/623-r1/6.2.3-r1-sabit-revizyon-raporu.md` |
| 6.3 / 6.3.3 | Bağımsız yerel F-01–F-03 ve kaynak sabitlemesi PASS. `6d311d36715a159b4a64e61078a639f26b180b82` | 1122 / `a441d124e372dccb11496f33a195198c6a75c393e43b130d929c287aeed345b3` | `.tmp/strategy-6.3.2-r6/6.3.2-r6-bagimsiz-kabul.md`, `.tmp/633/6.3.3-sabit-revizyon-raporu.md` |
| 6.4 / 6.4.3 | R.2 bağımsız yerel ve kaynak sabitlemesi PASS. Üretim `3434dd1bcab6b564c51d461dfcab052abcf33e00`, doğrudan ebeveyn `b2a933ec6c01dd415c0d87a21b7496cfffd29141`. | 1128 / `e0d9f661b7d33909081ff336b4454537342d4debcc9b57c6addf5fbd4e1b83b5` | `.tmp/backend-6.4.2-r2/6.4.2-R.2-nihai-bagimsiz-kabul.md`, `.tmp/backend-6.4.3/6.4.3-sabit-revizyon-raporu.md` |
| 6.5 / 6.5.3 | R.6 nihai bağımsız yerel PASS, altı bulgu kapalı. Üretim `7baaf507f8ffd2fe072bd9f1e6fc74895215e39f`, doğrudan ebeveyn `c4f479a5d75f08c424143c87fbe9b2814464986c`. | 1130 / `1ad246d24efe027d3e8bf8f09ec7b923229d60d55818cbace3530fe7950bc6eb` | `.tmp/frontend-6.5.2-r6/6.5.2-R.6-bagimsiz-kabul.md`, `.tmp/frontend-6.5.3/6.5.3-sabit-revizyon-raporu.md` |

- 5.5 R.4 adayı Windows ve kilitli WSL’de ayrı ayrı **2206/2206**, reliability **306/306** ve güvenlik **83/83**. 5.6 sabit WSL tam **2210/2210** ve yayın/bakım **42/42**. 5.6 Windows tam koşusu önceki adayın kanıtıdır.
- 6.1 R.5 adayı iki ortamda **2224/2224**. R.6 iki ortamda **92/92** taze odaklı, ayrıca **120/120** finansal koruma. 6.2 R.9 adayı iki ortamda **2320/2320** tam ve **616/616** odaklı koştu. R.10 bu sonuçları kaynak, artefakt ve ortam eşleşmesiyle kullandı. 6.2.3 R.1 sabitlemesinde yayın/bakım **42/42**.
- 6.3 kapsamındaki tam Python **2420/2420** her platformda 6.3.2 R.5 adayında çalıştı. **2378** resmî test ve **42** bağımsız vaka içerir. R.6 her platformda **468/468** ve üç ek terminal vakası çalıştırdı. 6.3.3 temiz Git arşivinde Windows ve kilitli Ubuntu 24.04 WSL’de ayrı ayrı **513/513** taze odaklı sonuç var. Önceki tam, 311 reliability ve 557 frontend testleri eşleşen kanıt üzerinden yeniden kullanıldı.
- 6.3.3 arşivinde 46 binding ve 14 replay kaynak referansı, taze replay **36/36**, iki eş wheel, 23 kilitli runtime bağımlılığı, offline wheel kurulumu ve kaynak dışı CLI/API geçti. Resmî doğrulama 713 kaynak, 251 yayın girdisi ve wheel ile 224 ortak dosya kaydetti. Bozuk kanıt `SOURCE_EVIDENCE_STALE` ile reddedildi. Kanıtlar `.tmp/633/source-manifest.json`, `release-proof.json`, `installed.json`, `windows-hedefli.log` ve `wsl-hedefli.log` altında.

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

6.3.3 kanonik kaynak envanteri SHA-256 `330f6bb8185854fd7768a4bb53cb8e7c45a7d3473ee571dc02ed51c99b760995`.

## 6.3.4 dokümantasyon konsolidasyonu

6.3.4 tamamlandı. Üretim kabul referansı `6d311d36715a159b4a64e61078a639f26b180b82` ve üstteki wheel bu revizyona aittir. Belge revizyonunun envanteri, 6.3.3’ün 1122 dosyalık arşiv kaydından ayrı tutulur. Yeni bir beta paketi üretildiğinde kök README dahil paket manifesti ve ilgili yayın kanıtları o paketin girdilerinden yeniden oluşturulur.

6.4 backend denetimi bu belge revizyonundan başladı.

## 6.4 backend kabulü ve 6.4.3 kaynak sabitlemesi

- **B64-01 PASS.** SQLite sonuç kilidi kalktığında aynı claim sonucu kalıcı oldu. Sonuç yazımı tekrarlandı, iş ve broker gönderimi yinelenmedi.
- **B64-02 PASS.** Yalnız readiness yazımı arızalandığında yeni risk kapalı kaldı. Salt okunur iş ve yetkili risk azaltma kendi kontrollerinden geçti.
- **B64-06 PASS.** Hatalı GRID HTTP 202 ile alındıktan sonra FAILED / INVALID_GRID_INTERVALS oldu. Gerçek 30 saniye eşiğinden sonra sağlıklı iş ilerledi ve readiness engellenmedi.
- **B64-04 PASS.** HTTP sayı taşması ve sonlu olmayan girdiler reddedildi. Geçerli sayı ve kesin ondalık dize kabulü korundu.

**Kanıt kökeni.** R.1 adayında Windows ve kilitli Ubuntu 24.04 WSL ayrı ayrı **2404/2404** resmî test. R.2 aynı adayda iki ortamda **331/331** taze hedefli ve **10/10** bağımsız. 6.4.3 temiz üretim arşivinde iki ortamda **331/331** taze hedefli ve **51/51** yayın/bakım testi. Tam ve bağımsız kanıt, kanonik 1128 kaynak baytı, wheel payload ve ortam eşleşmesiyle yeniden kullanıldı. Tarihsel 2420, o turdaki 2378 resmî kimlik ile dört bağımsız dosyadaki 42 vakayı içerir. 2404 koleksiyonu sonraki 2389 resmî vaka ve 15 yeni iş yaşam döngüsü vakasından oluşur.

**Kanonik yayın.** İki eş offline build, 23 kilitli bağımlılık, kaynak dışı CLI/API, RECORD, iki UID, 46 binding ve 14 replay kaynak bağı ve paketli 36/36 replay doğrulandı. Adaydan sabit wheel’e 232 üye payload ve RECORD eşleşti. Yeni epoch ve altı ZIP dosya modu metadata farkını açıklar. Resmî yerel yayın LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING. Kök README yayın manifestine dahil. Dosya ve wheel kanıtları `.tmp/backend-6.4.3/source-sha256.json`, `.tmp/backend-6.4.3/wheel-diff.json` ve `.tmp/backend-6.4.3/release-proof.json`.

**Fixture kayıtları.** R.2 ve 6.4.3 Windows ilk hedefli koşumlarında eşit created_at, onayın readiness arıza trigger’ı kurulmadan önce seçilmesine yol açtı. Kontrollü eşit/sıralı zaman ve değişikliksiz başarılı tekrar ayrı saklandı. Windows WinError 32, elle çalıştırılan WSS fixture cleanup zincirinde açık kalan SQLite bağlantısıyla ilişkilendirildi. Bu iki test düzeneği takibi açık.

## 6.5 frontend kabulü ve 6.5.3 kaynak sabitlemesi

F65-01–F65-06 bağımsız yerel PASS. R.2 F65-03, R.4 aritmetik merkez ve fiyat metni FAIL kayıtları R.6 bağımsız kanıtıyla kapandı. Tam ve kompakt Chromium, 14 gerçek HTTP payload’ı ve üretim derleyicileriyle doğrulandı. 1.121 önceki aritmetik etiket gerçek backend ile yeniden üretildi, 1.064 yeni vektör ve 78 şema alanı eşleşti. Canlı finansal yetki kapalıydı.

6.5.3, R.6 kabulündeki 23 üretim/test yolunu `7baaf507f8ffd2fe072bd9f1e6fc74895215e39f` revizyonunda sabitledi. Kanonik 1130 dosyalık envanter SHA-256 `15a495cf363631401fffadc1efbccbbc53238dffc107704d6f5212e9eeff50d8`. Adayla üretim arşivi arasında üç belge sürümü farkı var. 349 çalışma ağacı ve kanonik satır sonu farkı ayrı denetlendi. İki eş offline wheel, 24 web varlığı, 232 üye ve RECORD bayt eşliği, 46 binding ve 36 paketli replay, 23 kilitli bağımlılık ve kurulu CLI/API doğrulandı. Yeni commit epoch’u ve 10 ZIP üye izin kaydı metadata farkını açıklıyor.

**Yerel yayın.** Sabit wheel SHA-256 `1ad246d24efe027d3e8bf8f09ec7b923229d60d55818cbace3530fe7950bc6eb`. 573/573 frontend, 2/2 koruma entegrasyonu ve 103/103 hedefli Python testi taze. Yayın kapısı 717 kaynak girdisiyle `LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING`. Bozuk kaynak hash’i `SOURCE_EVIDENCE_STALE` ile reddedildi. 4.2 CONDITIONAL PASS, B64-03, B64-05 ve dış ortam takipleri geçerli.

**6.6 giriş referansı.** Performans ve kaynak kullanımı için bu üretim revizyonu, yukarıdaki wheel ve onu izleyen belge revizyonu başlangıçtır. Ayırıcı kabul koşulları yol haritasındadır.

## 6.6 performans kabulü ve 6.6.3 kaynak sabitlemesi

**Nihai bağımsız yerel PASS.** A readiness, B yedek saklama ve kurtarma otoritesi, C frontend ilk yükü ve D özet test sözleşmesi kapandı. 6.6.2 ve R.2'nin B66-04 tarihsel FAIL kayıtları R.4'ün bağımsız EACCES, EIO, süreç yarışı, kesinti ve restore kanıtıyla kapandı. R.4 kanıtı `.tmp/performance-6.6.2-r4/` altında.

**Kanonik kaynak ve yayın.** Üretim/test `88eb935ee5741cca4b55dc85e42ece258c334edc`. 1.130 kanonik kaynak ve iki eş offline wheel. Sabit wheel SHA-256 `5d945124fe9315ec72de1fe15ec8d53e37d9bf7e3277f287996d0dcc0308297d`. 232 üye, RECORD, 46 binding, 36 paketli replay, 23 kilitli bağımlılık, kurulu CLI/API ve 251 dosyalık yerel paket doğrulandı. Aday ve sabit wheel payload ve RECORD eş. ZIP zaman damgaları üretim commit epoch’uyla değişti. Aynı epoch kontrolü aday wheel’i bire bir üretti. Resmî kapı 717 kaynakla `LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING` döndü. Kontrollü eski kaynak hash'i `SOURCE_EVIDENCE_STALE` ile reddedildi.

**Regresyon.** R.3 tam 2.427 Python ve 311 reliability kanıtı aynı kaynak/ortam bağıyla doğrulandı. Tek test dosyasının LF projeksiyonu ve etkilenen bakım/readiness/restore testleri kanonik arşivden taze çalıştırıldı. WSL 211/211, Windows 57/57 hedefli test geçti. 573 frontend ve iki koruma entegrasyonu sabit arşivde tekrar çalıştırıldı. Kanıtlar `.tmp/performance-6.6.3/` altında.

**Dış doğrulama açık.** Ölçüme dayalı VPS başlangıç önerisi 2 vCPU, 2 GiB RAM ve 25 GiB SSD. Gerçek VPS servisleri, 24 saatlik çalışma, fiziksel tarayıcı/GPU ve Binance Demo finansal kabulü bekliyor. Windows normal çalışmada 6.5.3 ve 6.6.1 public BTCUSDT verisiyle 300 mum ve canlı güncellemeler gösterdi. Test izolasyonu aynı makinede Binance public DNS erişimini engelledi. Windows public veri teşhisi ayrı kayıttır. 4.2 CONDITIONAL PASS, B64-03, B64-05 ve diğer dış ortam takipleri geçerli. Finansal yürütme kapalı. [Teknik geçmiş](DEVELOPMENT_HISTORY.md#66-performans-ve-kaynak-kullanımı) · [Yol haritası](ROADMAP.md)

## 6.7.5.U2.C3 Uygulayıcı doğrulaması

U2-G04-01, U2-C1R-01 ve U2-C2R-01 için C3 adayında yerel uygulayıcı kontrolleri geçti. Tek ve iki sekmeli Chromium koşularında terminal yeni oturumu doğruladıktan sonra gecikmiş eski 200 ve 401, yeni durumu değiştirmedi. İptal edilmiş cookie ile GET ve CONFIRM reddedildi. Finansal yürütme kapalı. Birleşik bağımsız kabul ve kaynak sabitlemesi bekliyor. G04 ve P3 açık, U2 DEFER. Kanıt `.tmp/architecture-6.7.5-u2-c3/REPORT.md` altında.

## 6.7.5.U2.C4 Uygulayıcı doğrulaması

C3.R sırasında bulunan U2-C3R-01 için C4 adayı, önceki oturumun tamamlanma yollarını mevcut nesil denetimine bağlar. Bağımsız birleşik kabul bekliyor. G04 ve P3 açık, U2 DEFER. Finansal yürütme kapalı. [Teknik geçmiş](DEVELOPMENT_HISTORY.md#675u2c4-terminal-asenkron-tamamlanmaları)

## 6.7.5.U2.C5 Yerel uygulayıcı adayı

C1–C5 birleşik bağımsız kabulü bekliyor. Tarihsel C4.R FAIL, G04 ve P3 açık, U2 DEFER. Uygulayıcı kanıtı `.tmp/architecture-6.7.5-u2-c5/REPORT.md` altında.

## 6.7 nihai yerel kabul ve kaynak sabitlemesi

6.7.7 birleşik davranış ve entegrasyon PASS. 6.7.8 bağımsız nihai yerel PASS. 6.7.9 kapanışı iki commit’in GitHub main’e fast-forward yayını ve doğrudan uzak ref eşitliğiyle tamamlanır. Uzak ref ve belge commit’i .tmp/architecture-6.7.9/release-references.json içinde kaydedilir. Finansal yürütme kapalıdır.

| Sabit girdi | Referans |
| --- | --- |
| Üretim ve test commit’i | 863cb077074c4ea68ffd6c9ca72270ea70a93554 |
| Kanonik Git arşivi, 1134 dosya | a669b274320623f319290b6270857540e70050e1ce4b564a47aac323e408cbcd |
| Çevrimdışı kurulan wheel, 234 üye | 596a647a5a4eb448e1b4fefb525225a5a7cff4b85f6fb7c73b44664fea72d0eb |

6.7.7 tam Python 2.432 ve referans Python 552 PASS, hata/skip/xfail sıfır. Frontend 586, koruma entegrasyonu 2 ve replay 36 PASS. 6.7.8 önceki Python test kimliklerini doğruladı. Ayrıca 61 kurulu finans testi, 4 fiziksel sentetik REST, 9 hücre, 3 SQLite süreç kesintisi, 3 kritik Chromium oturum deneyi, 586 frontend ve 36 replay taze geçti. Nihai wheel’de RECORD, 23 kilitli bağımlılık, CLI/API, guardian/worker ve paketli frontend doğrulandı. Soğuk grafik 8 JS/CSS isteği, 798.954 bayt ve sıfır terminal chunk verdi. Replay oturum kimlikleri ve saat alanları wheel hash’ini değiştirebilir. [Teknik bilanço](DEVELOPMENT_HISTORY.md#67-bütünsel-mimari-denetim-ve-kod-sadeleştirme)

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

## 3 Aralık 2026 — Google Cloud ilk özel kurulum

Kullanıcının VPS kurulum yetkisiyle Google Compute Engine üzerinde `agentrader-beta`, `europe-west3-a`, Ubuntu 24.04 x86_64, e2-standard-2 ve 40 GB pd-balanced oluşturuldu. Proje `project-ba16c34d-da22-4166-ace`. Faturalandırma etkin; kredi bakiyesi CLI ile doğrulanmadı. Kaynak commit 863cb077074c4ea68ffd6c9ca72270ea70a93554; kurulan wheel SHA-256 596a647a5a4eb448e1b4fefb525225a5a7cff4b85f6fb7c73b44664fea72d0eb. Kabuldeki yerel Linux wheelhouse kullanılarak çevrimdışı kurulum ve pip check geçti.

API ve status-reader ayrı UID altında aktif. Ortak veri dizini nosymfollow/nodev/nosuid/noexec bind mount. API yalnız 127.0.0.1:8765 üzerinde; erişim IAP SSH tüneli için hazır. IAP SSH allow öncelik 900; doğrudan internet SSH deny öncelik 1000. nginx durduruldu. Uygulama ve hesap verileri yerelden taşınmadı. Finansal yetki kurulmadı; bot bağlantısı kapalı ve bot worker başlatılmadı. Ayrı demo kabulü yapılmadı.

İlk bağımlılık kurulumunda require-hashes, sürüm lock dosyasının satır içi hash taşımaması nedeniyle reddedildi; ardından kabulde kullanılan wheelhouse ile no-index kurulum yapıldı. İlk mum sorgusu eksik göreli request-governor yolu nedeniyle 503 oldu; release/data ortak kalıcı dizine ve finansal governor yolu ortak governor dosyasına bağlandıktan sonra 200 döndü. /api/status anahtarsız 401, yetkili /api/health 200 ve BTCUSDT 15m mum sorgusu 200. İlk curl servis başlangıç yarışında 000 döndü; servis hazır olduktan sonra HTTP kontrolleri geçti. Yerel ilk FAIL ve çıktı kayıtları oturumda korunur.

Açık: SSH tüneli üzerinden tarayıcı/WSS, gizli erişim anahtarının kullanıcıya güvenli teslimi, domain/HTTPS, bot anahtarlarının sunucuda güvenli yapılandırılması, worker/guardian ve LOCK-01, yedek/offsite/uyarı, kaynak/bağımlılık kapsamlı kurulu dosya eşliği, 24 saat çalışma ve Demo kabulü. Müşteri yayını tamamlandı sayılmaz. GitHub Actions kurulmadı; mevcut main değiştirilmedi.

### VPS özel grafik kabulü — 3 Aralık 2026

IAP SSH tüneli bilgisayarda 127.0.0.1:18765 üzerinden sunucunun 127.0.0.1:8765 API'sine açıldı. Chromium headless gerçek kurulu wheel'i kullandı: pairing 200, 300 mumluk LIVE snapshot ve artan sequence ile LIVE update mesajları, 11 canvas ve sıfır pageerror. Görsel screenshot incelendi. Bu SSH içindeki HTTP/WS kabulüdür; dış HTTPS/WSS, fiziksel cihaz ve uzun oturum kabulü değildir. İlk rapor yazımı Windows cp1252/Unicode hatasıyla başarısız oldu; UTF-8 ile tekrar geçti. Rapor .tmp/gcp-deploy-20261203/browser.json, ekran görüntüsü server-chart.png. Sentetik piyasa kullanılmadı; yalnız Binance Demo public verisi okundu. Finansal yürütme ve bot worker kapalı. Özel web erişim dosyası Git dışında ve Windows kullanıcı ACL'siyle sınırlı; içeriği belgeye/loga alınmadı. Hesap anahtarlarının seçimi/yapılandırması bekliyor. Yerel tünel arka planda çalışır; kapanırsa erişim de kapanır.

### VPS mevcut demo hesabı hazırlığı — 3 Aralık 2026

Kullanıcı mevcut demo hesabıyla geçişi ve yerel botun durdurulmasını seçti. Windows ve Ubuntu-24.04 WSL kontrolünde çalışan bot-worker/guardian bulunmadı; dolayısıyla durdurulacak süreç yoktu. Yerel execution-demo-web deposunda aktif oturum 0, iki NEW ve bir FILLED kayıt vardı; tarihsel depo değiştirilmedi. Mevcut demo anahtarlarıyla yalnız GET sorgularında açık normal emir, conditional emir ve sıfırdan farklı pozisyon sayısı 0/0/0 görüldü. Anahtarlar yalnız demo alanlarıyla IAP SSH üzerinden sunucuya aktarıldı; root:root 0600 ortam dosyası kuruldu ve geçici credential kopyaları temizlendi. Risk dosyası root:agentrader 0640. Yeni finansal yürütme yetkisi kurulmadı; eski ledger/DB kopyalanmadı.

Sunucudan aynı salt okunur GET sorguları 0/0/0 döndü. Bot servisi --execute-demo olmadan başlatıldı. İlk UI SNAPSHOT FAILED/BOT_EXCHANGE_UNAVAILABLE oldu; ortak chart ve request-governor DB dosyalarının API UID sahipliğinde 0600 olması worker erişimini engelliyordu. Servisler durdurulup iki dosya dağıtım sözleşmesindeki agentrader:agentrader-web 0660 olarak düzeltildi. Yeniden UI kabulü ayrıca kaydedilecek. Finansal yürütme kapalı; yerel tarihsel NEW kayıtları terminal kanıtıyla güncellenmedi ve genel migration tamamlandı kabul edilmedi.

VPS hesap ekranı tekrarında salt okunur Demo etiketi, hesap veri zamanı ve açık pozisyon 0 arayüzde görüldü; SNAPSHOT kuyruğu gerçek worker üzerinden işlendi. Grafik LIVE kaldı, pageerror 0. Bu dar hesap/grafik entegrasyon kabulüdür; finansal yürütme kabulü değildir. Hassas hesap tutarları kanonik belgelere aktarılmadı. .tmp/gcp-deploy-20261203/browser.json ve server-bot.png kullanıcıya ait özel test çıktılarıdır ve Git dışında tutulur. Yerelde bot/guardian süreci bulunmadığı için process kill uygulanmadı.

### VPS yerel yedek ve sağlık kabulü — 3 Aralık 2026

Kullanıcı bildirim kanalı olarak yalnız sunucuda sağlık kaydını seçti. Onaylı Git arşivindeki beta_ops.py ve beta_notify.py wheel kurulumunun scripts/maintenance yoluna eklendi; üretim Python davranışı değiştirilmedi. Yerel backup/health unit'leri ve timer'lar kuruldu. İlk boş OnSuccess/OnFailure drop-in, systemd bağımlılığını temizlemedi ve olmayan offsite unit çağrısı günlüğe düştü. Sunucuya özel unit'lerden bu bağımlılıklar kaldırıldı; nihai systemctl show OnSuccess/OnFailure boş, backup Result=success. Haricî bildirim veya offsite kurulmadı.

Pozitif kabul: canlı servisler çalışırken dört DB SQLite backup API ile kopyalandı; manifest/hash/bütünlük doğrulandı; yeni izole restore-drill-20261203 dizininde RESTORE_DRILL_PASSED, automatic_worker_start=false. Canlı DB'ler geri yüklenmedi. İkinci günlük yedek tetiklemesi başarılı. Sağlık NO_LOCAL_BLOCKER_OBSERVED, alerts=[] ve financial_execution_authorized=false. Negatif kabul: yalnız geçici kopyanın application.sqlite3 dosyası bozulunca yedek doğrulaması reddetti; gerçek yerel kapalı portla probe API_UNAVAILABLE üretti. API, worker ve status-reader aktif kaldı.

Günlük yedek 02:00 UTC (Asia/Baku 06:00, en fazla 5 dakika rastgele gecikme), sağlık yaklaşık beş dakikada bir. Yedek kökü /var/lib/agentrader-backups, 0700; sağlık /var/lib/agentrader/health.json. Yerel yedek manifesti encrypted=false: özel disk izinleriyle korunur, uygulama düzeyinde şifreli offsite değildir. VM/disk kaybına karşı sunucu dışı yedek, dış uyarı, domain/HTTPS ve uzun süreli kabul açık. Finansal yürütme kapalı. Kurulum/pozitif/negatif yardımcıları .tmp/gcp-deploy-20261203 altında; ham finansal veri veya anahtar kanonik belgelere taşınmadı.

### GitHub otomatik dağıtım hazırlığı — 3 Aralık 2026

Kullanıcı GitHub üzerinden otomatik dağıtım kurulumunu istedi. .github/workflows/deploy-demo.yml ve deploy/github altında build, manifest ve sunucu aktivasyon adayı hazırlandı. Yalnız main push/workflow_dispatch; izole yerel kabul, iki wheel karşılaştırması, manifest/hash ve ayrı deploy işi tasarlandı. Linux'ta 13 pozitif/negatif sınır testi ve bash/Python sözdizimi geçti. Tam Actions build, canonical source sabitlemesi ve gerçek CI dağıtım kabulü henüz yapılmadı. Workflow GitHub'a push edilmedi. Mevcut sunucu sürümü ve servisler değiştirilmedi.

Google WIF pool/provider ve github-demo-deploy service account oluşturuldu. Trust repository_id=1456536080, repository_owner_id=173052193 ve refs/heads/main koşuluna bağlı. IAP yalnız 10.156.0.2:22; özel read role yalnız instance get/list ve project get. GitHub demo environment ve iki gizli olmayan değişken kuruldu. Ayrı SSH anahtarı yerel Git-dışı geçici dizinde üretildi; özel anahtar GitHub'a kaydedilmedi. İlk gh secret komutu desteklenmeyen --file parametresiyle başarısız oldu. Düzeltme ile sunucu deploy UID/sudoers kurulumunu içeren komut otomatik onay incelemesince kalıcı ayrıcalık yetkisi yeterince açık olmadığı gerekçesiyle reddedildi. Bu komut çalıştırılmadı. Açık anahtar ve server_deploy.py yalnız sunucunun /tmp alanına aktarılmış durumda; ghdeploy hesabı, sudoers ve /usr/local/sbin aracı kurulmadı. Uygulama kaynaklarına veya financial execute ayarına değişiklik yapılmadı.

Devam için somut yetki: repo main tarafından kullanılan ayrı ghdeploy SSH hesabı, GitHub demo environment DEMO_SSH_KEY secret'ı ve yalnız /usr/local/sbin/agentrader-deploy aracına parolasız sudo. Bu kalıcı dağıtım erişimidir. Root araç /etc/agentrader ve DB dosyalarını GitHub'a aktarmaz. Finansal mod/guardian, aktif oturum/belirsiz intent, pending/running queue ve migration değişikliği otomatik dağıtımı engeller. Başarısız aktivasyonda servisler güvenli durur; DB otomatik geri yüklenmez. Kullanıcı onayı ve kalan gerçek CI kabulü bekleniyor.

### GitHub dağıtım erişimi onayı — 3 Aralık 2026

Kullanıcı önceki yanıtta somutlaştırılan kalıcı ghdeploy SSH hesabı, GitHub demo environment SSH secret'ı ve yalnız root dağıtım aracına parolasız sudo kapsamını açıkça onayladı. DEMO_SSH_KEY secret'ı stdin üzerinden kuruldu; özel değer çıktıya alınmadı. Sunucuda ayrı kullanıcı ve restrict açık SSH anahtarı, root sahipli /usr/local/sbin/agentrader-deploy ve sınırlı sudoers kuruldu; visudo PASS. Onay sonrası 13 Linux sınır testi ve bash sözdizimi PASS. GitHub Actions etkin. Uzak main başlangıcı 65a7d54f7c0ddb34568011f0fa722ee3551aac10. Sonraki kapı ilk gerçek Actions build/deploy kabulüdür; şu an çalışma sürümü değişmedi.

İlk yayın girişimi: c49cbad commit'i yerelde oluşturuldu; GitHub OAuth oturumunun workflow kapsamı bulunmadığı için remote push reddedildi. Uzak main değişmedi; Actions koşusu veya otomatik sunucu geçişi başlamadı. gh auth refresh --hostname github.com --scopes workflow komutu otomatik onay incelemesince hesap düzeyindeki kalıcı credential kapsamına açık izin eksikliği gerekçesiyle çalıştırılmadan reddedildi. Sonraki adım bu kapsam için açık kullanıcı onayı ve GitHub cihaz/tarayıcı yetkilendirmesidir. Önceki SSH/sudo onayı bu ayrı credential kapsamı olarak yorumlanmadı. Finansal yürütme kapalı.

### GitHub otomatik dağıtım ilk uçtan uca PASS — 3 Aralık 2026

GitHub workflow OAuth kapsamı kullanıcı tarafından ayrıca onaylandı; cihaz akışı tamamlandı. c49cbad ve ab818955ec0fd1647ce395caaedee6faf74eab39 normal push ile main'e yayımlandı. İlk koşu https://github.com/uzeyireshref/agentrader/actions/runs/47151001547 build ve deploy success. Temiz ubuntu-24.04 runner'da ağ namespace izolasyonlu 2432 Python, 586 frontend, reliability PASSED ve 36/36 replay geçti. Aynı girdili iki wheel cmp eşliği ve kaynak doğrulaması geçti. Test edilmiş artifact 28 manifest dosyasıyla ab818955ec0fd1647ce395caaedee6faf74eab39 commit'ine bağlı; finansal eylem false.

OIDC/WIF, hedef IP:22 ile sınırlı IAP, sabit SSH host anahtarı, demo environment SSH secret'ı ve root dağıtım aracı gerçek Actions koşusunda çalıştı. Sunucu current artık /opt/agentrader/releases/ab818955ec0fd1647ce395caaedee6faf74eab39; deployed.json önceki 863cb077 sürümünü ve financial_execution=false kaydetti. API/bot/status-reader ve backup/health timer'ları aktif. Sağlık NO_LOCAL_BLOCKER_OBSERVED, alerts=[]; finansal yetki false. Dağıtım sonrası gerçek Chromium pairing 200, 11 canvas, LIVE WS ve sıfır pageerror ile geçti.

Bu kabul main push → test → paket → özel tünelden salt okunur demo dağıtımı zinciridir. Migration değişikliği, finansal mod/guardian, aktif oturum, belirsiz intent veya dolu kuyruk manuel inceleme gerektirir. Başarısız aktivasyonda servisler durur; DB otomatik geri alınmaz. Root dağıtım aracının değişikliği sunucuya ayrıca kurulur. Şifreli offsite, domain/HTTPS, uzun gözlem ve finansal Demo/gerçek hesap kabulü açık kalır. Yerel müşteri Windows paketi bu yayın kapsamına dahil edilmedi; Git dışında kalan dosyalar korunur.

Koşu logu ve test edilmiş artifact .tmp/github-deploy/run-47151001547 altında. Bu dokümantasyon kapanışı [skip ci] ile yayımlanır; kabul edilmiş uygulama commit'i sunucuda korunur, gereksiz ikinci dağıtım tetiklenmez.

## Kullanıcı eylemi teşhis kaydı — yerel aday

Kilitli ve ağ rotası olmayan Ubuntu 24.04’te 389 ortak regresyon taban ve adayda geçti. Adayın 14 yeni teşhis testi de geçti. Windows temiz adayda hedefli 109 ve frontend’de 587 test geçti. İlk arşiv denemesinde tarihsel binding manifesti taban ve adayda QUERY_EVIDENCE_STALE_OR_MISSING üretti. Arşivlerin ayrı çalışma kopyalarında manifest yeniden oluşturuldu. SQLite, borsa ve ağ girdileri kullanıcı verisi taşımayan yerel örneklerdi. Yerel wheel tekrarı, RECORD, binding ve 36 replay kanıtı, kaynak özetiyle birlikte .tmp/error-records/ altında. Bağımsız nihai kabul, kanonik yayın, VPS restart ve Binance Demo kabulü açık. [Kapsam](ERROR_RECORDS.md)

## VPS SINGLE MARKET incelemesi — 8 Aralık 2026

caa057d üzerinde VPS worker yaşam döngüsü, son onay, emir kimlikleri ve üç hesap sorgusu salt okunur doğrulandı. Son iş worker kesintisiyle işaretlenmedi. Son onaya ait giriş ve korumalar brokerda bulunmadı. Yerel adayda lot sınırı, kesin gönderilmeme, değişmeyen izleme süresinde ilk SL/TP ve onaylı ile ikinci ön kontrolün JSONL kaydı doğrulandı. İzole kilitli WSL’de olay odaklı 20/20 ve kararlı test saatiyle geniş 414/414 geçti. Yerel duvar saati gerilemesiyle hatalı girdiyi güvenli reddeden ilk koşular ayrıca saklandı. Kaynak sabitlemesi aynı adayın kodunu, testini ve paketini bağlar. bb71549 üzerindeki Demo girişinde SL/TP kurulamadı. Broker pozisyonu yetkili kapanıştan sonra sıfır, yerel oturum CLOSED, rezerv RELEASED ve HALT etkin olarak doğrulandı. Yerel adayda ilk stop öncesi recovery okuma kritik yolu VPS örnek gecikmeleriyle 15,185 saniyeden 10,941 saniyeye indi. Aday aynı 12 saniyelik sentetik izleme turlarında iki korumayı tek tek gönderip doğruladı. Sabit 4e43994 üzerinde 473/473 Python, 590/590 frontend ve 36/36 replay geçti. Mevcut VPS dağıtım ve HALT uzlaştırması başarılı. 8 Aralık 06:07 Bakü saatinde worker READY, guardian ARMED ve Demo hesabında açık pozisyon veya emir yok. ARMED standby lease, worker fiziksel kilidi tutarken guardian’a mutasyon yetkisi vermez. Bu olay bulgusu açık. Yeni SINGLE girişinin SL/TP ile broker kabulü bekliyor.

## 8 Aralık 2026 — SINGLE yürütme zinciri

4e43994 üzerinde özgün giriş ve aktif close-all SL Binance USD‑M Demo GET ile doğrulandı. TP özgün kimliğinde bulunmadı. Worker'ın `CRITICAL_UNPROTECTED` uyarısı, Binance'in close-all yanıtındaki türetilmiş `reduceOnly=true` alanının yanlış yorumlanmasına bağlandı. Worker fiziksel kilidi tuttuğu sırada guardian standby kaldı. Pozisyon SL ile korunduğu için kapanış koşulu oluşmadı.

Yerel sentetik karşılaştırmada sağlıklı monitor 13 → 11, guardian devir turu 26 → 11 ve giriş ile ilk SL/TP toplamı 55 → 54 GET. VPS'te yalnız açık koşullu emir listeleme bölümünde üç okuma 2,279–2,322 saniye ve tek okuma 0,764–0,765 saniye. Yerel aday tam VPS yürütme yolunda ve gerçek guardian devrinde dış kabul bekliyor. Olay ve kanıt akışı `.tmp/R/single-4e43994-incident/` altında.

Sabit yerel üretim adayı `67141a3e061246d7bda174e81848feadc877e463`. Kaynak arşivi 1154 dosyada çalışma ağacıyla bayt düzeyinde eşleşti. İki çevrimdışı wheel aynı SHA-256 değerini verdi (`a45e6d246589382007f7b4a7327a7f72e00a0ea0edd052f08481`). 238 RECORD üyesi, altı Python kaynak eşlemesi, kurulu CLI/API, binding, replay 36/36 ve frontend 590/590 doğrulandı. WSL geniş regresyonu 577/578, süreç devir grubunun gerçek saatle ayrı tekrarı 4/4. VPS üzerinde aynı salt okunur Binance yanıtı kurulu doğrulayıcıda uyuşmazlık verdi, aday çift görünümle aktif stopu doğruladı.

### 67141a3 VPS aktivasyonu — 8 Aralık 2026

Manuel release seçimi aynı execution ve uygulama depo kimlikleri, şema, etkin Binance Demo SL ve giriş HALT’ı korunarak tamamlandı. Yedek doğrulandı. API, bot, guardian ve status-reader çalışıyor. Yeni giriş claim’i oluşmadı. Stop özgün kimliğiyle iki broker görünümüne bağlandı. Tam koruma kabulü FAIL. Genel `_owned` görünüm eşitliği tetiklenmemiş stop detayındaki sıfır `actualPrice` ile açık listedeki sıfır `actualQty` farkını reddetti. Otomatik turlar sürdü, TP oluşmadı ve `MANAGING` görülmedi. Kapatma testinin önkoşulu açık. Kanıt `.tmp/R/single-4e43994-incident/REPORT.md` altında.

## Binance emir görünümü ve VPS SINGLE kabulü — 8 Aralık 2026

Sabit üretim revizyonu `69235b5da07f21061a69ee4bfadea24523eff937`. Beş karşı örnek tabanda FAIL, adayda PASS. WSL alan eşliği 84/84 ve kararlı test saatiyle ağsız geniş regresyon 421/421. Frontend 590/590, replay 36/36, iki aynı wheel ve 238 RECORD üyesi ile çevrimdışı kurulu CLI/API doğrulandı. SHA-256 `6b015605ddcf3fb0687f8314eb8cd44f9192cc1f8539ea0b6e6df40b15fab194`.

VPS’te aynı yürütme deposu, şema, açık Demo pozisyonu, özgün SL ve giriş HALT’ıyla etkinleştirildi. Binance’te özgün stop ve eksik TP’nin yeni kaydı aynı pozisyon yönünde aktif close-all olarak ayrı detay ve liste GET’leriyle doğrulandı. Yerel durum PROTECTED, art arda üç otomatik tur MANAGING. Yeni giriş claim’i oluşmadı. Bu kabul mevcut SINGLE Demo oturumunun onarım ve izleme yolunu kapsar. `.tmp/R/single-order-views-20261208/REPORT.md`.

## SINGLE Demo kapanış testi — 8 Aralık 2026

69235b5 üzerinde mevcut SINGLE oturumu AgentTrader `commands` CLI üzerinden CLOSE_POSITION / APPLIED / FULL_FILL durumuna ulaştı. Binance Demo özgün kapanış emrinin tam dolumunu ve iki özgün SL/TP emrinin EXPIRED durumu ile child oluşmadığını doğruladı. Açık pozisyon, normal emir ve koşullu emir sayısı sıfır. Oturum ve plan CLOSED, risk rezervi RELEASED. Yeni giriş claim’i yok, HALT etkin ve servisler çalışıyor. Web önizleme ve onayı tamamlandı, ancak web kapanışı PRECONDITION_FAILED / NOT_SENT olarak kapandı ve emir niyeti oluşmadı. Kapanış kabulü CLI yolu içindir. `.tmp/R/single-order-views-20261208/REPORT.md`.

## SINGLE web kapanışı yerel kabulü — 8 Aralık 2026

Yalıtılmış web API, worker, geçici SQLite ve sentetik broker ile yeni MARKET giriş, SL/TP, MANAGING ve web CLOSE_POSITION aynı oturumda doğrulandı. Üretim tabanının worker kodu kapanışı PRECONDITION_FAILED / NOT_SENT ile sonlandırdı. Düzeltilen worker, 17 saniye gönderim öncesi ve 34 saniye toplam broker gecikmesiyle tam kapanış, terminal SL/TP, CLOSED ve RELEASED üretti.

Sabit üretim revizyonu `19d60b106c5953508ba34304419ff511a4b35fef`. Ağsız ilgili regresyonlar 531/531, frontend 590/590 ve replay 36/36. İki kanonik wheel bayt düzeyinde eşleşti. 238 RECORD üyesi ve çevrimdışı kurulu CLI/API doğrulandı. Wheel SHA-256 `88786f815e8a72f18afa067c1cb7fcfcb781a15f3bbb4d40c203657d586b61ee`.

Kullanıcı onayıyla VPS’te 19d60b1 etkinleştirildi. Yedek, boş Binance Demo hesabı, aynı veritabanları, şema ve servis sağlığı doğrulandı. Önceki oturumun iki yerel NEW koruma kaydı özgün Binance kimliğiyle EXPIRED. Etkinleştirme sırasında giriş HALT’ı korundu. Kanıt `.tmp/R/single-web-close-20261208/REPORT.md` altında.

## SINGLE Demo giriş denemesi — 9 Aralık 2026

Boş Binance Demo hesabı ve önceki oturumun CLOSED ve RELEASED sonuçları doğrulandı. Kullanıcı onayıyla mevcut recover komutu giriş HALT’ını kaldırdı. Web MARKET önizlemesi başarılı. Web onayı 22,528 saniyede BOT_EXCHANGE_UNAVAILABLE / NOT_SENT oldu. Yerel emir niyeti `INDEPENDENT_DEMO_GUARDIAN_REQUIRED` ile gönderim öncesi reddedildi. Binance özgün giriş kimliği için emir bulunamadığını doğruladı. Pozisyon, açık normal emir ve açık koşullu emir sayıları sıfır. Giriş denemesinin oturumu ve planı CLOSED, rezervi RELEASED.

Yalıtılmış regresyonda fiziksel otorite kilidi tutulurken çalışan guardian `ARMED` durumundan `STANDBY_BLOCKED` durumuna geçti. Gönderim denetimi canlı denemeyle aynı NOT_SENT kodunu verdi. Kilit serbest kalınca lease yeniden `ARMED` oldu. VPS’te işlem anındaki lease geçişi saklanmadı. Canlı SL/TP, otomatik takip ve web kapanışının kabulü giriş engeli nedeniyle açık.

## Guardian kilit kabulü — 9 Aralık 2026

`0b40d73fba1de57195aee05f52711265d17c6a76` üzerinde yalıtılmış gerçek OS kilidi regresyonunda worker yürütme ve otorite kilitlerini tutarken guardian ARMED kaldı. İkinci gönderim broker çağrısından önce reddedildi. Geçersiz otorite mührü STANDBY_BLOCKED üretti. Geçerli mühürle ARMED durumu döndü ve worker kilidi bırakınca mevcut recovery yolu çalıştı. Guardian JSON servis günlüğü yalnız durum değişikliklerini kaydetti.

Ağsız WSL regresyonu 426/426. Kanonik kaynak ve satır sonları, iki eş wheel, 238 RECORD üyesi, 36 replay ve çevrimdışı CLI/API doğrulandı. VPS’te boş Demo hesabı ve yedek doğrulanarak aynı depo ve şemayla 0b40d73 etkinleştirildi. Guardian günlüğünde STARTING ve ARMED gözlendi. Kanıt `.tmp/R/single-guardian-20261209/REPORT.md` altında.

0b40d73 VPS kabulünde ilk giriş onayı broker ön okuması nedeniyle NOT_SENT oldu. Binance giriş kimliğini bulamadı ve hesap boş kaldı. Sağlıklı ön okumalar sonrasında yeni web onayı 17,489 saniyede ENTRY_SUBMITTED oldu. Binance girişi tam doldurdu ve SL’yi etkinleştirdi. TP ön okumasında READ_FAILED, yerel TP niyetinde NOT_SENT ve otomatik takipte SESSION_REVIEW_REQUIRED görüldü. Guardian ARMED kaldı.

Mevcut web CLOSE_POSITION onayı 39,232 saniyede APPLIED / FULL_FILL oldu. Binance pozisyonun tam kapandığını, SL’nin tetiklenmeden EXPIRED olduğunu ve TP’nin brokerda bulunmadığını doğruladı. Açık pozisyon ve emir sayıları sıfır. Oturum ve plan CLOSED, risk rezervi RELEASED. Giriş HALT’ı etkin. Guardian kilidi, web girişi, SL ve web kapanışı kabulü geçti. TP ve otomatik MANAGING kabulü açık.

## SINGLE koruma ön okuması — 9 Aralık 2026

Yalıtılmış worker karşı örneğinde özgün stop etkinleştikten sonra bir TP ön okumasına retryable READ_FAILED verildi. 0b40d73, SESSION_REVIEW_REQUIRED durumuna geçti. d0189f7 mevcut koruma ertelemesini kullandı. Özgün stop etkin kaldı, TP NOT_SENT olarak kaydedildi ve sonraki turda tek yeni TP kurularak MANAGING doğrulandı. Restore ve belirsiz gönderim engelleri geçti. Tarihsel VPS kaydı ilk okuma hatasının endpoint’ini veya ayrıntılı ağ nedenini taşımıyor.

Üretim revizyonu `d0189f7ec4eb17ab3a5e442741e327dcbd5f3855`. Ağsız backend 437/437, frontend 590/590 ve replay 36/36. İki eş wheel, 238 RECORD üyesi, binding ve çevrimdışı kurulu CLI/API doğrulandı. VPS’te yedek, aynı fiziksel depolar ve şema doğrulandı. Etkinleştirmeden sonra onaylı recover komutu boş Binance Demo hesabını doğrulayıp giriş HALT’ını kaldırdı.

Canlı web girişi 17,525 saniyede ENTRY_SUBMITTED oldu. Binance özgün stopu doğruladı. Worker dördü geçici ön okuma hatası, on üçü gönderim bütçesi ertelemesi olan kesin NOT_SENT TP kayıtlarından sonra otomatik turları sürdürdü. Son TP denemesi retryable=false / NOT_SENT ile inceleme durumunu ve HALT’ı tetikledi. TP ve MANAGING gerçekleşmedi.

Web kapanışı 50,880 saniyede PRECONDITION_FAILED / NOT_SENT oldu. Binance ve yerel journal, kapanış gönderimi olmadığını ve stopun etkin kaldığını doğruladı. Aynı revizyonda mevcut güvenli CLI yolu yaklaşık 91 saniyede APPLIED / FULL_FILL oldu. Binance stopu tetiklenmeden EXPIRED, TP yok ve hesap boş olarak doğruladı. Oturum ve plan CLOSED, risk rezervi RELEASED. HALT etkin. Tam web döngüsü kabulü açık. Kanıt `.tmp/R/single-tp-read-20261209/REPORT.md` altında.

## SINGLE web döngüsü ve kapanış yükü — 9 Aralık 2026

7ed35a7 için ağsız backend kontrolleri 674/674, frontend 590/590, replay 36/36 geçti. İki eş wheel ve 238 RECORD üyesi doğrulandı. 18 kesin gönderilmemiş TP kimliğiyle üçer eş koşuda tam kapanış 115 → 47 GET, GET istek ağırlığı 1.995 → 523 oldu. Her GET için 5 ms sentetik gecikmede medyan süre 0,693 → 0,318 saniye oldu. Her koşu APPLIED ve RELEASED ile tamamlandı.

VPS Demo kabulünde web girişi, brokerda etkin SL/TP, iki ayrı MANAGING turu ve web kapanışı doğrulandı. Giriş onayı 14,87 saniye, kapanış onayı 40,15 saniye sürdü. Borsa kapanışın tam dolduğunu ve iki korumanın alt emir oluşturmadan EXPIRED olduğunu gösterdi. Hesap boş, oturum ve plan CLOSED, rezerv RELEASED. İşlem sırasında ara yama veya manuel kurtarma gerekmedi. Önceki d0189f7 web döngüsü başarısızlığı bu revizyonda kapandı. Yerel karşılaştırma kanıtı `.tmp/R/single-close-evidence-20261209/` altında.

## Yönlü GRID Demo — 9 Aralık 2026

3d45094 sürümünün 778 ağsız backend kontrolü, 590 frontend testi, 36 replay ve 238 wheel RECORD girdisi doğrulandı. İki çevrimdışı wheel eşleşti. Yedek alınarak aynı fiziksel depolar ve şema üzerinde VPS aktivasyonu tamamlandı. API, worker, guardian ve status-reader etkin. Binance hesabı boş, Hedge, ISOLATED ve 3x. İlk boş GRID oturumu CLOSED, rezerv RELEASED. Giriş HALT’ı etkin. Yeni sürümde finansal GRID döngüsünün kabulü açık.

3d45094 üzerinde Binance Demo giriş ve web kapanışı gerçekleşti. İki koşullu koruma etkinleşti. Beş azaltıcı hücre kuruldu, beş açıcı hücre toplu gönderim öncesi tazelik denetiminde ertelenemedi. Worker oturum incelemesi ve giriş HALT’ı oluşturdu. Web STOP_GRID ve ardından aynı oturum için ikinci web uzlaştırması sonunda Binance boş, oturum CLOSED ve rezerv RELEASED. Tam otomatik on hücreli döngünün dış kabulü açık. Yerel adayda rezerv öncesi taze sahiplik gözlemi kullanılıyor, son gönderim öncesi bağımsız okuma korunuyor. Kesin gönderimsiz eskime mevcut erteleme yoluna bağlandı. İlgili 215 regresyon ve yeni gecikme senaryosu geçti. Bu ek değişiklik VPS’te çalıştırılmadı.

GRID toplu emir rezervi taze sahiplik kanıtını kullanır, son gönderimde tekrar doğrular. Risk hesap okumaları sınırlı paralel yürür. Onaylı pozisyon kapanışı gönderilince belirsiz finansal komut yoksa STOPPING oturumu worker takibine geri döner. Hesap giriş HALT’ı korunur. İlgili 217 ağsız kontrol geçti.

26a0232 Demo girişinde iki koruma etkinleşti. Worker koşullu detay GET -2013 ile durdu. Tek STOP_GRID web onayı ve otomatik worker uzlaştırmasıyla CLOSED ve RELEASED doğrulandı. Yeni aday, kayıtlı borsa kimliği bulunan koşullu emri istemci kimliği sorgusunda -2013 alırsa aynı detay endpoint’inde algoId ile okur ve iki kimliği eşleştirir.

## SINGLE limit emrinin bekleme süresi · 12 Aralık 2026

04c406a tabanındaki dar kapsamlı düzeltme. Ubuntu 24.04 ağ izolasyonunda ilk koşuda 567 Python testi geçti. Son koşuda ek ilk gönderim testi dahil 566 geçti, önceki koşuda geçen iki NEUTRAL süre deneyi tekrarlanmadı. Derleme ve 596 arayüz testi geçti. Sentetik tarayıcı deneyinde ilk izin gerçekten dolduktan sonra aynı emir açık kaldı. Plan saat kanıtı sona erdirilince tek iptal, sıfır pozisyon ve yenilemeden sonra aynı onayda gerekçe görüldü. VPS aktivasyonu ayrı doğrulanır. 674-delivery kabulü değişmedi.

İlk GitHub koşusu 49005890639 Python kabulünde durdu. Yerel tam koşuda eksik üretilmiş iki replay raporu kontrolü ve iş özeti sorgusunun ilgisiz hata sonucunu okuması başarısız oldu. Replay raporu dağıtım sırasıyla üretildi. Ön kontrol gerekçesini okuyan sorgu yalnız plan önizlemeleriyle sınırlandı. Test beklentileri korunarak 2.680 Python testi, 596 arayüz testi, derleme ve gerçek onay süresini bekleyen sentetik tarayıcı deneyi geçti.

### SINGLE kademeli dolum · 12 Aralık 2026

Yerel product/single-web çalışma ağacı, d9a769e tabanı. Önceki kısmi dolumda iptal davranışı yalnız KEEP taşımayan planlarda varsayılandır. İlk çakışma deneyinde stop öncesindeki ek dolum ObservationChanged ile yönetimi durdurdu. Kimlik ve miktar artışı doğrulanırsa kanıt bir kez yeniden kuruluyor. Hassas fiyat testi, gönderilen yeni seçim alanını da bekliyor ve tüm ondalıkları birebir karşılaştırıyor.

İzole Ubuntu 24.04 üzerinde seçili 720 Python, 599 arayüz testi ve dokuz tarayıcı senaryosu geçti. Ardından eklenen SHORT hedge deneyiyle kademeli doluma özel 11 test geçti. Tarayıcıda stoplu ve stopsuz ek dolum, yenileme, işçi yeniden başlatma, manuel kapanış, borsa stopu, iptal seçimi ve süre sonu sentetik brokerda sınandı. Ana klon .tmp/R altında logquickgrow2.log, growing-ui-first.log, logpygrowfinal.log, loguigrowfinal.log ve logquickgrow6.log bulunur. Bağımsız nihai kabul ve VPS yayını yapılmadı. 674-delivery hükmü değişmedi.
