# Grafik performansı ve doğruluk incelemesi

22 Kasım 2026. İnceleme, çalışma ağacındaki mevcut grafik ve terminal değişiklikleri üzerinde yapıldı. Canlı veri yolunda iki farklı durumun ayrılması önemli. Mum değiştiğinde doğrulama, gösterge hesabı ve seri yazımı çalışabiliyor. Kullanıcı yalnızca imleci hareket ettirdiğinde ise aynı geçmiş için bu hesapları tekrarlamanın maliyeti doğrudan etkileşime yansıyor.

## Bulgular ve uygulanan düzeltmeler

| Yol | Önceki davranış ve etkisi | Uygulanan değişiklik |
| --- | --- | --- |
| Gelen mumlar | Tek mumluk güncellemede bile bütün zamanlar bir Map içine ekleniyor, dizi yeniden kuruluyor ve sıralanıyordu. | `types.ts` sıralı iki girdiyi birleştiriyor. Olağan son mum güncellemesinde değişmeyen başlangıcı bir kez kopyalıyor. Araya giren mum, daha eski düzeltme, kapanmış mumun yeniden açılmasını engelleme ve 4.000 mum sınırı korunuyor. |
| Yeniden bağlantı | Üretici ve paket sayaçları önceki değerleriyle eşleştiğinde kabul edilen yeni anlık görüntü ekrana yazılmayabiliyordu. Durum ile görünen fiyat ayrışabiliyordu. | `renderRecovery.ts` kabul edilen mum dizisinin değişmesini de çizim nedeni olarak işliyor. Aynı veriye ait olağan bağlantı sinyali yalnızca durumu güncelliyor. |
| Fiyat ve hacim serisi | Son iki mumdaki zamanlardan biri kaldırıldığında sıradan bir ekleme eski zamanı motorda bırakabiliyordu. Geçmişi karşılaştırmak için ara diziler üretiliyordu. | `seriesWriter.ts` örtüşen konumlardaki zaman değişimini saptayınca iki seriyi birlikte kuruyor. Normal akışta aynı mum nesnesini yeniden yazmıyor. Artımlı yazımın yarıda kalması durumunda iki seriyi yeniden kuran kurtarma yolu korunuyor. |
| Veri kanıtı | Altı sayısal alanın her biri için ayrı tampon ve bayt başına metin dönüşümü yapılıyordu. Bu iş güncelleme kabul edilirken ana iş parçacığında çalışıyor. | `evidence.ts` sekiz baytlık tamponu yeniden kullanıyor. Python referanslarıyla sınanan bayt sırası, sıfır normalizasyonu ve SHA-256 girdisi korunuyor. |
| İmleç ve veri penceresi | İmleç olayı geçmiş kalitesini yeniden tarıyor, seçilen mum değişince panel zaman ızgarasını tekrar doğruluyordu. Birkaç bileşen aynı mum aramasını ve fiyat karşılaştırmasını ayrı ayrı yapıyordu. | Veri penceresi son görünümün hazırlık sonucunu kullanıyor. OHLC etiketi, oturum ve mıknatıs aynı ikili mum aramasını kullanıyor. Oturumun hassas ondalık değerlerini hazırlayan kod tek yerde toplandı. |
| Fiyat biçimleme ve piyasa araması | İmleç hareketi yeni sayı biçimleyicileri oluşturuyor, grafik durumu yenilendiğinde aynı arama tekrar çalışıyordu. | Fiyat ve gösterge metinleri basamak sayısına göre biçimleyiciyi paylaşıyor. Piyasa araması katalog, sorgu veya favori filtresi değiştiğinde yenileniyor. |

## Doğrulamanın kapsamı

- Önceki mum birleştirme koduyla yapılan karşılaştırmada, farklı konumlardan düzeltme ve ekleme içeren 250 deterministik senaryo aynı mum dizisini üretti. 4.000 mum üzerinde iki satırlık güncellemeyi 300 kez işleme süresi 84,7 ms'den 3,4 ms'ye düştü (yedi turun ortancası). Bu deney yalnızca veri birleştirmeyi ölçmek için veri kanıtı içermeyen test paketleri kullandı.
- Ön yüzde 539 test, arka uçta akış, geçmiş sınırı, veri kanıtı ve saat denetimi için 38 test çalıştırıldı. Üretim paketi TypeScript kontrolüyle derlendi.
- Yeni regresyon örnekleri eşit sayaçlı yeniden bağlantıyı, seriden eski zamanın kaldırılmasını, aynı mumun tekrar yazılmamasını ve 4.000 mum sınırında iç içe geçen geçmiş düzeltmelerini kapsıyor.
- Node ölçümünde 4.990 satırın kanıt için hazırlanması, iki ısınma turundan sonraki yedi turun ortanca değerinde 50,0 ms'den 3,8 ms'ye indi. Bu süre yalnızca sayısal alanların hazırlandığı adımı kapsıyor. Ağ aktarımı, bütün paketin doğrulanması ve ekran çizimi ayrı maliyetler.
- Tarayıcı düzeneği gerçek üretim paketine yerel, deterministik veri gönderiyor. 4.000 mum ve 200 çizimle yakınlaştırma, kaydırma ve bir çizim tutamacını sürükleyip iptal etme davranışını denetliyor. Geçmişte gezinirken yeni bir mum geldiğinde görünür zaman aralığını ayrıca kontrol ediyor.

## Kalan maliyetler

Tarayıcı ölçümünde ana düzeltmeleri içeren pakette üç ayrı 60 saniyelik koşunun p95 kare aralığı 16,8 ms oldu. Projenin hedefi en fazla 33,34 ms. İlk koşuda en büyük aralık 50,1 ms ve uzun görev sayısı 12 idi. Diğer iki koşuda maksimum 33,4 ms ve uzun görev sayısı sıfırdı. Son iki küçük kod sadeleştirmesini içeren üretim paketinin 10 saniyelik profilinde 597 örnek, p95 16,8 ms, maksimum 33,4 ms ve sıfır uzun görev kaydedildi. [Üç uzun koşu](../../reports/chart-audit-final-20261122.json) · [Son paketin profili](../../reports/chart-audit-release-20261122.json)

1. **Çizim etiketlerinin ekrandaki sınırları.** Kısa Chromium profilinde `getBoundingClientRect` ve SVG nitelik yazımları öne çıktı. `drawingLabels.ts` etiket çakışmalarını belirlemek için dönüştürülmüş ekran koordinatlarını okuyor. Seçim, yakınlaştırma veya yazı tipi değiştiğinde önceki ölçüyü kullanmak etiketleri yanlış gizleyebilir. Profil tek başına bu çağrıların tamamını etiket yerleşimine bağlamıyor.
2. **Çok sayıda açık gösterge.** `indicatorCalculator.ts` geçmiş düzeltmelerini yakalamak için öneki karşılaştırıyor. `useIndicatorLayers.ts` etkin VWAP serilerini mum dizisi üzerinden yeniden hesaplıyor. Özellikle tam ondalık hacimli VWAP ve açık veri penceresi için canlı fiyat güncelleme süresi ayrı ölçülmeli. Referans hesaplarla sayısal eşitlik burada temel başarı ölçütü.
3. **Fiyatın ekrana ulaşma gecikmesi.** `agentrader/api/market.py` bağlantı başına 250 ms aralıkla akış durumunu alıyor, ardından gönderim gerekip gerekmediğine karar veriyor. `market_feed.py` bu sırada veri özetlerini ve paket kopyalarını hazırlıyor. Çok sekmeli kullanımda bu maliyet tekrar eder. Tarayıcının kare aralığı sunucudaki bu beklemeyi ölçemez.
4. **4.000 mumluk pencerenin ileri kayması.** En eski mumun seriden gerçekten silinmesi için motor verisi yeniden kuruluyor. Yalnızca yeni mumu eklemek eski veriyi ve zaman eksenini motorda bırakabilir. Bu işlem açık mumun her fiyat değişiminden ayrı değerlendirilmeli.

Gerçek sağlayıcı gecikmesi, fiziksel dokunmatik yüzey, mobil GPU ve uzun oturumda bellek büyümesi için bu koşulardan sonuç çıkarılamaz.
