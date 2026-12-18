# Yol haritası

## Kalıcı konsolidasyon

Her teslimde değişen alanın dosyalarını, klasörlerini ve mekanizmalarını gerçek tüketici, güncellik, ad, konum ve sorumluluk açısından incele. Aynı sonucu üreten yolları normal ve olumsuz senaryolarıyla karşılaştır. Gereksizliği doğrulanan kodu, testi, talimatı ve çıktıyı kaldır. Tekrar üretilebilir geçici kopyaları arşivleme. Benzersiz geliştirmeyi, kullanıcı verisini ve geçerli kabul kanıtını koru. Yeni dosyayı sorumluluğunu taşıyan bileşene yerleştir. Adını ve doğrudan tüketicilerini kontrol et. Taşıma veya silme sonrasında importları, belge bağlantılarını ve kabul girdilerini doğrula. Güncel kararı [kanonik kaynağında](README.md) güncelle, diğer belgelerden oraya bağlantı ver. Tarihsel kararları [Git geçmişinden](README.md#tarihsel-kayıtlar) oku.

## Güncel sıra

### Bot terminali uygulama planı

Hesap ekranında süreye bağlı yenilemenin yerini [son kayıt ve istek üzerine yenileme](VERIFICATION_STATUS.md#hesap-önbelleği) aldı. Demo kabulünde değişmeyen pozisyon için hesap okuması sayısını ve elle yenileme sonrası veri zamanını kontrol et.

Sekiz aşamanın [birleşik yerel kabulü](VERIFICATION_STATUS.md#terminalin-birleşik-kabulü) ve [kaynak ve paket doğrulaması](VERIFICATION_STATUS.md#terminal-kaynak-ve-paket-doğrulaması) geçti. Kaynak 77f0872 içinde sabitlendi. Sıradaki dış kabul için Demo dağıtımı ve finansal yürütme ayrı yetki gerektirir. Açık NEUTRAL kontrolleri sürüyor.

6. aşamanın [tek işlem formu](VERIFICATION_STATUS.md#tek-işlem-formu), 7. aşamanın [grid ekranları](VERIFICATION_STATUS.md#grid-kurulumu-ve-izleme) ve 8. aşamanın [geçmiş ve gezinme değişiklikleri](VERIFICATION_STATUS.md#geçmiş-ve-gezinme) yerelde uygulandı.

5. aşamanın [açık koruma taslağı](VERIFICATION_STATUS.md#açık-koruma-taslağı), [SINGLE stop sıkılaştırması](VERIFICATION_STATUS.md#manuel-stop-devri), [TP ile hedef payı değişimi](VERIFICATION_STATUS.md#hedef-devri), [maliyete çekme ile takip ayarları](VERIFICATION_STATUS.md#açık-stop-politikası) ve [ara hedeften sonra kalan pozisyonun korunması](VERIFICATION_STATUS.md#kalan-pozisyon-koruması) yerelde uygulandı.

1. aşamanın [yerel arayüz kontrolleri](VERIFICATION_STATUS.md#bağlı-terminalde-açık-pozisyonlar) geçti. 2. aşamadaki [geniş koşunun zaman hataları](VERIFICATION_STATUS.md#terminal-test-saatleri) yerelde kapandı. 3. aşamanın [SINGLE satır işlemleri](VERIFICATION_STATUS.md#pozisyon-satırından-ön-kontrol) ve 4. aşamanın [açık emir yönetimi](VERIFICATION_STATUS.md#açık-emirler) yerelde uygulandı.

İlk teslim bağlı Hesap ekranıdır. Sonraki adımların her birinde önce sentetik karşı örneği üret, sonra uygulama, bağımsız kabul ve kaynak sabitlemesini ayrı kaydet. Aşağıdaki her satırın iki kabulü de gerekir. Dış kabuller ve yayın sınırları aynen sürer.

| Sıra ve kullanıcı eylemi | Olumlu kabul | Olumsuz kabul |
| --- | --- | --- |
| 1. Hesapta pozisyonu oku | BOTH işaretten Long/Short olur, Hedge yönü korunur. Miktar, giriş, Mark, kâr, ROE ve likidasyon 390 ve 1440 pikselde yatay kaydırmadan okunur. Sembol grafiğe gider. | Sıfır satır yok. Tanımsız veya çelişkili yön tahmin edilmez. 15 saniyeyi aşan veriler tarihli son kayıt olarak gösterilir. İşlem için yenileme gerekir. Gelecekteki veya geçersiz görüntü kabul edilmez. |
| 2. Pozisyonun riskini ve sahibini incele | Hesap, ürün, sembol, taraf ve oturum kanıtıyla sahiplik, miktar birimi, nominal, teminat, kaldıraç, teminat modu ve doğrulanmış SL/TP göster. | Sembol tek başına sahiplik sağlamaz. Planlanan koruma ile borsadaki emir ayrılır. Eksik kanıtta risk sıfır görünmez. |
| 3. Pozisyonu azalt veya kapat | Satırdan mevcut ön kontrole doğru oturumla geç. Miktar, kalan giriş ve onay sonrası gerçekleşen miktarı yenilemede doğrula. | Harici, eski, çoklu eşleşen veya uygunsuz oturumda gönderim yok. Belirsiz yanıtta tekrar yok. GRID ve NEUTRAL durdurma ile kapatma ayrı kalır. |
| 4. Emirleri yönet | Normal ve koşullu emirlerde amaç, sahiplik, gerçekleşen ve kalan miktar, durum ve zaman göster. Yetkili Limit düzeltme ve iptalini ön izlet. | Eksik dolum sıfır sayılmaz. Kimlik çakışması, yabancı emir, geç dolum ve koruma iptalinde yanlış emir etkilenmez. |
| 5. Açık korumayı düzenle | SL/TP, hedef payı, maliyete çekme ve takip stopu için sürümlü plan ile borsa teyidini eşleştir. Değişen riski onaydan önce göster. | Eski sürüm, eşzamanlı dolum, yeniden başlatma ve kayıp yanıtta çift gönderim veya korumasız geçiş yok. Bu aşama ayrı yürütme kabulü gerektirir. |
| 6. Yeni işlem hazırla | Günlük formda fiyat, yön, miktar veya bütçe, bakiye payı, kaldıraç, SL/TP ve mali sonuç kalsın. Yüzde ve tutar girişini aynı hesaba bağla. Teknik seçenekleri ayrıntıya taşı. | Fiyat adımı, yetersiz bakiye, çok hedef kısıtı, bayat Mark ve ayar farklarında yanlış uygunluk yok. Grafik taslağı korunur. |
| 7. Grid kur ve izle | Bant, hücre, ücret, en yüksek maruziyet ve net performansı iki grid türünde göster. | Bekleyen, kısmi ve yabancı emirler gerçekleşmiş sayılmaz. Açık NEUTRAL kabulleri kapanmadan yürütme kapsamı genişlemez. |
| 8. Geçmiş ve gezinme | Gerçekleşmiş net sonuç, komisyon ve funding ile teknik kayıtları ayır. Pozisyonlar, emirler ve ayarlara ilgili yönetim işlemlerini taşı. Geri bildirimi ikincil yap. | Eski bağlantılar, açık oturumlar, erişilebilir klavye akışı, belirsiz sonuç makbuzları ve gelişmiş araçlar kaybolmaz. |

Her aşamada masaüstü, dar ekran ve grafik yan panelini karşılaştır. Bağlı terminal ile örnek görünümün ortak sunumunu yalnız davranış eşdeğerliği kanıtlanınca birleştir. Finansal işlemleri yerel arayüz deneylerinden ayrı tut.

[53. turda](VERIFICATION_STATUS.md#53-tur--izleme-ve-onay) duraklatılmış izleme ve [davranış incelemesindeki](VERIFICATION_STATUS.md#davranış-incelemesi) dört başarısız kontrol yerelde düzeltildi. NEUTRAL kalan emri, yabancı emir ve yanlış sembol bulguları ile seçili inceleme dışındaki testlerin elle doğrulanması açık.

[65. turda](VERIFICATION_STATUS.md#65-tur--gtc-ve-iptal) uzak GTC ve yönetim kapsamı Demo kabulünü geçti. [67. turda](VERIFICATION_STATUS.md#67-tur--rezerv-reddi) SINGLE portföy ve rezerv reddi yerelde doğrulandı.

[Konsolidasyon kabulü](VERIFICATION_STATUS.md#konsolidasyon-kabulü) tamamlandı ve kaynak yerel Git geçmişinde sabitlendi. Yayın öncesinde [açık kabulleri](VERIFICATION_STATUS.md#açık-kabuller) ve [ayrı koşuları](../scripts/README.md#test-keşfi-ve-ayrı-koşular) gözden geçir. [Paketleme](../deploy/github/README.md#yerel-paket-kabulü) ve dağıtım için yetki sınırlarını koru.

## Risk denetimi sonrasında web emri sadeleştirmesi

[Sekiz aşamalı planda](EMIR_SADELESTIRME.md) SINGLE için ilk üç aşamanın hedeflenen kabulleri ve aşama 4 yerel kabulü geçti. [Aşama 5](VERIFICATION_STATUS.md#70-tur--kilitte-geç-dolum) için yerel kabul geçti. [71. tur](VERIFICATION_STATUS.md#71-tur--stop-yenilemesi) ile aşama 6 SINGLE yerel kabulü geçti. Aşama 7'de [stop yenileme ve alt emir kapanışı](VERIFICATION_STATUS.md#72-tur--stop-testleri) denetlendi. [Manuel kapanış](VERIFICATION_STATUS.md#73-tur--manuel-kapanış-testleri) ile seçili SINGLE test denetimi geçti. [Aşama 8 yerel deneyleri](VERIFICATION_STATUS.md#74-tur--işçi-devri) çalışan işçiyle geçti. [75. turda](VERIFICATION_STATUS.md#75-tur--işçi-durduğunda-kapanış-kaydı) işçi kapalıyken kapanış kaydı ve iki karma hesap ekranı geçti. [76. turda](VERIFICATION_STATUS.md#76-tur--iptal-günlüğü) paket geçti. API, eski iptal günlüğü ve iki MARKET kapanışı doğrulandı. Kalıcı düzeltme sonrasında GTC iptali, iki kimlik kaydı ve iki sağlık kontrolü geçti. Chrome bağlantısı sağlandığında 65. ve 76. tur iptal nedenlerini ve iki MARKET kapanışının güncel makbuzlarını yeniden yüklemeden sonra mevcut kayıtlardan doğrula. Bu kontrol yeni emir gerektirmiyor.

## Uzun süreli Demo veya gerçek Binance öncesi

Kesintiye dayanıklı dağıtımı ilk uzun süreli Demo pozisyonundan ve gerçek hesap açılışından önce gözden geçir. Kısa Demo testinde açık pozisyonla manuel yeniden başlatma izni bu aşamalara taşınmaz. [Dağıtım kararı](ARCHITECTURE_DECISIONS.md#dağıtım-ve-oturum-devri)

## Dış takipler

GRID hücre açılışı, koruma ve kapanışı ile NEUTRAL dolum, azaltma, yenileme ve terminal mutabakatını ayrı doğrula. Teşhis kaydının [kabul kapsamını](ERROR_RECORDS.md), kesintisiz pilotu, sunucu dışı yedek ve restore deneyini açık tut. AI entegrasyonu için önce veri sözleşmesi, salt okunur yetki ve insan onayı sınırları değerlendirilecek. Bu takipler dış işlem izni vermez.
