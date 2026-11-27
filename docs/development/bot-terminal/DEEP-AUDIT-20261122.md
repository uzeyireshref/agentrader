# Botun kapsamlı teknik incelemesi — 22 Kasım 2026

## Sonuç ve kapsam

Botun yavaşlığı tek bir frontend bileşeninden kaynaklanmıyor. En somut iki
etken, hesap snapshotlarına büyük geçmiş komut sonuçlarının tekrar gömülmesi
ve bütün işler çevresinde seri REST uzlaştırmasının tekrarlanması. Bunlara
kuyruk, veri tazeliği, plan listeleme ve hata sonrası toparlanma davranışları
ekleniyor. Ayrıca GRID/NEUTRAL son derleme ile kullanıcı önizlemesi arasında
SINGLE'deki kadar güçlü bir bağ bulunmuyor.

Bu çalışma analiz teslimidir. Üretim Python/TypeScript kodu, risk profili,
borsa emirleri ve hesap ayarları değiştirilmedi. Worker başlatılmadı veya
yeniden başlatılmadı; API'ye iş, önizleme veya onay gönderilmedi. İnceleme
betikleri yalnız salt okunur yerel veritabanı sorguları ve geçici depolarda
sahte borsa kullanır. Testler ayrı kaynak kopyasında çalıştı.

İnceleme anında 127.0.0.1:8765 erişimi reddedildi ve ilgili web/worker süreci
görülmedi. Kalıcı kayıtta mevcut SINGLE oturumu MANAGING ve paused=false,
fakat sağlık kaydı yaklaşık 14,8 saat eskiydi. Bu kayıt güncel izleme veya
borsada güncel koruma kanıtı değildir. Önceki teslimdeki başarılı uzlaştırma
sonucu tarihli kanıttır; burada canlı işlem durumu yeniden doğrulanmadı.

## Korunacak önceki davranışlar

- Mevcut BTCUSDT SINGLE oturumu, plan/hesap bağı ve emir kimlikleri korunmalı.
- max_positions=1 ve diğer risk sınırları artırılarak hata gizlenmemeli.
- TARGET_SYMBOL_OCCUPIED doğru bir ret; aynı sembolde bağımsız ikinci giriş
  açmak için sahiplik denetimi gevşetilmemeli.
- Her finansal niyet gönderimden önce kalıcı olmalı; belirsiz POST/DELETE
  özgün kimliğiyle sorgulanmalı, kör tekrar yapılmamalı.
- İncelenen emir ile son yürütme parametrelerinin bağı korunmalı; fiyatın
  değişen değerlemesiyle emrin değişmesi birbirine karıştırılmamalı.
- Saat eşitleme, yalnız GET için sınırlı -1021 toparlanması, tek yürütücü
  kilidi, koruma doğrulaması ve teminat rezervleri korunmalı.
- Hesaplama bir senaryodur; emir uygunluğu ve kullanıcı onayı yerine geçmez.

## Yöntem ve ölçümler

Kaynak incelemesi frontend polling → yerel HTTP kuyruğu → worker admission →
plan/komut önizlemesi → onay → risk rezervi → emir günlüğü → transport → sonuç
sorgusu → koruma/izleme/toparlanma zincirini kapsadı. SINGLE, GRID, NEUTRAL,
timer ve çoklu oturum yolları karşılaştırıldı. Dış API sözleşmelerine ilişkin
yeni bir iddia veya güncel Binance performans ölçümü yapılmadı.

Yerel kayıtların son 2.000 satırında görülen süreler aşağıdadır. Bunlar
created_at ile terminal updated_at farkıdır: kuyruk ve yürütme birleşiktir,
yalnız ağ veya CPU süresi değildir. Örnekler önceki sürüm ve arızaları da
içerir; son düzeltmenin tek başına performans karşılaştırması sayılamaz.

| İş | Örnek | Medyan | P95 | Açıklama |
|---|---:|---:|---:|---|
| SNAPSHOT | 1.672 | 6,18 sn | 22,55 sn | 1.614 başarılı, 54 hata, 4 inceleme |
| ANALYZE_PLAN | 299 | 12,88 sn | 30,08 sn | 204 başarılı, 95 hata |
| PREVIEW_PLAN | 17 | 12,77 sn | 27,07 sn | 6 başarılı, 11 ret/hata |
| CONFIRM | 5 | 12,15 sn | 18,85 sn | Çok küçük örnek; maksimum 76,81 sn |

Eski kesintiden kalan NEEDS_REVIEW snapshotında yaklaşık iki günlük terminal
süre vardır; bu normal snapshot süresi veya ağ gecikmesi olarak yorumlanmadı.
P95 küçük örneklerde interpolasyonsuz sıra istatistiğidir.

Diğer doğrudan ölçümler:

| Ölçüm | Sonuç |
|---|---:|
| Uygulama SQLite dosyası | 1.123.115.008 bayt |
| Bütün bot işleri | 2.294 |
| Bütün SNAPSHOT sonuçlarının metin toplamı | 1.116.110.597 bayt |
| Son başarılı snapshot | 825.998 bayt |
| Bunun commands alanı | 812.267 bayt — yaklaşık %98,3 |
| En büyük geçmiş komut | PUBLIC_QUERY, 810.600 bayt |
| Son 2.000 satırdaki snapshot ortalama sonuç boyutu | 666.878 bayt |
| Tek korumalı SINGLE'in bir yönetim turu | 10 GET + worker saat sorgusu |
| Beş kayıtlı grid emri bulunan örnek yönetim turu | 14 GET + saat sorguları |

Sahte borsada SINGLE yönetiminin yerel CPU/SQLite süresi yaklaşık 5,5 ms,
GRID örneğinin 6,2 ms çıktı. Bunlar gerçek ağ hızını ölçmez; bu iki küçük
senaryoda hesaplamanın kendisinin saniyelik gecikmeyi açıklamadığını gösterir.

## Bulgular

Öncelik tanımı: P1 onay tutarlılığı, toparlanma veya ciddi kapasite sorunu;
P2 kullanılabilirlik/ölçeklenme sorunu; P3 izlenebilirlik ve bakım iyileştirmesi.
Bir satırın P1 olması canlı hesapta zarar oluştuğu anlamına gelmez.

### B01 — Hesap görünümleri geçmişteki büyük sorguları tekrar kopyalıyor [P1, ölçüldü]

`BotEngine.snapshot` her seferinde `commands.list()` sonucunu ekliyor.
`ExchangeCommands.list` son 200 komutun ayrıntılı sonucunu getiriyor. Böylece
bir defa okunmuş piyasa geneli sorgusu sonraki bütün hesap snapshotlarına
gömülüyor; her biri uygulama kuyruğunda ayrıca kalıcılaştırılıyor.

Son görünümde 826 KB'nin 812 KB'si bu alandı. Bütün snapshot sonuçları yaklaşık
1,116 GB tutuyor; SQLite freelist=0 olduğundan büyüklük yalnız eski boş
sayfalardan kaynaklanmıyor. Bir 810 KB sorgunun tekrar tekrar saklanması
JSON kodlama/hash, DB yazımı, HTTP, tarayıcı ayrıştırma ve bellek maliyeti yaratıyor.

Çözüm: hesap görünümünde komut özeti ve sonuç referansı taşı; ayrıntıyı kimlikle
ve talep üzerine aç. Büyük okuma sonuçlarını tek kez sakla, snapshotlara
kopyalama. Kalıcı finansal günlüğü ve sonuç bütünlük doğrulamasını koru.
Örnek veride commands çıkarılınca yaklaşık 14 KB kalıyor; gerçek yeni DTO'nun
boyutu uygulanıp ölçülmeli. Bu oran toplam gecikmenin aynı oranda düşeceği
anlamına gelmez.

Kod: `application/bot_engine.py:143–147`, `bot/exchange_commands.py:179–191`.

### B02 — Bir saniyelik worker ayarı bir saniyelik takip sağlamıyor [P1, ölçüldü]

Worker boş kuyrukta bile iş kontrolünden önce ve sonra `monitor` çalıştırıyor.
Tek basit SINGLE için iki turda yaklaşık 22 HTTP okuması oluşuyor: her turda
10 yönetim GET'i ve bir saat GET'i. Gerçek çevrim, bu çağrıların süresi artı
sondaki bir saniyelik sleep'tir. Önce/sonra bariyeri, işin tehlikesine veya
son izleme zamanına göre değişmiyor.

Çözüm: tek yazarı koruyan, oturum bazında son başarılı kontrol ve sonraki
zorunlu kontrol zamanını bilen zamanlayıcı. Uzun komutlar sırasında koruma
kontrol noktalarını koru; aynı değişmemiş oturumu gereksiz biçimde iki kez
tam doğrulama. Finansal iş öncesindeki gerekli taze okuma kaldırılmamalı.

Kod: `application/bot_worker.py:194–227`, `bot/v2_runner.py:287–367`.

### B03 — Okumalar da yönetim ve onayla aynı yürütücüyü bekliyor [P1, kaynakla doğrulandı]

SNAPSHOT, senaryo hesaplaması, önizleme, onay, geçmiş sorguları ve otomatik
yönetim aynı global execution_lock altında çalışıyor. Okuma önceliği düşük
olsa da başlamış uzun bir iş kesilmiyor. Bir sekmedeki analiz diğer sekmenin
hesap görünümünü ve sonraki onayını bekletebiliyor.

Çözüm: arayüz okumalarını, güvenilir yazıcının ürettiği son salt okunur
projeksiyondan sunmak; senaryo hesaplarını salt okunur adaptörle ayırmak;
hesap/simge bazında aynı anda gelen okumaları birleştirmek. Kullanıcı onayı
yine tek yürütücüde taze risk/hesap/kimlik kontrolünden geçmeli. İkinci bir
finansal writer açmak veya global kilidi silmek uygun çözüm değildir.

### B04 — GRID/NEUTRAL son derleme incelenen özetle bağlanmıyor [P1, GRID deneyle doğrulandı]

BotEngine onay sırasında bir kez derleyip önizleme fingerprint'ini kontrol
ediyor. Ardından runner.open tekrar snapshot alıp derliyor. SINGLE'e
expected_preflight aktarılıyor; GRID/NEUTRAL'e aktarılmıyor.

İzole GRID deneyinde Mark 75.725'ten 75.490'a değişti: yaklaşık 31 bps, planın
50 bps sınırının içinde. Hücre sınırı geçildiği için başlangıç miktarı
0,0009'dan 0,0018'e çıktı. Fingerprint değişmesine rağmen doğrudan runner
yürütmesi sahte emirleri oluşturdu. Test geçici DB ve bellek borsasıyla yapıldı;
normal web onayındaki iki okuma arasına gerçek ağ yarışı sokulmadı. Kaynakta
bu son karşılaştırmanın eksikliği açık; NEUTRAL aynı eksik imzayı taşıyor,
onun miktar değişimi ayrıca deneyle gösterilmedi.

Çözüm: bütün stratejilerde son derlemeyi incelenen fingerprint'e bağla;
fark varsa reserve/claim/ilk POST öncesi dur. Risk sınırına uyulması,
kullanıcının gördüğü başlangıç miktarıyla eşleşme denetiminin yerine geçmez.
Bu düzeltme mevcut SINGLE davranışını değiştirmeden genişletilebilir.

Kod: `application/bot_engine.py:225–248`, `bot/grid_runner.py:105–135`,
`bot/neutral_runner.py:66–88`.

### B05 — Geçici GET hatası kalıcı global halt bırakıyor [P1, tekrar üretildi]

V2Runner.manage, salt okunur çağrıda bile her ValueError/ExchangeError için
global halt yazar. Worker geçici okuma için sınırlı retry yapabiliyor; fakat
başarılı retry bu halt'ı kendiliğinden kaldırmıyor. İzole deneyde başarısız
GET → başarılı read-only MANAGING sıralamasından sonra halt hâlâ vardı.

Önceki RESUME_MONITOR düzeltmesi bu kilidi yalnız tek ve iki koruması doğrulanmış
oturumda, tam eşleşen neden için kaldırıyor. Bu doğru bir emniyet sınırıdır;
fakat genel retry yoluyla aynı durum hâlâ üretilebilir. Çoklu oturumda global
halt GRID/NEUTRAL STOPPING davranışını da etkiler; bu zincir canlıda denenmedi.

Çözüm: okuma erişilemezliği, sahiplik çelişkisi ve belirsiz finansal mutasyonu
ayrı durumlar olarak işle. Oturum bazlı engeller ve neden kimlikli halt kaydı
kullan. Yalnız GET hatası diye her kilidi otomatik silme; başarılı taze
uzlaştırma ve belirsiz mutation bulunmaması zorunlu kalmalı.

Kod: `bot/v2_runner.py:369–374`, `application/bot_worker.py:120–156`.

### B06 — Timer admission toplam iş süresini sınırlamıyor [P1, kaynakla doğrulandı]

Admission bütçesi 16 saniye ve yorumunda da yalnız bir istek bütçesi olduğu
yazıyor. Bir iş çok sayıda seri sorgu veya monitor kontrol noktası içerebiliyor.
Transport GET'i iki kez 15 saniyelik timeout'a gidebilir. Timer'lar monitor
başında sırayla ele alınıyor; uzun oturum turu boyunca yeniden tick edilmiyor.
Bir timer'ın diğer timer'ı da geciktirmesi mümkün.

Sonuç, borsadaki countdown'un planlanmadan dolması olabilir; timer modülü
managed-session kurulumunu zaten reddediyor ve belirsizlikte yeni girişleri
engelliyor. Bu mevcut sınırlar korunmalı. Burada canlı timer kurulmadı.

Çözüm: toplam deadline ve timer'a kalan süreyi bütün alt çağrılara taşıyan
zaman bütçesi; yeterli süre yoksa işe başlamadan ret. Daha kısa güvenli GET
timeout'ları ve timer öncelikli kontrol noktaları. Lease'i kendiliğinden
uzatmak veya süresi geçmiş timer'ı kör yeniden kurmak çözüm değildir.

Kod: `application/bot_worker.py:58–86`, `shared/transport.py:82–97`,
`bot/cancel_timers.py:200–214`.

### B07 — Emir ve fill geçmişi her tur baştan taranıyor [P2, kaynak ve ölçüm]

SINGLE'in bilinen çıkışları, GRID'in emir geçmişi ve geçmişten itibaren fill
kayıtları tekrar okunuyor. Grid _results terminal bazı kayıtları yerelden
kullanıyor; dolayısıyla her eski terminal emir mutlaka ağ çağrısı demek değildir.
Ancak geçmiş veri işleme, açık emir sorguları ve fill sayfalaması büyümeye devam
ediyor. Çoklu oturumda AccountOwnership aynı hesap/peer kanıtlarını tekrarlıyor.

Çözüm: mevcut OrderJournal üzerine kalıcı fill cursor/checkpoint ve düzenli
tam uzlaştırma. Mevcut stream_monitor_session akışındaki yeniden bağlanmada
read-only bariyer yaklaşımı kullanılabilir. Stream mesajı tek başına dolum
kanıtı sayılmamalı; gecikmiş fill, cancel race ve child order kimlikleri korunmalı.
Metadata uygun TTL ile paylaşılabilir; emir gönderimi öncesindeki taze filtre
kontrolü önbelleğe kör güvenmemeli.

### B08 — Plan listeleme gizli N² sorgu maliyeti taşıyor [P2, tekrar üretildi]

Snapshot son 100 plan için tek tek PlanService.show çağırıyor. show yalnız
okumuyor; her çağrıda sync/expire ve BEGIN IMMEDIATE yürütüyor. Pending planlar
her seferinde yeniden okunup doğrulanıyor.

İzole ölçüm: 1 planı listelemek 4 SELECT; 20 pending plan 460 SELECT; 100
pending plan 10.300 SELECT ve yaklaşık 2,35 saniye. Bu büyüme bekleyen plan
sayısına bağlıdır; bütün tarihsel planlar sürekli taranıyor demek değildir.
Mevcut örnekte az plan bulunduğundan birinci darboğaz B01/B02'dir.

Çözüm: sync/expire işlemini bir kez yapıp bütünlük doğrulamalı toplu okuma;
listeleme DTO'sunda yalnız özet, ayrıntıda doğrulanmış plan.

Kod: `bot/plans.py:173–194,223–229`, `application/bot_engine.py:143–144`.

### B09 — Veri tazeliği ve arayüz zamanlaması birbiriyle yarışıyor [P2, kaynak ve kayıt]

Snapshot observed_at toplamanın başlangıcı. Toplama 15 saniyeyi aşarsa server
ret veriyor. 12–14 saniyede biten sonuç ekranda ancak birkaç saniye güncel
kalabiliyor. Frontend 5 saniyelik durum polling'i, 10 saniyelik hesap aralığı,
analizle karşılıklı okuma kapısı ve hata sonrası 30 saniye bekleme kullanıyor.
Sonuç, kullanıcıya sık sık güncel → eski → bekleniyor döngüsü olarak yansıyor.

Çözüm: her veri grubunun observed_at/finished_at/fresh_until bilgisini ayır;
ekrana son doğrulanmış değeri yaşıyla sun. Finansal onayda server tazeliği
yeniden doğrulasın. Bütün eşikleri büyüterek eski veriyi güncel göstermemeli.

Kod: `application/bot_engine.py:111–145`, `frontend/src/BotConnected.tsx:156–194,256`.

### B10 — Canlı analiz ve hesap yenileme yerel olarak koordine, sekmeler arası değil [P2]

Analytics 1,2 saniye debounce ve sonuçtan sonra 5 saniye aralık kullanıyor;
hesap okumalarıyla yalnız aynı React ağacındaki ref'ler üzerinden anlaşabiliyor.
Taslak değişince eski sonuç gizleniyor, fakat sunucuda başlamış eski analiz
iptal olmuyor. Birden fazla sekme aynı hesap için aynı veriyi yeniden istiyor.
Kuyrukta iki okuma sınırı koruyucu, ancak yoğunlukta ret/30 saniye backoff
döngüsü yaratabiliyor. Kilitlenme veya mutlak starvation kanıtlanmadı.

Çözüm: sunucuda hesap/simge/normalize taslak bazında coalescing; başlamamış
eski analizleri güvenli iptal; yalnız okumalar için ortak cache ve sekme
liderliği. Finansal onay talepleri bu mekanizmayla birleştirilmemeli.

Kod: `frontend/src/BotPlanAnalytics.tsx:20–37`, `application/bot_inbox.py:77–82`.

### B11 — Heartbeat sağlıklı ilerleme ölçmüyor [P2, kaynakla doğrulandı]

Ayrı thread her 5 saniyede heartbeat'i güncelliyor. Monitor veya uzun bir iş
beklerken worker FRESH kalabilir. API'deki 30 saniyelik tazelik bunun süreç
canlılığı olduğunu gösterir; başarılı oturum uzlaştırması değildir.
Frontend paused uyarısını gösteriyor, fakat eski runtime_health için ayrı
takip gecikmesi durumu hesaplamıyor. İnceleme anındaki eski MANAGING kaydı,
zaman damgası okunmadan aktif izleme sanılmamalı.

Çözüm: process_alive, loop_progress, current_phase, last_successful_monitor,
last_protection_check ayrı ölçümler. Sağlık yaşı aşıldığında emir tekrar
göndermeyen görünür uyarı; servis watchdog'u önce güvenli devralma şartlarını
denetlemeli. Otomatik restart, belirsiz işi yeniden yürütme yetkisi olmamalı.

### B12 — Tanı bilgisi kalıcı kayıtta var, normal API görünümünde eksik [P2]

Önceki düzeltme pause kaydına güvenli hata kodu/HTTP/teslim bilgisi ekledi.
Ancak snapshot pause kaydını bool'a çeviriyor; runtime_health yalnız state,
timestamp ve service_stopped saklıyor. UI, son retry nedenini ve kaç deneme
olduğunu göremiyor. Genel ValueError/KeyError/TypeError/ArithmeticError aynı
ön kontrol hatasına dönüştüğünden gerçek programlama hatası da bu metnin
arkasında kalabilir. Snapshot mark okumalarındaki istisnalar sessiz yutuluyor.

Çözüm: allowlist'li diagnostic DTO, phase, attempt, correlation_id; erişimi
sınırlı ve sırları ayıklanmış iç hata kaydı. Ön gönderim reddiyle gönderimden
sonraki belirsizlik ayrılmalı. Ham exception/signed URL veya credentials
istemciye aktarılmamalı.

Kod: `shared/state.py:116–124`, `application/bot_engine.py:134,138–141`,
`application/bot_worker.py:42–54,131–156`.

### B13 — Onay süresi, kuyruk süresi ve tarayıcı bekleme sınırı farklı [P2]

Önizleme 60 saniye; tarayıcı iş takibi yaklaşık 90 saniye; her fetch 15 saniye;
server işinin toplam deadline'ı yok. Bir seri GET iki timeout denemesiyle
yaklaşık 30 saniye sürebilir; bütün iş birden fazla böyle sorgu içerebilir.
Tarayıcı takibi bittiğinde iş devam edebilir. Mevcut kod yeniden finansal
gönderim yapmıyor ve kayıtlı onayı sorgulayabiliyor: bu korunacak doğru davranış.

Çözüm: sunucu aşamasını ve queue_age/run_age ayrımını görünür yap; güvenli
okuma takibini aynı job_id ile sürdür. TTL yalnız UX için gevşetilmemeli;
son gönderim anında kapsam/süre denetimi devam etmeli. Yerel bekleme
sürelerinde monotonic clock, yetki zamanlarında doğrulanmış duvar saati kullan.

### B14 — Oturumun uzun ömürlü devralınması sınırlı [P2, deneyle/sabit sınırla doğrulandı]

SINGLE/GRID sahiplik yolu yaklaşık 6 gün sonra bilinçli ret veriyor;
account_trades en fazla 7 günlük aralık kabul ediyor. Sekiz günlük istek
ağ çağrısına geçmeden reddedildi. Bu emniyetli ret, uzun süre açık kalabilen
pozisyonun otomatik yönetiminin sonsuza kadar süreceği anlamına gelmiyor.

Çözüm: doğrulanmış, kalıcı ve bütünlüklü fill checkpoint'leri; pencere
yenileme/uzun oturum devralma prosedürü ve kullanıcıya yaklaşan süre uyarısı.
Geçmiş eksikse kendi kendine sahiplenme yapılmamalı.

Kod: `bot/v2_runner.py:293`, `bot/grid_runner.py:324`,
`bot/account_ownership.py:40`, `bot/history.py:10–21`.

### B15 — Arşiv/temizlik politikası payload büyümesini dengelemiyor [P2]

Prune yalnız başarılı SNAPSHOT/ANALYZE_PLAN okumalarını 7 gün sonra, en fazla
200 satırlık partilerle siliyor. Başarısız okumalar, büyük READ_COMMAND
sonuçları ve eski planlar farklı yaşam döngüleri gerektiriyor. Bu sınırın
finansal denetim izlerini koruma amacı doğru; bütün DB'yi temizlemek çözüm değil.
666 KB'lik bir görünümün 10 saniyede bir saklanması teorik olarak günde
yaklaşık 5,76 GB metin üretir; gerçek sıklık yavaşlık ve polling'e bağlıdır.

Çözüm: önce B01 tekrarını kaldır; ephemeral snapshotlarda son değer/seyrek
arşiv ve ayrı retention; finansal intent/journal kanıtını muhafaza et.
Ardından yedek/kopya üzerinde prune, WAL checkpoint ve gerektiğinde kontrollü
compact ölç. Çalışan yürütücü varken gelişigüzel VACUUM uygulanmamalı.

### B16 — Sabit 5 dakika plan ömrü ürün davranışı olarak net değil [P2, ürün kararı]

make_plan bütün stratejiler için expires_at=now+300 oluşturuyor. GRID/NEUTRAL
bu süre dolunca yeni girişleri DRAINING'e geçiriyor. Bu güvenli bir sınırlama,
fakat saatlerce grid çalıştırmayı bekleyen kullanıcıya şaşırtıcı gelebilir.
60 saniyelik onay penceresi, 5 dakikalık giriş yetkisi ve pozisyonun yönetim
ömrü ayrı kavramlar olarak gösterilmeli. Bu inceleme süreyi uzatma önerisi
veya yetkisi değildir; süre, ürün kararı ve ayrı kapsamlı onayla belirlenmeli.

### B17 — Ölçüm ve kuyruk görünürlüğü optimizasyonu zorlaştırıyor [P3]

Job updated_at claim'de ve finish'te değişiyor; started_at, finished_at,
phase süreleri ve ağ çağrı sayısı ayrı tutulmuyor. Historical kayıttan
kuyruk/yürütme dağılımını güvenilir ayırmak mümkün değil. Claim sorgusu mevcut
owner/state indeksini kullanıyor, ama CASE öncelik sırası geçici B-tree
gerektiriyor. Kuyruk en fazla 50 iş olduğundan bu sort mevcut ana darboğaz
değil; indeks optimizasyonuna B01/B02'den önce başlanmamalı.

Çözüm: sır içermeyen süre ve sayım telemetrisi; kuyruk wait/run P50/P95,
snapshot bytes, REST count, monitor lag ve ret nedenleri. Üretimde ağır
profil çıkarma yerine sınırlı örnekleme.

## Mevcut güçlü yanlar

Tek yürütücü ve kalıcı intent/journal yapısı; önizleme/onay hesap-digest-süre
bağı; onay başına deterministik job kimliği; belirsiz finansal sonuçlarda
yeniden POST yapılmaması; gerçekleşme bazlı envanter ve ayrılmış risk
rezervleri; reduceOnly/closePosition korumaları; bütünlüklü sonuç kayıtları;
farklı simge/hesap/kimlik namespace kontrolleri sağlam başlangıçlar.

Önceki frontend düzeltmeleri süresi bitmiş önizlemeyi açıklıyor, aynı onayın
tekrar gönderimini engelliyor ve kayıtlı sonucu sorguluyor. Yaşanan her ret
yazılım hatası değildir: dolu sembol, lot/minimum tutar, risk ve hesap modu
retleri korunması gereken davranışlardır.

## Mevcut işlemi bozmayan uygulama sırası

1. **Salt okunur görünümü küçült:** snapshot.commands özet/referans; komut
   ayrıntısını ayrı ve talep üzerine al. Hesap görünümü güncellemesi dışında
   hiçbir emir/yönetim semantiği değişmesin.
2. **Onay bağını tamamla:** GRID/NEUTRAL'e expected_preflight; farklılıkta
   reserve/claim/ilk POST öncesi ret. SINGLE regresyonları değişmeden geçsin.
3. **Toparlanma durumlarını ayır:** transient read, ownership conflict,
   uncertain mutation ve operator halt. Oturum bazlı nedenler; bilinmeyen
   finansal işlemde bütün emniyet engelleri devam etsin.
4. **Ölçümlü zamanlayıcı:** önce faz süreleri/monitor lag; ardından aynı tek
   writer içinde gereksiz ikinci tam turu azalt. Timer ve koruma deadline'ları
   sıradan analizlerden önce gelsin.
5. **Okuma projeksiyonu ve hesaplama paylaşımı:** coalescing/cache; finansal
   onayda ayrı taze snapshot. Sonuçları mevcut akışla gölgede karşılaştır.
6. **Kalıcı checkpoint ve stream entegrasyonu:** fill/terminal order geçmişini
   artımlı işle; restart ve gap halinde tam read-only uzlaştırma bariyeri.
7. **Arşiv ve ürün netliği:** yaşam döngülerine ayrı retention, bounded export,
   bakım penceresinde compact; grid giriş yetkisi ve izleme ömrü açık anlatım.

Her aşama ayrı küçük değişiklik, izole regresyon ve geri alma planı taşımalı.
Mevcut oturumla gölgede yalnız GET karşılaştırması yapılabilir; yeni emir veya
koruma değiştiren test ancak ayrıca belirlenmiş kapsamla çalıştırılmalı.

## Düzeltmeler için kabul koşulları

| Alan | Regresyon koşulu |
|---|---|
| Snapshot | Büyük PUBLIC_QUERY sonucu her okumada tekrar saklanmaz; ayrıntı kimlikle doğrulanabilir |
| Onay | GRID hücre sınırı geçilince farklı başlangıç miktarıyla ilk POST oluşmaz |
| Belirsizlik | Timeout sonrası özgün clientOrderId/clientAlgoId ile sorgu; ikinci finansal gönderim yok |
| Retry/halt | Başarılı taze uzlaştırma yalnız ilgili nedenli engeli çözer; operator/risk halt korunur |
| Scheduler | Uzun analiz koruma/timer deadline'ını aşacaksa admission reddeder veya güvenli checkpoint sağlar |
| Restart | SUBMITTING/UNKNOWN niyetler yeniden yürütülmez; önce read-only sahiplik/koruma uzlaştırması |
| History | Delayed fill/cancel race ve 6+ günlük oturum eksik veriyle sahiplenilmez |
| UI | Stale sağlık FRESH worker'dan ayrılır; pending/unknown onayda yeni gönderim teşvik edilmez |
| Risk | max_positions ve bütçe/teminat/filtre kapıları değişmeden korunur |

Performans hedefleri uygulanmadan başarı iddiası değil, önerilen kabul
ölçütleridir: sıradan hesap görünümü <50 KB; geçmiş sorgunun boyutundan
bağımsız snapshot; fazları ayrılmış P95; tek oturum sabit durumunda daha az
REST isteği ve daha düşük monitor lag. Kesin gecikme hedefi gerçek Demo
bağlantısıyla kontrollü ölçümden sonra belirlenmeli.

## Doğrulama ve sınırlar

Bu tur 15 backend modülünde **322 test**, frontend'de **532 test** geçti.
Backend modülleri bot_terminal, bot_analytics, hardening, transport,
v2_preflight, v2_runner, grid_runner, neutral, runtime, stream_recovery,
recovery_guardian, cancel_timers, position_commands, batch_create ve plan_v2.
Tam Python deposu paketi bu analiz için yeniden çalıştırılmadı. Üretim kodu
değişmediği için yeniden frontend derlemesi veya worker dağıtımı yapılmadı.

Ayrıca dört izole deney kanıtı var: SINGLE/GRID ağ çağrısı sayımı; geçici GET
sonrası kalıcı halt; GRID son derlemede seed değişimi; plan listesinde N²
SELECT büyümesi. Bunların geçmesi mevcut testlerin ilgili açığı kapattığı
anlamına gelmez: deneyler sorunlu mevcut davranışı ölçer.

Kanıt dizini: `reports/bot-deep-audit-20261122/`:
measurements.json, storage-breakdown.json, grid-final-compilation.json,
scaling-experiments.json, test-summary.json, backend-tests.log,
frontend-tests.log. İlgili önceki teslimler:
[Emir akışı incelemesi](ORDER-FLOW-AUDIT-20261121.md),
[İzleyici toparlanması](MONITOR-RECOVERY-20261122.md).
