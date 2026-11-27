# Emir oluşturma akışı incelemesi — 21 Kasım 2026

Kapsam: bağlı Demo terminalinde SINGLE/Market/Limit formu, ortak grid form
geçişleri, canlı hesaplama, önizleme, onay kuyruğu ve son SINGLE gönderim sınırı.
Bu çalışma yeni borsa emri veya hesap ayarı değişikliği yapmaz. Daha önce açılmış
Demo pozisyonu geliştirme testi olarak kullanılmaz.

## Bulgular ve değişiklikler

| Bulgu | Sonuç | Düzeltme |
| --- | --- | --- |
| SINGLE ön kontrol parmak izi değişken Mark değerlemesini içeriyordu. | Sabit limit fiyatı ve aynı miktar, küçük fiyat hareketinde `PLAN_PREFLIGHT_CHANGED` alabiliyordu. | Kimlik; plan digest, yürütülecek miktar, giriş, hedef ve korumaları bağlar. Piyasa değerlemesi yeniden hesaplanır; planın bütçesi, drift sınırı ve sunucu risk profili her defasında geçmelidir. Grid karşılaştırması gevşetilmez. |
| Onaydan sonra runner yeniden derliyor, ancak son derlemeyi gösterilen emre bağlamıyordu. | İkinci ve son görünüm arasında miktar değişirse başka miktar gönderilebilirdi. | Web SINGLE yürütmesinde son derlemenin kimliği rezervasyon, claim ve POST öncesinde tekrar karşılaştırılır. Fark varsa sıfır gönderimle ret. |
| Son iş durumu, başarısız GET/poll sonucunda arayüz callback'ine ulaşmıyordu. | Kullanıcı onay penceresinde eski durumu görüyordu. | Her gözlenen iş durumu callback'e aktarılır; hata ve iş kimliği modal ve Kayıtlar içinde görünür. |
| Aynı modal başarısız/belirsiz onaydan sonra yeniden kullanılabiliyordu. | Tekrar tıklama aynı başarısız işi döndürüyor, bazen hiç tepki yokmuş gibi görünüyordu. | Her önizleme için tek arayüz onay denemesi. Bekleyen/belirsiz sonuçta yeniden önizleme kapalı; kayıtlı iş izlenir. Yalnız açıkça yürütme öncesi ret kodları yeni önizlemeye izin verir. Backend tekilleştirmesi korunur. |
| Onay gönderildikten sonra süre dolması “işlem gönderilmedi” mesajı gösterebiliyordu. | Kullanıcı yanlışlıkla işlemin gönderilmediğini düşünebilirdi. | Gönderilmiş talep ile hiç gönderilmemiş süresi dolmuş önizleme ayrılır; süre dolması gönderilmiş talebi iptal etmez. |
| HTTP isteklerinin süresi sınırsızdı; kayıp sonuçta kimlik taşınmıyordu. | Arayüz sonsuza kadar meşgul kalabiliyor ve kullanıcı tekrar göndermeye yönelebiliyordu. | İstek başına 15 saniye iptal sınırı; POST tekrar edilmez. Talep kimliği, kabul edilmişse iş kimliği hatada korunur. Bu sınır server işini iptal etmez. |
| Sembol değişirken eski fiyatlar ve uçuşta hesap yanıtları taşınabiliyordu. | Yeni sözleşmede eski fiyat veya Mark görünümü kalabiliyordu. | Sembole özgü fiyatlar/tetik/hedefler temizlenir. Önceki hesap isteğinin nesli geçersizleştirilir ve yeni okuma istenir. |
| Fiyat adımı/gelişmiş alan retleri formda yeterince yerelleşmiyordu. | Kullanıcı hatayı ilgili alanda düzeltemiyordu. | Limit, stop ve çoklu hedef fiyatlarında tam ondalık tick denetimi; kaldıraç/drift/tetik için alan hataları ve ilgili detayın açılıp odaklanması. Market ve priceMatch risk referansı fiyat adımına zorlanmaz. Backend doğrulaması otoritedir. |
| Bütçe türü ile ana alan etiketi farklılaşabiliyordu. | Nominal bütçe, teminat ve azami kayıp karışabiliyordu. | Ana bütçe etiketi seçilen bütçe türüne uyar. |
| Taslak hesap ayarları ile borsanın mevcut ayarları farklı olabiliyordu. | Tekrarlanan hesap modu/kaldıraç/marjin retleri. | Canlı senaryoda mevcut ayarlar gösterilir. Açık düğme yalnız güncel veriyi taslağa kopyalar; borsa ayarı değiştirmez. |
| Hesap görünümünün dört bağımsız okuması seri çalışıyordu. | 15 saniyelik güncellik penceresi gereksiz yere tüketilebiliyordu. | Var olan en fazla dört salt okunur bağımsız transport kopyası kullanan `read_many` yolu kullanılır. Şema ve toplam güncellik sınırı korunur. |
| Hazır worker ile duraklatılmış oturum takibi farklı durumlardı; uyarı yalnız Hesap görünümündeydi. | Yeni işlem ekranında takip sorunu gözden kaçabiliyordu. | Son hesap görünümünde duraklatılmış oturum varsa bütün sekmelerde açık uyarı ve Hesap bölümüne geçiş gösterilir. Duraklatma otomatik kaldırılmaz. |

## Onay sözleşmesi

Onay, önizleme digest'i ve hesap kimliğine ek olarak planı ve sunucu risk
profilini bağlar. SINGLE yürütmesinde aynı emir miktarı, giriş seçenekleri ve
korumalar korunur. Yeni piyasa verisi tüm mevcut hesap/pozisyon sahipliği,
güncellik, fiyat sapması, teminat, filtre ve risk kontrollerini tekrar geçmelidir.
Referans fiyatı, miktar, risk profili veya tolerans otomatik genişletilmez.

Kuyruk `SUCCEEDED` sonucu tek başına dolum demek değildir. Kullanıcıya iç sonuç
durumu (`MANAGING`, `UNKNOWN`, `APPLIED` vb.) ayrıca gösterilir. Ağ kopması,
bekleyen talep veya `NEEDS_REVIEW`, yeni POST için gerekçe değildir.

## Doğrulama

- İzole backend regresyonları: aynı miktarlı limit emri ve tolerans içi Mark
  değişimi; önizleme/son derleme arasında miktar değişiminde sıfır POST;
  eski onay, başka hesap/digest, mükerrer onay, kayıp yanıt ve koruma akışları.
- React/DOM regresyonları: süre dolumu, gönderilmiş talebin süre dolumu,
  ret mesajının modal içinde kalması, ikinci onayın engellenmesi, kayıp POST/GET,
  istek süresi, fiyat adımı, bütçe etiketi ve açık hesap ayarı aktarımı.
- Test çıktıları: `reports/order-flow-backend-tests.log` ve
  `reports/order-flow-frontend-tests.log`. Nihai çalıştırma özeti bu dosyalarda.
- Genel backend turu: 1.763 test; 9 test çalışan Demo yürütücüsüyle varsayılan
  runtime kilidinde çakıştı. Bu testlerin bulunduğu dört modül, `.env`/gerçek
  veri içermeyen ayrı geçici kaynak kopyasında yeniden çalıştırıldı: 58 test,
  tamamı başarılı. `reports/order-flow-isolation-tests.log` bu tekrarın kaydıdır.
- Nihai tam arayüz turu: 531 test başarılı; TypeScript ve üretim derlemesi başarılı.
- İş takip penceresi toplam 90 saniyeyle, tek HTTP isteği 15 saniyeyle
  sınırlanır. Yavaş hesap okuması bittikten sonra en az 3 saniye ara verilir;
  böylece eski gözlem zamanı yüzünden arka arkaya hesap işi oluşturulmaz.

## Uygulama sınırı

Yerel arayüz derlemesi API'nin statik varlıklarına yazılır. Çalışan Python
worker yeni modülleri ancak kontrollü yeniden başlatma ile yükler. Aktif oturum
veya yürütülmekte olan onay bulunuyorsa bu inceleme onları sonlandırmaz,
yeniden onaylamaz veya emirlerini iptal etmez. Yeni borsa yürütme kabul testi
bu bakım çalışmasının parçası değildir.

Yerel worker, yürütme kilidi alınabilen boş anda ve bekleyen kullanıcı işlemi
olmadığı doğrulanarak yeniden başlatıldı. Son kontrolde `FRESH`, yürütme modu
açık ve worker hata kodu boştu. Önceden açılmış oturum `PROTECTED` kaldı;
borsada STOP_MARKET ve TAKE_PROFIT_MARKET korumaları GET ile görüldü. Oturumun
yeniden başlatmadan önce kaydedilmiş `READ_RETRIES_EXHAUSTED` takip duraklatması
korundu. Bu durumu gidermek ayrı salt okunur uzlaştırma ve izlemeye dönüş
akışını gerektirir; duraklatma kaydı elle silinmedi.
