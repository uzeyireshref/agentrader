# Yol haritası

## Web emri sadeleştirmesi · 13 Aralık 2026

[Sekiz aşamalı kabul planı](EMIR_SADELESTIRME.md) 21. turda. 320 ve 360 ms değişken gecikmede üçüncü SINGLE açıldı ve sonraki iki turda üç oturum da yönetildi. Öncelik ilk koruma sırasında eski oturumların izleme aralığı ve girişten stopa kadar geçen süre. 450 ms, bağımsız kabul ve tek yazıcı üzerinden Demo gerçekleşmesi açık.

## Uzun süreli Demo veya gerçek Binance öncesi

Kesintiye dayanıklı dağıtımı ilk uzun süreli Demo pozisyonundan ve gerçek hesap açılışından önce gözden geçir. Kısa Demo testinde açık pozisyonla manuel yeniden başlatma izni bu aşamalara taşınmaz. [Dağıtım kararı](ARCHITECTURE_DECISIONS.md#dağıtım-ve-oturum-devri)

## Bütünsel mimari denetim öncesi durum · 11 Aralık 2026

Operasyonel başlangıç sürümü 2a127ce. Hesap düz, yerel oturum kapalı ve yeni işlem kabulü hazır. Sonraki denetimin girdileri işlem sonucunun gösterimi, yerel mutabakat, analiz kuyruğu ve bakım sırasında yürütücü devridir. [Doğrulama](VERIFICATION_STATUS.md)

## SINGLE Limit olayının takibi · 11 Aralık 2026

Aday kaynak `2a127ce`. Açık oturumun yönetimi `521edb8` üzerinde sürüyor. Yeni sürümün etkinleştirilmesi, mevcut oturum ve giriş kilidini dikkate alan ayrı bakım gerektiriyor. Önceki onay yeniden kullanılmaz. [Doğrulama durumu](VERIFICATION_STATUS.md)

## 521edb8 VPS kabulü · 11 Aralık 2026

Kullanıcı onaylı bakım ve doğrudan VPS tarayıcı doğrulaması tamamlandı. [Doğrulama durumu](VERIFICATION_STATUS.md)

## Bilet içi ayar yönetimi ve kısmi hesap · 11 Aralık 2026

`521edb8` kaynak, paket, izole regresyon ve gerçek VPS API’siyle oturumlu tarayıcı kabulünü tamamladı. Kullanıcı GitHub yayınını seçti. Çalışan VPS sürümünün değiştirilmesi ayrı bakım kapsamındadır. [Doğrulama durumu](VERIFICATION_STATUS.md)

## Yeni işlem ekranı ve dış kabul · 11 Aralık 2026

İki sütunlu bilet, 11 worker regresyonunun kapanışı, doğrudan VPS tarayıcı kabulü ve tek yetkili Demo döngüsünün hesap mutabakatı tamamlandı. Bu kabul 3× Isolated Hedge BTCUSDT SINGLE Long Limit ve yalnız Take Profit senaryosunu kapsar. [Doğrulama durumu](VERIFICATION_STATUS.md)

## İşlem bileti · 11 Aralık 2026

Kaynak, paket, Demo VPS ve oturumlu tarayıcı kabulü tamamlandı. Demo emrinin dolumu, seçilen korumanın borsada oluşması ve pozisyonun kapanışı ayrı finansal kabul kapsamındadır. Ek tmpfs deneyindeki worker farkı standart kabul ortamı dışındaki açık takiptir. [Doğrulama durumu](VERIFICATION_STATUS.md)

**10 Aralık 2026 · İşlem bileti.** Veri ve izleme güncelliği, isteğe bağlı SINGLE korumaları ve form sıralaması yayımlanmış Demo geçmişi üzerinden ayrı teslim adayı olarak doğrulanır. Etkin VPS sürümünde sağlık farkı salt okunur karşılaştırıldı. Yeni adayın canlı etkinleştirilmesi ve gerçek finansal yaşam döngüsü ayrı kabul kapsamıdır.

10 Aralık 2026. GRID onay hatasının kalıcı oturumla bağlanması ve dolumsuz SEED sonrası incelenen kilidin kaldırılması için yerel kabul yapıldı. Bağımsız VPS üzerinde tek GRID biletinin doğal dolum, koruma ve kapanış ölçümleri ayrıca kaydedilir.

NEUTRAL Demo kabulünde aynı oturumdaki açıcı dolumu, koruma kurulumu, hücre azaltma ve yenileme ile terminal uzlaştırma izleniyor. Kota ve geçici worker hazırlık süresi olayları ayrıca kaydediliyor.

| Aşama | Çıktı |
| --- | --- |
| 1–3 | Genel denetim, bağımsız bulgu doğrulaması ve kök neden çalışması. Tarihsel kanıt ayrıntıları teknik geçmişte. |
| 4.1–4.6 | Gönderim yetkisi, fill sahipliği, cancel reconciliation, fiziksel kilit/recovery, güvenlik ve veri erişimi. 4.2 CONDITIONAL PASS. |
| 5.1–5.6 | Genel yeniden denetim, düzeltme ve bağımsız yerel kabul. 5.6 yayın altyapısı ve sabitleme yerel PASS. |
| 6.1–6.3.3 | Grafik, finansal matematik ve strateji uzmanlık çalışmaları bağımsız yerel PASS. İlgili kaynak sabitlemeleri tamamlandı. |
| 6.3.4 | Tamamlandı. Teknik geçmiş, güncel bağlam ve AI çalışma kuralları birleştirildi. |
| 6.4 / 6.4.3 | Backend mimarisi bağımsız yerel PASS. Üretim kaynak sabitlemesi ve ayrı teknik hafıza güncellemesi tamamlandı. |
| 6.5 / 6.5.3 | Tamamlandı. Frontend ve kullanıcı deneyimi R.6 bağımsız yerel PASS. Sabit üretim `7baaf507f8ffd2fe072bd9f1e6fc74895215e39f`. |
| 6.6 / 6.6.3 | Tamamlandı. A, B, C ve D nihai bağımsız yerel PASS. Sabit üretim `88eb935ee5741cca4b55dc85e42ece258c334edc`. |
| 6.7 / 6.7.9 | Bağımsız nihai yerel PASS. Sabit üretim 863cb077074c4ea68ffd6c9ca72270ea70a93554. Kapanış GitHub main yayını ve doğrudan uzak ref doğrulamasına bağlı. |

## Sonraki çalışmalar

1. **6.8 AI entegrasyonuna hazırlık.** Sıradaki aşama. Veri ve karar sözleşmelerini, açık insan onayını ve entegrasyon sınırlarını incele.
2. **7 Gerçek AI entegrasyonu.** 6.8 hazırlık kabulüne göre ilerle.
3. **Linux VPS ve Binance Demo kabulü.** Servis izolasyonunu, gerçek broker geçmişini, pozisyon ve emir davranışını doğrula.
4. **Ayrı gerçek Binance kabulü.** Gerçek hesap ve finansal yürütme için ayrı kapsam ve geçiş kararı gerekir.

Giriş revizyonları, bağımsız kabuller ve dış koşullar [doğrulama durumunda](VERIFICATION_STATUS.md).

### VPS ilerlemesi — 3 Aralık 2026

Google Cloud ilk özel API kurulumu yapıldı; IAP SSH ve HTTP/mum okuma kontrolleri geçti. Bot worker, domain/HTTPS, yedek/uyarı, tarayıcı/WSS ve Demo kabulü açık. Finansal yürütme kapalı. [Kurulum kaydı](VERIFICATION_STATUS.md#3-aralık-2026--google-cloud-ilk-özel-kurulum).

3 Aralık devamı: SSH tünelindeki özel grafik/tarayıcı ve LIVE WS dar kabulü geçti. Hesaplı worker, dış HTTPS/WSS ve uzun süreli pilot açık; finansal yürütme kapalı.

VPS salt okunur worker ve mevcut Demo hesap ekranı dar kabulü geçti. Sonraki işler domain/HTTPS, yedek/offsite/uyarı, 24 saat gözlem ve ayrı finansal Demo kabulüdür.

VPS yerel yedek ve sağlık timer'ları kuruldu; pozitif/negatif doğrulama ve izole restore geçti. Şifreli sunucu dışı yedek, domain/HTTPS, 24 saat gözlem ve ayrı finansal Demo kabulü açık. Dış bildirim kullanıcı tercihiyle kurulmadı.

GitHub otomatik dağıtım: dosya/kimlik hazırlığı ve 13 sınır testi tamam. Kalıcı deploy SSH/yalnız dağıtım aracına sudo için kullanıcı onayı; tam build, source freeze, push ve gerçek CI kabulü bekliyor.

GitHub main → izole test → doğrulanmış paket → Google VM salt okunur demo otomatik dağıtımı ilk gerçek koşuda PASS (47151001547). Manuel migration/finansal durum kapıları korunur. Şifreli offsite, uzun gözlem ve ayrı finansal kabul açık.

## Kullanıcı eylemi teşhis kaydı — kabul sırası

Yerel JSONL adayı ve kanıt paketi hazır. Sıradaki ayrı adımlar bağımsız kod ve mimari kabulü, kaynak sabitlemesi ve yayın kararı, ardından salt okunur VPS restart/release tatbikatı. Binance Demo girdileriyle kök neden araştırması ayrı yetki ve kabul gerektiriyor. Bu çalışma R aşamasındaki açık finansal ve dağıtım kapılarının sırasını değiştirmiyor. [Girdi kapsamı](ERROR_RECORDS.md)

### VPS SINGLE MARKET takip kaydı — 8 Aralık 2026

Son onay ve önceki plan girişleri VPS ve Binance Demo üzerinden salt okunur incelendi. Mevcut SINGLE giriş ve koruma zincirindeki düzeltme onaylı lotu ve ikinci ön kontrol değerlerini kayıt altına alır. bb71549 Demo testinde gerçekleşen giriş koruma kurulmadan kaldı ve güvenli kapatılıp uzlaştırıldı. Mevcut yürütme yolu yerelde sadeleştirildi. 4e43994 VPS'e dağıtıldı, temiz hesap doğrulamasıyla giriş HALT'ı kaldırıldı. Ayrı Demo SINGLE broker testi açık. Worker kilidi elde kaldığında guardian'ın müdahale edemediği olay bulgusu mevcut devir takibinde açık.

4e43994 üzerindeki 06:14 Demo işlemi Binance'te gerçekleşti. Aktif SL doğrulandı, TP ve Agentrader koruma projeksiyonu tamamlanmadı. Yerel aday, onay bütçesini ilk koruma izleme fazından ayırır ve aynı broker kanıtının yeniden okunmasını azaltır. Bağımsız nihai kabul, yetkili VPS etkinleştirmesi ve yeni canlı giriş oluşturmadan mevcut stopla uyumluluk doğrulaması açık. [Olay ve ölçüm](VERIFICATION_STATUS.md#8-aralık-2026--single-yürütme-zinciri).

67141a3 etkinleştirildi ve özgün stopun broker kanıtı doğrulandı. Tetiklenmemiş stopun detay ve açık liste alan farkı TP kurulumunun dış kabulünü engelledi. Kapanış testinin önkoşulu açık. [VPS kabul kaydı](VERIFICATION_STATUS.md#67141a3-vps-aktivasyonu--8-aralık-2026).

69235b5 ile 67141a3’ün TP kabul engeli kapandı. Aynı açık Demo oturumunda Binance SL ve TP etkin, yerel koruma kanıtı PROTECTED ve üç otomatik tur MANAGING. Yeni giriş HALT’ı sürüyor. Kapanış testi ayrı takip. [Doğrulama](VERIFICATION_STATUS.md#binance-emir-görünümü-ve-vps-single-kabulü--8-aralık-2026).

Mevcut SINGLE Demo oturumunun işlem döngüsü AgentTrader CLI kapanışıyla tamamlandı. Binance sıfır pozisyon ve açık emir, yerel CLOSED ve RELEASED doğrulandı. Web üzerinden CLOSE_POSITION ilk denemede NOT_SENT döndürdü. [Kapanış kaydı](VERIFICATION_STATUS.md#single-demo-kapanış-testi--8-aralık-2026).

Web kapanışındaki 3 saniyelik worker sınırı düzeltildi. Yalıtılmış yerel kabulde yeni SINGLE giriş, SL/TP, otomatik takip ve web kapanışı tamamlandı. 19d60b1 VPS’te etkin. Yetkili giriş HALT’ı kaldırıldıktan sonra yeni Demo döngüsü guardian’ın son gönderim kontrolünde durdu. Hesabın boşluğu doğrulandı. [Demo giriş denemesi](VERIFICATION_STATUS.md#single-demo-giriş-denemesi--9-aralık-2026).

Guardian bekleme kontrolü ve durum geçişi kaydı 0b40d73 ile düzeltildi. VPS’te guardian ARMED kaldı ve web giriş, SL ile web kapanışı doğrulandı. TP ön okuma hatası otomatik takibi durdurdu. Pozisyon web üzerinden sonuçlandırıldı, hesap boş ve rezerv RELEASED. TP ve otomatik MANAGING kabulü açık. [Kilit ve Demo kabulü](VERIFICATION_STATUS.md#guardian-kilit-kabulü--9-aralık-2026).

d0189f7 ile geçici TP okumasından sonra izleme otomatik devam etti. VPS’te TP gönderim bütçesi ve son gönderilmeme olayı tam koruma kabulünü engelledi. Web kapanışı NOT_SENT oldu. Aynı revizyonda güvenli CLI kapanışı, Binance hesabının boşluğu ve yerel CLOSED / RELEASED doğrulandı. [Koruma ve Demo kabulü](VERIFICATION_STATUS.md#single-koruma-ön-okuması--9-aralık-2026).

## SINGLE web yaşam döngüsü — 9 Aralık 2026

7ed35a7 için VPS Demo web giriş, ilk koruma, otomatik yönetim ve web kapanış doğrulaması tamamlandı. Kapanış sonrası broker ve rezerv uzlaştırması [doğrulama kaydında](VERIFICATION_STATUS.md#single-web-döngüsü-ve-kapanış-yükü--9-aralık-2026) yer alır.

## Yönlü GRID Demo — 9 Aralık 2026

3d45094 VPS’te etkin. Başlangıç, hücre kurulumu, koruma ve web kapanışı için dış kabul açık.

3d45094 dış denemesi güvenli kapanışla sonuçlandı. On hücrenin birlikte otomatik kurulumu ve ilk web kapanışı sonrasında otomatik rezerv uzlaştırması açık.

GRID toplu emir rezervi taze sahiplik kanıtını kullanır, son gönderimde tekrar doğrular. Risk hesap okumaları sınırlı paralel yürür. Onaylı pozisyon kapanışı gönderilince belirsiz finansal komut yoksa STOPPING oturumu worker takibine geri döner. Hesap giriş HALT’ı korunur. İlgili 217 ağsız kontrol geçti.

26a0232 Demo girişinde iki koruma etkinleşti. Worker koşullu detay GET -2013 ile durdu. Tek STOP_GRID web onayı ve otomatik worker uzlaştırmasıyla CLOSED ve RELEASED doğrulandı. Yeni aday, kayıtlı borsa kimliği bulunan koşullu emri istemci kimliği sorgusunda -2013 alırsa aynı detay endpoint’inde algoId ile okur ve iki kimliği eşleştirir.
