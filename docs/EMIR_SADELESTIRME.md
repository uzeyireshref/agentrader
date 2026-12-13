# Emir açma ve toparlanma planı · 13 Aralık 2026

Taban f2ffa5c (Demo uygulaması aafa52f). Hedef, tek onayın bir giriş üretmesi ve her aşamada kalan miktarın, korumanın ve sonucun aynı bilette bulunması. Yerel uygulama, bağımsız kabul ve yayın ayrı.

| Sıra | Teslim ve değişiklik | Olumlu kabul | Karşı örnek ve durdurma koşulu |
|---|---|---|---|
| 1 | Bilet, giriş engelini ve kullanıcı eylemini gösterir | Geçerli bilette önizleme açık | Stopsuz eşin etkisi ilk onaydan önce görünür. Bekleyen işte ikinci onay yok |
| 2 | Karar için gerekmeyen gelir sorgusu kaldırılır | Günlük sınır yokken bozuk gelir servisi ve sıfır gelir isteği | Sınır varken eksik geçmişte sıfır yazım. Rapor ve hazırlık yolları tam veri alır |
| 3 | LIMIT uzaklığı ile MARKET sapması ayrılır | Bekleyen alış ve satış uzak fiyatı kabul eder | Hemen dolabilecek taraf, stop, hedef, fiyat filtresi ve eski onay geçilemez |
| 4 | Tekil ve birleşik riskin kapsamı görünür olur | Önizleme ve rezerv aynı portföyü sınar | Yeni rezerv yarışı, kısmi dolum, 100/40/25 teminat örneği. Örtüşme kanıtı olmadan teminat geri eklenmez |
| 5 | Eş oturumdan yayılan engeller ayrılır | Sağlıklı eşin koruma ve azaltması sürer | Sahipsiz emir, kayıp stop ve bilinçli kapalı stop ayrılır. Bilinmeyen hesap riskine izin yok |
| 6 | Duraklama sonrası aynı teslim bulunur | Yanıtı kayıp yenileme tek stopla sonuçlanır | Alt emir önce dolarsa kalan hedef temizlenmeden rezerv çözülmez |
| 7 | Testlerin karar kapsamı denetlenir | Aynı kararı sınayan tekrarlar tek tabloya taşınır | Üretim hesabını kopyalayan test yerine bağımsız miktar ve yazım günlüğü. Koruduğu kusur gösterilmeden test silinmez |
| 8 | Gerçek bilet, süreç ve strateji kabulü | Chrome yeniden yükleme, aynı makbuz, net miktar ve rezerv | Geç dolum, iki azaltma sırası, GRID ve NEUTRAL eşleri. Çift yazımda yayın durur |

Her adımda ilk hatayı sakla, değişikliği aynı girdilerle yeniden dene. İstek sayısı, yazım sayısı, iş süresi ve kullanıcıya yansıyan son durum ayrı ölçülür. Deneyler ağsız Ubuntu 24.04 içinde geçici DB ve sentetik brokerla yapılır. Geri dönüşte yalnız ilgili değişiklik ayrılır, açık emir ve rezerv silinmez. 674-delivery ve önceki bağımsız FAIL kararları kendi kapanış deneylerini gerektirir.

## Güncel durum · 21. tur

| Aşama | Yerel sonuç | Kalan iş |
|---|---|---|
| 1 | Hesap modu, eş oturum ayarı, sembol risk kısıtlaması, emir sınırı ve eski fiyat ayrı nedenlerle gösteriliyor. Belirsiz sonuçta yeniden gönderim uyarısı korunuyor. | Kodu olmayan hataları kaynağında sınıflandır. |
| 2 | İki korumalı SINGLE için izleme ve hazırlık kontrolü 38 yerine 36 GET. Üç oturumun bir tam izleme turunda sembol ayarları 9 yerine 3 sorgu gerektiriyor. | 12 koruma ve 6 gerçekleşme okuması iki oturumda hâlâ mevcut. Gerçek taşıma ve kota maliyetini ölç. |
| 3 | Yeni açık fiyatlı GTX planında bekleyen yön MARKET sapmasından ayrıldı. Yerel kabul geçti. | Eski yetki ve hemen dolabilecek tarafın karşı örneklerini koru. |
| 4 | Hiç dolmamış veya kısmen dolmuş çapraz LIMIT için tüm miktar korunurken doğrulanmış pozisyon ve emir teminatı iki kez istenmiyor. Açık kâr mahsuptan düşülüyor. | Değiştirilen emirlerin yükünü ve son kontrolü ölç. |
| 5 | Bilinçli stopsuz, girişi bitmiş ve izole riski rezervle doğrulanan SINGLE eş, başka sembolde web girişini tek başına engellemiyor. Eksik koruma ve sahiplik çelişkisi engel. | Demo işçisinde sürüm ve ağ koşullarını doğrula. |
| 6 | İlk onay SINGLE oturumunda saklanıyor. Kesin NOT_SENT girişte hedef boşsa kullanılmayan rezerv çözülüyor. Yeni onayla tekrar giriş sınandı. Hedefte pozisyon, normal veya koşullu emir görünürse rezerv korunuyor. | Uzun süreli devir ve eski kimliksiz kayıtları doğrula. |
| 7 | Çift toplanan 39 test düzeltildi. Üç stop testinde hazırlık birleştirildi. Son kontrol kaldırılınca iki karşılaştırmalı deney bozuldu. | Aynı kararı sınayan diğer testleri incele. |
| 8 | Üçüncü SINGLE 320 ve 360 ms değişken gecikmede giriş, stop ve hedef üretti. Gerçek beklemeli 360 ms deneyinde sonraki iki turda üçü de yönetildi. | İlk koruma turunda eski pozisyonlar ertelendi. Üçüncü giriş 450 ms’de gönderilemedi. Demo gerçekleşmesi ve bağımsız kabul açık. |

### Açık sorunların takibi

| Öncelik | Gözlem | Kapanış deneyi |
|---|---|---|
| 1 | Eski süre hesabını tek başına geri almak 320 ms’de üçüncü girişi tekrar durdurdu. Yeni giriş sırasında eski stop gerçekleştiğinde temizleme ve rezerv çözümü yerelde doğrulandı. Gerçek beklemeli 360 ms koşusunda bir oturumun başarılı raporları arasında 34,75 sn geçti. | İlk koruma sırasında eski oturumların en uzun izleme aralığını kısalt. Aynı olay sırasını geç gerçekleşme ve kayıp iptal yanıtıyla tekrar çalıştır. |
| 2 | Tek eşle 450 ms’de ilk POST 9,57 sn. 600 ms’de süre doluyor. | Son filtre ve risk okumalarının gecikmesini azalt. Eksik emir listesi, eski fiyat ve değişen filtreyle gönderim engelini koru. |
| 3 | Kayıp yanıtta ilk makbuz UNKNOWN. Sonraki izleme gerçekleşmeyi bulabiliyor. | Bileti yeniden açınca özgün kimlik üzerinden güncel sonucu ve korumaları doğrula. İkinci giriş olmamalı. |
| 4 | Eksik veya çelişen eş korumasında yeni web girişinin NOT_SENT sonucu yerelde doğrulandı. | Demo ve bağımsız kontrolde hedef doluysa rezervin tutulduğunu, boşsa yalnız yeni rezervin çözüldüğünü doğrula. |

[Kanıt ve açık kabuller](VERIFICATION_STATUS.md) · [Teminat koşulları](ARCHITECTURE_DECISIONS.md) · [Teslim sırası](ROADMAP.md)
