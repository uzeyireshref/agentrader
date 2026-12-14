# Emir açma ve toparlanma planı · 13 Aralık 2026

Taban f2ffa5c (Demo uygulaması aafa52f). Hedef, tek onayın bir giriş üretmesi ve her aşamada kalan miktarın, korumanın ve sonucun aynı bilette bulunması. Yerel uygulama, bağımsız kabul ve yayın ayrı.

| Sıra | Teslim ve değişiklik | Olumlu kabul | Karşı örnek ve durdurma koşulu |
|---|---|---|---|
| 1 | Geçerli emri durduran hatalı koşulu bul ve kaynağında düzelt. Gerekli retlerin nedenini bilette göster | Aynı geçerli girdide önce yanlış ret, düzeltmeden sonra tek giriş ve plana uygun koruma doğrulanır | Geçersiz girdide sıfır emir ve doğru gerekçe. Stopsuz eşin etkisi onaydan önce görünür. Bekleyen işte ikinci onay yok |
| 2 | Gereksiz API sorgularını ve tekrarlanan hesaplamaları kaldır. Kota sayımını doğrula | Boşta, izlemede, girişte ve kapanışta toplam çağrı ve ağırlığı karşılaştır. Günlük sınır yokken gelir isteği yapılmaz | Günlük sınır varken eksik geçmişte sıfır yazım. Değişen hesap, yabancı emir, belirsiz teslimat ve kota sınırı korunur |
| 3 | LIMIT uzaklığı ile MARKET sapması ayrılır | Bekleyen alış ve satış uzak fiyatı kabul eder | Hemen dolabilecek taraf, stop, hedef, fiyat filtresi ve eski onay geçilemez |
| 4 | Tekil ve birleşik riskin kapsamı görünür olur | Önizleme ve rezerv aynı portföyü sınar | Yeni rezerv yarışı, kısmi dolum, 100/40/25 teminat örneği. Örtüşme kanıtı olmadan teminat geri eklenmez |
| 5 | Eş oturumdan yayılan engeller ayrılır | Sağlıklı eşin koruma ve azaltması sürer | Sahipsiz emir, kayıp stop ve bilinçli kapalı stop ayrılır. Bilinmeyen hesap riskine izin yok |
| 6 | Duraklama sonrası aynı teslim bulunur | Yanıtı kayıp yenileme tek stopla sonuçlanır | Alt emir önce dolarsa kalan hedef temizlenmeden rezerv çözülmez |
| 7 | Testlerin karar kapsamı denetlenir | Aynı kararı sınayan tekrarlar tek tabloya taşınır | Üretim hesabını kopyalayan test yerine bağımsız miktar ve yazım günlüğü. Koruduğu kusur gösterilmeden test silinmez |
| 8 | Gerçek bilet, süreç ve strateji kabulü | Chrome yeniden yükleme, aynı makbuz, net miktar ve rezerv | Geç dolum, iki azaltma sırası, GRID ve NEUTRAL eşleri. Çift yazımda yayın durur |

Her adımda ilk hatayı sakla, değişikliği aynı girdilerle yeniden dene. İstek sayısı, yazım sayısı, iş süresi ve kullanıcıya yansıyan son durum ayrı ölçülür. Deneyler ağsız Ubuntu 24.04 içinde geçici DB ve sentetik brokerla yapılır. Geri dönüşte yalnız ilgili değişiklik ayrılır, açık emir ve rezerv silinmez. 674-delivery ve önceki bağımsız FAIL kararları kendi kapanış deneylerini gerektirir.

## 42. tur · Aşama 1, SINGLE onayı ve kapanış makbuzu

[41. turda](VERIFICATION_STATUS.md) eski sürümde iki Demo işlemi ve Chrome'da kapanışlar doğrulandı. 42. tur yerel adayında pozisyon miktarı uyuşmazlığı gönderim öncesinde doğru gerekçeyle duruyor. Kapanışta dolum ile oturum ve rezerv sonucu ayrıldı. Dış kabulde aynı onayın ilk ve güncel sonucu Kayıtlar ekranında yeniden yüklemeden sonra eşleşmeli. Başka bir komut ilk uyarıyı kaldıramaz. Bu kontrol ve kesintisiz iki döngü tamamlanmadan aşamayı kapatma. [Aşama 2 izleme notları](EMIR_MIMARI_INCELEME.md) için bookTicker maliyeti ve stop kaybında kontrol sırası açık.

**Aşama 1 dönüş kaydı.** [33. tur kanıtında](VERIFICATION_STATUS.md) VPS 8f03f49 ile BTC korunurken iki ETH girişi doldu, stop ve hedef doğrulandı. İki kapanış aynı komutla kesinleşti, rezervler çözüldü ve işçi yeniden hazır oldu. İlk kapanış ve ikinci giriş için yeni önizleme gerekti. İkinci girişteki kalıcı kilit elle kaldırıldı. Kesin gönderilmeyen kota reddinin gerekçesini koruyan düzeltme yalnız yerelde sınandı.

**Aşama 2 kabulü.** Aynı iş yükünde yerel borç ve borsa sayacını ayrı izle. Sıralı, ters sırada gelen, eksik ve pencere değiştiren yanıtları sına. Onaydan izlemeye devredilen sorguları toplamda say. Gereksiz sorgular azalırken koruma ve kapanış izleme verisinin güncelliğini, yazım sayısını ve mali sonucu doğrula.

**Aşama 2 bittiğinde önce aşama 1'e dön.** Kota reddinde doğru neden, sıfır gönderim ve kalıcı kilit oluşmadığını doğrula. BTC açıkken müdahale, ek onay veya mükerrer emir olmadan iki ardışık ETH açma ve kapatma döngüsü tamamla. Her döngüde korumaları, rezerv çözümünü, BTC izlemesini ve READY durumunu denetle. Tarayıcıyı yeniden yükleyip aynı bilette ilk makbuzla güncel kapanışın eşleştiğini görmeden aşamayı kapatma.

## Tarihsel durum · 28. tur

| Aşama | Yerel sonuç | Kalan iş |
|---|---|---|
| 1 | Açık. Demo pozisyonu etkin oturumla eşleşti. İzole eşte başlangıç teminatının tekrar istenmesi yerelde düzeltildi. Aday koşul Demo verisiyle salt okunur ön kontrolden geçti. | Sürüm kabulü ve çalışan işçi üzerinden Demo emir deneyi açık. Plan zamanı reddini izle. |
| 2 | Tam dolmuş korumalı SINGLE girişleri aynı izleme turunda bir kez okunuyor. Üçüncü giriş ve iki takip turu 274 yerine 257 GET. | Değişebilir hesap verisini güncel tut. İlk korumada ertelenen eş oturumları izle. |
| 3 | Yeni açık fiyatlı GTX planında bekleyen yön MARKET sapmasından ayrıldı. Yerel kabul geçti. | Eski yetki ve hemen dolabilecek tarafın karşı örneklerini koru. |
| 4 | Hiç dolmamış veya kısmen dolmuş çapraz LIMIT için tüm miktar korunurken doğrulanmış pozisyon ve emir teminatı iki kez istenmiyor. Açık kâr mahsuptan düşülüyor. | Değiştirilen emirlerin yükünü ve son kontrolü ölç. |
| 5 | Bilinçli stopsuz, girişi bitmiş ve izole riski rezervle doğrulanan SINGLE eş, başka sembolde web girişini tek başına engellemiyor. Eksik koruma ve sahiplik çelişkisi engel. | Demo işçisinde sürüm ve ağ koşullarını doğrula. |
| 6 | İlk onay SINGLE oturumunda saklanıyor. Kesin NOT_SENT girişte hedef boşsa kullanılmayan rezerv çözülüyor. Yeni onayla tekrar giriş sınandı. Hedefte pozisyon, normal veya koşullu emir görünürse rezerv korunuyor. | Uzun süreli devir ve eski kimliksiz kayıtları doğrula. |
| 7 | Çift toplanan 39 test düzeltildi. Üç stop testinde hazırlık birleştirildi. Son kontrol kaldırılınca iki karşılaştırmalı deney bozuldu. | Aynı kararı sınayan diğer testleri incele. |
| 8 | Üçüncü SINGLE 320 ve 360 ms değişken gecikmede giriş, stop ve hedef üretti. Gerçek beklemeli 360 ms deneyinde sonraki iki turda üçü de yönetildi. | İlk koruma turunda eski pozisyonlar ertelendi. Üçüncü giriş 450 ms’de gönderilemedi. Demo gerçekleşmesi ve bağımsız kabul açık. |

### Açık sorunların takibi

24. turda normal emir sorguları 37’den 20’ye düştü. Kısmi ve bekleyen emirler, stop, hesap modu ve açık emirler aynı turda tekrar okunuyor. İlk oturumda okunan hesap ayarları ve açık emirler ikinci oturumda kullanıldığında değişen kaldıraç ve yabancı emir gözden kaçtı. Ayrıntılar [doğrulama kaydında](VERIFICATION_STATUS.md).

| Öncelik | Gözlem | Kapanış deneyi |
|---|---|---|
| 1 | Yeni giriş sırasında eski stop gerçekleştiğinde temizleme ve rezerv çözümü yerelde doğrulandı. 24. turdaki aynı sıralı TLS deneyinde ertelenen oturumun iki başarılı raporu arasındaki süre 28,18 sn’den 23,88 sn’ye indi. | İlk erteleme sürüyor. Giriş ile stop arasındaki beklemeleri incele. Geç gerçekleşme ve kayıp iptal yanıtını tekrar sına. |
| 2 | Her iki gecikme deneyinde giriş, stop ve hedef ilk turda gönderildi. Tek eşte hedef doğrulaması ertelendi. | Bekleyen makbuzu ilk kimlikle doğrula. Stop değişimi, dolum ve kayıp yanıtta ikinci emir çıkmamalı. |
| 3 | Kayıp yanıtta ilk makbuz UNKNOWN. Sonraki izleme gerçekleşmeyi bulabiliyor. | Bileti yeniden açınca özgün kimlik üzerinden güncel sonucu ve korumaları doğrula. İkinci giriş olmamalı. |
| 4 | Eksik veya çelişen eş korumasında yeni web girişinin NOT_SENT sonucu yerelde doğrulandı. | Demo ve bağımsız kontrolde hedef doluysa rezervin tutulduğunu, boşsa yalnız yeni rezervin çözüldüğünü doğrula. |

[Kanıt ve açık kabuller](VERIFICATION_STATUS.md) · [Teminat koşulları](ARCHITECTURE_DECISIONS.md) · [Teslim sırası](ROADMAP.md)
