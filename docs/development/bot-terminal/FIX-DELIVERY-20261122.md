# Bot düzeltmelerinin teslimi — 22 Kasım 2026

17 bulgunun durum ve kapsam eşlemesi [takip listesinde](FIX-TRACKER-20261122.md).
Bu çalışma yeni bir strateji veya risk profili getirmez. İşlem büyüklüğü,
max_positions=1, sahiplik, borsa filtreleri, teminat rezervi ve onay koşulları
korunur. Finansal POST/DELETE otomatik tekrarı eklenmedi.

## Çalışan uygulama

Yerel web: http://127.0.0.1:8765/?view=bot.
Son doğrulamada worker FRESH, execute-demo açık, hata kodu yok ve kuyruk boş.
Servisler yalnız global yürütücü kilidi boşken ve bekleyen finansal iş
bulunmadığı doğrulandıktan sonra yeniden yüklendi.

Uygulama şeması 16'ya sürümlü/atomik migration ile geçirildi. Migration
mekanizması önceki uygulama deposunun yedeğini aldı. Finansal yürütme deposu
yerine uygulama deposuna yalnız job timing ve worker progress tabloları
eklendi. Fill checkpoint'leri yürütme deposunda hesap/oturum/plan kimliğine
bağlıdır; önceki emir/plan kimlikleri yeniden yazılmaz.

## Ölçülen değişimler

| Alan | Önceki ölçüm | Yeni ölçüm |
|---|---:|---:|
| Hesap snapshotı örneği | 825.998 bayt | 12.386–12.387 bayt |
| Doğrulanmış yerel snapshot GET medyanı | Önceden ayrı uç yoktu | yaklaşık 26,7 ms / üç örnek |
| 100 bekleyen planın listelenmesi | 10.300 SELECT / 2,35 sn | 203 SELECT / 0,052 sn |
| Boş kuyrukta yönetim çağrısı | İki tam tur | Bir tam tur |

Snapshot örneklerinin hesap içerikleri aynı değil: yeni örnekte pozisyon
yok. Büyük farkın ana nedeni, eski PUBLIC_QUERY sonucunun tekrar
kopyalanmasının kaldırılmasıdır. Yerel cache GET süresi yeni borsa verisi
toplama süresi değildir; snapshot observed_at ve stale denetimleri korunur.
Tek canlı okuma işinin run süresi 3,30 saniye, kuyruk süresi 0,39 saniyeydi;
bu tek örnek bir P95/SLA iddiası değildir.

Fiziksel SQLite dosyasına VACUUM uygulanmadı. Başarılı ephemeral snapshot ve
analizler artık 24 saat tutulur, partiler en fazla 200 satırdır. Eski büyük
satırların süresi doldukça alan yeniden kullanılabilir; finansal intent,
komut, onay ve belirsiz sonuç kanıtları bu temizlikle silinmez.

## Mevcut işlem hakkında doğrulama

Önceki BTCUSDT oturumu CLOSED ve inaktif. Gerçek Demo GET sorgusu mevcut
STOP_MARKET korumasının FINISHED olduğunu, 0.0013 miktarın 59842.5 ortalama
gerçekleşmeyle kapandığını gösterdi. Trigger zamanı 1795314640044 ms;
düzeltme çalışması ve bu turdaki proje başlatmasından öncedir. Hedef
TAKE_PROFIT_MARKET EXPIRED durumunda. Oturumun ayrı bot piyasa çıkışı listesi
boş. Son hesap okumasında açık pozisyon ve etkin bot oturumu yok.

Bu tur yeni giriş veya pozisyon kapatma onayı gönderilmedi. Önceden
yetkilendirilmiş otomatik yönetim modu korunarak çalıştırıldı; yeni özellik
testleri canlı emir üretmek için kullanılmadı.

## Güvenlik sözleşmeleri

- GRID/NEUTRAL ve SINGLE, son derleme değişirse reserve/claim/ilk POST öncesi
  durur. Bu aşamada mint edilmiş kullanılmayan yetki iptal edilerek sembol
  slotunun yeni önizlemeyi kilitlemesi önlenir.
- Geçici GET hatası ancak aynı yönetim çağrısında finansal mutation
  denenmediği ve belirsiz finansal niyet olmadığı kanıtlanırsa global halt
  üretmez. Unknown veya mutation sonrası başarısız okuma fail-closed kalır.
- Cache yalnız görüntü/senaryodur. PREVIEW_PLAN, yetki ve CONFIRM cache'den
  üretilmez. Onayda taze hesap/risk/filtre ve kapsam kontrolü devam eder.
- Timer bütçesi sonraki HTTP çağrılarında ve paralel GET thread'lerinde
  ortak deadline olarak denetlenir. Salt okunur monitor turu timer'a süre
  bırakmak için ertelenebilir; bu durum başarılı izleme gibi gösterilmez.
  Süresi geçen/belirsiz timer kör yeniden kurulmaz. Bu, ağ/OS kesintilerinde
  mutlak gerçek zamanlı heartbeat garantisi değildir.
- Fill checkpoint'inin hesap, plan, oturum, başlangıç zamanı ve içeriği
  doğrulanır. Devam fromId ile yapılır; timestamp+1 kullanılmaz. Altı günlük
  boşluk veya checkpoint'i olmayan eski oturum kendiliğinden sahiplenilmez.
  Cursor desteklemeyen adaptörler önceki sınırlı davranışı korur.
- Süreç heartbeat'i, worker fazı ve son başarılı oturum uzlaştırması ayrıdır.
  Yeni/taze bir retry veya timer ertelemesi başarılı izleme sayılmaz.

## Test ve kanıt

20 ilgili backend modülünde 415 test geçti. Son yetki temizliği, cache,
timer ertelemesi ve eski sağlık kaydı uyumluluğunu içeren 12 hedefli test de
son kaynak üzerinde geçti; bu sayılar örtüşür ve birbirine eklenmez.
Frontend'in 536 testi, TypeScript denetimi ve üretim derlemesi geçti.
Tam Python deposu paketi bu tur yeniden çalıştırılmadı.

Fill cursor gerçek Demo geçmişiyle ayrıca doğrulandı: geçici yürütme DB'si
ve GET dışındaki yöntemleri reddeden adaptörde ilk tam okuma ve sonraki ID
okuması aynı iki fill kaydını verdi. Canlı yürütme veritabanına checkpoint
testi yazılmadı. Uzun oturum/gap/tamper senaryoları izole fixture'larla test edildi.

Kanıtlar `reports/bot-fixes-20261122/` altında:
backend-tests.log, test-summary.json, final-targeted-tests.log,
frontend-tests.log, build.log, live-snapshot.json, final-runtime.json,
plan-list-measurement.json, history-shadow.json, session-closure.json.

Kalan ürün sınırları: cache atomik borsa görünümü değildir; ağ kesintisinde
borsada kalan emirlerin riski sürer; genel ürün/COIN-M/Spot desteği bu
değişikliklerle genişletilmedi. Çoklu kullanıcı/çoklu makine yük kapasitesi
ve uzun süreli kesintisiz çalışma için ayrıca yük testi gerekir. Hiçbir
başarılı test bütün olası piyasa ve ağ koşullarının garantisi olarak sunulmaz.
