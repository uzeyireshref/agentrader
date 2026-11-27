# İzleyici ve yeni giriş reddi: 22 Kasım 2026

## Kök neden ve kapsam

Worker her tur yeni DemoExchange oluşturuyor; saat farkı sıfırdan başlıyordu.
Snapshot yolu saati eşitlerken monitor ve RESUME_MONITOR yolu ilk imzalı
okumadan önce eşitlemiyordu. Yakın tarihli başarısız hesap okumasında Binance
`-1021` zaman damgası reddi görüldü. Eski duraklama kaydı yalnız
READ_RETRIES_EXHAUSTED tutuyordu; ilk kesintinin tüm nedenlerini bu kayıttan
kesinleştiremiyoruz. Bu nedenle hem doğrulanmış saat açığı hem tanı eksikliği
giderildi.

İkinci mesaj, hedef BTCUSDT sembolünde zaten pozisyon/koruma emri bulunmasına
rağmen aynı sembolde yeni bağımsız giriş istenmesinden kaynaklanıyordu.
Kontrol doğru reddediyor, ancak bare ValueError yüzünden arayüz genel bir
plan/hesap/risk/filtre/sahiplik mesajı gösteriyordu. Sahiplik denetimi öncesinde
taze pozisyon ve emir verisiyle TARGET_SYMBOL_OCCUPIED döndürülüyor.
Koruması doğrulanamayan eş oturum için SESSION_PROTECTION_UNVERIFIED ayrıldı.
Risk profilindeki max_positions=1 değişmedi.

## Düzeltmeler

- İzleme, timer ve izlemeyi sürdürme öncesinde saat eşitlemesi.
- İmzalı GET için kesin -1021 reddinde bir kez saat yenileme ve yeniden okuma.
  SINGLE_SHOT_GETS hariç; POST/PUT/DELETE otomatik tekrarlanmaz.
- Kalıcı duraklama kaydında güvenli hata kodu, HTTP durumu, teslim durumu ve
  retryable bilgisi. Ham istisna metni ve imzalı URL saklanmaz.
- RESUME_MONITOR taze salt okunur uzlaştırmadan sonra duraklamayı kaldırır.
  Global giriş kilidi yalnız tam eşleşen V2 monitor hata nedeni, tek etkin
  oturum, protected sonucu, en az iki doğrulanmış koruma ve belirsiz finansal
  işlem bulunmaması halinde kaldırılır. Operatör/risk kilitleri korunur.
- Yeni preflight nedenleri Türkçe ve eyleme dönük arayüz mesajlarına bağlandı.

## Demo üzerinde doğrulama

Önce kopya yürütme veritabanında, GET dışındaki bütün yöntemleri reddeden
adaptörle mevcut oturum uzlaştırıldı: MANAGING/protected, 0.0013 BTC,
iki koruma doğrulandı. Ardından mevcut worker güvenli yürütücü kilidi altında
yeniden başlatıldı; PREVIEW_CONTROL + CONFIRM yalnız RESUME_MONITOR kapsamıyla
işlendi. Sonuç MONITOR_RESUMED, order_sent=false, entry_halt_cleared=true.

Sonraki API snapshot: monitor_paused=false, runtime_health=MANAGING,
service_stopped=false, entry_halted=false; aynı 0.0013 BTC pozisyonu ve iki
algo koruma emri mevcut. Yeni giriş önizlemesi TARGET_SYMBOL_OCCUPIED döndü.
Yeni giriş emri veya pozisyon kapatma komutu gönderilmedi.

Kanıtlar: reports/monitor-recovery-result.json ve
reports/monitor-recovery-verification.json. Snapshot atomik değildir ve bu
sonuçlar sürekli ağ/borsa erişimi garantisi vermez.

## Testler

İzole kaynak/veri deposunda transport 15, v2_preflight 17, hardening 18,
bot_terminal 35 ve v2_runner 43 test geçti (128 toplam).
Global yürütücü kilidiyle çakışan kaynak koşusunun yerine ayrı kaynak kopyası
kullanıldı; üretim kilidi devre dışı bırakılmadı.
532 frontend testi ve TypeScript + üretim derlemesi geçti. Yeni tanı
mesajlarının hedefli testi de geçti. Eksik koruma, ikinci etkin oturum ve
alakasız halt nedeninin otomatik kaldırılmadığı ayrıca doğrulandı.
