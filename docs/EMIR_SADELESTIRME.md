# Emir açma ve toparlanma planı

43. tur kararıyla bu plan [risk motoru denetimi](ROADMAP.md#güncel-sıra) tamamlanana kadar bekliyor. [59. turun](VERIFICATION_STATUS.md#59-tur--demo) ardından SINGLE için kalan kabulü [güncel sıradan](ROADMAP.md#risk-denetimi-sonrasında-web-emri-sadeleştirmesi) izle. Dış işlem ayrıca yetki gerektirir.

Hedef tek onayla bir giriş yapılması ve kullanıcının kalan miktarı, korumayı ve güncel sonucu aynı bilette görebilmesidir.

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

[41. turda](VERIFICATION_STATUS.md#bookticker-maliyeti) gerçek VPS üzerinde bookTicker maliyet sorunu gözlendi. İki Demo döngüsü ve Chrome kapanışları o sürüme aittir. 42. tur yerel adayında pozisyon miktarı uyuşmazlığı gönderim öncesinde doğru gerekçeyle duruyor. Kapanışta dolum ile oturum ve rezerv sonucu ayrıldı. Dış kabulde aynı onayın ilk ve güncel sonucu Kayıtlar ekranında yeniden yüklemeden sonra eşleşmeli. Başka bir komut ilk uyarıyı kaldıramaz. Bu kontrol ve kesintisiz iki döngü tamamlanmadan aşamayı kapatma. Stop kaybında kontrol sırası ayrı takip edilir.

### Kapanış ölçütleri

Kota reddinde doğru neden, sıfır gönderim ve kalıcı kilit oluşmadığını doğrula. BTC açıkken müdahale, ek onay veya mükerrer emir olmadan iki ardışık ETH açma ve kapatma döngüsü tamamla. Her döngüde korumaları, rezerv çözümünü, BTC izlemesini ve READY durumunu denetle. Tarayıcıyı yeniden yükleyip aynı bilette ilk makbuzla güncel kapanışın eşleştiğini görmeden aşamayı kapatma.

[Çevrimdışı kapanış gecikmesi](VERIFICATION_STATUS.md#single-çevrimdışı-kapanış-gecikmesi) ayrıca doğrulanmalı. Önceki kota, dolum ve ters sırada gelen yanıt deneylerinin karşılaştırma ölçütleri için `git show 13813b4:docs/EMIR_SADELESTIRME.md` ve `git show 13813b4:docs/EMIR_MIMARI_INCELEME.md` kayıtlarına başvur. [Teminat koşulları](ARCHITECTURE_DECISIONS.md)
