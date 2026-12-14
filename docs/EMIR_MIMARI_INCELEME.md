# SINGLE emir mimarisi · 38. tur

14 Aralık 2026 · Ürün dalı `release/single-gradual-757ca8e`, taban `8f03f49`, 37. turun yerel değişiklikleri dahil. Bu turda ürün ve test kodu değişmedi. Aşama 2 açık. Yeni adayın VPS'e geçişini önermiyorum.

## Kararı değiştiren deney

Aynı işçi, açık BTC, iki art arda ETH MARKET girişi ve kapanışı, çağrı başına 125 ms. Yalnız yerel kota saatinin başlangıcını 5 saniyelik adımlarla kaydırdım. İlk ETH döngüsü 12 koşuda da tamamlandı. İkinci döngüde sonuçlar ayrıştı.

| Başlangıç farkı (sn) | İkinci döngüde gözlenen sonuç |
|---|---|
| 50 | İki kapanış APPLIED, iki rezerv RELEASED, kota reddi yok |
| 0, 5, 45, 55 | İki kapanış ve rezerv çözümü tamamlandı. Okuma reddi görüldü |
| 10, 15 | İkinci satış NOT_SENT. ETH açık, rezerv COMMITTED. İş kaydı SUCCEEDED |
| 20 | Giriş doldu. İlk izleme sonunda ETH açık, stop ve hedef yok. Daha sonra ikisi de kuruldu |
| 25 | Giriş NOT_SENT. Geçici OPENING kaydı sonradan kapandı ve rezerv çözüldü |
| 30, 35 | İkinci giriş onayı başarısız |
| 40 | İkinci önizleme başarısız |

Bu dağılım canlı hata olasılığı vermez. 12 zamanlamadan yalnız biri sıfır ret ölçütünü geçti. İki OPENING koşusunda ilk test durduğu için ayrı deneyde yeni komut vermeden izlemeyi sürdürdüm. 20 saniye farkta giriş isteği 82,500, ilk reddedilen emir detayı 83,250, stop isteği 103,750 ve hedef isteği 104,875. **Giriş ve stop istekleri arası 21,25 sanal saniye.** Dolumdan stopun borsada etkinleşmesine kadar gerçek geçen süre ölçülmedi. 25 saniye farkta ETH hiç açılmadı. Aynı yerel durumdan iki farklı finansal sonuç çıktı.

## Kullanıcı işlemi nerede bölünüyor?

1. [Web bileti](../frontend/src/BotConnected.tsx) önizleme ve onayı ayrı işler olarak gönderiyor. [Kuyruk](../agentrader/application/bot_inbox.py) kimliği ve iş sonucunu saklıyor. Biletin güncel kapanışı göstermesi için komut kimliğiyle sonuca dönmesi gerekiyor. Arayüzdeki settled_reductions ve confirmedClose dalları bu ayrımı yapıyor. Yeniden yükleme testi açık.
2. [İşçi](../agentrader/application/bot_worker.py) her turda önce observe ile oturumları izliyor, sonra işi alıyor. Giriş veya bekleyen kapanıştan sonra aynı turda tekrar izliyor. 37. turdaki 5/10 saniyelik düzen yalnız boş kuyrukta devrede. Arka arkaya işlerde bu tasarruf yok.
3. [Motor](../agentrader/application/bot_engine.py) prepare_plan ile önizlemeyi derliyor. [V2Runner.open](../agentrader/bot/v2_runner.py) onayda yeni görünüm alıyor, planı ve rezervi bağlıyor. _post girişten hemen önce güncel tutarı, koşulları ve toplam riski kontrol ediyor. ENTRY_SUBMITTED işini izleme devralıyor.
4. [WorkerReadiness.admit](../agentrader/application/worker_readiness.py) süre, çalışma sağlığı ve finansal belirsizliği denetliyor. [Taşıma katmanı](../agentrader/shared/transport.py) fiziksel istek başına [kota](../agentrader/shared/rate_budget.py) ayırıyor. İncelenen yolda giriş sonrası stop için gereken okuma kapasitesi aynı karar içinde güvenceye alınmıyor. Kapanışın hazır olma kontrolünden muaf tutulması da sorgu kotası sağlamıyor.
5. Her oturum _manage_exposure → _exposure → _owned yolundan geçiyor. Çoklu oturumda [AccountOwnership.verify](../agentrader/bot/account_ownership.py) aktif oturumları tekrar dolaşıyor. Dolum, ayar, emir ve rezerv kanıtlarını bütün hesap için topluyor. Bir turda N oturum için N kez bütün oturumları inceleme potansiyeli var. Sorgu sayısının tam olarak N² olduğu iddia edilmiyor.
6. [Pozisyon komutu](../agentrader/bot/position_commands.py) basit çoklu kapanışta miktarı dolmuş girişten aday olarak alıyor. _close_exposure satılabilir miktarı güncel kanıtla doğruluyor. Satış dolunca UNKNOWN / FULL_FILL makbuzu dönebiliyor. İşçi korumaları temizliyor, geç dolumları kontrol ediyor ve rezervi çözüyor. reconcile aynı komutu sonuçlandırıyor. UNKNOWN yeniden satış izni vermiyor.

## İlk kapanışın 670 birimi

| Karar | Yerel ağırlık | Hesap genelinde liste çifti | Hüküm |
|---|---:|---:|---|
| İş öncesi ETH ve BTC izleme | 222 | 2 | İlk birleştirme adayı. Her iki geçiş de bütün hesabı inceliyor |
| Satış kararı, gönderim ve emir detayı | 116 | 1 | Son miktar ve sahiplik doğrulamasını koru |
| ETH satışı sonrası izleme, iptaller ve son kanıt | 228 | 2 | İptaller iki gözlemi ayırıyor. Geç dolum karşı örneği var |
| BTC izleme | 103 | 1 | Son ETH kanıtının neyi kapsadığını karşılaştır. BTC strateji kararını atlama |
| Komutun sonuçlandırılması | 1 | 0 | Makbuzla güncel sonucu bağla |

Toplam 6 çift × 80 = 480 birim. Kalan 190 birim diğer istekler. İkinci kapanışın sonundaki ilk ret BTC openOrders okumasında. Bu çağrı kotayı tüketen zincirin son halkası. Kapanış önizlemesi de ayrı bir iş. İkinci önizlemenin 222 birimi tamamen iş öncesi iki oturum izlemesinden geldi.

İkinci ETH giriş onayında 580 birimin 400'ü beş liste çiftine gitti. BTC izleme, rezerv öncesi hesap, gönderim öncesi hesap, ETH izlemesi ve BTC izlemesi. Bu beş gözlem arasında giriş ve koruma yazımları var. Yalnız istek adresinin aynı olması silme kanıtı sağlamıyor.

## Sadeleştirme kararları

| İncelenen alan | Karar ve gerekçe |
|---|---|
| İşçi ve sahiplik döngüleri | Aynı izleme kararında hesap görünümünü bir kez üretip oturumların bu görünümden hangi kararı verebildiğini ayır. Yeni bir dış emir iki oturum arasında gelebiliyor. Sadece mutation_sequence veya süreye bağlı önbellek bu olayı kaçırdı. Son gönderim ve rezerv çözümü kendi güncel kanıtını istemeli |
| İlk koruma | İlk stop öncesinde bütün eş oturumların tekrar hangi nedenle okunduğunu çağrı bazında ayır. Sembol, pozisyon tarafı, miktar, önceki stop kimliği, bekleyen alt emir ve gönderim yetkisini doğrulamadan yazma. Aynı bütçede öncelikle koruma ve risk azaltma için yer bırak. Yeni sabit eşik eklemeden önce mevcut kota defterinden yükü ölç |
| Risk ve teminat | prepare_single tek emri boyutlandırıyor. prepare_plan eşlerle erken ret veriyor. [ReservationBook.reserve](../agentrader/bot/reservations.py) atomik birleşik riski, evaluate güncel portföyü denetliyor. İki aşama arasında değişen pozisyon ve emirler sıfır gönderim üretti. Ortak hesap evaluate_portfolio içinde. Bu kontrolleri topluca silmek için kanıt yok |
| Koruma ve toparlanma | [single_evidence](../agentrader/bot/single_evidence.py) emir geçmişini, [single_recovery](../agentrader/bot/single_recovery.py) ayrıntı ve liste tutarlılığını, [close_status](../agentrader/bot/close_status.py) kullanıcıya gösterilecek sonucu yönetiyor. Ortak veri doğrulamasını tek kaynağa taşı, geçmiş ve güncel kanıt ayrımını koru. Guardian, GRID ve NEUTRAL tüketicilerini ayrı sınamadan değiştirme |
| Hata kaybı | PositionQuantityMismatch bir ValueError. NEUTRAL bunu özel yakalıyor. SINGLE işçisi genel hata dalına düşürüyor. Aşama 1'de mevcut özel türü kullanıcıya güvenli bir gerekçeye eşle. Bilinmeyen teslimatı NOT_SENT sayma. Ham istisnayı gösterme |
| Eski kod | _verify_active içindeki closing seçeneğini iki çağıran da vermiyor. Çağrı grafiğinde hep False. Bu küçük sadeleştirme için aday. _protections içindeki prove_unsent başka yollarda kullanılıyor. Onu silme |

10 temel Python dosyasında özel fonksiyon adlarını ürün, test ve scripts kaynaklarıyla karşılaştırdım. Yalnız tanımda görünen özel fonksiyon bulmadım. Bu tarama erişilebilirlik ispatı değil. _manage_exposure 561, verify 434, _record 294, _run_locked_worker 240 satır. En büyük işlevleri sırf uzun oldukları için bölmek aynı hesap taramalarını azaltmaz.

## Testler ve bitiş ölçütü

- [test_multi_session.py](../tests/test_multi_session.py) içindeki idle_worker testi tam olarak [0,0,10,10,13,13] dizisini şart koşuyor. Daha az tarama yapan doğru bir çözümü reddedebilir. Bunun yerine yeni işin ilk yoklamada alınmasını, güncel kanıtı, çağrı üst sınırını ve son mali durumu ölç. Emir kimliği ve yazım sayısındaki kesin kontrolleri koru.
- [Koruma bütçesi testleri](../tests/test_worker_protection_budget.py) ertelenen işi ve yeniden denemeyi kapsıyor. Erteleme sonucunu tek başına başarı kabul etme. Simülatördeki açık miktarı ve etkin stopu ayrı kontrol et. İlk makbuz, son komut, rezerv ve BTC izlemesini birlikte doğrula.
- Önce ikinci girişte korumasız kalma ve ikinci satışın gönderilememesi vakalarını çöz. Sonra hesap taramalarını azalt. Sabit aynı 12 başlangıçla yeniden ölç. Kabul için iki ayrı ETH girişi, iki doğrulanmış koruma takımı, iki tekil kapanış, iki APPLIED, iki RELEASED, BTC izlemesi, sıfır kota reddi ve sıfır elle müdahale gerekli. Bütün girişleri engellemek bu ölçütü geçmez.
- Önceki dış stop kaybı deneyinde oluşan 4/9 saniyelik ek gecikme çözülmeden ve VPS kota sayacı görülmeden aşama 2 açık kalır. Ardından aşama 1'in bilet ve tarayıcı kabulüne dön.

## Kanıt sınırı

Ağsız Ubuntu 24.04, geçici SQLite, MultiExchange, işçi ve yerel reserve. İlk taramada monoton saat ilerletildi. Ayrı koşuda duvar ve açılış saatleri de eşitlendi. İkisi de 11 başarısız, 1 başarılı. İlk iki OPENING gözleminde durup ileriye bakan ayrı deneyde test değişkeni ve saat uyumu hataları düzeltildi. Başarısız günlükler korundu. Yerel kanıtlar çalışma alanındaki .tmp/R/emir-engelleri-20261213 altında audit38.py, sweep38.py, evidence38.py ve r38-*.log dosyalarında. Bu geçici dosyalar ürün paketine dahil değil.

Sentetik adaptörde sync_time boş, okumalar sıralı. DemoExchange bazı okumaları paralel yapabiliyor. Gerçek yanıt başlıkları, paylaşılan IP yükü ve ağ gecikmesi bu deneyde yok. VPS, Demo, fiziksel tarayıcı ve tam regresyon bu turda çalıştırılmadı.
