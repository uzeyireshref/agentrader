# AgentTrader teknik gelişim geçmişi

## 28. tur · 13 Aralık 2026

Tam risk rezervli izole eş için açık zararın başlangıç teminatını azaltması tek başına başka sembolü engellemiyor. [Binance pozisyon alanları](https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/Position-Information-V3) üzerinden bakım teminatı ve açık emir yükü doğrulanıyor. Geçersiz plan zamanı ayrı ret kodu taşıyor.

## 27. tur · 13 Aralık 2026

Toplu hesap yanıtları da mevcut gzip yolunu kullanıyor. Çoklu SINGLE açılışında yalnız tam dolmuş tek girişin gerçekleşmelerini ortak sahiplik kontrolü doğruluyor. Strateji fiyatı açık emirlerle birlikte okunuyor. Son gönderim öncesi ayrı fiyat kontrolü korunuyor.

## 26. tur · 13 Aralık 2026

Web SINGLE son risk kontrolü hedef ve eşlerin basamaklarını tek güncel hesap yanıtından seçiyor. Tek eşe özel ayar sorgusu ayrımı kaldırıldı. Her rezervin kendi sembolü, nominali ve kaldıracı doğrulanıyor. Önizleme verisi gönderime taşınmıyor.

## 25. tur · 13 Aralık 2026

Fiyat, sembol ve teminat kontrollerindeki genel istisnalar ret nedenini kaybettiriyordu. Ortak doğrulamalar mevcut ön kontrol kodlarını kullanıyor. Beklenmeyen istisna metni kullanıcıya taşınmıyor.

## 24. tur · 13 Aralık 2026

İşçi sonraki turu önceden ikinci oturuma ayarlıyordu. İlk iki oturum tamamlandığında üçüncü oturum beklerken ikinci tekrar izleniyordu. Artık süre dolduğunda yarım kalan oturumdan devam ediliyor. İlk oturum bütün süreyi tek başına tüketirse sıra diğerlerine geçiyor. Yeni girişin ilk koruma önceliği korundu.

Birden fazla korumalı SINGLE aynı turda birbirinin girişini yeniden okuyordu. İşçi artık sahipliği doğrulanmış FILLED girişini aynı oturum, sembol, istemci kimliği ve yazım sayacıyla eşleştiriyor. Paylaşım turla sona eriyor. Devam eden emirlerde ve değişebilen hesap verilerinde yeni okuma sürüyor. İlk koşuda eksik engine alanı eski kayıtları bozdu. Alan yoksa paylaşım uygulanmıyor.

## 23. tur · 13 Aralık 2026

Çoklu SINGLE yönetiminde tam dolmuş korumalı giriş tek normal emirse, bağlı dolum yoksa ve korumalar hâlâ NEW ise beklenen miktar girişten çıkarılıyor. Hesap sahipliği karardan önce gerçekleşme geçmişini yeniden doğruluyor. Kısmi dolum, toparlanma ve kapanış kanıtı yolları önceki okumayı koruyor.

## 22. tur · 13 Aralık 2026

Her okumada yeniden kurulan TLS bağlantısının maliyeti VPS’te ayrıştırıldı. Doğrudan GET için aynı süre bütçesinde, aynı sunucu ve TLS bağlamındaki boş bağlantılar yeniden kullanılıyor. Yanıt verisi saklanmıyor. Proxy ve yazma yolu aynı kaldı. Bütçe bitince bağlantılar kapanıyor.

Rezerv durumu ve plan bağı tek satırdan doğrulanıyor. GRID ve eş oturum sahipliği aynı kontrolü kullanıyor. Toplu sembol ayarı zaten okunmuşsa hedef ayarı bu yanıttan seçiliyor. Eksik veya çift satır, onayda SYMBOL_SETTINGS_UNVERIFIED üretiyor. Tek sembol için bütün kaldıraç basamaklarını indirmek Demo ölçümünde daha pahalıydı.

## 21. tur · 13 Aralık 2026

Kapanışta iptal sonrası son okumanın süresi dolduğunda bot aynı turdaki iptali belirsiz sayıp hesabı durdurabiliyordu. Artık yalnızca finansal belirsizlik yoksa son GET zaman aşımı mevcut CLEANUP_REQUIRED yoluna dönüyor. Kapanış yeniden doğrulanana kadar rezerv tutuluyor.

Eski işçi izleme süresini onay bütçesinden düşerken yavaşlayan ağ aynı anda onayın maliyetini de yükseltiyordu. Korumalı ve dolmuş SINGLE oturumlarında süreyi bu turdaki en eski başarılı izleme raporuna bağladık. Oturum ve koruma önceliği aynı sorgudan çıkıyor. Çoklu izleme sembol ayarlarını hesap düzeyinde bir kez okuyor. Emir ayrıntılarının dört okuyuculu grubu oturumlar arasında paylaşılıyor. Oturum kimliği, emir türü ve her oturumun kendi rezervi ayrı kalıyor.

## 20. tur · 13 Aralık 2026

Bağımsız okumalar mevcut sınırlı okuyucu grubunda birleştirildi. Tek bağlantıda kısa aralıklı saat sorguları azaltıldı. Önceki filtreler yalnızca son sorguların birlikte başlatılmasını sağlar. Karar güncel kurallardan çıkar. Geç değişebilen koruma ve gerçekleşme bilgileri tekrar okunur. Bozuk açık emir listesi artık ORDER_COUNT_UNVERIFIED olarak gösterilir.

## 19. tur · 13 Aralık 2026

Korumalı SINGLE eşin giriş ve listelenen koruma ayrıntıları birlikte okunuyor. Hatalar ilgili emrin denetiminde ele alınıyor. Web girişinde eşin koruma kanıtı çelişirse kesin gönderilmeyen emir artık genel hata yolunda rezerv tutmuyor. Hedef boşluğu yine ayrıca doğrulanıyor. İşçi, birden fazla korumalı SINGLE varken de sağlıklı izleme turundan kalan zamanı onaya ayırabiliyor.

## 18. tur · 13 Aralık 2026

Paralel okumalar aynı adaptörün TLS ayarını kullanıyor. HTTP açıcıları ayrı. SINGLE sahiplik kontrolü aynı gözlemde aynı oturumun FILLED girişini yeniden sorgulamadan kimlik ve miktarını doğruluyor. Bekleyen emir, kısmi dolum, eş oturum ve değişebilen koruma bilgileri yeniden okunuyor.

## 17. tur · 13 Aralık 2026

İşçi ikinci SINGLE girişinden sonra ilk oturumu tekrar izlediği için yeni stop gecikiyor ve hedef sonraki tura kalabiliyordu. Yeni giriş ilk izleme turunda öne alınıyor. Diğer oturumların sırası korunuyor. Onay kaydı ve tur başındaki oturum listesi artık iki kez okunmuyor. Tek etkin SINGLE yanında ikinci SINGLE onayında, hemen izlemeye geçildiği için uyku payı peşinen düşülmüyor. Ret halinde bekleme süresi kalan tur süresine göre kısalıyor.

## 16. tur · 13 Aralık 2026

SINGLE onayında son fiyat okumasına süre kalmayabiliyordu. Aynı kontrol içinde bağımsız okumalar mevcut eşzamanlı GET yoluna taşındı. Rezerv öncesi ve gönderim öncesi veriler ayrı toplanıyor. Son anda değişen fiyat bandı, geçersiz fiyat görünümü, sembol kısıtlaması, açık emir sınırı ve eş oturum ayarları artık adlandırılmış ret üretiyor. Gönderim başlamadan kanıtlanan ret mevcut NOT_SENT akışını kullanıyor. Hedefin boşluğu doğrulanmadan rezerv çözülmüyor.

## 15. tur · 13 Aralık 2026

SINGLE izleyicisi gerçekleşmeleri okuduktan sonra hesap modu, sembol ayarı ve pozisyonları aynı grupta alıyor. Tek oturumda açık normal emirleri de bu grupta okuyor. Birden fazla oturum varsa açık emir kontrolü eşlerin ayrıntılarından sonra kalıyor. Sahiplik denetimi yalnız aynı gözlemde okunan sembolün ayarını tekrar kullanıyor. İlk koruma için ayrı okuma dalı kaldırıldı.

## 14. tur · 13 Aralık 2026

USD-M önizleme ve analiz zaten alınan accountConfig içindeki dualSidePosition alanını kullanıyor. SINGLE ve GRID izlemesinde sahiplik denetimi aynı gözlemin modunu kullanıyor. Gönderim öncesi güncel hesap kontrolü ayrı kalıyor. Eksik veya geçersiz mod ACCOUNT_MODE_UNVERIFIED, planla çelişen geçerli mod ACCOUNT_MODE_MISMATCH üretiyor.

## 13. tur · 13 Aralık 2026

Son gönderimden önce kesin olarak durdurulan giriş, eşin ön kontrol hatasına yeniden takıldığı için rezervi ve plan yerini kilitliyordu. Hedef envanterini okuyan kod açılış ve toparlanmada ortaklaştırıldı. Gönderim olmadan sonlanan girişin ardından aynı sembol yeni onayla tekrar açılabildi.

Boş geçici depodaki sahiplik reddi çalışan sistemin teşhisi değildi. VPS kayıtları önizlemede okuma kesintisi ve bilinçli stopsuz izole oturumu gösterdi. Web SINGLE girişinde bu oturumun sınırlı riskini mevcut rezervle doğruluyoruz. Aynı sembolde onaylanmış planın çakışması artık ayrı neden döndürüyor. Tek etkin SINGLE varken onay, izleme turunda kalan süreden yararlanabiliyor.

## 12. tur · 13 Aralık 2026

Hiç dolmamış LIMIT hem rezervde hem serbest bakiyeden düşülmüş emir teminatında sayılıyordu. Doğrulanmış NEW giriş mevcut çapraz teminat hesabına alındı. Sahiplik doğrulamasının tüketilmeyen üç kimlik kümesi kaldırıldı. Emir ayrıntısı ve açık liste karşılaştırmaları korunuyor.

## 11. tur · 13 Aralık 2026

İlk girişte tüm açık hesap kalemleri aynı hatayı veriyordu. Eş oturum varken bazı sahiplik hatalarında işçi gerekçeyi kaybediyordu. Mevcut ön kontrol ve sahiplik denetimi artık aynı üç açık nedeni üretiyor. Hedef sembol kontrolü her iki yolda da önce çalışıyor. Ek borsa isteği veya otomatik sahiplenme yok.

## Onuncu tur · 13 Aralık 2026

SINGLE stop reddinde tüm çağrılar aynı kanıt kaydını kullanıyordu. İkinci kayıt yolu ve kullanılmayan zamanlayıcı sınıflandırması kaldırıldı. Karar anında ve gönderimden önce güncel borsa bilgisi ayrı ayrı okunuyor. Doğrulanmış ret listesi genişletilmedi.

## Dokuzuncu tur · 13 Aralık 2026

İşçi durunca kaybolabilen ilk yanıt, girişin onayla tek bağlantısıydı. Yeni web SINGLE oturumları bu kimliği taşıyor. Kayıtlar görünümü giriş ve kapanış sonucunu bir kez hesaplıyor. İlk iş kaydı korunuyor. Otomatik modda izleyiciden düşmüş girişler için hesap yeniden okunuyor.

## Sekizinci tur · 13 Aralık 2026

Açık normal emir veya pozitif açık sonuç görüldüğünde bütün çapraz teminat mahsubu kapanıyordu. Mevcut hesapta kalan girişler kimlik ve tutarla eşleştirildi. Kâr ek kapasiteden düşüldü. İlk uygulamadaki çelişki kontrolü sağlıklı eşin yönetimini de durdurduğu için yeni işlem ön kontrolüne daraltıldı.

## Altıncı tur · 13 Aralık 2026

Kısmi LIMIT emrinin dolmayan kısmı için rezerv, seçenek alanının varlığına göre daraltılıyordu. Koruma, ilk miktar ve kesin iptal veya süre bitişi kanıtı esas alındı. GRID aynı denetimde aldığı basamakları tekrar kullanıyor. Eş sembol ayrıca doğrulanıyor. Rezerv sayımı ve ikinci defter kurulumu kaldırıldı.

## Dördüncü sadeleştirme turu · 13 Aralık 2026

Tek çapraz eşin doğrulanmış pozisyon teminatı ortak riskte iki kez isteniyordu. Aynı rezervle eşleştirme artık iki marjin türünde de kullanılıyor. Web işçisinde ayrıca ortak risk reddi sonrası AUTHORIZED kalan plan gözlendi. SINGLE doğrudan giriş onayı ilk oturumla aynı veritabanı işlemine taşındı. Reddedilen onay sembolü tutmuyor. İlk oturum yazımından sonraki kesintide de bu davranış sınandı.

## İkinci sadeleştirme turu · 13 Aralık 2026

SINGLE web ikinci girişinde doğrulanmış izole teminatın tekrar ayrılması dar bir durumda kaldırıldı. Ortak rezerv okuması ve dört gelir hesabı birleştirildi. Önizleme aynı gözlemde aynı hesap modunu tekrar istemiyor. Beş çoklu oturum testi artık hata nedenini ve yeni yazım olmadığını birlikte denetliyor.

Temiz f2ffa5c kaynağında aynı 165 grafik testi eski kaynak özetlerine takılıyordu. Sekiz kaynak özeti yeniden üretildi, 36 senaryo tekrar oynatıldı ve temiz test dizininde eksik rapor klasörü oluşturuldu. Katalog kontrolü ve harici yürütme sınırı korunuyor.

Tam tarayıcı grubu, net miktar sabitken kapanış makbuzu veya giriş iptalinin eski kalabildiğini gösterdi. Yerel sonuç değişimi otomatik modda açık biletin yeniden okunmasını tetikliyor. Başka bir komutun tamamlanması açık makbuza yetki vermez. Dolan stopun tetiklendiği ve bağlı gerçekleşme birlikte gösteriliyor.

## SINGLE ön kontrol ve kayıp yenileme · 13 Aralık 2026

f2ffa5c tabanında günlük sınır kapalıyken gelir geçmişinin giriş kararına bağımlılığı kaldırıldı. Stopsuz pozisyonun diğer girişlere etkisi ve GTX mesafe kuralı forma taşındı. Eş rezerv kaynaklı ret önizlemeye alındı. 100 toplam, 40 mevcut ve 25 ek teminat deneyinde 60 serbest kapasite birleşik zarfı karşılamıyor. Eski rezervin broker teminatıyla aynı yük olduğuna dair genel kanıt yok. Muhasebe kuralı korundu.

d9a769e bağımsız incelemesinin kayıp yanıt sırası bu hatta yeniden sınandı. Doğrudan manage çağrısından önce işçinin kullandığı okuma eklendiğinde belirsizlik kaldı. Özgün koruma niyetini kanonik kanıtla uzlaştıran yol eklendi. Önceki başarısızlıklar ve deneme kapsamı doğrulama kaydında.

## Demo kapanışı ve kabul edilen sürümün etkinleştirilmesi · 11 Aralık 2026

Kapanışın tam dolumu, yerel oturum ve rezerv uzlaştırıldı. 2a127ce etkinleştirildi. [Operasyon ve doğrulama kaydı](VERIFICATION_STATUS.md)

## SINGLE Limit girişinin izlemeye devri · 11 Aralık 2026

`521edb8` üzerinde borsada tamamlanan bir Limit girişinin onay işi ilk izleme turundaki miktar uyuşmazlığıyla incelemeye geçti. `2a127ce`, borsanın kabul ettiği web Limit girişini mevcut worker izleme turuna devreder. Aynı emrin sonraki okuması ara gerçekleşmeleri kapsıyorsa tüm gözlem yenilenir. Kimlik ve üst miktar sınırı denetimleri korunur. [Doğrulama durumu](VERIFICATION_STATUS.md)

## 521edb8 VPS aktivasyonu · 11 Aralık 2026

Kabul edilen wheel yedekten sonra d14e346 yerine etkinleştirildi. Hesap ayarları ve plan önizlemeleri gerçek VPS oturumunda doğrulandı. [Doğrulama durumu](VERIFICATION_STATUS.md)

## İşlem hesabı ve bilet içi ayar onayı · 11 Aralık 2026

`521edb8` ile sabitlenen sürüm, kısmi taslağın teorik sonuçlarını ve sunucunun lot, risk, masraf ve likidasyon senaryosunu bilette gösterir. VPS worker izinde Cross için açık gösterilen stopun analiz isteğinde kapalı taşındığı saptandı. Analiz ve ön kontrol aynı etkin koruma seçimini gönderiyor. Bilet güncel hesap ayarlarıyla farkları mevcut komut önizlemesine bağlar. Her değişikliğin ayrı onayı ve taze hesap okuması vardır. Cross için başlangıç stopu politikası sürer. [Kabul](VERIFICATION_STATUS.md)

## Canlı işlem özeti ve test saati · 11 Aralık 2026

`9d7f98b` mevcut ANALYZE_PLAN sonucunu biletin yanına taşıdı. Dar ekranda form ve özet sıralı gösterilir. `d14e346` paylaşılan iki unittest düzeneğinin doğrudan tearDown çağrısında da temizlik işlemlerini çalıştırır. Önceki düzeneğin saat yaması worker'ın sentetik monoton saatine taşındığında işlem geçmişinin bitişi oturum başlangıcından önceye düşüyordu. Sabit olumsuz koşum aynı 11 worker testini düşürdü. Düzeltmeyle aynı sıralı koşumda 19/19 geçti. İki yeni test, her iki düzeneğin süreç saatini geri yüklediğini sınar. Üretim worker'ı bu düzeltmeden etkilenmez.

Aynı kaynak VPS üzerinde etkinleştirildi. Bağımsız salt okunur denetim kapanış komutunun child emrini plan digest’i ve oturum kimliğiyle eşleştirdi. Giriş ve çıkış dolumları kalıcı kapanış kanıtındaki iki işlemle eşleşti. [Kabul](VERIFICATION_STATUS.md)

## İşlem bileti nihai kabulü · 11 Aralık 2026

Eski oturumlu bilet izleme uyarısı gösterirken VPS deposunda aktif oturum ve tutulan rezerv sayısı sıfırdı. Bilet artık aktif oturum ve worker ile ortak sağlık değerlendirmesini kullanır. Operasyon sağlığındaki ayrı dokuz terminal algo kaydı yeni projeksiyonda doğru sınıflandırıldı. Mark yaşı hesap görüntüsünden bağımsız kontrol edilir. Geç gelen sözleşme yanıtı atılır. Açık önizlemede hesap okuması sürer ve elle girilen fiyatlar korunur. SINGLE stopsuz plan, izole teminat, kapalı otomatik teminat ekleme ve masraf dahil risk bütçesi koşullarına bağlıdır.

VPS bakım tabanı ile bilet kaynağı birleştirildi. Çalışan iki aşamalı Market sapması korundu. Bağımsız kesirli referans önceki 480 girdiyi ve sabit Limit örneklerini kapsar. İlk geniş koşudaki 14 başarısızlığın ikisi eksik replay hazırlığına, 12’si tabanda yeniden üretilen kabul farklarına bağlandı. Kanonik kabulde 2.672 backend, 593 frontend, 26 dağıtım testi ve 36 replay geçti. Ek tmpfs koşumunda 2.661 geçti, 11 worker vakası başarısız oldu. Aynı arşivin standart geçici dizininde worker modülü 18/18 geçti. tmpfs farkının tetikleyicisi kesinleştirilmedi.

Çalışma kaynağı `26d69fc7672190172ed171825a46786adef56763`. Arşiv SHA-256 `67b00273ae183f290004d59321aa950574ef2a929bcb7cb631fb91e648d0a04f`. Ayrı paketleme alanlarında aynı wheel elde edildi. VPS kurulum dosyaları doğrulandı, API ve worker çalıştı, guardian etkin kaldı. Oturumlu Chrome’da BTCUSDT ile 1000WHYUSDT arasında otomatik fiyat ve hesap ayarları değişti. BTCUSDT Limit biletinde yalnız Take Profit seçilerek ön kontrol tamamlandı ve onay penceresi kapatıldı. Broker yazma yetkisi kullanılmadı.

## İşlem bileti ve izleme durumu · 10 Aralık 2026

Kaynak revizyonu `4bd8901adc6f262df67491458b2f0db7a1ce1495`, yayımlanmış Demo tabanı `5a64cbf69fe1acad2df0fb73bcabc0e909b2018e`. Geniş çalıştırmada 665 backend testi geçti. Dört GRID bant assertion’ı, değiştirilmemiş tabanın kanonik arşivinde aynı girdiler ve sonuçlarla tekrarlandı. Bu bağımsız GRID açığı inceleme dalının VPS’e dağıtımı öncesinde ele alınmalı. Kaynak arşivi üzerindeki paket, frontend ve ek işlem senaryoları ayrıca doğrulanır.

Sözleşme, Mark ve veri güncelliği biletin üstüne alındı. Worker canlılığı, son başarılı oturum izleme kaydı ve yerel operasyon sağlığı ayrı kaynaklardan okunur. Ekrandaki oturum uyarısı, en son hesap önbelleği yerine `/api/bot/status` üzerindeki anlık SQLite projeksiyonunu kullanır. Operasyon özetinde algo günlüklerine özgü terminal `FINISHED` ve `RESOLVED_FLAT` durumları tanınır. VPS karşılaştırmasında etkin sürüm dokuz tanınmayan kayıt bildirdi. Aday aynı kayıtlarda dokuz terminal `FINISHED` ve `NO_LOCAL_BLOCKER_OBSERVED` üretti.

Güncel hesap önbelleği yeniden kullanılır. Eski veya eksik kayıt aynı worker üzerinden yeni salt okunur bir snapshot talebi doğurur. Market planı elle yazılmış referans yoksa önizleme anındaki taze Mark değerini kullanır. Limit fiyatı ve grid merkezi taslakta ayrı kalır. Hesap ayarlarının taslağa aktarılması açık kullanıcı eylemidir.

SINGLE planı için etkin Stop Loss ve Take Profit bağımsız saklanır. Stop yoksa `stop: null`, hedef yoksa `targets: []` kullanılır. Stop olmadan yalnız izole marjin ve kapalı otomatik teminat ekleme ile nominal veya teminat boyutlandırması desteklenir. İlgili işçi risk sınırları izole başlangıç teminatı ve masraf rezervini değerlendirir. Take Profit kapalıysa hedef emri kurulmaz. Yerel takip stopu ilk stopu güncellediği için başlangıç stopunu gerektirir. GRID ve NEUTRAL'ın strateji gereklilikleri sürer. Sahiplik, ayrı onay, son gönderim kontrolü ve terminal uzlaştırma uygulanır.

9 Aralık 2026 Demo adayında GRID ve NEUTRAL izleme turunun yinelenen saat sorgusu kaldırıldı. NEUTRAL kapanışında üç sembol kontrolü sembol parametresiyle yapılıyor. Hesap genelinde sahiplik doğrulaması sürüyor. `8a23d0d` üzerinde ilk veya sonraki açıcı hazırlık ve yetki süreleri aynı hata olarak işlenince otomatik boşaltma görüldü. Yeni aday, gönderim sınırında gerçek giriş yetkisini ve worker hazırlığını ayrı denetliyor.

Bu tarihçe 6.4.3 sabit üretim revizyonuna kadar ürünün değişimlerini ve kapanış kararlarını izler. [Güncel kabul](VERIFICATION_STATUS.md), [mimari](PROJECT_CONTEXT.md) ve [invariantlar](ARCHITECTURE_DECISIONS.md) ayrı kanonik belgelerdir. Tarihli belgeler ve yerel `.tmp` kayıtları bağlamlarında okunur. Yerel kanıt yolları yeni klonda mevcut olmayabilir. Özgün önce/sonra ağacı eksik olduğunda doğrulanabilir birleşik kaynak, deney ve güncel davranış kaydedildi.

## İlk ürün, grafik ve terminal

- **Başlangıç, `c0b39a2`.** Yerel Python ve Binance USD‑M Demo odaklı kişisel işlem aracı. İlk ürün belgelerinde dış grafik, Pine ve webhook varsayımları vardı. Kendi grafik terminaline geçişle veri, kesin fiyat, çizim, gösterge ve alarm yaşam döngüsü uygulamanın sorumluluğu oldu. Web temelinde yerel HTTP, kalıcı çizim/çalışma alanı ve oturum oluşturuldu. v1 tarihli başlangıç kayıtları ve W1–W3 doğrulamaları korunur. [İlk hedefler](project/history/01-PROJE-VE-HEDEFLER.md) · [Grafik yön değişikliği](chart/history/19-KENDI-GRAFIK-TERMINALI-VE-GECIS.md) · [Doğrulama günlüğü](project/VALIDATION-HISTORY.md).
- **Alarm, grafik–bot ve borsa işlemleri, `dce16e3` → `4e76630` → `8604de0`.** Çizim ve göstergeler için deterministik okuma sözleşmeleri, binding, uygunluk, shadow sinyal, plan önizleme, açık onay ve izole replay geliştirildi. Emir ürünü araştırması yetenek kataloğunu bilgi yüzeyi olarak tuttu. Demo tarihsel denemeleri ayrı, sınırlı yetki ve plan bağları ile yapıldı. Yeni revizyonun kapsamlı dış kabulü açık kalır. [Grafik–bot teslimleri](integration/README.md) · [Borsa araştırması](research/crypto-bot-20261115/README.md) · [Bot geçmişi](bot/README.md).
- **Grafik etkileşimi.** 15 Kasım’da lineer ana mum alanının görünür alt kenarı sıfırın altına inerken, pozitif fiyat önkoşulu tüm araçların önizlemesini düşürüyordu. İlk çözüm aralığı aynı genişlikte yukarı taşıdı. İzole tarayıcı probunda dört yükseklikte koordinat doğrulandı ve frontend 362 geçti. Kullanıcı görünümünün zorla hareket etmesi çözümü geçersiz kıldı. Sonraki teslim işaretli lineer geometriyi destekledi, pozitif işlem fiyatı şartını ayrı tuttu. Altı native Chromium kontrolü ve reload kanıtı kaydedildi. Fiziksel B5 ve GPU ayrı. İlk deneme `git show 6d311d3:docs/chart/DRAWING-BOTTOM-FIX-20261115.md` ve `reports/drawing-bottom-*-20261115.log` altında izlenebilir. [Sonraki teslim](chart/REA-NAVIGATION-SIGNED-DRAWINGS-20261115.md).
- **Terminal, `58be4f1` ve çevresi.** Plan analitiği ile işleme alınan taslağı bağlama, emir/hesap izleme ve recovery akışları büyüdü. 22 Kasım denetiminde snapshot içinde büyük geçmiş iş sonuçlarının tekrarı, iş çevresinde seri REST uzlaştırması ve zayıf GRID/NEUTRAL önizleme bağları raporlandı. Ölçüm, kapsam ve 17 bulgunun teslim durumu ilgili kayıtlarındadır. Eski teslimdeki aktif Demo oturumu ve işçi durumu yalnız o tarihin gözlemidir. [Derin denetim](development/bot-terminal/DEEP-AUDIT-20261122.md) · [Bağımsız teyit](development/bot-terminal/ANALIZ-TEYIDI-20261122.md) · [Düzeltme takibi](development/bot-terminal/FIX-TRACKER-20261122.md) · [Teslim](development/bot-terminal/FIX-DELIVERY-20261122.md).

## 1–3 Genel denetim ve kök neden

**Amaç ve başlangıç.** Araştırma ve uçtan uca ürün teslimleri, ayrı bileşenler arasındaki finansal yetki ve kalıcı durum zincirini bütün halinde ispatlamıyordu. Genel denetim, bağımsız doğrulama ve kök neden adımları ayrıldı. Sonraki 5.1 raporu özgün bulguların 4.x karşılıklarını izler. Yerel 22 Kasım denetimleri erken terminal problemlerini somutlar, ancak her birinin resmî 1–3 aşamasıyla birebir eşdeğerliği belgelenmiş değildir.

**Bulgu ve kök neden.** Gönderim süresinin fiziksel sınırdan önce kontrol edilmesi, terminal emir ile fill uzlaştırmasının farklı yaşam döngülerinde olması, farklı süreçlerin yetkiyi ayrı görmesi ve salt okunur yüzeyin gereksiz durum/REST işine girmesi ana kümelerdi. Erken terminal denetimi, görünümden önce snapshot payload ve seri sorgu maliyetini ayırdı. [İlk analiz](development/bot-terminal/DEEP-ANALYSIS-20261117.md) · [22 Kasım incelemesi](development/bot-terminal/DEEP-AUDIT-20261122.md).

**Çözüm, doğrulama ve takip.** 4.1–4.6 kontrollü düzeltmelerine geçildi. Özgün 1–3 resmî üçlüsünün tam raporu, ayrı kaynak snapshot’ları ve tüm özgün önem dereceleri için güvenilir bir yerel zincir saptanmadı. `.tmp/51/5.1-denetim.md` izlenebilirlik tablosu ve `58be4f1` → `351a8b6` bileşik diff kullanılabilir. Her tarihsel kusurun güncel kararı sonraki aşamalar ve [takip tablosunda](VERIFICATION_STATUS.md#açık-takipler) bulunur. **Ders.** Önce gözlenen yan etkiyi ve çağrı yolunu belirle, sonra kaynak değişikliğini kanıta bağla.

## 4.1–4.6 Kontrollü düzeltmeler

Birleşik kaynak `351a8b600d69b44783c78feee878aca83f737a34`, ebeveyn `58be4f1e729d9a8936a71d24840e9de92423a521`. Alt aşamaların ayrı sabit commit’leri için bu birleşik farkı tek başına kullanma. 5.1’in iki ortamda 496 hedefli testi, 5.2’nin deneyleri ve aşağıdaki alan kaynakları ilgili sözleşmeleri destekler.

### 4.1 Emir gönderim otoritesi

**Amaç, karşı örnek ve kök neden.** Plan onayı/claim geçerliyken bekleme, broker okumaları veya saat hareketi fiziksel gönderim anındaki yetkiyi değiştirebilir. Süre denetimi yalnız mantıksal iş veya gönderim öncesi erken aşamada kaldığında sınır atlanabilir. Özgün kapanış sözleşmesinde countdown, süresi dolmuş inceleme, hesap ayarı, amend, izole margin, native trailing, seçili iptal, üç strateji/batch ile restart ve saat geri alma ayrı başlıklardı. Özgün tüm pre-fix test kayıtları bu aşama için ayrı revizyona bağlanamadı.

**Nihai çözüm ve korunan davranış.** Kalıcı deadline ve kontrollü monoton süre, REST/TLS ve emir WebSocket gönderim sınırına kadar taşınır. Commit-time kontrolü, owner ve HALT_ENTRY yeni giriş kararını yeniden sınırlar. İmza için gereken wall clock ile tüketilen süre bütçesini ayır. Kesin gönderilmemiş iş için `NOT_SENT`, geçiş sonrası belirsizlikte `UNKNOWN`, broker sonucu için ayrı kanıt tutulur. Yetkili risk azaltma ve koruma yolları kendi sözleşmeleriyle devam eder. [Deadline](../agentrader/shared/mutation_deadline.py) · [Transport](../agentrader/shared/transport.py) · [Emir WS](../agentrader/shared/ws_orders.py).

**Doğrulama ve kabul.** 5.1 izlenebilirliği kalıcı süre ve worker receipt ile yeniden başlatma sınırını yerelde doğrular. 5.4 A ve sonraki 6.3 son gönderim deneyleri kesin sıfır gönderim ve gerçek/olası gönderim ayrımını genişletti. Tarihsel 4.1 bağımsız yerel PASS, 4.2 ve 4.3 görev kayıtlarında devralındı. Boot kimliği, geçersiz saat kanıtı ve süreçler arası süre devamlılığı kapanış sözleşmesinin parçasıydı. Gerçek ağ/broker kabulü açık. **Ders.** Yerel niyet ile broker mutasyonu arasındaki son denetlenebilir eşiği koru.

### 4.2 Fill sahipliği ve finansal uzlaştırma

**Amaç ve karşı örnek.** Reverse sırasında eski kapanış ve yeni giriş aynı zamana denk gelebilir. Terminal native stop alt emrinin fill’i broker history’ye gecikebilir. Milisaniye çakışmasında eski kapanış yeni oturumun sorgusuna girdi ve yabancı fill olarak sınıflandı. Yeni broker girişi FILLED iken yerel plan NEEDS_REVIEW ve üst komut UNKNOWN kaldı. Zamanlar ayrıldığında APPLIED olabiliyordu. Saat veya broker flat görünümüyle sahiplik atama, yanlış pozisyon/rezerv sonucu üretir. 5.2’de aynı zamanlı fill kimlikleri 2 ve 3 ayrı oturumlara bağlandı. Geç fill altı günlük sınırın üzerindeyken checkpoint ilerledi. Bir ms daha eski örnekte eski checkpoint ve COMMITTED rezerv korundu, mutasyon sıfır.

**Çözüm.** Hesap, plan, oturum, emir ve gerekli child bilgisine bağlı fill miktarı, v1/v2 kapsama ve digest kontrollü checkpoint. Geçmişi sınırlı overlap ile tekrar oku ve yanlış yön, miktar, child veya kapsama boşluğunda fail-closed kal. Terminal ile finansal kapanışı ayır ve rezervi doğru pozisyon, fill ve temizlik kanıtı tamamlanınca bırak. 5.4 D, kanıtsız eski fill’i kabul etmek yerine plan/hesap bağlı inceleme teşhisi ekledi. [Geçmiş](../agentrader/bot/history_reconciliation.py) · [Sahiplik](../agentrader/bot/account_ownership.py).

**Doğrulama ve kabul.** FILL-02 v1→v2 reopen, yedi günlük boşluk reddi ve reverse sahipliği yerel kapalı. FILL-01 güvenli engel PASS, pencere dışı recovery açık. FILL-03 özgün diff kökeni açık ve güncel davranış kabul edildi. FILL-04 gerçek broker sayfalama ve AUTH-01 rotasyon Demo’da. Aşama **CONDITIONAL PASS**. Kanıt `.tmp/52/5.2-dogrulama.md` ve `.tmp/54d/5.4-D-uygulama.md`. **Ders.** Zaman yakınlığı sahiplik yerine geçemez.

### 4.3 Cancel reconciliation

**Amaç ve karşı örnek.** Kayıp DELETE yanıtı ve broker terminali ile yerel commit arasındaki süreç kesintisi, alındığı kesin olmayan komutu yeniden gönderme riski yaratır. P1-A’da emir terminale ulaştı ve yerel iptal UNKNOWN kaldı. P1-B’de eski reverse alt iptal kaydı UNKNOWN iken üst komut terminal NOT_SENT idi. Yeni sürüm terminal üst komutu uzlaştırmayınca `MONITOR_UNCERTAIN_MUTATION` tarayıcıdan devamı engelledi. Atomik alt/üst bağlantı yeni akışta 4.1’de ele alınmıştı. 4.3 eski kaydın güvenli devrini de kapsadı.

**Çözüm ve davranış.** İptal kapsamı dondurulur. Hesap ve broker emir kimliği doğrulanır. Terminal broker gözlemi `TERMINAL_OBSERVED` ile uzlaştırılır. Önceden kaydedilen teslim ve alias durumu korunur. Kesin gönderilmediği ispatlanamayan komut UNKNOWN kalabilir. Mevcut bağımsız native koruma kapsamdan dışlanır. [İptal](../agentrader/bot/cancel_commands.py) · [Journal](../agentrader/bot/order_journal.py).

**Doğrulama ve kabul.** 5.2 gerçek OS kill deneylerinde DELETE öncesi 0/0, broker kabulü sonrası 1/0, terminal kayıt sonrası 1/0 ilk/yeniden gönderim gözlendi. Üçünde rezerv COMMITTED. CANCEL-01 yerel kapalı. CANCEL-02 güncel assertion ve davranış kabul edildi, özgün diff kanıtı açık. Rotasyon ve gerçek broker terminal gecikmesi Demo koşulu. Kanıt `.tmp/52/5.2-dogrulama.md` ve `.tmp/54d/5.4-D-uygulama.md`. **Ders.** Broker terminalini teslim journal’ının geçmişini silmeden işle.

### 4.4 Fiziksel süreç sahipliği, recovery ve koruma

**Amaç, başlangıç ve karşı örnek.** Birden fazla süreç aynı SQLite durumundan yeterli yetki çıkarabiliyor veya restore sırasında eski sahip hareket edebiliyordu. İnceleme; süreç ölümü, yeniden açılış, eski generation ve farklı broker koruma yanıtlarının aynı kimlikle çelişmesi üzerinde yoğunlaştı.

**Çözüm ve revizyonlar.** Fiziksel owner lock, generation ve restore fence tek mutasyon sahibini belirler. `PREPARED` yerel niyet, `SUBMITTING` gönderim penceresi ve `NOT_SENT` kanıtlı yerel sonuç ayrılır. Guardian aynı koruma kanıtı ve sahiplik kontrolü ile onarım yapar. 4.4.17 iki broker görünümünde aynı finansal alanları karşılaştırdı. 4.4.19/R.2 eşleşmeyen alias, fiyat ve restore koruma yollarını birlikte değerlendirdi. Sonraki 6.2 turları zaman otoritesi ve Worker/Hesap görünümünü ekledi. [Owner](../agentrader/shared/execution_owner.py) · [Restore fence](../agentrader/shared/restore_fence.py) · [4.4.17 matrisi](bot/single-broker-kaniti-4417.md).

**Doğrulama ve kabul.** 5.1 subprocess, eski nesil, devralma ve restore kontrolünü yerelde geçerli buldu. `.tmp/audit-4410-kill-probe.py`, `.tmp/audit-4412-crossing-process.py`, `.tmp/audit-4416-protection-views.py` ve `.tmp/44r2-wsl.log` ilgili kanıtlardır. 4.4 tarihsel nihai bağımsız yerel PASS ve 7/7 invariant, 4.5.1 ile 4.6.1 görev kayıtlarında devralındı. LOCK-01 VPS’te açık. **Ders.** Recovery varsayım yerine kalıcı kanıttan yetki alır ve belirsiz gönderimi yinelemez.

### 4.5 Güvenlik ve operasyonel dayanıklılık

**Amaç ve karşı örnek.** API ve worker yetkilerinin, sayfa oturumu ile aktif piyasa akışının ve canlı süreç ile başarılı ilerlemenin ayrı sınırları gerekir. İlk 4.5.2-B deneyinde dört yavaş GET 20 sn, iki timeout 60,5 sn ve kuyruk yükünde oturum tur aralığı 16 sn ölçüldü.

**Çözüm.** API/worker kimlikleri ve salt okunur durum, paylaşılan inbox sözleşmesiyle ayrıldı. 4.5.2-B kontrollü testinde ortak monitor bütçesi 12 sn, 1 sn yerel tolerans, heartbeat/loop 30 sn ve oturum başarısı 90 sn sınırları kaydedildi. Feed kapasitesi ve tazeliği ayrı sinyal. Sabit bütçe broker gönderim yetkisini uzatmaz. 5.4 A, koruma işlerinin ertelenmesi ve kuyruk fairness’ini; 5.4 C restore ve HTTP/WSS oturum iptalini tamamladı. [Ölçüm](development/452b-acceptance.md) · [Readiness](../agentrader/application/worker_readiness.py) · [Oturum](../agentrader/api/session.py) · [Dağıtım](../deploy/beta/README.md).

**Doğrulama ve kabul.** İki gerçek yerel UID ve offline kurulum, pacing, timer ve feed negatif kontrolleri; `.tmp/453`, `.tmp/454`, `.tmp/452b-uid.log`. 4.5 tarihsel bağımsız yerel A–E 5/5 kabulü 4.6.1 görev kaydında devralındı. 5.1’de operasyonel uçlar kısmen açık, 5.5 R.4’te yerel PASS. Gerçek VPS ve tarihsel WSS anomalileri izlenir. **Ders.** Readiness, finansal başarının veya dış ortam kabulünün yerine geçmez.

### 4.6 Performans ve teknik borç

**Amaç ve bulgu.** Status erişimi, snapshot payload tekrarı, seri REST ve büyüyen geçmiş tablolarının maliyetini azaltmak. 22 Kasım denetiminde geçmiş komut sonuçlarının snapshot’ta tekrar seri hale getirilmesi ve seri REST zinciri deneyle ayrıldı. Tam operations envanterinin tablo büyüklüğüne duyarlılığı 5.1’de kalıyordu.

**Çözüm ve koruma.** Sınırlandırılmış veri erişimi, eski durum ve hit/miss yolu, durum/telemetri indeksleri ve snapshot ayrımı. Okuma finansal mutasyon oluşturmaz. Tam operasyon geçmişi ayrı sorgulanır. [Durum sorguları](../agentrader/application/queries.py) · [Telemetri](../agentrader/shared/operation_telemetry.py) · [Erken ölçüm ve tasarım](development/bot-terminal/DEEP-AUDIT-20261122.md).

**Doğrulama ve kabul.** `.tmp/461`, `.tmp/462a`, `.tmp/462b`, `.tmp/463` sınır, performans ve UID kayıtları; 5.1’de incelenen kapsam giderilmiş. Mevcut ölçeğin dışındaki ölçümler 6.6’ya ait. **Ders.** Snapshot’ı otorite veya tam geçmiş yerine kullanma.

## 5.1–5.6 Genel bağımsız kabul ve yayın

**Amaç ve başlangıç.** 4.x parçalarının birlikte çalışması, temiz kaynak kurulumu ve test zinciri doğrulandı. 5.1 496 hedefli testte geçmesine rağmen beş bulgu kaydetti. 5.2 bağımsız deneyleri ve 5.3 sekiz ölçütlü kabul matrisi, finansal ve operasyonel sorunları paket/oturum sorunlarından ayırdı. Kaynaklar `.tmp/51/5.1-denetim.md`, `.tmp/52/5.2-dogrulama.md`, `.tmp/53/5.3-kabul-sozlesmesi.md`.

| Bulgu ve önceki sonuç | Kök neden ve uygulanan çözüm | Korunan koşul ve doğrulama |
| --- | --- | --- |
| 51-01 · P1 · Kesin olarak stop POST gönderilmeden monitor bütçesi bitti; kalıcı pause onarımı engelledi. | Kesin no-send bütçe ertelemesi ile broker belirsizliği aynı recovery sonucuna gidiyordu. 5.4 A ayrı geçici koruma bütçesi durumu getirdi. | Kayıp yanıt ve gerçek UNKNOWN yine engel. Güvenli stop/hedef ve risk azaltma, gerçek worker restart ve sıfır/tek POST kontrolleri. |
| 51-02 · P2 · Temiz arşiv wheel’i yetenek kataloğunu taşımadı. | Katalog göz ardı edilen yerel girdiye bağlıydı. 5.4 B kanonik dar paket yolu ve gerekli replay girdileriyle temiz build sağladı. | İki offline kurulum, paket dışı CLI/HTTP, eksik hash negatifleri. Katalog broker yazma yetkisi vermez. |
| 51-03 · P2 · Uzun kuyruk işleri monitor’ün adil ilerlemesini bozdu. | Dış iş ve monitor zaman sınırları bütün çağrı zincirine tutarlı taşınmıyordu. 5.4 A ortak bütçe kontrollerini yaydı. | Timer, rate governor ve gerçek hata yolları. Kontrollü gecikme ölçümleri ve ayrı readiness. |
| 51-04 · P2 · Restore sonrası eski HTTP/WSS oturum kimliği yaşayabiliyordu. | Restore edilmiş uygulama DB’si tarayıcı oturumlarını geri getiriyordu. 5.4 C hedef kopyadaki oturumları transaction içinde iptal etti. | Restore fence, finansal DB ayrımı, yeni eşleştirme ve eski cookie reddi; DB/yayın hata yolları. |
| 51-05 · P3 · Sessiz WSS’te logout/expiry ve erken 1008. | Aktif feed ve oturum kontrol yaşam döngüsü ayrıldı. Süreli session revalidation ve güvenli kapanış eklendi. R.1 tanı kodları timeout, DB, iptal ve istemci ayrımını açtı. | Sessiz logout/expiry/restore/DB hatası yaklaşık 2 sn içinde kapanır. Sağlıklı cookie/bearer ve uygun yük korunur. Eski erken 1008’in tam kökeni açık. |

**İlk kabul ve düzeltme turları.** 5.4 D fill/cancel takiplerini topladı. İlk 5.5 iki ortamda 2203/2203 ile yine de FAIL verdi. README’deki unittest yolu pytest autouse yetki fixture’ını yüklemiyordu, temiz frontend build ignored Decimal referans girdisini üretmiyordu, WSS erken kapanış kanıtı eksikti. R.1 pytest ve açık üretici sırasını bağladı, WSS tanılarını ekledi. R.2–R.3’te ardışık testte WSS tanısının stderr’e yazılıp caplog’a ulaşmaması, Uvicorn fixture’ının süreç genelinde logger propagation’ı kapatmasına bağlandı. Dar fixture izolasyonu, gerçek HTTP ve mevcut assertion’ları korudu. ChartBot süreç sonlandırma/temizlik sırası da ayrı doğrulandı. R.4 Windows/WSL tam 2206/2206, reliability 306/306, güvenlik 83/83 ve iki yönlü sıra/hata kontrolüyle bağımsız PASS. İlk kayıtlar `.tmp/55`, `.tmp/55r1`–`.tmp/55r4` altında.

**5.6 neden gerekti.** 5.5 sabit kaynakta paket oluşturulabiliyordu, ancak manifestteki Decimal gösterge üreticisi doğrulayıcının izinli kaynak sözleşmesine girmedi ve `SOURCE_PATH_NOT_ALLOWED` üretti. Manifest üreticisi, çalıştırıcı ve doğrulayıcı ortak kesin yol sabitine bağlandı. Eksik, hash’i değişmiş, komşu, traversal veya kök dışı yol reddedilir. Kilitli Linux, iki temiz build, offline kurulum ve iki UID yerel kabulü geçti. Commit epoch’ı ile ZIP metadata ve içerik/RECORD karşılaştırması ayrı kaydedildi. Satır sonu dönüşümü ve çalışma ağacı/kanonik arşiv iki envanter olarak izlendi. Kanıt `.tmp/55freeze`, `.tmp/56`, `.tmp/56freeze`.

**Kabul ve ders.** 5 ve 5.6 revizyonları, wheel ve regresyon kökeni [doğrulama kaydında](VERIFICATION_STATUS.md#sabit-zincir-ve-kabul-kökeni). 4.2 koşullu ve dış kabul açık. Temiz build’in bütün gerekli girdilerini üret ve doğrula. Test fixture’ı süreç genelindeki durumu sonraki vakalara taşımamalı.

## 6.1 Grafik motoru

**Amaç ve başlangıç.** Canlı/kapalı mum, gösterge ve alarm aritmetiği, çizim geometrisi ve grafik–bot etkisi bağımsız denetlendi. 6.1 iki P1 ve bir P2 gözledi. Aynı açık mumun kümülatif monotonluğu tam denetlenmedi, yanlış OHLC/VWAP güvenilir sayıldı ve 108 temasını bastırabildi. Float→Decimal dönüşümü exact alarm sınırında yanlış olay tüketti. Ham fiyat OLS, log viewport projeksiyonunda dış bant geometrisini bozdu. `.tmp/61/6.1-grafik-uzmanlik-denetimi.md`.

| Tur | Karşı örnek, neden ve çözüm |
| --- | --- |
| 6.1.1 → 6.1.2 | Mum, exact alarm ve log projeksiyonun özgün üç örneği ele alındı. Tam regresyonda çağrı sözleşmesi uyumsuzluğu, geçerli EMA’da yanlış kalıcı tetik ve ince tick’te çizim kaybı kaldı. |
| R.1 → R.2 | Mum alanları/cursor/sağlık, ortak alarm aritmetiği ve sınırlı native log projeksiyonu genişletildi. R.2’de WebSocket’te bilinen tepe REST’te geriledi, geçerli EMA kesişimi alarm kaydına düşmedi, geniş ve ince tick’li viewport çizgi, hit alanı ve dolguyu kaybetti. |
| R.3 → R.4 | REST/WS otoritesi, interval/kesinleştirme ve checkpoint, parametrik log kesit ele alındı. Alarm 7/7 ilk gerçek bar-close ve intrabar kontrolleri, log 240 vaka/226 görünür sonuç geçti. Bellekte kabul edilen 122 tepe henüz diske yazılmadan yeniden oluşturulan feed, REST 117 ve WSS 118 ile gerileyip gerçek 120 temasını kaçırdı. |
| R.5 → R.6 | Tek kalıcı mum otoritesi ve yayın öncesi yazım. Önceki tepe düşemez. Commit öncesi hata ve sonrası ayrı süreç kesintisi test edildi. REST 117 ve WSS 118 reddedildi, 122 korundu, 120 TOUCH oluştu. Windows SQLite fixture yaşam döngüsü ayrıca ele alındı. |

**Korunan davranış ve kabul.** STALE sırasında alarm/shadow bastırma, geçmiş sinyal üretmeme, ilk güvenli kapanışta tek alarm, finansal kapılar, çizgi/projeksiyon tutarlılığı. R.6 bağımsız PASS: 9291 sayısal çıktı ve 240 log viewport kanıtı yeniden bağlandı, taze odak ve 120 finansal koruma iki platformda geçti. 6.1.3 19 dosyayı sabitledi. Taze replay semantik olarak 36/36, üretilen fixture kimliği ve bağlı hash’ler nedeniyle byte karşılaştırması ayrı tutuldu. Kanıt `.tmp/611`, `.tmp/612`, `.tmp/612r1`–`.tmp/612r6`, `.tmp/613`. Fiziksel tarayıcı, gerçek GPU ve tarihsel fixture takipleri açık. **Ders.** Doğrulanmış durumu commit’ten önce yayımlama, yaklaşık sayıyı exact alarmın kesin kararı olarak kullanma.

## 6.2 Finansal matematik

**Amaç ve başlangıç.** Plan hesabı, emir parametresi, portföy rezervi ve gerçekleşme sonrası kapanışın aynı finansal kurallara dayanması sınandı. 6.2 denetiminde dört P1: SHORT stop ücretinin iki ayağından biri yanlış nominale bağlı, izole likidasyon kökü yanlış bakım bracket’ında, GRID 4 birim kapanışta MARKET tavanı 2, fiyat alanı kaldırılan `priceMatch` emri yerel bütçeyi garanti etmiyor. Sayısal karşı örnekler `.tmp/finance-6.2/6.2-finansal-matematik-denetimi.md` içindedir. Örneğin `1,04 × 102 = 106,08` varsayımsal gerçekleşme 105 bütçeyi aşar. Doğrulanan yerel olgu, tavan taşımayan emrin kapıdan geçmesidir.

**6.2.1 çözümü ve koruma.** Giriş ve stop ücretleri ayrı fiyatla ortak hesaplandı. İzole likidasyon kökü kendi nominal basamağı ve `cum` ile, teminat azaltma aynı denklemle kontrol edildi. GRID uzlaşmadan sonra geçerli lot parçasını seçti. Risk artırıcı sınırsız `priceMatch` derleme ve son gönderimde `PRICE_MATCH_UNBOUNDED` ile reddedildi. Açık LIMIT, izinli risk azaltma ve önceki oturum uzlaştırması korundu. F05 (P2) ortak LOT/MARKET kesişimiyle plan/runtime hedeflerini birleştirdi. Bölünemeyen kısmi dolum native stop ve son hedef yolunda kalır. F06 (P2) sunucu yürütmesinde ofseti düzeltti. 0,01 köken ve 0,02 tick ile sunucuda geçerli olan 100,01 tarayıcı ön doğrulamasında reddedilebiliyor. F07 (P2) izole hesapta kaybolan `cum` değerini doğru basamağa taşıdı. F08 (P2) cross ihtiyat modeli, sentetik eşzamanlı hedge örneğinde güvenli ret veriyor ve broker paritesi açık. F09 (P3) 100,01 tam lotun hemen altındaki bütçeyi kesin bölme ve son bütçe kontrolüyle reddetti.

| Tur | Karşı örnek, kök neden, düzeltme veya bağımsız karar |
| --- | --- |
| 6.2.2 | A/B/D geçti. GRID 4/2 geçti, fakat manuel SINGLE tek emir kullandı ve NEUTRAL minimum altı LONG, kapatılabilir SHORT’u engelledi. Kalan miktar ve engel operatör görünümünde eksikti. C/E FAIL. |
| R.1 → R.2 | Ortak lot kapasitesi, otomatik ve manuel SINGLE eşdeğerliği ve NEUTRAL taraf bazlı kapanış. 0,0007/0,0004 SINGLE iki parça. 0,0002 LONG ve −0,0008 SHORT, minimum 0,0005 iken SHORT kapandı ve rezerv korundu. R.2, tek emir tavanına uymayan REVERSE’ın önce kaynak DELETE yapabildiğini ve NEUTRAL yerel niyetini broker koruması olarak gösterebildiğini doğruladı. |
| R.3 → R.4 | REVERSE önizleme/onayda lot ve yetkiyi ilk mutasyondan önce denetledi. Kaynak iptali yarışında yeni fill kapasitesi tekrar kontrol edildi. R.4’te 0,0005 > 0,0003 örneği 0 DELETE/0 POST; iptal sırasında 0,0007 dolum örneği 1 DELETE/0 POST. Ancak çelişkili korumalar aktif gösterildi ve belirsiz SINGLE trailing niyeti görünümden kayboldu. |
| R.5 → R.6 | Ayrıntı/açık liste koruma görünümü, yerel niyet ve gözlem ortak `OrderEvidence` kullandı. R.6, önceden aktif trailing için `reduceOnly` çelişkisinin worker yolundan Hesap görünümüne taşınmadığını gösterdi. Bir dal başarı zamanı yazdı, diğeri özgün kimlik ve nedeni kaybetti. |
| R.7 → R.8 | `SESSION_REVIEW_REQUIRED`, `DETAIL`/`OPEN_LIST`, kimlik ve önceki başarı zamanı korundu. R.8, daha yeni kalıcı çelişkiden sonra eski ama uyumlu iki broker kaydının pause’u silebildiğini gösterdi. Recovery yalnız teslim zamanına bakıyordu. |
| R.9 → R.10 | Aynı emir, sembol ve taraf için kapsamlı kalıcı çelişki zamanı otorite oldu. `updateTime` broker revizyonunu, yerel gözlem zamanı teşhisi taşır. T+200 çelişkisinden sonra T+100 ve eşit/ters kayıtlar ret. Yeni tutarlı kayıtla pozitif recovery, restart ve SQLite kopyası geçer. Worker, giriş engeli ve Hesap aynı kanıtı taşıdı. A–G bağımsız PASS. |

**6.2.3 ve R.1.** İlk ön kontrol index’e yazmadan durdu. R.10 çalışma ağacı 1119/1119 eşleşse de kanonik Git projeksiyonunda liste dışı 351 dosyanın CRLF/LF farkı nedeniyle yalnız 768/1119 tam eşleşti. Bu 351 yolun ebeveyn blob’ları korundu. R.1 iki ayrı envanter ve 41 onaylı dosyanın kesin byte kontrolüyle 1119 kanonik kaynak, iki kilitli temiz Linux build, yeni epoch ve aynı epoch kontrolü ile CRLF/LF ve ZIP zaman alanlarını ölçtü. Seçili yayın ve bakım 42/42. Resmî yerel doğrulama negatif stale kontrolden geçti. `.tmp/finance-6.2.1`, `.tmp/finance-6.2.2`, `.tmp/finance-6.2.2-r1`–`r10`, `.tmp/623` ve `.tmp/623-r1` raporları. Cross, min lot altı, gerçek broker sırası ve tarihsel anomaliler açık. **Ders.** Broker korumasının kimliği, finansal içeriği, tutarlılığı ve zaman otoritesi birlikte doğrulanmalı.

## 6.3 Trading stratejileri

**Amaç, başlangıç ve bulgu.** SINGLE, GRID ve NEUTRAL kararları normal ve uç olay dizileriyle değerlendirildi. Üç P1 çıktı. F-01 GRID seçimde bandı denetleyip tekli/toplu son gönderimde dış bantta açılış yaptı. F-02 eski mark üç stratejide geçici veri engelinden kalıcı pause ve hesap HALT üretti. F-03 NEUTRAL normal bant kaybını global stop olarak yorumlayıp karşı taraf için piyasa kapanışına girdi. P0 gözlenmedi. `.tmp/strategy-6.3/6.3-strateji-denetimi.md`.

| Tur | Karşı örnek, kök neden ve çözüm |
| --- | --- |
| 6.3.1 → 6.3.2 | Ortak mark sırası/tazelik, GRID tekli/batch bant kararı, NEUTRAL olağan bant ve global stop ayrımı. Özgün altı vaka geçti. Bağımsız 6.3.2’de GRID stopu son filtre okumasında kayboldu ve yine açıcı POST çıktı. SINGLE terminali stale/sıra dışı mark veya baseline sırasında yeni UNKNOWN ile pause’u yanlış sildi. |
| R.1 → R.2 | Son fiyat/filtre ve koruma otoritesini aynı tekli/toplu zincirde topla. Kaybolan stopta sıfır gönderim, geçerli pozitif GRID. Terminal taze mark ve yeni finansal engelleri denetledi. Beş önceki karşı örnek geçti. R.2 GRID eski watermark’ı yeni recovery turuna taşıyıp child çözülmeden pause’u kaldırdı. F-01 ve F-03 bağımsız PASS, F-02 FAIL. |
| R.3 → R.4 | Mevcut turdan geçerli mark ve ayrı uzlaştırma tamamlanması beklenir. GRID’in hatalı resume’u `MONITOR_RECONCILIATION_REQUIRED` ile durdu. R.4, NEUTRAL erken koruma emekliliği dönüşünün child kimliği olmayan `FINISHED` kardeş korumayı atladığını gösterdi. `TRIGGERING` kontrolü tek başına yetmedi. |
| R.5 → R.6 | Ortak conditional kümesi `TRIGGERING`, `TRIGGERED` ve `FINISHED` için ilgili child, durum ve fill kanıtını arar. `NEW` geçerli emeklilik pozitif kontrolüdür. Eksik child, okunamayan child, eksik/yanlış taraf fill, yeni HALT ve servis durdurma kaydı pause’u kaldırmadı. Oturum ve rezerv bütünlüğü sürdü. F-02 ve bütün 6.3 bağımsız PASS. |

**Deney kapsamı.** Özgün denetimde SINGLE iki yön ve 160 fiyat dizisinde 3840 olay ve 7 kat ölçekli karşılıklarını sınadı. GRID ters fill sırası ve gap, NEUTRAL iki taraf fill sırası ve tek taraf flat, ayrı restart ve kayıp yanıt kontrolleri içerildi. Negatif deneyler ile geçerli iç bant ve global stop pozitifleri aynı kayıt dizisinde tutuldu.

**Nihai ürün sınırı ve doğrulama.** Tekli/batch aynı strateji giriş kuralları ve son kontrol. Broker stop okumasıyla POST arasında atomiklik yoktur. `UNKNOWN`, kısmi gerçekleşme, kayıp yanıt, terminal child ve rezerv için ortak finansal invariantlar geçerlidir. NEUTRAL olağan bant dışı giriş engeli, gerçek global stop ve mevcut koruma farklı kararlardır. R.6 iki ortamda 468 odaklı ve üç bağımsız terminal deneyi. R.5 tam ve frontend kanıtı kaynak/ortam eşleşmesiyle kullanıldı. `.tmp/strategy-6.3.1`, `.tmp/strategy-6.3.2`, `.tmp/strategy-6.3.2-r1`–`r6`.

**6.3.3 kaynak sabitlemesi.** 18 onaylı dosya, 1122 kanonik kaynak ve iki eş wheel. 350 diğer çalışma ağacı/arşiv farkı CRLF/LF idi. Önceki aday ve sabit kaynak karşılaştırmasında dört wheel Python üyesi yalnız satır sonuyla ayrıştı. Ayrı epoch deneyi, ZIP zaman damgası ve external_attr mod farklarını sınıflandırdı. Önceki ham index hash değişiminin kesin kökeni doğrulanmadı, index blob/mod karşılaştırması eşleşti. 513/513 taze odaklı iki ortam ve 36/36 taze replay, resmî yerel yayın ve negatif stale kanıt. `.tmp/633/6.3.3-sabit-revizyon-raporu.md`. Gerçek broker, VPS, zamanlama ve UI koşulları [açık takiplerde](VERIFICATION_STATUS.md#açık-takipler). **Ders.** Recovery için kanıtın varlığı kadar bağlı olduğu süreç, tur, emir ve finansal kapsam da önemlidir.

## 6.3.4 Teknik proje hafızası

6.3.4 dokümantasyon konsolidasyonu tamamlandı. İlk ürün kararları, uzmanlık denetimlerinin karşı örnekleri, revizyon zinciri ve açık takipler kanonik belgelere aktarıldı. AI oturumları AGENTS.md ve orada belirtilen kanonik belgelerle başlar. Eski planlar, tarihli kanıtlar ve eksik tarihsel kaynak sınırları kendi bağlamında korunur.

6.4 Backend mimarisi denetimi bu dokümantasyon ve 6.3.3 üretim kabulüyle başladı.

## 6.4 Backend mimarisi

**Denetim.** 6.4, API, kuyruk, worker, guardian, kalıcılık ve karar otoritesini kaynak ve sentetik deneyler üzerinden inceledi. B64-01 ve B64-02 P1, B64-03 ve B64-04 P2, B64-05 P3 olarak doğrulandı. P0 gözlenmedi. Grafik önizleme ve terminalin risk profili ayrımı B64-03, eski sağlık kabiliyeti etiketi B64-05 olarak açık kaldı. Kanıt kökü `.tmp/backend-6.4`.

| Tur | Karşı örnek, kök neden ve çözüm |
| --- | --- |
| 6.4.1 · B64-01 | SQLite yazım kilidi domain işi tamamlandıktan sonra sonuç transaction’ını kesti. Worker sonucu bellekte kaybetti. Sonraki iş tamamlandı, önceki RUNNING kaldı ve 30 saniye sonrasında readiness’i engelledi. Sonuç ve claim kimliği tek bekleyen kayıtla aynı worker’da tutulur. Sonuç, hash, timing ve outcome koşullu transaction ile yazılır. Lock çözülünce yalnız yazım yinelenir. |
| 6.4.1 · B64-02 ve B64-04 | Yalnız readiness INSERT arızası işle aynı hata sınırını paylaşınca sağlıklı CONTEXT kuyruğa takıldı. Readiness yetkisi başarılı commit sonrasında kuruldu, yazım hatası önceki proof’u geçersiz bıraktı ve güvenli işler kendi kapılarıyla ilerledi. Yeni risk engellendi. HTTP sayı taşması ve sonlu olmayan girdiler için 422 ve sıfır kuyruk yazımı doğrulandı. |
| 6.4.2 · Bağımsız FAIL, B64-06 | Özgün SQLite yazım arızası kapanmıştı. HTTP 202 ile alınan liste biçimindeki GRID alanı, claim sonrası derleyicide AttributeError üretti. Exception dış döngüye ulaştı ve tamamlanma kaydı hiç oluşmadı. Sonraki CONTEXT başarılı olsa da yaşlı RUNNING yeni risk hazırlığını bloke etti. B64-02 ve sayı doğrulaması bu kabulde bağımsız PASS aldı. |
| 6.4.2 R.1 · Ortak sonuçlandırma | Derleyici tüketilen iç şekilleri alan erişiminden önce doğrular. Olağan exception aynı claim bağlı sonuç sınırına ulaşır. Olası finansal etkiden sonra belirsizlik NEEDS_REVIEW ve mevcut domain journal’da kalır. İlk turdaki geniş sınıflandırma salt okunur recovery retlerini değiştirdi. İkinci tur hata tipini iç helper’da dönüştürünce doğrudan koruma assertion’ları bozuldu. Son çözüm yalnız terminal CONFIRM’in salt okunur RESUME_MONITOR yolunda beklenen ret kodunu korudu. Doğrudan recovery hata tipleri ve test assertion’ları korundu. |
| 6.4.2 R.2 · Nihai bağımsız PASS | Hatalı GRID, HTTP 202 ve gerçek RUNNING sonrasında FAILED / INVALID_GRID_INTERVALS oldu. Geçerli GRID ve takip eden CONTEXT tamamlandı. Gerçek 30 saniye eşiği sonrasında eski iş yeni risk hazırlığını engellemedi. Tekrarlanan SQLite lock, commit sonrası okuma arızası ve stale finalizer kontrolü geçti. Child kesintisinde NEEDS_REVIEW, domain UNKNOWN ve manuel HALT korundu. Bir önceki sentetik gönderimin ardından ek gönderim sıfır. İki ortamda 10/10 bağımsız ve 331/331 taze hedefli test. |

**6.4.3 kaynak sabitlemesi.** Altı onaylı dosya `3434dd1bcab6b564c51d461dfcab052abcf33e00` revizyonunda sabitlendi. Ebeveyn `b2a933ec6c01dd415c0d87a21b7496cfffd29141`. Kanonik 1128 dosya R.2 projeksiyonuyla eşleşti. Temiz build wheel’i, resmî yerel yayın ve test kökeni [doğrulama kaydında](VERIFICATION_STATUS.md). Teknik belge güncellemesi ayrı teslimdir. R.2 ilk Windows fixture sıralama hatası, WinError 32 ve dış ortam koşulları kanıtlarıyla açık takipte kaldı.

**Mühendislik dersi.** İş sonucu üretimi, domain teslim kanıtı ve sonuç commit’i ayrı otoritelerdir. Olağan exception da claim’e bağlı tamamlanma kaydı üretmelidir. Başarısız proof yazımı risk yetkisini kapatırken güvenli işlerin kendi kontrollerinden geçmesine izin verir. [İşçi](../agentrader/application/bot_worker.py) · [Inbox](../agentrader/application/bot_inbox.py) · [Readiness](../agentrader/application/worker_readiness.py)

## 6.5 Frontend ve kullanıcı deneyimi

**Başlangıç.** Üretim `3434dd1bcab6b564c51d461dfcab052abcf33e00` ve kanonik belge `c4f479a5d75f08c424143c87fbe9b2814464986c`. 6.5 denetimi iki P1 ve dört P2 bulgusu üretti. Grafik ve işlem terminali için fiziksel cihaz koşulları dış kabulde kaldı. Kanıt kökleri `.tmp/frontend-6.5/` ve `.tmp/frontend-6.5.1/`.

| Bulgu | Özgün davranış ve kabul edilen çözüm |
| --- | --- |
| F65-01 · P1 | Tek worker kapısı readiness kaydı arızasında hesap okumayı ve risk azaltma ön kontrolünü engelliyordu. Okuma, yeni risk ve koruma kabiliyetleri ayrıldı. Artırım kapalıyken izinli azaltmanın ön kontrolü ve okuma ilerler. |
| F65-02 · P1 | UNKNOWN ve NOT_SENT aynı kesin başarısızlık etiketiyle görünüyordu. Ortak sonuç etiketleri ve hash doğrulamalı iş özeti bilinmeyen teslimi, kesin gönderilmeyeni ve reddi ayırıyor. |
| F65-03 · P2 | Sıfır kökenli tick geçerli offset fiyatı reddediyordu. Tam ve kompakt panel aynı broker minimum, maksimum ve adımı tüketir. Ortak taslak doğrulaması exact sıralamayı, plan şemasını ve NEUTRAL aritmetik merkezini aynı şekilde uygular. Açık mark aktarımı dışında fiyat metni değişmez. |
| F65-04 · P2 | Oturum kapanınca gecikmiş iş yanıtı review’u yeniden açabiliyordu. Geçerli oturum ve yüzey nesli, abort ve geç yanıt denetimleri state yazımını ve onayı sınırlar. |
| F65-05 · P2 | Escape kapanışta odağı BODY’ye bırakıyordu. Modal açıcı etkileşim sırasında saklanır. Kapanışta geçerli açıcı, üst modal veya terminal yüzeyi kullanılır. |
| F65-06 · P2 | Eksik iş zarfı ve eksik hesap snapshot’ı uygulama kabuğunu düşürüyordu. İş özeti ile hesap snapshot’ı kendi sınırlarında doğrulanır. Cache ve worker aynı snapshot doğrulayıcısını kullanır. Kısmi veri izole edilir, sahte sıfır gösterilmez, gezinme ve Kayıtlar çalışır, sonraki geçerli veri toparlar. |

| Tur | Karşı örnek ve sonuç |
| --- | --- |
| 6.5.1 → 6.5.2 | Özgün altı tekrar adayda geçti. Bağımsız 6.5.2, ince SINGLE fiyatları yuvarlayan iki karşılaştırmayı ve cache/worker snapshot’ındaki eksik koleksiyon sorununu buldu. F65-03 ve F65-06 açık kaldı. |
| R.1 → R.2 | R.1, exact karşılaştırmayı genişletti ve ortak snapshot runtime doğrulamasını ekledi. R.2 iki snapshot taşıması, toparlanma ve geç oturum cevabında F65-06’yı kapattı. Modelden geçen GRID ve NEUTRAL fiyatları formdaki ayrı Number karşılaştırmalarında reddedildi. |
| R.3 → R.4 | R.3 alan hata ve model sonucunu ortak exact doğrulamaya bağladı. Formun ayrı fiyat ilişkisi kuralları, ikinci preview denetimi ve yinelenen ilk hedef filtre kontrolü çıkarıldı. R.4 bu düzeltmeyi doğruladı. Gerçek NEUTRAL derleyicisinin kabul ettiği aritmetik merkez frontend’de reddedildi. Broker filtresinden geçen plan şeması dışı 45 karakter fiyat da gönderildi. F65-03 bağımsız FAIL kaldı. |
| R.5 → R.6 | R.5, NEUTRAL aritmetiğinde backend’in 28 basamaklı yarım-çift işlem sırasını izledi ve birleşen seviyeleri reddetti. Ortak girişte 40 karakter ve adjusted exponent −18…+18 sınırı uygulandı. Backend sözleşmesi korundu. R.6 özgün karşı örnekleri iki yüzeyde yeniden üretti, adayda kapanışı doğruladı ve 6.5 nihai bağımsız yerel PASS verdi. |

**Kanıt ve sabitleme.** R.6 gerçek Chromium tam/kompakt terminalde 14 HTTP payload’ını üç üretim derleyicisinde yeniden çalıştırdı. 1.121 aritmetik etiketin backend kökeni ve 1.064 ayrı yeni girdi ile 78 alan kontrolü doğrulandı. Sabit üretim `7baaf507f8ffd2fe072bd9f1e6fc74895215e39f` ve 1130 kanonik yol. Wheel SHA-256 `1ad246d24efe027d3e8bf8f09ec7b923229d60d55818cbace3530fe7950bc6eb`. Taze 573 frontend testi ve iki koruma entegrasyonu, 232 eş wheel üyesi ve RECORD ile resmi yerel yayın kapısı doğrulandı. Kanıtlar `.tmp/frontend-6.5.2-r6/6.5.2-R.6-bagimsiz-kabul.md` ve `.tmp/frontend-6.5.3/6.5.3-sabit-revizyon-raporu.md` altında.

## 6.6 performans ve kaynak kullanımı

### Ölçüm profili ve bulgular

6.6, 6.5.3 sabit üretiminden başlayan tek hesaplık yerel denetimdi. Kilitli Ubuntu 24.04 WSL'de geçici SQLite, sentetik broker ve loopback kullanıldı. API, worker ve guardian 64,6 saniyelik birleşik yükte bir çekirdeğin yaklaşık %4,6'sını ve ortak sayfalar dahil yaklaşık 154 MiB toplam tepe RSS kullandı. 31 CONTEXT işinde kalıcı kuyruk bekleyişi p95 1,02 sn, iş süresi p95 54,65 ms ve loopback health p95 9,93 ms oldu. 301 mum okuması 0,77–0,83 ms p95, 4.001 mum okuması 9,28–10,85 ms p95 verdi. Cache kapalı ilk grafik yaklaşık 900 kB JS/CSS taşıdı. Ayrı 66,1 saniyelik ağır Chromium ölçümü yerel tarayıcı yükünü örnekledi. Bu pencereler saatler veya günler boyunca kaynak eğilimi hükmü vermek için kısa. Ham ölçümler yerel `.tmp/performance-6.6/` altında.

| Bulgu | Kök neden ve kabul edilmiş değişiklik |
| --- | --- |
| B66-01 · P2 | Readiness OR sorgusu tamamlanmış geçmişi de tarıyordu. 50.000 tamamlanmış işte ilk p95 37,44 ms. PENDING için owner/state/created_at, RUNNING için owner/state aralığı mevcut `app_bot_queue` indeksinde ayrı sorgulanır. Yeni indeks veya migration yok. 6.6.1 eş fixture'da 27,33 → 0,65 ms p95, bağımsız 6.6.2 koşumu açık iş yokken 19,73 → 0,49 ms p95. 30 saniye eşiği, owner, kilit arızasında güvenli ret ve claim bağlı sonuçlandırma korundu. |
| B66-02 · P2 | Zamanlanmış tam SQLite yedekleri sınırsız birikiyordu. Birleşik doğrulama sonrasında en yeni yedi yönetilen set, 2 GiB disk hedefi ve kota baskısında iki doğrulanmış kurtarma noktasının önceliği uygulanır. Pin, ilgisiz veya doğrulanamayan setler otomatik temizleme dışında kalır. |
| B66-03 · P3 | İlk grafik açılışı gizli bot ağacını mount ediyor ve iki terminal parçasını indiriyordu. Tam veya kompakt terminalin ilk kullanımı mount'u tetikler. Bağımsız Chromium ölçümünde ilk JS/CSS 10 → 8 istek ve 899.988 → 798.954 bayt. Doğrudan terminal rotası, ilk açılış ve Bot → Grafik → Bot sekme durumu korundu. |

### Yerel yayın ve yedek kurtarma otoritesi

6.6.1-R.1 yayın engeli, SQLite authorizer'ın sorgu derlenirken her `result` sütun referansını görmesiyle oluştu. Eski test, satır düzeyinde gövdeye erişim olmasa da koşullu sorguyu reddediyordu. Test tek bağlantı ve tek SELECT, yasak `payload`, başarılı veya ilgisiz hatada gövdeye erişmeme ve yalnız sınırlı exchange hatasında en çok 4.096 karakterlik hash doğrulamalı teslim tanısı sözleşmesini ölçer. Üretim sorgusu ve özet yanıtı aynı kaldı. Payload seçimi, sınırı kaldırma ve tanıyı düşürme olumsuz kontrolleri testi başarısız kıldı.

6.6.2 A, C ve D için bağımsız PASS verdi. B66-04 yüzünden genel sonuç FAIL idi. R.1 öncesinde boş WAL ve SHM taşıyan eski geçerli setler saklama ve zorunlu rol hesabına alınmıyordu. Ortak doğrulama, boş WAL ve doğrulanmış ana SQLite dosyasına eşlik eden SHM önbelleğini tanır. Sekiz eski set üzerine bir yeni set oluşturulduğunda toplam yediye indi ve iki biçim de restore edildi. Hash dışı dolu WAL ve rollback journal reddedilir.

R.2, mevcut set okumasındaki gerçek EACCES ve tek seferlik EIO'nun market rolünü düşürüp eksik yeni sete kurtarma otoritesi verebildiğini gösterdi. R.3, aynı süreç kilidi içinde `latest.json` ve seçtiği set doğrulanmadan yayın ve saklama temizliğini durdurur. Okuma düzelse bile eksik kaynakla yayın reddedilir. Tam kaynakla doğrulanmış set atomik olarak yayımlanır. Sağlık komutu ortak işaretçi okuyucusunu kullanır. Kalıcı bozulmada operatör doğrulanmış bir kurtarma noktası seçer.

R.4 iki hata karşı örneğini, yayın ve temizlik sırasında eşzamanlı yedekleme ve restore reddini, beş süreç kesintisini ve yeniden başlatmayı bağımsız tekrar etti. Restore'da gerçek SQLite kontrol satırları, execution UNKNOWN ve inceleme çiti korundu. R.4 B66-04'ü kapattı ve 6.6 nihai bağımsız yerel PASS verdi. [Readiness](../agentrader/application/bot_inbox.py) · [Yedek ve restore](../agentrader/maintenance/backup.py) · [Terminal](../frontend/src/App.tsx) · [Özet regresyonu](../tests/test_hardening.py)

### Kapasite, Windows tanısı ve dış sınırlar

Başlangıç VPS denemesi için **2 vCPU, 2 GiB RAM, 25 GiB SSD** önerisi ölçülen düşük yerel CPU/RSS'e, işletim sistemi ve cache payına, bakım çakışmasına ve yedek/restore disk başlığına dayanır. Öneri gerçek VPS kapasite kabulünü bekler. Bir ve dört aktif oturumla grafik, yedek ve monitör eşzamanlı çalıştırılarak 30 dakika ve ardından 24 saat ölçülmeli. En az %20 boş disk, en büyük WAL ve restore alanı, bellek ve throttle izlenmeli. Fiziksel tarayıcı, GPU, gerçek VPS ve Binance Demo finansal kabulü ayrı takipler.

Windows piyasa verisi teşhisinde test ağ izolasyonu Binance public DNS erişimini engelledi. İzole paket katalog için 503 MARKET_UNAVAILABLE verdi. Aynı makinede normal Windows başlangıcıyla 6.5.3 ve 6.6.1 paketleri Chromium'da 300 BTCUSDT mumu ve canlı kline güncellemeleri gösterdi. Kimlik doğrulaması gerektirmeyen halka açık veri kullanıldı ve finansal yürütme kapalıydı. Bu kısa deneyin kapsamı Windows public veri erişimidir. Binance Demo finansal kabulü, gerçek finansal yürütme ve VPS kabulü açıktır. Kayıt `.tmp/market-data-diagnostic/teshis-raporu.md` altında.

**Kaynak sabitlemesi.** 6.6.3 üretim/test revizyonu `88eb935ee5741cca4b55dc85e42ece258c334edc`. Dokuz üretim, işletim ve test yolu 1.130 girdilik kanonik arşivde sabitlendi. Proje hafızası ayrı belge değişikliğidir. [Doğrulama durumu](VERIFICATION_STATUS.md#66-performans-kabulü-ve-663-kaynak-sabitlemesi)

## 6.7.5.U2.C3 Yerel terminal oturumu sahipliği

C1 başarılı terminal GET çıkışında özgün cookie’yi tekrar doğruladı ve C2, aynı sekmede geçersizlik görüldüğünde önceki terminal işini kapattı. C2.R, ikinci sekmede açılan yeni oturumla yapılan başarılı okumadan sonra ilk sekmenin eski bakiye yanıtını kabul ettiğini gösterdi. C3, mevcut SQLite oturum hash’ini terminalin iş nesline bağladı. Başarılı oturum okuması yeni sahibi bildirdiğinde önceki bekleyen işler ve görünür finansal durum temizlenir.

Üç tarihsel sıralama kurulu aday wheel’inde uygulayıcı doğrulamasından geçti. Birleşik bağımsız kabul bekliyor. G04 ve P3 açık, U2 DEFER. Yerel uygulama ve yama kanıtı `.tmp/architecture-6.7.5-u2-c3/` altında. [Sunucu oturumu](../agentrader/api/session.py) · [Terminal sahipliği](../frontend/src/BotConnected.tsx) · [Doğrulama durumu](VERIFICATION_STATUS.md#675u2c3-uygulayıcı-doğrulaması)

## 6.7.5.U2.C4 Terminal asenkron tamamlanmaları

C3.R, önceki oturum sorgusunun gecikmiş bağlantı hatasının yeni terminal hazır durumunu temizlediğini gösterdi. C4, manuel ve otomatik giriş ile oturum okumasının başarı ve hata yollarını mevcut yenileme nesline bağladı. Giriş formu yüklemesi terminal iş kilidinden ayrıldı. C4 bağımsız kabulü ayrı aşamadır. Yerel kanıt `.tmp/architecture-6.7.5-u2-c4/REPORT.md` altında.

## 6.7.5.U2.C5 Tarayıcı giriş sırası

C4.R tarihsel FAIL kaydı U2-C4R-01 ile izlenir. C5, giriş başlığını imzalı cookie ile eşleştirir. Korumalı tarayıcıda başlıksız yenilemenin 409 ile mevcut oturumu koruması kabul edilen API kararıdır. [Oturum sözleşmesi](development/customer-beta-20261121/OPERATIONS.md#tarayıcı-oturumunu-yenileme).

## 6.7 Bütünsel mimari denetim ve kod sadeleştirme

Başlangıçta 19 aday değerlendirildi. Altı READY adayı uygulandı ve bağımsız kabul edildi. F1 recovery ile operasyon metadata’sını ayırdı. F2 terminal sabitini, S1 cancellation DDL’yi tekilleştirdi. U1 üç gereksiz export’u kaldırdı, T1 atomic opening assertion’larını ortaklaştırdı, D1 tarihsel planın kapsamını netleştirdi. F3 KEEP, S2 G02 PASS / KEEP ve U2 G04 PASS / KEEP. F4 CONDITIONAL PASS / DEFER.

S2.C1 ve U2.C1–C5 doğruluk düzeltmeleri bağımsız PASS aldı. C1.R–C4.R tarihsel FAIL kayıtları C5.R kabul zincirinin parçasıdır. 6.7.7 birleşik kabulü ve 6.7.8 bağımsız nihai yerel kabul PASS. [Sabit revizyon ve kanıtlar](VERIFICATION_STATUS.md#67-nihai-yerel-kabul-ve-kaynak-sabitlemesi)

Üretim LOC 43.922 → 44.014, net +92. READY grubu +7, S2.C1 +9 ve U2.C1–C5 +76 satır. Doğruluk düzeltmeleri toplam +85. En büyük Python SCC 16 → 10 ve cancellation DDL 3 → 1. Belirli bağımlılık döngüleri ve kod tekrarları azaldı. Runner, SQLite ve UI için geniş ortaklaştırmalar uygulanmadı. Finansal doğruluk ve oturum sahipliği güçlendi. Toplam üretim hacmi arttı. Geniş AI slop temizliği ve kod küçültme hedefi kısmen karşılandı.

## 3 Aralık 2026 — VPS ilk kurulum

Google Cloud üzerinde kabul edilmiş 6.7.9 wheel ile özel API kurulumu başladı. Ubuntu VM, IAP SSH ve ayrı API/status-reader servisleri doğrulandı. Kaynak kod davranışı değiştirilmedi. Finansal yürütme kapalı; müşteri yayını, worker ve dış kabul açık. İlk kurulum sonuçları ve hata/düzeltme kayıtları [doğrulama durumunda](VERIFICATION_STATUS.md#3-aralık-2026--google-cloud-ilk-özel-kurulum).

3 Aralık VPS devamı: özel IAP SSH tünelinde kurulu uygulama Chromium ile eşlendi; 300 canlı mum ve artan WebSocket güncellemeleri geçti. Görsel kontrol yapıldı. Finansal yürütme kapalı; dış HTTPS/WSS ve hesaplı bot kabulü açık. [Kanıt kapsamı](VERIFICATION_STATUS.md#vps-özel-grafik-kabulü--3-aralık-2026).

VPS devamında mevcut demo hesabı kullanıcı seçimiyle salt okunur bağlandı. Yerel/broker açık risk kontrolü geçti; eski depolar korunarak ayrı sunucu depoları kullanıldı. Ortak governor/chart izinleri düzeltilince gerçek worker SNAPSHOT ve hesap ekranı geçti. Finansal yürütme kapalı, müşteri yayını ve dış kabul tamamlanmış sayılmaz.

VPS yerel yedek/sağlık adımı: dört SQLite depo yedeği, izole restore, bozuk kopya reddi ve API ulaşılamama uyarısı geçti. Günlük 02:00 UTC yedek ve yaklaşık beş dakikalık yerel sağlık timer'ları etkin. Kullanıcı dış bildirim istemedi; şifreli offsite ve domain/HTTPS açık. İlk systemd OnSuccess override anomalisi ve nihai ayar [doğrulama kaydında](VERIFICATION_STATUS.md#vps-yerel-yedek-ve-sağlık-kabulü--3-aralık-2026). Üretim kaynağı değişmedi; finansal yürütme kapalı.

GitHub otomatik dağıtım adayı hazırlandı; 13 Linux sınır testi geçti. WIF/IAP kimliği ve GitHub environment değişkenleri kuruldu. Kalıcı deploy SSH/sudo yetkisi adımı otomatik onay incelemesince reddedildi; secret ve sunucu ayrıcalığı kurulmadı, workflow push edilmedi. Somut yetki ve kalan kabul [doğrulama durumunda](VERIFICATION_STATUS.md#github-otomatik-dağıtım-hazırlığı--3-aralık-2026). Mevcut sunucu hizmeti değişmedi.

GitHub dağıtım erişiminin somut kapsamı kullanıcı tarafından onaylandı; ayrı SSH kullanıcı/secret ve sınırlı sudo kuruldu. 13 sınır testi tekrar PASS. İlk Actions uçtan uca kabulü izleniyor; finansal yürütme kapalı.

3 Aralık GitHub dağıtımı uçtan uca PASS: 47151001547 koşusunda 2432 Python, 586 frontend, reliability ve 36 replay; build/deploy success. Sunucuda ab818955ec0fd1647ce395caaedee6faf74eab39 doğrulandı, servis/timer sağlığı ve dağıtım sonrası Chromium LIVE grafik geçti. Finansal yürütme kapalı. [Kanıt ve sınırlar](VERIFICATION_STATUS.md#github-otomatik-dağıtım-ilk-uçtan-uca-pass--3-aralık-2026).

## 5 Aralık 2026 — Kullanıcı eylemi teşhis kaydı

HTTP/worker sınırları ve açık tarayıcı doğrulama retleri ortak, sınırlı JSONL adayına bağlandı. SINGLE, GRID ve NEUTRAL karşılaştırmasındaki plan ve hesap değerleri mevcut gözlemden alınıyor. Mevcut journal ve finansal akışlar tanı kaydından yetki almıyor. İlk yalıtılmış regresyon, binding manifesti hash eşliği için yeniden üretildikten sonra tabanda 389, adayda 403 test geçti. VPS, Demo ve bağımsız nihai kabul açık. [Kapsama ve saklama](ERROR_RECORDS.md)

## 8 Aralık 2026 — VPS SINGLE onayı ve ilk koruma

VPS incelemesi, caa057d sürümünün son SINGLE MARKET işini aynı worker sürecinde broker gönderiminden önce sonlandırdığını gösterdi. Taze okumalar arasında lot değişebiliyordu. Önceki gerçekleşen girişlerde ilk stop gönderim bütçesi doluyordu. Yerel aday MARKET büyüklüğünü onaylı fiyat aralığına bağlar, kesin gönderilmedi kanıtını korur ve ilk SL/TP için tekrar broker okumalarını azaltır. Onay ve izleme süreleri caa057d sınırında kalır. Başarısız onaylarda JSONL, incelenen mark ve lot ile ikinci ön kontrolün kullandığı mark ve hesaplanan lotu kaydeder. LIMIT iptal yarışında özgün kimliğe bağlı terminal okuma ve mutasyon tekrar etmeme sözleşmesi korunur. bb71549 VPS'e dağıtıldı. Yeni Demo girişinden sonra ilk stop 24 saniyelik işin sonunda gönderim öncesi ertelendi. 12 saniyelik izleme turlarında yinelenen broker okumaları ve yerel kota reddi korumayı durdurdu. Aynı fiziksel yürütme kilidi nedeniyle guardian standby kaldı. Yetkili dış kapanış uzlaştırıldı ve HALT korundu. Yerel aday mevcut turdaki sembole özgü taze okumaları birleştirir, kesin gönderilmemiş emekli kimlikleri taze açık listeye karşı sınar ve ilk koruma sırasında rutin hesap/analiz işlerini bekletir. Ölçülen VPS sorgu gecikmeleriyle sentetik tekrarda ilk recovery turunda SL, ikinci turda TP gönderildi, üçüncü turda iki kimlik doğrulandı. Kullanıcı sadeleştirmeyi kabul etti. Sabit üretim revizyonu 4e43994 üzerinde izole WSL ve paket doğrulandı. Önceki oturumun kapanışı ve temiz Demo hesabı doğrulandıktan sonra mevcut recover komutuyla HALT kaldırıldı. Dağıtım sonrası API, worker ve guardian hazır. Guardian fiziksel devir bulgusu açık. Yeni giriş ve SL/TP broker kabulü ayrı bekler.

## 8 Aralık 2026 — SINGLE giriş, ilk koruma ve guardian uzlaştırması

4e43994 VPS olayında MARKET giriş gerçekleşti ve close-all stop brokerda aktif oldu. Brokerın `reduceOnly=true` yanıtı uygulamanın eksik istek alanından türettiği `false` beklentisiyle çelişti. Koruma kanıtı tekrar eden yanlış alarma dönüştü ve TP ilerlemedi. Onay işi aynı HTTP bütçesinde 24,438 saniye sürdü. Aday giriş onayını izleme fazından ayırır, close-all broker yanıtını özgün kimlik ve çift görünümle bağlar ve eski yanlış alarmı yalnız aynı ACK ve geçerli kanıtla uzlaştırır. Sağlıklı tur ve guardian devir yolunda yinelenen broker listeleri azalır. [Kabul ve açık koşullar](VERIFICATION_STATUS.md#8-aralık-2026--single-yürütme-zinciri).

8 Aralık 2026 devamı. Kullanıcı yetkisiyle 67141a3, aynı fiziksel yürütme deposu, giriş HALT’ı ve Binance stopu korunarak VPS’te etkinleştirildi. Stopun ACK ve çift görünümü uzlaştı. Oturumun genel sahiplik kontrolü, tetiklenmemiş stop detayında sıfır `actualPrice` ve açık listede sıfır `actualQty` görülmesi nedeniyle durdu. TP kurulmadı. [VPS kabul kaydı](VERIFICATION_STATUS.md#67141a3-vps-aktivasyonu--8-aralık-2026).

### Binance emir görünümü ve mevcut oturumun koruma kabulü

67141a3 üzerindeki canlı karşı örnek, koruma journal’ı ile hesap sahipliğinin iki farklı alan eşitliği kullanmasından kaynaklandı. 69235b5, normal emir, koşullu emir ve son okuma yollarını tek karşılaştırmaya bağladı. Brokerın nötr göstergeleri kanıt türüne göre yorumlanır. Kimlik, kapsam, etkili emir parametreleri ve terminal/child kanıtı denetlenmeye devam eder. Aday aynı VPS deposunda etkinleştirildi. Özgün SL ile yeni TP doğrulandı ve üç otomatik MANAGING turu geçti. [Doğrulama](VERIFICATION_STATUS.md#binance-emir-görünümü-ve-vps-single-kabulü--8-aralık-2026).

### Mevcut SINGLE Demo oturumunun kapanışı

69235b5 üzerinde AgentTrader web terminali CLOSE_POSITION önizlemesini ve onay işini tamamladı. Komut PRECONDITION_FAILED / NOT_SENT, gönderim ve iptal kaydı sıfır. Aynı korumalı pozisyon belgelenmiş AgentTrader commands CLI yoluyla bir tam MARKET dolumuyla kapatıldı. Binance iki özgün close-all koşullu emri tetiklemeden EXPIRED durumuna geçirdi. Yerel oturum ve plan CLOSED, rezerv RELEASED. [Kapanış doğrulaması](VERIFICATION_STATUS.md#single-demo-kapanış-testi--8-aralık-2026).

### SINGLE web kapanış süresi

69235b5 üzerindeki web işi 3,314 saniyede gönderim öncesi sonlandı. Aynı kapanış işleyicisini çağıran CLI 34,486 saniyede tamamlandı. İç içe REST süreleri en kısa sınırı uyguladığı için aktif oturumun 3 saniyelik worker bütçesi kapanış ön kontrolünü kesti. Düzeltme, kuyruk erişim süresini broker işinden ayırır. Timer bulunmadığında tek aktif SINGLE için hazırlanmış web kapanışı mevcut onayın kalan süresini kullanır. Oturum, risk, tek kullanımlık onay ve fiziksel gönderim denetimleri mevcut komut yolunda uygulanır. [Yerel kabul](VERIFICATION_STATUS.md#single-web-kapanışı-yerel-kabulü--8-aralık-2026).

9 Aralık 2026 Demo giriş denemesinde 19d60b1, web önizlemesini tamamladı ve giriş onayını ilk ağ yazımından önce `INDEPENDENT_DEMO_GUARDIAN_REQUIRED` ile sonlandırdı. Yalıtılmış karşı örnekte guardian’ın bekleme kontrolü, gönderim yolunun tuttuğu otorite kilidini almaya çalıştığında geçerli lease `STANDBY_BLOCKED` oldu. Mevcut son gönderim denetimi bu durumda `NOT_SENT` üretti. [Demo kanıtı](VERIFICATION_STATUS.md#single-demo-giriş-denemesi--9-aralık-2026).

### Guardian bekleme ve yürütme yetkisi

0b40d73 guardian bekleme turunda mevcut otorite kaydını, mührü ve fiziksel depo kimliğini salt okunur doğrular. Aktif recovery ve broker gönderimi aynı özel kilitleri kullanır. Lease, bekleme koşulları denetlendikten sonra yenilenir. Durum geçişi mevcut guardian servis günlüğünde önceki durum ve gözlem zamanıyla kaydedilir. [Kilit kabulü](VERIFICATION_STATUS.md#guardian-kilit-kabulü--9-aralık-2026).

### SINGLE koruma ön okuması

0b40d73 Demo olayında SL kabul edildikten sonra TP ön okuması geçici olarak başarısız oldu. TP kesin NOT_SENT kaydı taşımasına rağmen genel hata dalı giriş HALT’ı yazdı. Worker aynı turdaki başarılı SL yazımı nedeniyle genel GET yeniden denemesini uygulamadı ve otomatik takip durakladı. d0189f7 kesin gönderim öncesi geçici hataları mevcut koruma ertelemesine bağlar. Sonraki tur taze broker verisiyle sahipliği ve eski kimliği uzlaştırır. Belirsiz yazımlar mevcut güvenlik engellerine tabidir. [Koruma kabulü](VERIFICATION_STATUS.md#single-koruma-ön-okuması--9-aralık-2026).

## SINGLE koruma kimlikleri ve kapanış maliyeti — 9 Aralık 2026

7ed35a7 ilk TP ön okumalarını kalıcı gönderim rezervasyonundan önce tamamlar. Kesin gönderilmemiş emekli kimlikler kapanışın iki sahiplik kontrolünde zaten alınan hesap listesiyle karşılaştırılır. Aktif kimlik, kalıcı çelişki, terminal alt emir ve son pozisyon miktarı kontrolleri korunur. Web kapanışı ve CLI aynı pozisyon komutunu kullanır. Geçici bağlantı hatası ancak ilk fiziksel yazımdan önce kanıtlandığında ertelenebilir.

## Yönlü GRID Demo — 9 Aralık 2026

7ed35a7 üzerinde nominal GRID onayı, SEED emri kaydedilmeden mark fiyatı yanıt gövdesinde 12 saniyelik süre bütçesini tüketti. Boş oturum mevcut salt okunur yönetim yoluyla kapandı. 3d45094 web onayında tekrarlanan ön okumayı kaldırır ve tohum sonrası yönetimi ayrı worker turunda yürütür. [Doğrulama](VERIFICATION_STATUS.md#yönlü-grid-demo--9-aralık-2026).

3d45094 üzerinde Binance Demo giriş ve web kapanışı gerçekleşti. İki koşullu koruma etkinleşti. Beş azaltıcı hücre kuruldu, beş açıcı hücre toplu gönderim öncesi tazelik denetiminde ertelenemedi. Worker oturum incelemesi ve giriş HALT’ı oluşturdu. Web STOP_GRID ve ardından aynı oturum için ikinci web uzlaştırması sonunda Binance boş, oturum CLOSED ve rezerv RELEASED. Tam otomatik on hücreli döngünün dış kabulü açık. Yerel adayda rezerv öncesi taze sahiplik gözlemi kullanılıyor, son gönderim öncesi bağımsız okuma korunuyor. Kesin gönderimsiz eskime mevcut erteleme yoluna bağlandı. İlgili 215 regresyon ve yeni gecikme senaryosu geçti. Bu ek değişiklik VPS’te çalıştırılmadı.

GRID toplu emir rezervi taze sahiplik kanıtını kullanır, son gönderimde tekrar doğrular. Risk hesap okumaları sınırlı paralel yürür. Onaylı pozisyon kapanışı gönderilince belirsiz finansal komut yoksa STOPPING oturumu worker takibine geri döner. Hesap giriş HALT’ı korunur. İlgili 217 ağsız kontrol geçti.

26a0232 Demo girişinde iki koruma etkinleşti. Worker koşullu detay GET -2013 ile durdu. Tek STOP_GRID web onayı ve otomatik worker uzlaştırmasıyla CLOSED ve RELEASED doğrulandı. Yeni aday, kayıtlı borsa kimliği bulunan koşullu emri istemci kimliği sorgusunda -2013 alırsa aynı detay endpoint’inde algoId ile okur ve iki kimliği eşleştirir.
# 10 Aralık 2026 · Oturum açıldıktan sonra başarısız GRID onayı

277a8a10 üzerinde son SEED kontrolündeki GET bütçe hatasından sonra başarısız iş, oluşturulmuş oturumu göstermedi. Normal GRID izleyicisi sıfır dolum görünümünü kalıcı ret kanıtının üzerine yazdı. Worker artık tüketilmiş onayın plan sürümü, digest ve giriş eylemiyle eşleşen oturumu hata sonucuna ekler. GRID hücre projeksiyonu özgün reddi korur. REVIEW_ENTRY_HALT tek SEED için özgün teslimi, rezervi ve broker hesabını yeniden denetler. Eski biçimde son claim, özgün kimliğin yokluğu ve oturumdan itibaren boş normal emir ve dolum geçmişi aranır. [Kabul raporu](../.tmp/R/grid-claim-recovery/REPORT.md)

## SINGLE limit emrinin bekleme süresi · 12 Aralık 2026

SINGLE limit emrini izlerken ilk gönderim onayının süresi yeniden uygulanıyordu. Borsada kabul edilmiş sıfır dolumlu emir artık yalnız plan süresi ve plan saat kanıtıyla bekler. İlk gönderim iki yetkiyi de gerektirir. Fiyat sınırı, GTD, yetki iptali, HALT ve kısmi dolum kontrolleri korunur. Kayıtlar aynı oturumun serbest bırakılmış rezervi ve terminal emriyle eşleştirilir. Gerekçe yoksa süre gözlemi kesin neden sayılmaz.

## SINGLE kademeli dolum · 12 Aralık 2026

757ca8e üzerine product/single-web d9a769e çalışma ağacından SINGLE biletini, rezerv ve kapanış mutabakatını, koruma yenilemeyi ve kademeli giriş desteğini birlikte taşıdık. Eski planlar ilk kısmi gerçekleşmede kalan girişi geri çekmeye devam eder. Yeni bilette seçim önizlemede gösterilir. Açık oturumdaki giriş sonucu ve bekleyen miktar aynı onay satırında izlenir. Ayrı NEUTRAL ve 674-delivery kabul durumu değişmedi.
