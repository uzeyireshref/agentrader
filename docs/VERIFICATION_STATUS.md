# Doğrulama durumu

## Açık kabuller

[Hesap önbelleği](#hesap-önbelleği) yerelde doğrulandı. Demo kullanıcı oturumunda dış kabul açık.

18 Aralık 2026 itibarıyla son kayıtlar aşağıdadır. Yeni gözlemde bu özeti güncelle. Çalışılan revizyonu Git üzerinden doğrula.

| Kapsam | Kanıt ve sınırı |
| --- | --- |
| Bot terminali | [Birleşik yerel kabul](#terminalin-birleşik-kabulü) ve [kaynak ve paket doğrulaması](#terminal-kaynak-ve-paket-doğrulaması) geçti. Dış kabul açık. |
| Geçmiş ve gezinme | [Bağlı terminal](#geçmiş-ve-gezinme) sentetik yanıtlarla sınandı. |
| Grid ekranları | [Kurulum ve izleme](#grid-kurulumu-ve-izleme) yerelde sınandı. NEUTRAL dış kabulü açık. |
| Koruma | [SINGLE taslağı](#açık-koruma-taslağı), [manuel stop](#manuel-stop-devri), [hedef devri](#hedef-devri), [otomatik stop](#açık-stop-politikası) ve [kalan miktar](#kalan-pozisyon-koruması) yerel testlerden geçti. Dış kabul açık. |
| Emirler | [Açık emir yönetimi](#açık-emirler) yerelde doğrulandı ve 77f0872 içinde sabitlendi. |
| Bağlı Hesap | [Terminal test saatleri](#terminal-test-saatleri) düzeltmesiyle 244 testlik grup art arda iki kez geçti. |
| Öncelikli denetim | [76. tur](#76-tur--iptal-günlüğü) paket kabulü geçti. Aşama 8 dış kabul açık. |
| SINGLE worker | [Çevrimdışı kapanış](#single-çevrimdışı-kapanış-gecikmesi) yerel Chrome deneylerinde 10 saniye içinde kesinleşti. |
| Geliştirme | [Konsolidasyon kabulü](#konsolidasyon-kabulü) PASS. Yerel kaynak sabitlendi. Tam ürün kabulü açık. |
| Paket ve dağıtım hazırlığı | [GitHub](https://github.com/uzeyireshref/agentrader/actions/runs/49604801316) ilk Python kabulü başarısız, test adı bilinmiyor. Aynı kaynakla ikinci koşum geçti. Paket ve VPS kurulumu doğrulandı. |
| Betik ve doğrulama araçları | [Teslim 6](#teslim-6-yerel-kabul) yerel regresyon ve seçili tarayıcı kontrolleri. Dış kabul açık. |
| Web işlem alanı | [64. tur](#64-tur--limit-fiyatı) yerel Chrome 29/29. Aralıklı önizleme reddi izleniyor. |
| SINGLE | 61 ve 62. turlarda BotInbox üzerinden ikişer, 63. turda Chrome üzerinden bir Demo döngüsü doğrulandı. [Ürün sırası](ROADMAP.md) |
| Demo VPS | 76. turda `aa456e4` etkin. GTC iptali sonrası sağlık kontrolü geçti. Yalnız önceki BTC, izleme FRESH, Guardian ARMED, işçi READY. |
| 674-delivery | Açık. SINGLE deneyleri bu hükmü değiştirmez. Kendi kapanış koşullarıyla yeni kaynakta bağımsız nihai kabul ve kaynak sabitlemesi gerekir. |

## Hesap önbelleği

18 Aralık 2026 · e552740 sonrası sentetik Chromium testinde eski kayıtla açılışta bir SNAPSHOT, 60 saniye beklemede sıfır, pozisyon düğmesiyle bir, sonraki 60 saniyede sıfır ek okuma görüldü. Fiyat ve açık sonuç tarihli kaldı. İlk koşuda elle mod başlangıcı ve bozuk yanıtta bakiye temizliği başarısız oldu. Testte güncel açılış ile eski kayıtlı elle mod ayrıldı, geçersiz yanıt görünümü temizledi. Ubuntu ağ izolasyonunda derleme ve 668 test geçti. Güncel kayıt, görünürlük, hata, gelecekteki kayıt, eski veride işlem engeli, tekrarlanan bildirim ve miktar değişimi sınandı.

## Açık pozisyonların otomatik yenilenmesi

18 Aralık 2026 · c9b965a üzerinde Chromium’da elle yenilemeden 15 saniye sonra sabit pozisyonun Mark, açık sonuç, ROE ve likidasyon değerleri kayboldu. Düzeltmeden sonra sentetik saatte 40 saniye içinde dört otomatik okuma yapıldı. Başka bölüme geçişte okumalar durdu ve dönüşte yeniden başladı. Gecikmiş yanıt sırasında ikinci iş oluşmadı. HTTP 503 sonrasında veriler bir sonraki başarılı okumada geri geldi. 390 ve 1440 pikselde yatay taşma yok. Ubuntu ağ izolasyonunda derleme ve 668 arayüz testi geçti.

| Durum | Beklenen sonuç |
| --- | --- |
| Görünür Hesap, sabit miktar ve değişen Mark | Güncellik süresi dolmadan arka planda SNAPSHOT okunur. Fiyat, sonuç ve risk alanları yenilenir. |
| Elle yenileme, gizli sekme, boş hesap veya başka bölüm | Süreye bağlı yeni hesap işi yok. Mevcut kullanıcı yenilemesi ve değişiklik bildirimleri korunur. |
| Geciken veya başarısız okuma | Eşzamanlı ikinci okuma yok. Eski risk sonucu gizlenir. Yeni başarılı okumayla kendiliğinden geri gelir. |

## Terminal kaynak ve paket doğrulaması

18 Aralık 2026 · Kaynak `77f08724f033e302276ea3acd275ce509e9deb05`, Git ağacı `56f3b9c0ac9a920a890c8586f2199f5e0810cc15`. Önceki deneyin 1052 dosyası koşum sonrasında ilk manifestle eşleşti. Sabitlenen arşivle o andaki çalışma ağacı arasında 696 dosyada yalnız satır sonları farklıydı. Arşivin sıralı SHA-256 listesinin özeti `a1afd670f08a301cbf170b9210b5b9a929e43af27437ddd46532f04cad959440`.

Ubuntu 24.04, Python 3.12.3, Node 24.21.0, npm 11.19.0 ile ağ yalıtımında Git arşivinden 2798 Python, 667 arayüz, 36 grafik tekrarı ve 34 dağıtım sınırı testi geçti. Yerleşim kontrolü geçti. 46 bağlama girdisi ve 763 yayın girdisi doğrulandı. Değiştirilmiş kaynak özeti SOURCE_EVIDENCE_STALE ile reddedildi. Chrome deneyleri önceki birleşik kabul kapsamındadır.

23 bağımlılık kilitli özetlerle eşleşti. Tekrarlı üretimde aynı wheel alındı. RECORD içindeki 248 yol ve iki boş ortamdaki 252 kurulum kaydı doğrulandı. Her iki ortamda CLI, pip check ve kurulu grafik tekrarı geçti. Paket manifesti 28 dosyayı bağlıyor. Finansal yürütme kapalı, dış kabul yapılmadı.

| Artefakt | SHA-256 |
| --- | --- |
| wheel | `ea656ceecb9f7aec228192ac99c2a9d1242ef14220ae38f2c808f6197b13e962` |
| release.tgz | `eb5cc74d815ec3ce65c9fa8e071071a05b9062dcf75e771d937bc731e6156013` |

## Terminalin birleşik kabulü

Son tam Python koşusu 2798/2798 geçti. Starlette test istemcisinin httpx kullanımı için bir kullanımdan kaldırma uyarısı var. Son kopyanın test öncesi dosya listesi ve SHA-256 değerlerini içeren manifestin özeti `c2ab206dfb8be04bbfd6d8471fba89bab813fe85b5708b66a2b330cb2c1f603c`. Chrome grubu aynı ürün koduyla, test saati yardımcısının son sadeleştirmesinden önce çalıştı. Önceki iki tarayıcı hatası ayrıca yeni okumanın açıkça seçildiği sürümle geçti.

18 Aralık 2026 · aa456e40 üzerindeki yerel çalışma ağacı. Ubuntu 24.04 ağ izolasyonunda 30 Chrome senaryosu birlikte geçti. İlk denemede eski stop metni, sonraki toplu denemede iki eski hesap görüntüsü ön kontrolü durdurdu. Gecikmiş yeni okuma ve bilerek eski bırakılan kayıt birlikte doğrulandı. İlk 2796 Python testinde hücresiz grid ve 11 koruma bütçesi hatası görüldü. Hedefli tekrarlar 14/14 ve 25/25 geçti. İlk saat düzeltmesi eski kayıt testini bozdu, kapsam daraltılınca 277 testlik grup geçti.

Üretim derlemesi ve yeni sentetik koruma çıktılarıyla 667 arayüz testi geçti. Chromium’da 390 ve 1440 pikselde üç plan türünün fiyatı grafik geçişinde korundu. İşçiden gelen 33 hareketin biri transferdi. Ekrandaki 32 hareket ve 15,1 USDT net sonuç beklenenle eşleşti. Bağlama kanıtı aynı baytları üretti. Grafik tekrarında 36 sonucun tamamı eşleşti, çalışmaya özgü kimlikler farklıydı. Kaynak sabitlemesi, paket ve dış yürütme ayrı kabullerdir.

| Sıra | Beklenen sonuç | Karşı örnek |
| --- | --- | --- |
| 1–3 | Açık oturumun pozisyonunu ve tarafını göster, doğru oturumda azaltma ve kapanış makbuzunu izle | Eski veri, farklı sahip veya kayıp yanıtta yanlış yetki ve çift gönderim yok |
| 4–5 | Normal ve koşullu emirleri ayır, dolumdan sonra kalan korumayı yeniden yükle | Yabancı kimlik, değişmiş hedef ve eksik kanıtla değişiklik yapılmaz |
| 6–7 | Grafik ve terminal arasında geçişte taslak, miktar ve grid sonuçları korunur | Eski fiyat, eksik ücret ve kısmi dolum kesin sonuç sayılmaz |
| 8 | Birden çok varlığı ve sayfayı göster, eski bağlantıyı aç | Yanlış hesap, eksik yanıt ve yenileme hatasında eski toplam gösterilmez |
| Ortak veri sınırı | Demo USD-M ve iki alanı da olmayan eski kayıtlar okunur | Kısmi veya çelişen ürün ve ortam önbellekten veya iş yanıtından kabul edilmez. Hücresiz grid özetinde teminat korunur, hücre ve tek işlem kârı üretilmez. |

## Geçmiş ve gezinme

| Yerel kabul | Olumlu | Olumsuz |
| --- | --- | --- |
| Hesap geçmişi | Elle okuma, işaretli gerçekleşmiş sonuç, komisyon ve fonlama, varlık bazında tam ondalık toplam | Transfer ve açık sonuç dışarıda. Boş küme ayrı. Eksik, bozuk, farklı hesaba veya zaman aralığına ait yanıtta toplam yok. |
| Gezinme | Hesap ve Emirler üzerinden ilgili araçlar, eski Yönetim ve geri bildirim bağlantıları, klavye ve dar ekran | Bölüm açmak komut göndermez. Belirsiz makbuzlar Kayıtlar altında kalır. |

18 Aralık 2026 · aa456e40 üzerindeki çalışma ağacı. Ubuntu 24.04 ağ izolasyonunda sorgu, terminal ve çoklu oturum testleri 169/169 geçti. Bot arayüzü 158/158, koruma entegrasyonu 10/10 geçti. TypeScript ve geçici üretim derlemesi başarılı. Chromium’da sentetik salt okunur hesapla 320, 390, 768 ve 1440 pikselde geçmiş ekranında yatay taşma görülmedi. Klavye ile sorgu ve araç açma, eski bağlantılar ve grafik yan paneli kontrol edildi. Gezinme ek komut üretmedi. Gerçek hesap, Demo ve dağıtım denenmedi.

## Grid kurulumu ve izleme

18 Aralık 2026 · `aa456e4` tabanlı çalışma ağacı. Ağ yalıtımlı Ubuntu 24.04, geçici SQLite ve sentetik broker ile grid planı, yönlü ve nötr yürütücüler, terminal, çoklu oturum ve SINGLE için 342/342 geçti. Starlette test istemcisi uyarısı sürüyor. Bot arayüzü 156/156, koruma entegrasyonu 10/10, TypeScript ve Vite geçti.

İlk testlerde iki izleme çıktısında da grid özeti eksikti. Farklı komisyon varlığı deneyi ilk koşuda sıfır miktarlı test kaydını değiştirdiği için anlamlı değildi. Pozitif gerçekleşmeyle tekrarda net sonuç gizlendi. İlk TypeScript kontrollerinde görünüm türü ve boş zamanlayıcı değeri düzeltildi.

Chromium’da sentetik oturumların uzlaştırılmış izleme ve derlenmiş hesaplama verileriyle 320, 390, 768 ve 1440 pikselde taşma görülmedi. Yönlü örnekte 0,30 USDT brüt, 0,03 USDT komisyon, 0,27 USDT komisyon sonrası sonuç vardı. Nötr örnekte dört bekleyen emir ve sıfır tam çıkış vardı. Eski izleme gizlendi. Tarayıcıda ön kontrol yanıtları sentetikti. İki durdurma seçeneği iki oturumda ayrı ayrı denetlendi. Onay ve borsa yazımı yapılmadı. Bağımsız kabul, kaynak sabitlemesi ve dış yürütme açık.

Kabul matrisi. İki grid türünde bant, hücre sayısı, yön başına miktar, toplam nominal tavan ve ücret rezervi derlenmiş plana uymalı. Yalnız sahipliği uzlaştırılan gerçekleşmelerden brüt sonuç ve komisyon sonrası sonuç gösterilmeli. Kısmi ve bekleyen emirler tam dolum sayılmamalı. Yabancı emir, eski izleme, eksik ücret ve farklı komisyon varlığı yanlış net sonuç üretmemeli. Emir ve rezerv davranışı korunmalı.

## Tek işlem formu

18 Aralık 2026 · `aa456e4` tabanlı çalışma ağacı. İlk karşı örnekte miktar birimi doğrudan sunucuya gidiyordu. Dönüşümden sonra 149/149 bot arayüzü testi, 10/10 koruma entegrasyonu, TypeScript ve Vite geçti. Ağsız Ubuntu 24.04 üzerinde terminal, çoklu oturum ve SINGLE motoru için 226/226 geçti. Starlette istemcisi kullanım uyarısı sürüyor.

Chromium’da sentetik hesapla 320, 390, 768 ve 1440 pikselde kademeli hedefler ve ileri ayarlar açıkken yatay taşma görülmedi. 830,20 USDT bakiyenin %25'i 207,55 USDT teminata aktarıldı. Veri eskidiğinde düğmeler kapandı ve elle girilen tutar korundu. 90.000,1 fiyat × 0,0007 BTC için analiz ve ön kontrol isteklerinin gövdeleri aynı 63,00007 USDT nominal bütçeyi taşıdı. İstekler tarayıcıda yakalandı. Emir gönderilmedi.

Kabul matrisi. Sabit Limit miktarı ile eşdeğer nominal bütçe analiz ve ön kontrolde aynı sonucu üretmeli. Bakiye payı güncel kullanılabilir bakiyeden teminat tutarına tek seferde çevrilmeli. Eski, eksik veya başka sembolün bakiyesi kullanılmamalı. Geçersiz fiyat adımı, eksik Mark, ayar uyuşmazlığı, yetersiz bakiye ve çok hedefli taslakta hatalı uygunluk gösterilmemeli. Birim ve sembol değişiminde miktar yanlış yorumlanmamalı. Grafik bağlantısı ve teknik seçenekler korunmalı.

## Kalan pozisyon koruması

18 Aralık 2026 · `aa456e4` tabanlı çalışma ağacı. Ubuntu 24.04 ağ yalıtımında geçici SQLite ve sentetik broker ile 727/727 geçti. Starlette istemcisi kullanım uyarısı devam ediyor. Pay hassasiyeti ve doğrulanamayan çıkış görünümü için son değişikliklerden sonra ilgili koruma dosyası 40/40 geçti. Geniş grup bu son düzenlemelerden sonra tekrarlanmadı.

0,0007 girişten 0,0003 kapandıktan sonra 0,0004 korundu. Yeni iki hedef 0,0002'şer ayrıldı. TP yanıtı kaybında tekrar gönderim olmadı. İkinci çıkışta 0,0002 stop teyit edildi. Farklı paylarla aynı lotlara ulaşılması, tekrarlı ondalık oranlar, eski miktarlı stopun sıkılaştırılması ve çelişkili dolumda ön kontrolün reddi sınandı.

Servis çıktılarıyla React entegrasyonu 10/10, bot arayüzü 147/147, TypeScript ve Vite geçti. Chromium’da 320, 390, 768 ve 1440 pikselde miktarlar, yeni paylar, salt okunur onay ve doğrulanamayan çıkışta düzenleyicinin gizlenmesi denetlendi. Kısmi veya birden fazla denemeyle gerçekleşen hedef, manuel azaltma ve açık çıkış için düzenleme kapalıdır. Bağımsız kabul, kaynak sabitlemesi ve dış yürütme açık.

Kabul matrisi. İlk ara hedef tamamen dolduğunda açık miktar giriş eksi gerçekleşen miktarla eşleşir. Yeni stop, takip ve hedef payları kalan miktara uygulanır. Yeniden başlatma tamamlanan hedefi tekrarlamaz. Yeni hedefin kimliği önceki hedeften ayrılır. Eski onay, eksik veya çelişkili gerçekleşme, açık çıkış, manuel azaltma ve değişmiş miktar düzenleme yetkisi vermez. Önceki koruma ve rezerv korunur.

## Açık stop politikası

18 Aralık 2026 · `aa456e4` tabanlı çalışma ağacı. Ağsız Ubuntu 24.04 üzerinde sentetik broker ve geçici SQLite ile geniş grup 722/722 geçti. Starlette test istemcisi kullanım uyarısı sürüyor. Ardından aynı mesafenin farklı yazımı için eklenen karşı örnek başarısız oldu. Sayısal karşılaştırma düzeltmesinden sonra etkilenen koruma dosyası 34/34 geçti. Geniş grup bu son düzeltmeden sonra tekrarlanmadı.

Ortalama giriş 80.000 iken doğrudan stop 80.000 oldu. Ara hedef dolumu sonrasında kalan 0,0004 için aynı seviyeye taşındı. Takipte 80.190 olan stop, mesafe değişince 80.595 oldu ve takip kapatılınca orada kaldı. Yeniden açılan oturum, eski onay, miktar uyuşmazlığı, LONG ve SHORT yuvarlaması denetlendi.

Gerçek yerel servis çıktılarıyla 8/8 React entegrasyonu, 147/147 bot testi, TypeScript ve Vite geçti. Chromium’da 320, 390, 768 ve 1440 pikselde iki ön kontrol ile yeniden yüklenen takip formunda yatay taşma görülmedi. Salt okunur uygulama düğmesi kapalı kaldı. İlk çıkış sonrası düzenleme, bağımsız kabul, kaynak sabitlemesi ve dış yürütme açık.

Yerel kabul matrisi. Tam dolmuş SINGLE için girişe hemen taşıma, ilk ara hedef dolduktan sonra kalan miktarı girişe çekme, takip açma, mesafe düzenleme ve kapatma. İlk plan, etkin TP ve rezerv korunmalı. Kapatma son stopu gevşetmemeli. Yeniden başlatma eski geçişleri ve yeni politikayı doğrulamalı. Eski onay, geç dolum, geçersiz hedef sırası, hatalı mesafe veya aşılmış stopta yanlış emir ve piyasa kapanışı olmamalı.

## Hedef devri

18 Aralık 2026 · `aa456e4` tabanlı çalışma ağacı. İlk deneyde kuyruk hedef alanını reddetti. İlk geniş koşuda 716/717 geçti. Geçici kopyada scripts modülü bulunmadığı için hesap yetkisi testi başlayamadı. Kaynak kopyasına ilgili betikler eklendi. Ağsız Ubuntu 24.04, geçici SQLite ve sentetik broker ile 717/717 geçti. Starlette test istemcisi uyarısı sürüyor.

Son görünüm çıktısıyla 29/29 koruma, 5/5 React entegrasyonu, 147/147 bot testi, TypeScript ve Vite geçti. Chromium'da 320, 390, 768 ve 1440 pikselde düzenleyici ve ön kontrol yatay taşmadı. Salt okunur onay kapalı kaldı. Kayıp yanıttan sonra yeniden açılan oturumun iki hedefi, payları ve doğrulanan TP hem satırda hem düzenleyicide kontrol edildi.

Dokuz hedef senaryosunda yalnız pay değişimi, art arda sürümler, yeni TP, POST ve DELETE yanıt kaybı, eksik liste, değişen pozisyon, ret, kesinti ve stopla kapanış denetlendi. Pay değişiminde aynı borsa hedefi korundu. Son hedef değişimindeki başarılı örneklerde tek POST ve tek DELETE gözlendi. Ara hedefin yeni lot miktarı bir kez gönderildi. Yeni TP açık listede yoksa önceki TP kaldırılmadı. Çelişkili veya belirsiz teslimatta inceleme gerekebilir. Binance Demo'da iki tam kapanış TP emrinin geçici olarak birlikte kabul edilmesi sınanmadı. Bağımsız kabul, kaynak sabitlemesi ve yayın açık.

Tek ve tam dolmuş sabit korumalı SINGLE için ayrı ön kontrol ve onay. Yalnız ara hedef veya pay değişiminde borsa yazımı yok. Son TP değişiminde yeni emrin ayrıntı ve liste teyidinden önce iptal yok. Stop, ilk plan ve rezerv korunur. Yeniden başlatmada aynı kimlikler ve yeni paylarla yürütme doğrulanır. Hatalı toplam, lot altı miktar, geç dolum, eski inceleme, eksik liste ve kayıp yanıtta yanlış veya çift gönderim yok.

## Manuel stop devri

18 Aralık 2026 · `aa456e4` tabanlı çalışma ağacı. İlk denemede kuyruk yeni alanları reddetti. Ayrı kontrol tanımlandı. Sekiz yerel senaryo normal ve ardışık değişimi, iki kayıp yanıtı, gönderim öncesi kesintiyi, miktar değişimini, eksik listeyi, aşılmış tetiği ve reddi kapsıyor. Kayıp yanıtta yeniden açılan SQLite üzerinden tek POST ve tek DELETE gözlendi. Yeni liste kanıtı eksikse ve emir reddedilirse eski stop iptal edilmedi. Bu iki durumun otomatik çözümü doğrulanmadı. Yeniden inceleme gerekebilir.

İlk geniş koşu 617/618. Kayıp Limit iptalinde COMMITTED yerine RESERVED gözlendi. Gönderim öncesi test saatini 1 ms geriye almak aynı belirtiyi SNAPSHOT_STALE ile üretti. İlk koşunun hatası genel ValueError denetiminde yakalandığı için özgün nedeni kesin değil. Ortak saat ve özgül kimlik hatası denetimi sonrasında odak grubu üç kez 7/7, iki ek kurtarma testi içeren ağsız Ubuntu grubu 621/621 geçti. Üretim saat sınırı değişmedi.

Ön yüz bot testleri 147/147. JSDOM için pencere desteği eklendikten sonra motor çıktılı entegrasyon 4/4. TypeScript ve Vite geçti. Chromium'da 320, 390, 768 ve 1440 pikselde taşma görülmedi. Salt okunur onay kapalıydı. Starlette ve Node MockTimers uyarıları sürüyor. Bağımsız kabul, kaynak sabitleme, Demo ve VPS kapsam dışı.

Yerel yürütme matrisi. Tam dolmuş, tek hedefli, sabit korumalı SINGLE için açık onayla risk azaltan stop devri. Yeni stopun ayrıntı ve açık liste teyidinden sonra yalnız önceki stop kalkmalı. TP, pozisyon, giriş planı ve rezerv korunmalı. Eski kapsam, gevşetme, hedef değişimi, geç dolum, aşılmış tetik ve yinelenen onay yeni emir üretemez. POST veya iptal yanıtı kaybında aynı kimliklerle yeniden başlatma ve izleme çift gönderim yapamaz.

## Açık koruma taslağı

18 Aralık 2026 · `aa456e4` tabanlı çalışma ağacı. İlk karşı örnekte koruma anahtarı yoktu. İlk geniş koşuda 423/424 geçti. Stop kurtarmanın permanent-read senaryosu amaçlanan hatadan önce SNAPSHOT_STALE ile durdu. Ortak test saatini stop_rejection kurulumundan önce başlatıp kapanışta geri aldık. Üretim yaş sınırı korunarak tüm ilgili tüketicilerle ağsız Ubuntu, geçici SQLite ve sentetik broker grubunda 610/610 geçti. Starlette test istemcisi uyarısı sürüyor.

İlk TypeScript koşusunda kesin ondalık dönüşümün boş sonucu, ilk React entegrasyonunda DOM kurulmadan yüklenen olay desteği düzeltildi. Son durumda 147/147 bot testi, 4/4 motor çıktılı React testi, TypeScript ve Vite geçti. Chromium'da 320, 390, 768 ve 1440 pikselde yatay taşma yok. Süre dolunca girişler tutuldu, sonuç gizlendi ve yeniden inceleme kapandı. Tek gönderilen iş analizdi.

Kapsam iki doğrulanmış koruması olan, girişinin tamamı dolmuş ve miktarı değişmemiş SINGLE pozisyonudur. Long ve Short brüt sonuç, hedef lotları, sonraki dolum, eski Mark, eksik koruma, yeniden okuma ve onay reddi sınandı. Yeni plan sürümü kaydedilmez. Canlı koruma değişimi, bağımsız yürütme kabulü, kaynak sabitlemesi ve dış ortamlar açık.

5. aşama yerel kabul matrisi. Tek ve dolmuş SINGLE pozisyonunda aynı hesap, plan sürümü, emir kimlikleri ve miktar doğrulanınca stop, hedefler, paylar, maliyet ve takip ayarları incelenir. Eski ve yeni stopta brüt sonuç ile lotlara ayrılan hedefler gösterilir. Eksik teyit, farklı sürüm, geç dolum, yanlış yön, hatalı pay, geçersiz adım ve eski fiyat sonuç üretemez. Kayıp yanıt ve yeniden başlatmada inceleme emir oluşturamaz, iptal edemez ve planı değiştiremez. Yürütme ayrı kabul gerektirir.

## Açık emirler

18 Aralık 2026 · `aa456e4` tabanlı çalışma ağacı. İlk grupta 102/103 geçti. Portföy verisi test saatiyle aynı kaynaktan beslenince 103/103 geçti. Satır ön kontrolünden sonra ek dolum geldiğinde ilk deneyde değişiklik uygulandı. İlk düzeltmede doğrudan düzenlemenin birikimli envanter testi başarısız oldu (103/104). Dolum koşulu yalnız satır gözlemi taşıyan komuta bağlandı. Önceki test korunarak 104/104 geçti. Ek testte yanlış emir kimliği ve eski dolum hazırlıkta reddedildi. Geçerli isteğin tekrar uygulanması tek sentetik değişiklik üretti.

Son birleşik koşuda ağsız Ubuntu 24.04, geçici SQLite ve sentetik borsa ile 338/338 Python testi geçti. Ön yüzde 147/147 bot testi, 3/3 hesap entegrasyonu, TypeScript ve Vite derlemesi geçti. Starlette test istemcisi ve Node MockTimers uyarıları sürüyor. Chromium'da sentetik motor çıktısı ile 320, 390, 768, 1024 ve 1440 pikselde düzenleme satırı taşmadı. İncelemede yeni kalan miktar doğrulandı. Yalnız düzenleme ve iptal ön kontrolleri istendi. Salt okunur ekranda uygulama kapalı kaldı. Binance Demo, VPS, bağımsız kabul ve kaynak sabitlemesi kapsam dışı.

4. aşama kabul matrisi. Açık normal emirde toplam, gerçekleşen, kalan, durum ve zaman aynı kayda bağlı olmalı. Eksik veya çelişkili dolumda kalan miktar hesaplanmamalı. SINGLE Limit girişinde fiyat ve toplam miktar, yönlü GRID hücresinde yalnız toplam miktar ön kontrole gidebilir. NEUTRAL düzenleme, yabancı emir, tekrarlı kimlik, eski veri, geç dolum ve koruma iptalinde yanlış gönderim olmamalı. Normal ve koşullu emir kimlikleri ayrı doğrulanmalı. Onay öncesinde hiçbir borsa yazımı olmamalı.

## Pozisyon satırından ön kontrol

18 Aralık 2026, `aa456e4` üzerinde yerel çalışma. Windows Node 22.12.0 ile 133 bot testi, TypeScript ve son 244 testlik koşunun Python çıktısından üç React kontrolü geçti. Hesap satırında seçili taslaktan farklı sembol, kısmi giriş, yüzdeyle azaltma, kapatma, çift tıklama ve ayrı onay denendi. Yanlış hesap veya oturum yanıtı onay açmadı. Eski, duraklatılmış, belirsiz, miktarı uyuşmayan, çoklu eşleşen ve grid kayıtlarında SINGLE işlem düğmesi yok. Çok hedefte yalnız kapatma var. Yeniden açılan Kayıtlar ilk komut kimliğiyle dolumu okudu ve belirsizliği korudu.

Chromium 320, 390, 768 ve 1440 pikselde işlem alanı taşmadı. Sentetik API ile miktar ön kontrolünden vazgeçip kapatma ön kontrolüne geçildi. İlk tarayıcı seçicisi onay etiketi ve düğmesine birlikte eşleşti. Düğme rolüyle tekrarlandığında onaysız uygulama kapalıydı. Gerçek gönderim, bağımsız uçtan uca kabul ve dış ortam kapsam dışı.

## Terminal test saatleri

Kabul matrisi. Sentetik saat altında iş kuyruğu, motor ve rezerv aynı zamanı okumalı. Açıkça verilen saat değişmemeli. Sistem saati geriye giderken sentetik broker ile plan saati birlikte ilerlemeli. Süresi geçen onay yine reddedilmeli. Boşta izleme sanal 12. saniyede stopu, 13. saniyede yeni işi görmeli. Doğrudan kapatılan testler saati geri yüklemeli. Aynı 244 test tek kesintisiz koşuda geçmeli.

`aa456e4` üzerinde 18 Aralık yerel değişiklikleri. İlk saat testi üç nesnenin de eski saati kullandığını gösterdi. Düzenlemeden sonra [saat ve temizlik](../tests/test_fixture_clock_cleanup.py) 5/5. Önceki 242/244 koşularıyla aynı beş dosya, ağsız Ubuntu 24.04 WSL ve geçici SQLite üzerinde iki kesintisiz koşuda 244/244 geçti (107,51 ve 73,42 saniye). Her koşunun ürettiği koruma görüntüleriyle React 3/3 geçti. Sonuç yerel test tutarlılığıyla sınırlı. İşletim sistemi saatinin düzeltilmesi veya sürelerin uzatılması söz konusu değil.

## Pozisyon sahipliği ve koruma

18 Aralık 2026, `aa456e4` tabanında sabitlenmemiş yerel kaynak. Ubuntu 24.04 WSL, Python 3.12.3, pytest 8.4.2, ağsız alt süreçler ve geçici SQLite ile [koruma senaryoları](../tests/protection/test_protection_snapshot.py) 11/11. Depodaki sürüm kilidi ve yerel wheel dosyalarından üretilen geçici hash listesi kullanıldı. Bu liste bağımsız paket doğrulaması sağlamaz. Windows Node 22.12.0 ile 121 bot testi, TypeScript ve aynı Python koşusundan gelen [üç React senaryosu](../frontend/tests/integration/protectionSnapshot.tsx) geçti.

İlk SINGLE karşı örneğinde sahiplik alanı yoktu. İlk grid deneyinde yanlış test değişkeni ve henüz sonuçlanmamış işlem vardı. Düzeltilen senaryo geçişte eşleşme olmadığını, başarılı izlemede miktar ve yön eşleşmesini denetler. Tekil olmayan kayıt, eksik açık liste, farklı miktar, duraklatma ve eski izleme olumsuz örneklerdir. React ilk olumlu koşusundaki çift boşluk düzeltildi. Chromium'da 320, 390, 768, 1024 ve 1440 pikselde taşma görülmedi. İzleme 30 saniyeyi aşınca sahiplik ve korumalar, hesap 15 saniyeyi aşınca güncel tutarlar gizlendi.

İlk paralel denemelerde izleme devam onayı ve koruma süre kontrolleri başarısız oldu. Linux dosya sistemindeki ilk 233 testte iki grid senaryosu kaldı. Son kaynakta terminal, çoklu oturum, iki grid ve koruma grubunu kapsayan iki ayrı koşu 242/244 sonuçlandı. İlkinde geçmiş aralığı ve portföy güncelliği, ikincisinde emir önizlemesi ve boşta bekleme süresi takıldı. Son önizlemenin bitiş saati başlangıçtan yaklaşık 0,59 saniye önceydi. Ayrı tekrarlar geçti. Hepsinin aynı kök nedene bağlı olduğu kanıtlanmadı. Kesintisiz geniş kabul, bağımsız doğrulama, kaynak sabitlemesi ve dış ortam açık.

## Bağlı terminalde açık pozisyonlar

[Terminal planı](ROADMAP.md#bot-terminali-uygulama-planı) 1. aşama, `aa456e4` üzerine yerel değişiklikler. Windows Node 22.12.0 üzerinde 120 bot testi ve TypeScript kontrolü geçti. İlk yön testi ham BOTH değerinde başarısız oldu. İlk toplu koşuda 51/52 geçti. Gelecek tarihli önbelleğin tamamı reddedildiği için yeni testte satır bekleme hatası düzeltildi. Önceki kontroller korundu.

Chromium ve sentetik salt okunur API ile 320, 390, 768, 1024 ve 1440 pikselde üç satır yatay taşmadan görüntülendi. İlk açık sayfa deneyinde 15 saniye geçince Mark ve açık sonuç görünür kaldı. Zamanlayıcı sonrası aynı deneyde beş hücre ve toplam açık sonuç gizlendi. Üretim paketi, bağımsız kabul, kaynak sabitlemesi ve dış ortam bu kontrolün dışında.

## 76. tur · İptal günlüğü

[GitHub kabulü](https://github.com/uzeyireshref/agentrader/actions/runs/49789626415) ve yerel Ubuntu kabulü `da0d8cc` için geçti. 1.043 arşiv dosyası, 2.755 Python, 617 ön yüz ve 34 dağıtım testi, güvenilirlik, wheel ve RECORD doğrulandı. GitHub paketindeki replay kimlik ve saat farkları normalleştirilince olaylar eşleşti.

Eski sürümde de görülen EXECUTION_REVIEW_REQUIRED tek seçili iptalin iki kaydına bağlandı. Sahiplik, komut, üye ve Demo emir sorgusu eşleşti. APPLIED, CANCELED, dolum yok. İki RESPONSE_RECEIVED kaldı.

Yedek sonrasında iki eski kaydın kimliği, hesap bağlantısı ve dolumsuz iptali yeniden doğrulandı. Yalnız bu iki kayıt TERMINAL_OBSERVED yapıldı. Sağlık kontrolü geçti. BotInbox üzerinden iki ardışık korumalı MARKET işlemi manuel müdahalesiz kapandı. İlk makbuzlarda UNKNOWN ile FULL_FILL birlikte görüldü. Aynı komutlar 21,56 ve 19,59 saniyede APPLIED olarak doğrulandı. Rezervler bırakıldı. Yeni kilit ve açık emir yok. Sağlık tekrar geçti. Chrome ve yeni LIMIT bu kabulün dışında.

Kalıcı düzeltme `da0d8cc` paketine dahil değil. Sahipli emir testi önce iki eski durumla başarısız oldu. Geçici kaynakta eksik scripts tamamlandıktan sonra 320 test geçti. Ek kontrolde eksik plan sahibi kurulduktan sonra kesin iptalde sağlık temiz, başka hesapta kayıtlar değişmedi, açık emirde UNKNOWN korundu. [Kalıcı düzeltme](https://github.com/uzeyireshref/agentrader/actions/runs/49933641424) `aa456e4` ile yayımlandı. 2.755 Python, 617 ön yüz, 317 güvenilirlik ve 34 dağıtım kontrolü geçti. Tek değişen ürün dosyası [iptal mutabakatı](../agentrader/bot/cancel_commands.py).

17 Aralık 2026, Bakü saatiyle. BotInbox üzerinden tek ETHUSDT GTC LIMIT, Mark fiyatının yaklaşık yüzde iki altında NEW oldu. Seçili iptal APPLIED, borsa CANCELED, dolum sıfır, oturum CLOSED ve rezerv RELEASED. İki kimlik kaydı da kendiliğinden TERMINAL_OBSERVED oldu. Bakü saatiyle 03.47.41 ve otomatik 03.52.44 sağlık kontrollerinde uyarı yoktu. Ardından ayrı Demo sorgusu önceki BTC dışında pozisyon veya açık emir bulmadı. Çözümsüz ve tanınmayan kayıt sayıları sıfırdı. Eski ve yeni iptalde çalışan sürümün ekran sorgusu OPERATOR verdi. Chrome bağlantısı kurulamadı. Dolan LIMIT ve uzun süreli çalışma bu deneyin dışında.

## 75. tur · İşçi durduğunda kapanış kaydı

`ecaf123` ve 65–75. turların yerel çalışma ağacı. Ağsız Ubuntu 24.04, geçici SQLite, sentetik hesap ve yeniden derlenmiş ön yüz. [74. tur](#74-tur--işçi-devri) tek çevrim deneyleri önce iki kez başarısız oldu. Kalıcı komut APPLIED iken yeniden yüklenen Kayıtlar sayfası ilk kesintiyi incelemede gösteriyordu. Aynı deneylerde düzeltme sonrası 2/2 geçti. İlk geliştirme koşularındaki Python sorgu dizesi ve TypeScript test verisi hataları düzeltildi.

* [Chrome](../tests/browser/single_web.py) 30/30. Duran işçide aynı onay, tam dolum ve bırakılmış rezerv gösterildi. Hesap bağlantısı kapalı kaldı. İki ek Chrome deneyinde BTC GRID ve NEUTRAL ayrı ayrı açıkken 0,0007 ETH tek satışla kapandı. Yeniden yüklemede aynı komut bulundu. BTC emirleri ve rezervi değişmedi.
* 12 yürütme kaydı ve 7 onay veya işçi durumu karşı örneği geçti. Hesap, sahip, plan, onay, miktar, sonuç, oturum veya rezerv uyuşmazlığında kayıt gösterilmedi. Güncel işçide ek geçmiş sorgusu çalışmadı.
* Python 2.755/2.755. Ön yüz 615/615, koruma kayıtlarının React kontrolü 2/2, yerel dağıtım testleri 34/34. Starlette test istemcisi uyarısı sürüyor. Ek deneyler geçici kopyada yapıldı. GitHub, VPS ve Binance Demo bu kabulün dışında.

## 74. tur · İşçi devri

`ecaf123` ve 65–73. tur çalışma ağacı. Ağsız Ubuntu 24.04, geçici SQLite ve sentetik hesap. Ön yüz kaynakları değişmediği için 71. tur web paketi kullanıldı. [Chrome](../tests/browser/single_web.py) 10 + 10 + 9 ayrı senaryoda geçti. Arka uçta halt_fill, multi_session, neutral, grid_runner, position_commands ve market_close_limits grupları 252/252 geçti.

* Ek Chrome deneyinde 0,0009 BTC satışı dolduğu anda işçi süreci sonlandırıldı. Komut SUBMITTING, pozisyon sıfır, iki koruma açık ve rezerv COMMITTED idi. Tarayıcı çevrimdışıyken yeni Python süreci aynı veritabanı ve sentetik borsa durumuyla yalnız iki korumayı iptal etti. Aynı komut APPLIED oldu. Yeniden yüklenen Kayıtlar ekranında aynı kimlik, tam dolum ve serbest rezerv doğrulandı.
* İlk iki ek deneyde tek çevrimlik işçi APPLIED yazıp kapandı. Sayfa yeniden yüklendiğinde hesap bağlantısı kapalı ve onay incelemede göründü. Sürekli çalışan işçiyle iki deney geçti. İşçi kapalıyken güncel sonucun gösterilmesi açık. İlk deneylerde normal çıkış temizliği gerçekleştiği için korumalar açıkken devri yalnız ayrı süreç kesintisi kanıtladı.
* Dört ek yürütücü deneyinde iki kısmi satışın ikisi de ilk sırada tamamlandı. Diğer satış dolduğunda yeni emir çıkmadı, süresi dolduğunda yalnız 0,0002 BTC satıldı. Toplam satış 0,0007 BTC, rezerv RELEASED.
* İki ek işçi deneyinde GRID veya NEUTRAL açıkken 0,0007 ETH tek satışla kapandı. İlk UNKNOWN makbuzuna ait komut APPLIED oldu. ETH rezervi bırakıldı, BTC emirleri ve rezervi korundu. İlk kurulum geçici yetkiyi yüklemeyen dizinde durdu. Deneyler standart pytest yetkisiyle tekrarlandı. Karma hesap ekranı ve harici borsa sınanmadı.

Ek deneyler yerel geçici koşulardır. Ürün kodu ve kalıcı testler değişmedi.

## 73. tur · Manuel kapanış testleri

`ecaf123` ve 65–72. turların çalışma ağacı, ağsız Ubuntu 24.04, geçici SQLite, sentetik broker. [Pozisyon komutları dosyasının](../tests/test_position_commands.py) tamamında tek tek uygulanan değişiklikler aşağıda. Sayılar her değişikliğin bozduğu test adedidir.

| Deney kopyasındaki hata | Önce | Sonra |
|---|---:|---:|
| CLOSE makbuzunda yanlış alt emir kimliği | 0 | 2 |
| UNKNOWN ve FULL_FILL sonrasında tekrar satış | 0 | 1 |
| Yanıt kaybı anında ikinci satış | 0 | 1 |
| Yanıt kaybında erken rezerv çözümü | 0 | 1 |
| UNKNOWN her tekrarlandığında satış | 1 | 2 |
| Mutabakat beklerken APPLIED | 1 | 2 |
| Kısmi kapanışta APPLIED | 1 | 1 |
| Kapanışta rezervin tutulması | 19 | 20 |
| Kapanışın UNKNOWN kalması | 4 | 5 |
| CLOSE alt sonucunda automatic_resend açık | 0 | 2 |

İlk erken çözüm deneyi SQLite işlem çakışması üretti. Tabloda ayrı işlemle kalıcı RELEASED yazıldı ve COMMITTED beklentisi sınandı. İlk genel kimlik deneyi yalnız REVERSE ile yakalandığından son karşılaştırmada kimlik değişikliği CLOSE ile sınırlandı.

Hatasız dosyada 64 ve 65 test geçti. Geniş koşu son dosyayı da içeren 733 testten geçti. Starlette istemcisi uyarısı sürüyor. SQLite yeniden açıldı, aynı komut ve özetle tekrar çağrıldı. İşletim sistemi süreci, Chrome, VPS ve Demo bu deneyin dışında.

## 72. tur · Stop testleri

`ecaf123` ve 65–71. turların yerel değişiklikleri, ağsız Ubuntu 24.04, geçici SQLite ve sentetik broker. Yalnız deney kopyasında her seferinde tek hata oluşturuldu. [Yürütücü](../tests/test_v2_runner.py) ve [stop kurtarma](../tests/protection/test_stop_recovery.py) seçimi için pytest filtresi `break_even or unverified_replacement_stop or unknown_conditional_cleanup or flat_waits` idi.

| Kasıtlı değişiklik | Önce başarısız test | Sonra başarısız test |
|---|---:|---:|
| Zaman aşımı yakalandığında aynı stopu tekrar gönder | 0 | 3 |
| İptal yanıtı kaybolmadan aynı stopu iki kez iptal et | 0 | 1 |
| Hedef hâlâ açıkken rezervi bırak | 0 | 1 |
| 71. tur öncesindeki NEW koşuluna dön | 1 | 1 |
| Kapanışta rezervi tut | 3 | 4 |
| Eski stop iptalini atla | 7 | 7 |
| Yenileme miktarını 0,0001 yap | 8 | 9 |

Hatasız koşuda önce 12, sonra 13 senaryo geçti. İlk denemede fazladan gönderim ilk niyet kaydından önceydi ve iki test bunu yakaladı. Tabloda aynı yedi değişiklik iki sürümde de uygulandı. Gecikme senaryosunda iptal sonucu iki yeniden açılıştan sonra deney girdisiyle sağlandı. Daha geniş 642 test geçti. Starlette istemcisi uyarısı sürüyor. Üretim kaynakları değişmedi.

## 71. tur · Stop yenilemesi

`ecaf123` ve 65–71. turların çalışma ağacı, ağsız Ubuntu 24.04, geçici SQLite ve sentetik broker. [Kalıcı test](../tests/protection/test_stop_recovery.py) önce CLOSED ve RELEASED sonrasında FINISHED yerine UNKNOWN okudu. Hedefin iptali gecikince ara çevrim bu kusuru örtüyordu. İlk gecikme denemesinde beklenen çevrim sayısı da yanlıştı. Kabulü terminal kanıta bağladık.

* 18 yerel deneyde LONG ve SHORT için yenileme yanıtı, eski stop iptal yanıtı veya SUBMITTING aşamasında kesinti canlandırıldı. SQLite yeniden açıldığında etkin yenilemede tek stop kaldı. Alt emir önce dolduğunda hedef hemen veya üç çevrim sonra kapandı. Gecikmede terminal iptal bilgisi deney girdisinden geldi. İkinci iptal veya yeni satış olmadı.
* Altı ek deneyde alt emir kaydı eksikken yazım yapılmadı ve rezerv korundu. Kanıt geri geldiğinde kapanış tamamlandı.
* 641 odaklı Python testi geçti. Starlette test istemcisi uyarısı sürüyor. Beş yerel Chrome senaryosu geçti. Yanıtı kayıp stop yenilemesi doğrudan yürütücüde sınandı. Demo ve VPS doğrulaması yapılmadı.

## 70. tur · Kilitte geç dolum

`ecaf123` ve 65–69. turların yerel değişiklikleriyle ağsız Ubuntu, geçici SQLite ve sentetik broker kullanıldı. ETH SINGLE stop ayrıntısı kaybolduğunda BTC grid girişi iptalden önce, kısmen veya iptal sırasında doldu. Eski yolda altı çevrim sonunda tam dolumda GRID 0,0014 ve NEUTRAL 0,0008 BTC açık, etkin koruma sayısı sıfırdı. İlk düzeltmede pozisyon kapandı ancak eski koruma uyarısı CLOSED sonucunu örtüyordu. [Kalıcı test](../tests/test_halt_fill.py) satış kimliğini sembol, yön, tür ve miktar üzerinden, kapanışı oturum ve rezerv üzerinden sınar.

* İki strateji, iki izleme sırası ve 11 durumdan 44 yerel deney. 16 doğrulanmış korumasız pozisyon tek satışla kapandı. Dört korumalı pozisyon açık kaldı. Miktar, hesap veya yön uyuşmazlığı, belirsiz teslimat, hedef ya da atanmamış sembolde sahipsiz emir nedeniyle 24 durumda satış yapılmadı. Giriş kilidi ve ETH rezervi korundu.
* Altı ek deneyde SQLite yeniden açıldı. İki belirsiz iptalde terminal kanıt test girdisinde sonradan sağlandı. Tam dolumun ayrı çevrim kontrolünde ilk turda miktar sıfır, rezerv COMMITTED, ikinci turda RELEASED oldu. Açık oturuma erken CLOSED bildirimi inceleme kaydını değiştirmedi.
* Sağlıklı stop varken strateji otomatik yeniden başlamaz. SESSION_REVIEW_REQUIRED görünür kalır ve duraklatılmış risk denetimi sürer. Hedefin kendi kanıtı yetersizse otomatik satış da yapılmaz. Demo yürütmesi ve yayın yok.

Tam Python koşusunda 2.752 test ve ayrı altı yerel Chrome senaryosu geçti. Starlette test istemcisinin `httpx` kullanımına ilişkin uyarısı sürüyor.

## 69. tur · Karma oturumlar

`ecaf123` ve 65–68. turların yerel değişiklikleriyle ağsız Ubuntu, geçici SQLite ve sentetik broker kullanıldı. Başlangıçta BTC GRID veya NEUTRAL sembolündeki sahipsiz emir ETH SINGLE izlemesini duraklatıyor, azaltma NOT_SENT oluyordu. Ters yönde ETH stop detayı kaybolunca BTC kapatma komutu ProtectionEvidenceError ile duruyordu. Ayrıca hesap kilidinde yalnız girişleri durdurma deneyi iki stratejide de pozisyonu satıyordu.

* İki strateji ve iki fiyat yönünde 12 gözlem. BTC'deki sahipsiz emirde ETH dört kez tek satışla CLOSED ve RELEASED oldu. ETH veya atanmamış XRP emrinde sekiz kez incelemeye geçildi. ETH satılmadı. Kilit nedeniyle bot kendi BTC giriş emirlerini iptal etti. Sahipsiz emirlere dokunulmadı.
* Altı BTC kapatma deneyi sağlıklı eş, kayıp ETH stopu ve yabancı ETH emriyle tek kapanış ve RELEASED verdi. Yanlış hesap veya miktar, sahipsiz BTC veya XRP emriyle sekiz deneyde sıfır yazım, COMMITTED.
* Dört işçi deneyinde önizleme ve onaydan sonra yalnız ETH için birer satış yapıldı. Azaltmada miktar 0,0007'den 0,0005'e indi. Kapanışta ilk makbuz UNKNOWN, kalıcı sonuç APPLIED, rezerv RELEASED oldu. Giriş kilidi korundu.
* Giriş kilidinde altı yeni giriş durdurma deneyi DRAINING ve COMMITTED verdi. Ayrı fiyat stopu ve açık kapatma isteği sınandı. Etkin GRID veya NEUTRAL yanında SINGLE stop kaybı ya da yabancı SINGLE emri hâlâ SESSION_REVIEW_REQUIRED üretiyor. Üç izleme çevriminde mevcut grid stopu ve hedefi korundu. Geç dolum ve eksik grid koruması bu sonucun kapsamı dışında.

Nihai yerel kabulde 2.750 Python testi ve altı ayrı Chrome senaryosu geçti. Starlette test istemcisinin bağımlılık uyarısı sürüyor. GitHub, VPS ve Binance Demo bu koşunun dışında kaldı.

## 68. tur · Eş oturumlar

`ecaf123` ve 65–67. turların yerel değişiklikleriyle ağsız Ubuntu, geçici SQLite ve sentetik broker kullanıldı. İlk koşuda BTC stop detayı kaybolunca ETH izlemesi durakladı ve azaltma NOT_SENT oldu. İlk düzeltmede azaltma geçti ama izleme hâlâ duruyordu. Bozuk açık emir cevabında boş nesne boş liste sayıldı. Düzeltilmiş kontrolde boş nesne, hatalı satır ve yanlış sembol sıfır yazımla durdu.

* İki izleme sırası × iki komut × beş durum. BTC stop kaybı ve BTC'de yabancı emir varken ETH yönetimi sürdü. ETH'nin kendi miktar uyuşmazlığı ve yabancı emrinde sekiz ret, sıfır yazım. Atanmamış XRP emrinde hesap taraması inceleme istedi. Üç durumda toplam 12 açıkça istenen ETH azaltma veya kapatma tek satışla uygulandı. BTC rezervi ve giriş kilidi korundu. Dört olumsuz artış deneyi gönderimsiz kaldı.
* Sekiz ayrı stop veya hedef geçişinde ETH tek satışla kapandı. İki koruma temizlendi, rezerv RELEASED oldu. Bilinçli stopsuz izole eşin bakiye kontrolleri ve diğer sembolde azaltma [çoklu oturum testinde](../tests/test_multi_session.py) birlikte doğrulandı.
* Kritik BTC sırasında kapanmış ETH komutu ikinci işçi turunda da UNKNOWN kalıyordu. İşçi kabulünde her deney ayrı geçici yetkiyle çalıştırıldı. Son dört deneyde azaltma ve kapanış kayıtları APPLIED oldu. Kapanışın ilk makbuzu UNKNOWN kaldı. Tekrar satış olmadı.
* Aynı iki durağan SINGLE için hesap taraması 26→20, ara izleme 30→20 GET. Bunlar yerel çağrı sayılarıdır. Binance ağırlığı ve uzak gecikme ölçülmedi.

İlk genel koşuda iki defa okuma beklentisi başarısızdı. Yeni kontrol ilk sembolün yalnız kendi emrini, ikinci sembolün değişen yazım sırasından sonra kendi emrini okuduğunu doğruluyor. Kayıp stopta duraklama varsayımı yerine BTC için CRITICAL_UNPROTECTED ve ETH için MANAGING gözlendi. Nihai kaynakta 2.746 Python testi, 459 örtüşen odaklı kontrol ve ayrı altı yerel Chrome senaryosu geçti. Starlette TestClient bağımlılık uyarısı sürüyor.

## 67. tur · Rezerv reddi

`ecaf123` üzerindeki 65–66. tur yerel değişiklikleriyle, ağsız Ubuntu ve sentetik hesap kullanıldı. BTC üst sınırı ETH önizlemesinden sonra 20x altına indiğinde işçi önce NEEDS_REVIEW döndürdü. Düzeltme sonrası aynı işin sonucu NOT_SENT, nedeni BRACKET_LIMIT oldu. Özet ve ayrıntı eşleşti. Yeni rezerv, oturum, hesap kilidi veya borsa yazımı oluşmadı. BTC rezervi COMMITTED kaldı. Sınır normale dönünce yeni önizleme ve onay tek ETH giriş emri üretti.

339 odaklı kontrol ve üç Chrome senaryosu (yanıt kaybı, iptal, sıfır dolum) geçti. Ayrı geçici Chrome deneyinde önizlemeden sonra sentetik eş rezervi eklendi. Kayıtlarda “Gönderilmedi” ve basamak açıklaması görüldü. İlk otomasyon kayıt ekranında önizleme düğmesini aradı. Yeni işlem sekmesine dönünce tekrar önizleme ve tek emir doğrulandı. Dış işlem veya yayın yapılmadı.

## 66. tur · Portföy basamakları

`ecaf123` ve 65. turun yerel iptal nedeni düzeltmesi üzerinde, ağsız Ubuntu ve geçici SQLite kullanıldı. Sentetik BTC için eski bakım oranı %6, güncel oran %0,5 iken ETH önizlemesi geçti, rezerv LIQUIDATION_BUFFER verdi. Ortak basamak seçimiyle iki risk çıktısı eşitlendi. 40 bağlı, 25 yeni teminat ve 1,30 ücret için 26,30 serbest bakiye geçti, bir yüz milyonda bir eksiği reddedildi. BTC üst sınırı 20x'ten 10x'e indiğinde eski yol ikinci bir rezerv kaydı oluşturuyordu. Şimdi ilk kontrolde yalnız BTC kalıyor. Sınır son kontrolde değişirse ETH rezervi çözülüyor. İki bağımsız bağlantıda eşzamanlı iki rezerv için 51 bakiyede ikisi, 50,99999999 bakiyede biri kabul edildi (her biri 10 koşu).

Python genel koşusu 2.743 geçti. Bu kopyada üretilmiş replay özeti vardı. Depodaki özetle 385 odaklı kontrol ve beş yerel Chrome senaryosu geçti. İlk temiz derleme eksik gösterge referansı üretildikten sonra geçti. Son test genişletmesinde eksik izole basamak kanıtı test girdisinde tamamlandı, etkilenen 67 kontrol yeniden geçti. Sayılar örtüşür. Yeni dış deney yapılmadı.

## 65. tur · GTC ve iptal

İlk kopyada bir dosyanın satır sonları değişmişti. Git nesneleriyle eşleşen 1.043 dosyada kabul tekrarlandı. 2.742 Python, 617 ön yüz, 317 güvenilirlik ve 34 dağıtım kontrolü geçti. İki derleme, 244 RECORD girdisi, çevrimdışı kurulum ve [GitHub paketi](https://github.com/uzeyireshref/agentrader/actions/runs/49729928073) doğrulandı. Tekrar oynatma kaydındaki değişken kimlikler ve saatler ayrı karşılaştırıldı.

Chrome'da ETHUSDT GTC Long, Mark'ın yaklaşık yüzde iki altında tek emirle NEW oldu. BTC taslağında seçilen ETH oturumu doğru kapsamı gösterdi. Aynı emir iptal edildi. Borsa CANCELED, dolum sıfır, komut APPLIED, oturum CLOSED ve rezerv RELEASED. Yenilemeden sonra Chrome pozisyon açılmadığını gösterdi. Dolum sonrası koruma bu deneyde sınanmadı.

Yerel iptal nedeni düzeltmesinden önce sentetik gözlemde neden boştu. İlk olumsuz deneyde açık SQLite işlemi test kurulumunda düzeltildi. Sonraki kontrolde yanlış kimlik ve UNKNOWN kullanıcı iptali sayılmadı. Salt okunur Demo sorgusu eşleşti. 161 Python, 615 ön yüz kontrolü ve derleme geçti. Düzeltme yayımlanmadı. Kanıtlar yerel `.tmp/R/r65` altında.

## 64. tur · LIMIT fiyatı

Ubuntu 24.04 içinde ağsız sentetik borsada aynı 16 olayın önce 10'u, sonra 16'sı geçti. Önceki altı `PRICE_DRIFT_EXCEEDED` reddi artık açık fiyatla tek LIMIT üretti. Sekiz olumlu durumda emir ilk izlemede NEW kaldı, dolum yoktu. IOC, FOK, priceMatch ve ters yöndeki aşırı sapma iki yönde de emir üretmedi. Ayrı 12 son gönderim deneyinde sapma ve koruma ihlali, dokuz deneyde eski onay, değişmiş özet ve fiyat adımı ihlali sıfır yazımla sonuçlandı. Önceki planların toleransı ve MARKET geç fiyat reddi korundu. Kanıtlar yerel `.tmp/R/r64` altında.

2.742 Python testi geçti. Starlette test istemcisinde httpx kullanım uyarısı sürüyor. Son test düzenlemesinde GTX karşı örneğini korumak için sıra değiştirildi, ilgili 22 kontrol ayrıca geçti. 615 ön yüz testi, aynı koşunun koruma verileriyle iki entegrasyon testi, derleme ve 29 yerel Chrome senaryosu geçti. Kademeli dolum açıkken ayrıca 12 sentetik olay doğrulandı. Uzak fiyat matrisi işçi ve sentetik borsa üzerinden çalıştı. Demo'da uzak LIMIT ve iptal kabulü açık.

## 63. tur · Chrome ve oturum seçimi

`1cd166c` üzerinde sıfır nominal bütçeye pozitif sayı uyarısı verildi. İş günlüğünde geçerli taslak için tek plan ön kontrolü ve tek giriş onayı vardı. ETHUSDT SINGLE MARKET Long tamamen doldu. İki koruma kimliği Demo açık emirleriyle eşleşti. Tek kapanışın ilk makbuzu 7,59 saniyede UNKNOWN / FULL_FILL, alt emir FILLED, yeniden gönderim kapalıydı. 14,56 saniye sonra aynı komut APPLIED / FULL_FILL oldu. Chrome yenilemesi öncesi ve sonrası aynı kimlikte tam gerçekleşme görüldü. Oturum CLOSED, rezerv RELEASED. Kilit kaldırılmadı.

Yönetimde ETH seçilince BTC etiketi kaldı. Ön kontrol taslak sembolü değiştikten sonra da pasifti, hesabı yenileyince açıldı. Etiket sorunu yerelde tekrarlandı. İlk tam koşumda ters yön örneğinin motor, strateji ve durum bilgileri eksikti. Örnek tamamlandı. Ubuntu 24.04'te 615 React testi, 8 Python koruma kontrolü, aynı koşunun 2 React koruma testi ve derleme geçti. İlk hatalar ve tekrarlar yerel `.tmp/R/r63` altında. Yerel düzeltme Demo'da sınanmadı.

Yerel derlemede 29 SINGLE Chrome senaryosu geçti. Ayrı React deneyinde BTC taslağı ve ETH kapanış seçimiyle güncel veride yalnız ETH için tek önizleme, 60 saniyelik veride sıfır istek gözlendi. Bu son deney sentetik veriye dayanıyor. Demo'daki pasif düğmenin o andaki kesin nedeni kaydedilmedi.

## 62. tur · Paralel okumalar ve kapanış

Ubuntu 24.04 kabulünde 2741 Python, 617 ön yüz, 317 güvenilirlik ve 34 dağıtım kontrolü geçti. 1043 Git girdisi, 244 RECORD kaydı, iki eş derleme ve çevrimdışı kurulum doğrulandı. [GitHub arşivi](https://github.com/uzeyireshref/agentrader/actions/runs/49720977066) VPS ile eşleşti.

Üç paralel Demo saat sorgusunun ikisi 906'dan başladı. Sonuncunun sunucu zamanı dakika bitiminden 69 ms önce, yerel alımı 49 ms sonraydı. 920 eski dakikaya işlendi. Sonraki kontrol 13 gösterdi. Eksik kanıtı koruyan olumsuz senaryolar [yerel matriste](#61-tur--demo-ve-eşzamanlı-okumalar) sınandı.

BotInbox üzerinden iki ardışık SINGLE MARKET girişinin stop ve hedefleri borsada eşleşti. İki kapanış da ilk makbuzda UNKNOWN / FULL_FILL ve alt emir FILLED, aynı kimlikli güncel komutta APPLIED / FULL_FILL oldu. İlk makbuzdan sonra kesinleşme 8,94 ve 8,85 saniye sürdü. Rezervler bırakıldı, iki döngü sonunda READY görüldü. Yeniden gönderim, kontrol kesintisi veya kilit kaldırma gerekmedi. Bu tur Chrome, GRID ve NEUTRAL kabulü kapsamıyor. Yerel kanıtlar `.tmp/R/r62` altında.

## 61. tur · Demo ve eşzamanlı okumalar

Ubuntu 24.04 kabulünde 2741 Python, 617 ön yüz, 317 güvenilirlik ve 34 dağıtım kontrolü geçti. Windows arşivi ilk bayt karşılaştırmasında satır sonlarından ayrıldı. Git nesneleri ve Linux arşivindeki 1043 dosya adayla eşleşti. İki derleme, 244 RECORD kaydı, çevrimdışı kurulum ve [GitHub paketi](https://github.com/uzeyireshref/agentrader/actions/runs/49715545924) kontrol edildi. VPS geçişinde Guardian başlamadan önce işçinin kilit sahipliği doğrulandı.

Demo saat sorgusunda dakika sonundan 56 ms önceki sunucu zamanı ve sınırdan 63 ms sonraki yerel alım gözlendi. 787 eski dakikaya yazıldı, yeni dakika 1 ile başladı. İki ardışık SINGLE MARKET oturumu stop ve hedefle açıldı. İkisinde de ilk makbuz UNKNOWN / FULL_FILL olarak kaldı. Aynı kimlikli komut APPLIED / FULL_FILL oldu, rezerv bırakıldı. Kontrol sorgusu kesilmedi. Bu tur Chrome onayı veya makbuz kontrolü yapılmadı.

İkinci kapanış sonrasında üç okuma 1416'dan başladı. İkisi 1421 ve 1426 ile eşleşti. Yeni dakika 1431 gözlemi ve 966 yerel ağırlıkla 2397'ye ulaştı. İşçinin bu yanıt için HTTP tarihi saklanmadığından neden kesinleşmedi. Aynı sayılar ve doğrulanmış eski tarih ile yerel tekrar iki yanıt sırasında da 900 yerine 2331 saydı. Ek düzeltmede iki sıra da 900 verdi. Dört ağırlığın 24 sırası, tam kanıt ve tek eksik yanıtlarla toplam 120 durumda sınandı. Eksik aralıkta güncel kota korundu. Kanıtlar yerel `.tmp/R/r61` altında.

Yayın sonrası yerel değişiklikte 41 odaklı test ve 2741 Python testi geçti. Starlette test istemcisinde httpx uyarısı sürüyor. Ek değişiklik paketlenmedi ve VPS'te etkin değil.

## 60. tur · Dakika geçişi

Ubuntu 24.04, ağ yalıtımı ve geçici SQLite. İlk test `ff4e646` üzerinde LocalRateLimit ile kaldı. [HTTP istemcisi testi](../tests/test_shared_rate_ws.py) diğer istemcinin yeni dakika rezervini korudu. 561 okumanın toplamı normal ve eşleşen geç yanıtta 1122 oldu. Eski davranış geç yanıtta 2400 sayıyordu. Tarih eksik, çift veya yeni dakikadaysa 2400 korundu. Gerçek doluluk ve Retry-After sonraki isteği engelledi. VPS'teki önceki olayın nedeni kesinleşmedi.

Son HTTP testi eski kaynakta aynı retle kaldı. Değişiklik sonrası 41 odaklı kontrol ve 2741 Python testi geçti. Starlette test istemcisinde bir httpx uyarısı sürüyor. Temiz kopyada yerleşim kontrolü geçti. Yerel kanıtlar `.tmp/R/r60` altında.

## 59. tur · Demo

`ff4e646` için Ubuntu 24.04 kabulünde 2740 Python, 617 ön yüz, 316 güvenilirlik, 34 dağıtım ve 36 replay kontrolü geçti. [GitHub paketi](https://github.com/uzeyireshref/agentrader/actions/runs/49699528421) ile VPS arşivi eşleşti. Yerel wheel ile farklar replay kimlikleri, saatler ve RECORD ile sınırlı. 754 kaynak ve kurulu paket doğrulandı.

Tek BTC izlenirken iki tam dakikanın REST kota toplamları kilitli eski sürümde 1948 ve 1900, kilitli yeni sürümde 1236 ve 1236. IP gözlemi ve eşleşmemiş yerel ağırlık birlikte ölçüldü. Bu ölçüm tek başına çağrı sayısını veya her değişikliğin ayrı katkısını göstermez. 56. tur kapanışı ve rezervi doğrulandı. Kilit kaldırıldıktan sonra [bakım devri](DEVELOPMENT_HISTORY.md#16-aralık-2026--59-tur-vps-bakımı) girişleri tekrar kapattı.

Bakım kilidi kontrol sonrası kaldırıldı. READY durumunda iki tam dakika da 784 birim ölçüldü. BotInbox üzerinden iki SINGLE MARKET girişinde stop ve hedef borsada eşleşti. Her kapanış önce UNKNOWN / FULL_FILL döndü, aynı komut APPLIED / FULL_FILL oldu. İki rezerv de bırakıldı. Chrome yeniden yükleme sonrası her iki oturum kapalı ve iki komut da “Uygulandı” ve “Emir tamamen gerçekleşti.” olarak göründü. Girişler tarayıcıdan yapılmadı.

İkinci korumayı denetleyen bağımsız GET yerelde engellendi. Yeni dakikada koruma doğrulandı ve henüz gönderilmemiş kapanış bir kez çalıştırıldı. Yeni kilit oluşmadı. Kesintisiz tekrar açık. Önceki dakikada gözlenen 1276, sonraki dakikada 1278 oldu ve yerel ağırlık 1122'ye çıktı. Ağsız Ubuntu deneyinde 561 adet iki birimlik okuma, önceki yanıt dakika bitmeden gelirse 1122, geç gelirse 2400 sayıldı. Sonraki tek birim yalnız geç yanıtta reddedildi. VPS istek zamanları saklanmadığı için bu mekanizmanın olayla bağı kesinleşmedi.

## 58. tur · Kota ve izleme

Ubuntu 24.04, dış ağdan yalıtılmış sentetik deneyler. 57. turdaki ters yanıt örneği önce 2410 ve ret, sonra her iki sırada 2370 ve kabul üretti. Dört farklı ağırlığın 24 sıralamasında yanıtsız isteğin rezervi kaldı. Dört bağımsız süreç birlikte sınıra ulaştığında sonraki dört deneme de engellendi. Eşleşmeyen başlık sonrası aynı sayaç ilk adayda yanlış düşüldü, alt sınır güncellemesinden sonra korundu.

Sanal saatle 12 saniye boyunca yalnız giriş kilidi olan, duraklatılmamış stopsuz SINGLE oturumunda tam taramalar 12'den 3'e, GET sayısı 96'dan 24'e, hesaplanan ağırlık 1224'ten 306'ya indi. Olağan akış 233, duraklatılmış akış 1236 birimde kaldı. İki oturumda stop değişimi ve kuyruk beklemeyi kesti. İlk test tüm sorguları hesap çapında varsaydı. Çağrı izi stop yenileme öncesi ayrıca BTC kontrolü gerektiğini gösterdi. Test her iki oturumun tam taramalarını ve ek sembol kontrolünü birlikte doğruluyor.

Tam Python kabulü 2740/2740, Starlette test istemcisi için bir httpx uyarısı var. Odaklı 128 kontrol, 57. turun işçi matrisi, BTC korunurken iki ETH döngüsü ve Chrome'da iki kısmi LIMIT kapanışı geçti. Temiz kopyada yerleşim kontrolü hatasız. Ham kanıtlar yerel `.tmp/R/r58` altında. VPS'teki gerçek tüketim ve kilitsiz iki Demo döngüsü açık.

## 57. tur · Koruma ve kota

Ubuntu 24.04, ağdan yalıtılmış sentetik borsa. Yeni işçi testi `e54737f` üzerinde giriş kilidiyle başarısız oldu. Adayda geçerli NEW onayından sonra yalnız ilk stop veya hedef okumasında iki kimlik de HTTP 400 / -2013 READ_FAILED dönerse oturum OPENING kalıyor. PROTECTION_REQUIRED yeni girişleri engelliyor. Sonraki izleme aynı emri ayrıntı ve listeyle doğruluyor. Kalıcı kayıp ve çelişki güvenli duruş üretti. İlk kabul hataları ve ek deneyler yerel `.tmp/R/r57` altında.

Tam Python kabulü 2738/2738, Starlette test istemcisi için bir httpx uyarısı var. İşçi matrisi 18/18, Chrome kısmi LIMIT elle ve stopla kapanış 2/2. BTC açıkken iki ETH açma ve kapatma deneyi manuel kilit kaldırmadan geçti. İki kapanışta da ilk UNKNOWN aynı komutta APPLIED / FULL_FILL oldu, rezerv bırakıldı. Binance Demo'da denenmedi.

Ayrı JsonTransport deneyinde başlangıç sayacı 2290, iki eşzamanlı GET ağırlığı 40'ar birim. Yanıt sayaçları 2330 ve 2370 sırasıyla geldiğinde kalan yerel tutar sıfır, ters sırada 40. Bir sonraki bir birimlik istek yalnız ikinci koşuda reddedildi. VPS'teki payı ölçülmedi. Kota kodu değişmedi.

## 56. tur · Demo

[GitHub dağıtımı](https://github.com/uzeyireshref/agentrader/actions/runs/49686624162) ve VPS geçişi tamamlandı. 1043 arşiv dosyası Git nesneleriyle eşleşti. Python 2737, frontend 617, güvenilirlik 315, dağıtım 34 geçti. İki yerel wheel özdeş, 244 RECORD girdisi doğrulandı. GitHub paketinde yalnız replay kimlikleri, saatleri ve ilgili RECORD farklıydı. VPS arşiv özeti GitHub ile eşleşti.

54. tur kilidi kapanış, hesap ve izleme kontrolleriyle kaldırıldı. İlk ETH girişinde iki koruma borsada görüldü ancak yeni kilit oluştu. İkinci giriş yapılmadı. Tek kapanış komutu UNKNOWN / UNRESOLVED_CHILD sonrasında APPLIED / FULL_FILL oldu. Ham iş kaydında ilk sonuç kaldı. Chrome kalıcı iş günlüğü aynı komut için güncel tam gerçekleşmeyi, aynı oturum için kapanışı ve rezervin bırakıldığını gösterdi.

İşçi hata kaydı 54. turda `92f4b70:single_runner.py:1578`, 56. turda `e54737f:execution_runner.py:199` satırına ulaşıldığını gösterdi. İkisinde de gönderim sonrası ilk ayrıntı kontrolünde istemci kimliğinin ardından borsa kimliği de HTTP 400 / -2013 döndü. Zaman sırası 54'te stop, 56'da hedef ile uyumlu. Sorgu kimliği logda yok. 56. turda bu hatanın bütçesi tükenmemişti. Sonraki okuma süre aşımları ayrı. Giriş öncesi gözlemde yerel REST sayacı bazı dakikalarda sınıra ulaştı. Çifte sayım kanıtlanmadı.

## 55. tur · SINGLE stop

`92f4b70` üzerindeki yerel değişiklikler Ubuntu 24.04'te ağdan yalıtılmış sentetik borsada sınandı. Önce MARKET, ilk düzeltmeden sonra da Chrome'da kısmi LIMIT gereksiz kilit üretti. Son durumda her iki akışta ilk okumada, hedef öncesinde veya ikisinde istemci kimliği görünmezken doğrulanmış borsa kimliğiyle tek stop ve tek hedef kuruldu. Her akışta dört olumlu ve on bir olumsuz senaryo geçti. İki kimliğin kaybı, çelişki veya geçersiz kanıtta hedef gönderilmedi ve rezerv korundu.

Python 2737 geçti, Starlette test istemcisi için bir httpx kullanımdan kaldırma uyarısı var. Test parametreleri sadeleştirildikten sonra ilgili dosya 106/106 geçti. Chrome'da yedi standart deney ve gecikme eklenen iki kısmi LIMIT kapanışı geçti. API'de tekrarlanan onay aynı işe bağlandı. Ayrı motor deneyinde BTC korunurken iki ETH oturumu strateji çıkışıyla kilitsiz kapandı. İlk hatalar ve ek deneyler yerel `.tmp/R/r55` altında. Yayın, Demo ve tarayıcıda iki ardışık dış kapanış doğrulanmadı.

## 54. tur · Demo kabulü

[GitHub dağıtımı](https://github.com/uzeyireshref/agentrader/actions/runs/49679185870) ve VPS geçişi `92f4b70` ile tamamlandı. 1043 arşiv dosyası Git nesneleriyle eşleşti. Sembolik bağlantılı geçici dizinde iki farklı arşivde aynı 38 test kaldı. Doğrudan geçici dizinde 38/38 ve tam kabul geçti. Python 2735, frontend 617, güvenilirlik 315, dağıtım 34. İki yerel wheel özdeş, 244 RECORD girdisi ve iki kurulum doğrulandı. GitHub ile yerel pakette yalnız üretilen replay kimlikleri, saatleri ve ilgili RECORD farklıydı. GitHub ve VPS paket özetleri aynı.

51. turdaki kilit iki kapanış ve hesap denetimlerinden sonra kaldırıldı. İlk yeni ETH girişinde stop oluşturulduktan yaklaşık 0,74 saniye sonra GET algoOrder HTTP 400 / -2013 görüldü. Hedef daha sonra oluştu. Yaklaşık 18 saniye sonra başlayan sekiz yerel kota reddi ilk hatadan ayrı. Bağımsız okuma kesildiği için kapanış ayrı çağrıda aynı oturumla sürdürüldü. Borsada iki koruma doğrulandı. Tek kapanış komutu UNKNOWN / UNRESOLVED_CHILD sonrasında APPLIED / FULL_FILL oldu. Oturum CLOSED, rezerv RELEASED. Borsada yalnız BTC kaldı ve açık emir görülmedi. Yeni kilit korunuyor. İki kesintisiz döngü kabulü başarısız. Tarayıcıdan son makbuz doğrulanmadı.

Yerel ek deneyde ilk stop okuması borsa kimliğiyle başarılı olsa da hedef öncesinde istemci kimliği tekrar görünmezse CRITICAL_UNPROTECTED ve giriş kilidi oluştu. İki kimlik de görünmezse ikinci ayrıntı okuması hata verdi. Yanlış kimlik de duruş üretti. Tek geçici hata sonrasında iki koruma kuruldu. Demo kaydı çağrı noktasını ve sorgu kimliğini ayırmıyor. Deney kayıtları yerel `.tmp/R/r54` dizininde.

## 53. tur · İzleme ve onay

16 Aralık 2026 · `273f5bd` üzerindeki yerel test ve 52–53. tur değişiklikleri. Önceki sürümde üç sağlık deneyi başarısızdı. Düzeltmeden sonra 3/3 geçti. Stop ve hedefte -2014 sonrası aynı SQLite kaydı tekrar açıldığında SESSION_REVIEW_REQUIRED, duraklama ve giriş kilidi korundu. Ayrı tükenmiş okuma deneyi tanı kodunu doğruladı.

Denetimdeki üç uyumsuz iş yanıtı ve Beta kayıp yanıtı önce başarısızdı. Son koşumda aynı örnekler geçti. Tek sentetik dolum, tek giriş gönderimi, ayrıntı ve özette UNKNOWN ile NEEDS_REVIEW doğrulandı. Beş JSDOM senaryosunda tek onay gönderildi. Elle tekrar sorguda ilgisiz başarı ilk onayın yerini almadı. Python üreticisinden iki koruma görünümü dahil React ve istemci testleri 617/617. TypeScript ve derleme geçti. Geçici kopyada önce eksik grafik referansı üretildi ve eksik iş alanları taşıyan test verileri düzeltildi. Yerel kanıt `.tmp/R/r53` altında.

İlk tam Python koşumu 2734/2735 geçti. Duraklatılmış ETH hedefinin sağlık etiketi değişince doğrulanmış kapanışın kullanabildiği süre 3 saniyeye düştü. İşçinin kapanış koşulu düzeltildi. Aynı test geçti. Duraklatılmış BTC eşi veya ek Guardian engeli olan iki bağımsız deneyde ek süre verilmedi. Süre eşikleri, rezerv ve tek gönderim kontrolleri korundu.

İlk Chrome koşumu 27/29 geçti. Native senaryosu yerel oturum ekranında, gradual_restart başarılı önizleme sonrası onay penceresinden önce kaldı. Testin ikinci gezinmesi kaldırıldı. Paralel denemede oturum kayıpları görüldü, koşu kesildi. Deneylerin altyapısı ve uygulama arasındaki nedensellik kesinleşmedi.

Son ağsız WSL koşumunda Python 2735/2735, ayrı sıralı Chrome 29/29 geçti. Test istemcisinde Starlette ve httpx uyumluluk uyarısı sürüyor. Grafik replay 36/36 ve geçici depolarda yerel HTTP yeniden başlatma deneyi geçti. İlk replay kopyasında eksik olan grafik sözleşmesi depodan alındı. Bu sonuçlar Demo kilidinin kalktığını veya paket kabulünü göstermez.

## 52. tur · Etkin koruma

16 Aralık 2026 · `273f5bd` ve yerel test değişiklikleri. Ağsız WSL, sentetik broker ve geçici SQLite. Önceki işçi matrisi 8/10, düzeltmeden sonra 10/10. Aynı kayıt tekrar açıldığında tek geçici -2013 sonrasında stop ve hedef yönetimde kaldı. İki sorgu da başarısızsa, ayrıntı kimlikleri veya liste uyuşmuyorsa girişler durdu. Pozisyon ve rezerv korundu, yeni yazma olmadı.

Genişletilmiş deneyde kayıp liste sonrası mevcut son durum kontrolü bir okuma daha yaptı. -2014 sonrası yeniden başlatmada sağlık MANAGING görünürken izleme duraklatılmış ve giriş kilitli kaldı. Bu tutarsızlık açık. İlk deneyin sabit okuma sayısı ve değişmeyen sağlık etiketi varsayımları bu iki durumda geçersizdi. İzleme ve kilit ayrı doğrulandı. Yerel kayıtlar `.tmp/R/single52` altında. Demo olayının sorgu kimliği bilinmiyor.

Seçili regresyon ilk koşumda 594/596 geçti. İki yeni kontrolde yönetim sonucu MANAGING ile kayıtlı durum PROTECTED ayrı sınandı. Son koşumda 586 depo testi ve 20 geçici işçi senaryosu geçti. -2014 sağlık tutarsızlığı eski sürümde de iki korumada gözlendi. Bu sonuç tam ürün veya Demo kabulü sağlamaz.

## Davranış incelemesi

16 Aralık 2026 · Grup 15–18. 765 örnekte 764 PASS ve 1 FAIL. [Kayıp yanıt](../tests/test_beta_flow.py) sonrasında NEEDS_REVIEW işinin teslimi detayda UNKNOWN, özette null. İkinci emir yok. Bu farkın Demo olaylarına neden olduğu kanıtlanmadı. 36 grafik senaryosunda yanlış gözlemden bağımsız başarı etiketine güvenme kaldırıldı. Grup bazlı son koşumlar toplamı 3375 PASS, 4 FAIL. Üç istemci kimlik hatası açık. Toplam tek bir birleşik koşumdan gelmiyor.

16 Aralık 2026 · Grup 14. 235/235 geçti. 26 değişti, seçili 13 bozulmayı önce 0, sonra 13 test yakaladı. Python toplamı 1968/1968. Yerel kanıt `.tmp/qa66/RAPOR.md`.

16 Aralık 2026 · Grup 13. 618 başlangıç örneğinin 615’i geçti. Kayıp POST tekrarı birleştirilince 614/617 geçti. Üç kimlik hatası açık. TypeScript geçti. Yerel kanıt `.tmp/qa65/RAPOR.md`.

16 Aralık 2026 · Grup 12. 29 Chrome senaryosu önce ve sonra geçti. İki seçili senaryo önceden kaçırdığı bozulmayı yakaladı. Yerel kanıt `.tmp/qa64/RAPOR.md`.

16 Aralık 2026 · Grup 11. 96 test geçti. 80 örnekte seçili kusurlara tepki 0 → 12. 31 güçlendirme, 65 koruma. Birlikte 1733 PASS. Yerel kanıt `.tmp/qa63/RAPOR.md`.

16 Aralık 2026 · Grup 10. 0/197 hata. Seçili 97 testte 5 → 24 tepki. 42 güçlendirme, 155 koruma. Birlikte 1637 PASS. Yerel kanıt `.tmp/qa62/RAPOR.md`.

16 Aralık 2026 · Grup 9. 188 test başlangıçta ve sonda geçti. 75 örnekte seçili bozulmalara tepki veren 2 → 22. 40 güçlendirme, 148 koruma. Yerel kanıt `.tmp/qa61/RAPOR.md`.

16 Aralık 2026 · Grup 8. 349 testin tamamı önce ve sonra geçti. Seçili bozulmalara tepki veren 3 testten 38 teste çıkıldı. 102 örnek güçlendirildi, 247 korundu. İlk sekiz grup birlikte 1252 PASS. Yerel kanıt `.tmp/qa60/RAPOR.md`.

16 Aralık 2026 · Grup 7. Risk ve hesap grubunda 166 örnekte başlangıç ve son koşumda 0 hata. Kontrollü kusurları daha önce kaçıran 19 farklı örnek düzeltildi, 34 örnek ek ölçütlerle güçlendirildi, 113 korundu. İlk yedi grup birlikte 903 PASS. 903/3380 karar, 2477 açık. Yerel kanıt `.tmp/qa59/RAPOR.md`.

16 Aralık 2026 · Grup 6. NEUTRAL dosyasında 59 örneğin 31’i güçlendirildi, 28’i korundu. Tur farkı +181 / −52 satır. 273f5bd ve yerel test yamalarıyla NEUTRAL 59 PASS, ilk altı grup birlikte 737 PASS, ek yetki ve çoklu oturum kontrolleri 76 PASS. Toplam 737/3380 karar, 336 güçlendirme, 401 koruma ve 2643 açık örnek. Yerel kayıtlar `.tmp/qa58/inceleme.tsv` ve `.tmp/qa58/RAPOR.md`.

Eski 59 test iki ayrı +1 fiyat mutasyonunu kaçırdı. Güncel testlerde koruma fiyatı 7, limit fiyatı 13 örneği kırdı. Emir durumu enjeksiyonu aynı 23 örnekte önce 15, sonra 23 kez yakalandı. Kümeler örtüşüyor. Tekil iptal hatası ve diğer üyelerin terminal olduğu kayıp yanıt sonrasında kapanış geçti.

Açık NEUTRAL deneyi · Dört girişten biri dolup biri iptal edilirken parti yanıtı kaybolduğunda kalan iki NEW emri üç yeniden başlatmada da temizlenmedi. Brüt 0,0008 BTC ve COMMITTED rezerv sürdü. Sentetik emirler terminal olunca kapanış geçti. Kısmi sonucun güvenli çözümü için aynı kimliklerle yeniden okuma, mükerrer gönderimden kaçınma, açık girişler için yetkili çözüm ve bakiye kapandıktan sonra rezerv bırakma birlikte doğrulanmalı. Bu yerel bulgu Demo kök nedenini kanıtlamaz.

16 Aralık 2026 · Grup 5. Altı GRID dosyasındaki 109 örneğin 46’sı güçlendirildi, 63’ü korundu. Tur farkı +155 / −41 satır. 273f5bd ve yerel test yamalarıyla GRID 109 PASS, ilk beş grup birlikte 678 PASS. Bu koşumlar örtüşüyor. Toplam 678/3380 karar, 305 güçlendirme, 373 koruma ve 2702 açık örnek. Yerel kayıtlar `.tmp/qa57/inceleme.tsv` ve `.tmp/qa57/RAPOR.md`.

Aynı denetimli kusurlarla önce 7, sonra 37 örnek kırıldı. İlk testlerin kaçırdığı 18 emir durumu ve 5 karar kontrolü yakalandı. Yedi örnek ilk kez son kapanışa ulaştı. İki GRID koruması için geçici -2013 sonrasında sayısal kimlikle yönetim sürdü. Üç kabul ve bir ret içeren bağımsız toplu emir deneyi temiz kapanışla sonuçlandı. Demo 49–51, SINGLE ve frontend açıkları sürüyor.

16 Aralık 2026 · Grup 4. Dokuz dosyada 225 fonksiyon ve 314 örnek. 111 örneğin doğrulaması güçlendirildi, 203 korundu. Bu bölümde test kodu +231 / −26. Yerel çizelge `.tmp/qa56/inceleme.tsv`. İlk dört grupta 569/3380 karar, 259 güçlendirme, 310 koruma ve 2811 açık örnek. 273f5bd ve yerel test yamaları üzerinde birleşik 569 PASS, temiz yerel kopyada standart Python 2733 PASS ve Starlette TestClient için bir kullanımdan kaldırma uyarısı. Koşumlar örtüşüyor. Chrome ve frontend tekrar edilmedi.

Seçili 38 örnek önce geçti. 37 örnekte enjekte edilen kusur kaçtı, eksik marj girdisi ilk sürümde üretilmedi. Güncel sürümde 38 örnek kusurlarla kırıldı. Ayrı iki teminat mutasyonunu eski 22 ön kontrol örneği kaçırdı, güncel sürümde aynı bir örnek ikisini de yakaladı. İki SINGLE ve üç frontend karşı örneği açık.

16 Aralık 2026 · Koruma grubunun ikinci bölümünde 7 dosyada 58 fonksiyonun 123 örneği değerlendirildi. 84 örnek güçlendirildi, 39 korundu. Test kodu +105 / −54. Tüm koruma grubunda 255/255 PASS. Aynı sentetik hata enjeksiyonları önce 123 örneğin tamamından geçti, sonra 32 örnekte saptandı. Doğrulanmış kanıtı eksik gösteren ayrı bellek içi mutasyon önce 255 örneğin tamamından geçti, sonra iki örnekte yakalandı. Bunlar bağımsız ürün kusuru sayıları değildir.

Yerel karar çizelgesi `.tmp/qa55/inceleme.tsv` ve dosya dağılımı `.tmp/qa55/gruplar.md`. Toplam 255/3380 inceleme, 148 güçlendirme, 107 koruma ve 3125 açık örnek. Temel revizyon 273f5bd ve yerel yamalar. Önceki iki SINGLE ve üç istemci karşı örneği açık. Tüm Python, Chrome ve frontend bu bölümde tekrar koşulmadı.

16 Aralık 2026 · 273f5bd ve yerel değişiklikler. Dört dosyada 132/3380 test örneği için iş ölçütü ve karar kaydedildi. 64 örnek güçlendirildi, 68 korundu, 3248 açık. Yerel kayıt `.tmp/qa54/inceleme.tsv`. Son izole koruma koşumu 255 PASS. Diğer 123 koruma örneğine yalnız koşumdan karar verilmedi. Bu geçiş üç test dosyasında +54 / −24. Önceki istemci ve SINGLE kabulleri açık.

Geçerli girdiyi de reddeden doğrulayıcı 36 eski olumsuz örneği geçti. Yeni kontrollerin tümü bu kusuru yakaladı. 41 alanın ayrı ayrı görmezden gelinmesi her iki sürümde de yakalandı. Okuma sonrası hata ve ikinci aktif stop eski iki örnekten geçti, yenilerinden geçmedi.

## Bot test denetimi üçüncü geçiş

16 Aralık 2026 · 273f5bd üzerinde iki mevcut dosyada +27 / −7. [Koruma](../tests/protection/test_protection_snapshot.py) grubunda 255 PASS, derleme PASS, frontend 615 PASS ve aynı 3 FAIL. [Onay](../frontend/tests/botLive.test.tsx) dahil iki odak dosyasında eski sürümün kaçırdığı iki mutasyon yeni sürümde yakalandı. Tam Python ve Chrome sonuçları önceki geçişe ait.

Yerel worker matrisinde 8/10 geçti. Tek geçici −2013 sonrasında stop CRITICAL_UNPROTECTED, hedef SESSION_REVIEW_REQUIRED kaldı. İkisinde de giriş kilitli. Yalnız hedefte izleme duraklatıldı. SQLite yeniden açıldığında yeni yazma emri oluşmadı. JSDOM deneyinde üç uyumsuz başarılı yanıt onay penceresini ve sorgulama seçeneğini kaldırdı. Demo hatasının kaynağı doğrulanmadı. İlk koşumlar ve ayrım ölçütleri yerel `.tmp/qa53` dizininde.

## Bot test denetimi ikinci geçiş

15–16 Aralık 2026 · Son Python koşumunda 2.733 test geçti. Starlette test istemcisi bir kullanımdan kaldırma uyarısı verdi. Aynı taban `273f5bd`. İki geçişin birleşik test yaması SHA-256 `e15f81f65994b51ddcf19bb262e4e7e063f50eb3ac3e0dafe904c4e5b0d40e8e`. 22 test dosyası +421 / −150. Denetim dizini `.tmp/qa52`. Test envanteri, çağrı aşamasının kontrol satırları ve sonuçlar `index.html` içinde. Otomatik satır izlemesi tek başına semantik doğruluk kanıtı vermez.

**İstemci kabulü FAIL.** Derleme geçti. 618 frontend örneğinde 615 PASS ve 3 FAIL. [İş takibi](../frontend/tests/botJobTracking.test.ts) eşleşen yanıtta geçti. Onayın sorgulanmasında başka job_id, eksik job_id veya başka action içeren SUCCEEDED yanıtı [runBotJob](../frontend/src/trading/botApi.ts) tarafından kabul edildi. Deney sentetik. Gerçek sunucunun bu yanıtları döndürdüğü veya borsada yeni bir işlem olduğu gösterilmedi. İlk geçişteki iki SINGLE izleme başarısızlığı da açık.

[NEUTRAL](../tests/test_neutral.py) içindeki eski test_default_position_limit_rejects_two_sides_before_claim_or_orders adı aynı test_explicit_position_limit_rejects_two_sides_before_claim_or_orders fonksiyonunu ikinci kez topluyordu. İki iz eşleşti. İkinci ad kaldırıldı, açık sınır girdisi ve önceki kontroller korundu. Aynı önizleme onayını çağıran hardening testi [terminal](../tests/test_bot_terminal.py) testine, geçici -2013 testi [REST gecikme](../tests/test_runtime.py) matrisine taşındı. İkinci geçişin sekiz seçili Python mutasyonundan önce ikisi, sonra sekizi yakalandı. 120 tohum × 100 adımlık emir günlüğü deneyi geçti. Ayrı Chrome kabulü 29/29 geçti.

## Bot test denetimi

15 Aralık 2026 · Taban `273f5bd039471caaf0b23cb1877330872877b6d7`. Yalnız test farkının LF SHA-256 değeri `c507530351abf10ffaf133b08a3ec9e8ffbfe69e99314505537e4bfd67baf01c`. Ubuntu 24.04, Python 3.12.3, pytest 8.4.2, Node 24.21.0, npm 11.19.0. Ağ ad alanında yalnız loopback, sentetik borsa ve geçici SQLite. Yerel envanter ve ilk koşumlar `.tmp/qa51` altında. Önceki kabul ve dış takipler sürüyor.

* Regresyon tabanda 2.735, değişikliklerle 2.736 geçti. Tam koşu başladıktan sonra salt okunur Guardian beklentisi ayrıca güçlendirildi ve Guardian dosyasında 21/21 geçti. Bu sayılar toplanmaz. Frontend 612 ve Python koruma kayıtlarını kullanan iki React senaryosu geçti. İlk eksik gösterge girdisi üretildi. Derleme tamamlanmadan başlatılan Chrome koşusunda entry_loss ve outage başarısız oldu. Derleme sonrası izole tekrar 29/29 geçti.
* 11 test dosyasında +161 / −54 satır. Tek devir kontrolü tekrarlı Guardian devrine taşındı. Aynı açılış yardımcısının üç stratejiye ait çağrıları korundu. SINGLE ve NEUTRAL yeniden başlatmalarında SQLite yeniden açıldı. GRID kısmi dolumunda iptal ve rezerv, NEUTRAL kapanışlarında iki bacak, iki emir listesi ve rezerv doğrulandı. Grafik ve Guardian retleri daraltıldı. Sentetik koşullu sorgu iki kimliği destekliyor.
* Seçili on mutasyonun dördünü eski testler, tamamını güncel testler yakaladı. Önceden kaçanlar yanlış algoId, nominal sınırın kaldırılması, iki kota penceresi kusuru, salt okunur Guardian kontrolünün kaldırılması ve eski APPLIED makbuzunun kabulü. Bu oran tüm ürüne genellenemez.
* [49. tur](#49-tur--demo-kapanışı) için 3,2 sn taşıma gecikmesinde kısa bütçeli mutasyon sıfır POST, NOT_SENT ve COMMITTED üretti. Güncel yol bir POST, ilk UNKNOWN, aynı komutta APPLIED ve RELEASED üretti. Eş oturum ve giriş kilidi korundu.
* **Açık ürün bulgusu.** [51. tur](#51-tur--iki-demo-kapanışı) için ek izleme deneyi 8/10. Temiz okumalar geçti. İki kimlik gizlendiğinde veya liste eksik ya da çelişkili olduğunda güvenli duruş korundu. Tek geçici -2013 sonrasında etkin stop CRITICAL_UNPROTECTED, hedef ProtectionEvidenceError verdi. İki kimlik ve liste bağımsız olarak yeniden doğrulandığında bile aynı SQLite kaydıyla yeniden başlatma kilidi gidermedi. Yeni yazma olmadı, rezerv COMMITTED kaldı. Bu iki başarısızlık, ilk geçici kayıpta gereksiz duruşu önleme kabulüne aittir. Demo kök nedeni ve kilit açma yetkisi çıkarılamaz.

## Konsolidasyon kabulü

15 Aralık 2026 · **Bağımsız yerel kabul PASS.** Sekiz teslim ve backend için `60e788b6cf0662946ebc46c91001c9cf4f437b65` commit’inin Git ağacı `bec5285ea76425dd0dcdabb85dba5ddd1edad2b2`. Git arşivindeki 1.043 dosya [dış kanıt dizinindeki](#kanıtların-konumu) `.tmp/R/backend-consolidation-20261215/checked.json` ile eşleşti. Windows kopyasındaki 757 fark yalnızca CRLF/LF dönüşümüydü. 33 kanıt dosyasının özeti doğrulandı.

Ağsız bağımsız koşumda seçilen 685 test geçti. `13813b4` ile oluşturulan üç sentetik SQLite oturumu SINGLE, GRID ve NEUTRAL yürütücülerinde ek gönderim ve rezerv değişikliği olmadan sürdü. Bilinmeyen motor reddedildi. [Backend regresyonu](#backend-kabulü) ve [Teslim 8](#teslim-8-bütünsel-kabul) sonuçları kendi koşumlarına aittir.

**Konsolidasyon sırasındaki tam ürün kabulü FAIL.** [SINGLE çevrimdışı kapanışı](#single-çevrimdışı-kapanış-gecikmesi) 48. turda yerelde düzeltildi. [Teknik borçlar](DEVELOPMENT_HISTORY.md#15-aralık-2026--konsolidasyon-kapanışı) ve dış kabuller sürüyor. Yerel sabitleme yayın veya finansal yürütme yetkisi vermez.

## 51. tur · İki Demo kapanışı

15 Aralık 2026. [GitHub kabulü](https://github.com/uzeyireshref/agentrader/actions/runs/49617654788) ilk koşumda geçti. 50. tur yaması eşleşti. 28 dosya doğrulandı, paket SHA-256 `5cba93278bfd3b626f37e5609bd15420dd9556acfad3dcf5ec7e30acd9b0077e`. Dört yerel devir senaryosu geçti. BTC oturumu korunarak `273f5bd` etkinleştirildi. Yalnız 49. tur kilidi eski plan, kapanışlar, rezervler ve hesap doğrulandıktan sonra kaldırıldı.

Web iş kuyruğunda iki ardışık SINGLE MARKET girişi ve kapanışı. Sekiz iş başarılı, her kapanışta tek pozisyon eylemi. İlk yanıtlar UNKNOWN / FULL_FILL ve UNKNOWN / UNRESOLVED_CHILD. Aynı komutlar 8,76 ve 15,02 sn sonra APPLIED / FULL_FILL oldu. İki oturum CLOSED, iki rezerv RELEASED. Her iki makbuz da Chrome Hesap ekranında elle yenileme ve sayfa yüklemesi sonrası eşleşti. İşlemler tarayıcıdan başlatılmadı.

İkinci ETH dolumundan 6,215 sn sonra stop, 8,967 sn sonra hedef borsada oluştu. Yaklaşık 9,71 sn sonra ETH duraklatma kaydına HTTP 400 / -2013 işlendi. İşçi GET algoOrder sırasında 2.482 ms bütçe bildirdi. Sorgu kimliği ve hangi okumada hata alındığı kesinleşmedi. Açıkken iki emir kimliği de doğrulandı. Kapanış onayı 8,06 sn çalıştı. 49. turdaki 3,04 sn ön gönderim kesintisi tekrarlanmadı. Son bağımsız zaman kontrolünde yerel kota doldu, sonraki dönemde doğrulandı.

Son hazır olma kontrolü başarısız. Yeni kilit korundu. ETH ve açık emir yok, belirsiz komut yok. Aynı BTC izleniyor. Müdahalesiz kapanış kabulü geçti, döngü sonrasında yeni girişe hazır olma kabulü açık. Aralıklı Chrome önizleme reddi ayrıca izleniyor.

## 50. tur · Kilitli kapanış

Taban `8c8909e`. Altı ürün ve test dosyasının LF yaması SHA-256 `e41d0d2e264633861a44ab6392e4194a68de2d43f0ca6a38e9a87eeb8d5034e1`. Ağsız Ubuntu, geçici SQLite ve sentetik broker. İlk gecikme deneyi taşıma süresinin dolmasını uygulamadığı için hatayı kaçırdı. Süreyi uygulayan deney 9,06 sn izleme payında 3 sn ve NOT_SENT üretti. Duraklatılmış hedefte yalnız süre düzeltmesi UNKNOWN ve COMMITTED bıraktı. Son deneyde aynı koşullarda iki APPLIED, iki RELEASED, BTC korundu ve giriş kilidi kaldı. Başka belirsiz niyet, başka belirsiz komut ve SUBMITTING durumunda rezerv kaldı.

İlk onaylı koruma sorgusu -2013 verince ikinci okumada algoId kullanıldı. On kimlik ve liste deneyi geçti. İlk ek deneyde üç stop çelişkisinde istisna beklenmişti. Gerçek CRITICAL_UNPROTECTED, operatör ve mutabakat gereksinimi ayrıca doğrulandı. 49. turdaki sorgunun kimliği bilinmiyor. Dış neden kesinleşmedi.

2.735 Python, 614 arayüz, 36 grafik tekrarı, 754 dosya kontrolü, seçili 9 Chrome senaryosu ve kanonik kaynakta 243 odaklı test geçti. İlk test kurulumunda eksik iş tablosu uygulama başlatılarak düzeltildi. Derlemenin ürettiği replay kaydının kimlik ve zaman alanları değişti. İlk koşum ve sonuçlar yerel `.tmp/R/acceptance50` altında. Yayın, kilit kaldırma ve Demo işlemi yapılmadı.

## 49. tur · Demo kapanışı

15 Aralık 2026, `8c8909e`. Web iş kuyruğundan iki ETH SINGLE MARKET girişi, iki ENTRY_SUBMITTED. Dolumdan stop ve hedef oluşumuna kadar Binance Demo zamanları sırasıyla 6,038 / 8,182 sn ve 6,174 / 9,063 sn. İlk ölçüm OPENING sırasında korumaları doğrulayamadı. Geçmişte iki kimlik eşleşti. İkinci işlemde açık emirlerle de eşleşti.

İlk CLOSE_POSITION, UNKNOWN / FULL_FILL sonrasında aynı komutta yaklaşık 9 sn içinde APPLIED oldu. İkinci işlemde 18:03:17 UTC izleme kaydında GET algoOrder, HTTP 400, -2013, READ_FAILED, retryable=false ve 2.463 ms bütçe kaldı. Hangi kimliğin sorgulandığı ve ilk kilidi hangi çağrının yazdığı kesinleşmedi. Daha sonraki yerel kota engeli ayrı. İki kapanış onayı 6,92 / 6,77 sn kuyrukta bekledi, ikisi de 3,04 sn çalıştı. GET order ve GET accountConfig sırasında bütçe tükendi. İki SUCCEEDED işin sonucu NOT_SENT / REQUEST_BUDGET_PRE_DISPATCH, ikisinde de position_actions boştu. [İşçi](../agentrader/application/bot_worker.py) eş oturumla hazır olmayan durumda kapanışı da 3 sn ile sınırlıyor.

Ayrı onayla işçi durduruldu, Guardian açık kaldı. Miktar, oturum ve korumalar doğrulandı. Aynı ürünün tek yazıcılı CLOSE_POSITION komutu APPLIED / FULL_FILL oldu. İşçi yeniden başladı. İki oturum CLOSED, rezervler RELEASED. Borsada ETH ve açık emir yok. Önceki BTC kimliği ve miktarı değişmedi. Hesap ekranında iki makbuz elle yenileme ve sayfa yüklemesi sonrası eşleşti. Giriş kilidi kaldırılmadı. Müdahalesiz kabul başarısız.

## 48. tur · Yerel kabul

WSL Ubuntu, ağsız ortam, geçici SQLite ve sentetik broker. Taban `86e5264`, belge güncellemesinden önce sınanan geçici Git ağacı `792e0ee762a964c21a3ad3b17e096d9d9ac829a5`. Kesilen koşumlar hariç tam kabulde 2.733 Python, 614 frontend, 36 grafik tekrarı ve 754 dosyanın doğrulaması geçti. Ayrı dağıtım testleri 34/34. İki wheel aynı çıktı. 28 paket dosyası ve 244 RECORD girdisi doğrulandı. Yerel release.tgz SHA-256 `6f19c6a4752afdeb44cae5ef87cc74d7f6760c152abf17158e9af7159b3d135c`.

Kaynak ve wheel üzerinde dört marjin birleşimi, son anda kaybolan eş kanıtı, kısmi LIMIT, rezerv yarışı ve basamak kontrolleri aynı sonuçları verdi. Kanıt kaybında ETH gönderilmedi. İki ardışık ETH giriş ve kapanışında komutlar APPLIED, rezervler RELEASED oldu. BTC korundu, giriş kilidi oluşmadı. Kaynakta GRID ve NEUTRAL günlük sınır kapalıyken gelir sorgusu yapmadı. Sınır açık ve gelir baştan erişilemezken emir gönderilmedi. VPS ve Binance Demo bu kabulün dışında.

Chrome SINGLE ilk tam koşum 28/29. Çevrimdışı kapanış geçti, `overlap_gap` onay öncesinde PREVIEW_PLAN aşamasında BOT_VALIDATION_OR_PREFLIGHT_REJECTED aldı. İlk tekil koşumlarda iş günlüğü ve giriş ekranı beklemeleri de başarısız oldu. Ürün ve süreler değişmeden iki odaklı tekrarda 2/2, baştan tam koşumda 29/29 geçti. Önizleme reddinin kök nedeni doğrulanmadı.

## Risk motoru denetim girdisi

43. turun önceliği kullanıcı tarafından yeniden bildirildi. Özgün ölçüm [dış arşivdeki](#kanıtların-konumu) `.tmp/R/emir-engelleri-20261213/r42-riskcounts.log` dosyasında (SHA-256 `0938714d298f3c3c1b55f2252ff021a5e84b74c0f3bf706ab0f12164cda57862`). Karar metni ile ölçümün tur numaraları farklıdır.

Sentetik koşuda ilk giriş öncesi 20–25, ikinci giriş öncesi 30–35. satırlarda çağıranlar sırasıyla `prepare_single`, `evaluate`, `prepare_single`, `reserve`, `prepare_single`, `evaluate`. Her iki girişte de üç tekil ve üç birleşik portföy değerlendirmesi var. 26–29 ve 36–39. satırlar her döngüde bir giriş, iki koruma ve bir kapanış gösteriyor. 44. satırda iki kapanış APPLIED ve iki rezerv RELEASED. Bu gözlem altı borsa isteği veya altı gereksiz hesaplama anlamına gelmez. Süre, eşdeğerlik ve hangi kontrollerin kaldırılabileceği henüz doğrulanmadı.

Özgün 43. tur karar metni incelenen Git ve arşiv kayıtlarında bulunamadı. 42. turun `cycles42.py` deneyinde 20 numaralı senaryoyu gözlemciyle hem konsolidasyon öncesinde hem sonrasında ağsız yeniden çalıştırdık. Her iki sürümde iki giriş için aynı 6 + 6 çağrı, iki APPLIED kapanış ve iki RELEASED rezerv gözlendi. Risk motoru denetimi açık.

### 43. tur · Risk kararları ve gelir geçmişi

15 Aralık 2026 · `86e5264` Git arşivi, ağsız Ubuntu WSL, Python 3.12.3, geçici SQLite ve sentetik borsa. Çoklu oturum, terminal, portföy, GRID, NEUTRAL, pozisyon komutları ve v2 ön kontrolde 319 test geçti. Ayrı gözlemde tek oturumlu terminal girişinde 5, GRID başlangıcı ve kademe kurulumunda 6, NEUTRAL başlangıcı ve dört emirde 6 portföy hesabı görüldü. Bunlar farklı işlem aralıkları. Tekil ve birleşik girdiler boş hesapta sayısal olarak eşleşse bile zaman ve rezerv sahipliği değişebiliyor.

CROSSED modelinde birer birim LONG, giriş 100, bakım oranı 0,005 ile iki karşı örnek elde edildi. 25 teminatta 10x ve stop 85 tek başına geçti. 10x ve stop 95 ikinci sembolle aynı kapasitede LIQUIDATION_BUFFER döndü. 15 teminatta 10x ve stop 80 tek başına reddedildi. 2x ve stop 95 eşle 65 birleşik kapasitede geçti. İkinci deney kapasiteyi doğrudan verir, eş teminatı kanıtlamaz. Tekil veya birleşik denetimi koşulsuz silme. Yaş 15 saniyede geçti, 16'da SNAPSHOT_STALE döndü.

Günlük sınır kapalıyken `/income` zaman aşımı NEUTRAL başlangıcını sıfır emirle durdurdu. Sağlıklı koşuda ilk görünümde bir ve dört emir öncesinde dört okuma vardı. GRID testinde ilk görünüm sabit. Yalnız kademe kurulumunda gözlenen tek okuma kesilince ilk emir ve iki koruma kaldı, oturum OPENING durumunda gözlendi. Bu kalıcı kilit kanıtı değildir.

Geçici kopyada geçmişi genel olarak atlamak önce `prepare_many` içinde boş günlük kayıp dönüşümünü, sonra tam hesap incelemesinde eksik geçmiş reddini bozdu. Karar amaçlı okumayı ayırınca GRID testinin sabit görünümü yeni parametreyi kabul etmedi (37 hata). Deneyde bu parametreyi kabul eden test kopyasıyla sınır kapalıyken gelir okuması sıfıra indi. Servis kesintisinde GRID beş emir ve iki korumaya, NEUTRAL dört emre ulaştı. Sınır açıkken kesinti hâlâ ilgili gönderimi durdurdu. Ürün koduna taşınmadı.

Son deney kopyasında çoklu oturum, v2 ön kontrol, NEUTRAL ve GRID yürütücüsü için 168 test geçti. Bunlar kaynak koşumuyla örtüşür. Sabit ilk GRID görünümü ve değiştirilen test bağımlılığı nedeniyle bağımsız ürün kabulü açık.

### 44. tur · Emir kararında gelir geçmişi

15 Aralık 2026 · `86e5264` ile yerel aday ağsız Ubuntu 24.04 WSL, Python 3.12.3, özeti doğrulanmış bağımlılıklar, sentetik borsa ve geçici SQLite üzerinde karşılaştırıldı. Yeni iki test önce başarısız oldu. Düzeltme sonrası 13 dosyada 517 test geçti. Tam ürün ve dış kabul yapılmadı.

İlk görünüm dahil günlük sınır kapalıyken GRID gelir okuması 3 → 0, NEUTRAL 5 → 0. GET READ_FAILED ile eski kaynak her ikisinde sıfır emirle durdu. Adayda GRID üç emir ve iki koruma, NEUTRAL dört emir ve her ikisi COMMITTED. Sınır açıkken sağlıklı okuma sayıları değişmedi. İlk okumada hata sıfır emirle sonuçlandı. İlk emirden sonraki hatada izleyen yönetim adımları her iki sürümde GRID pozisyonunu kapattı, NEUTRAL emrini iptal etti ve rezervleri çözdü.

Ortak kademe hesabı borsa saat farkını kullanır. Sınır açıkken eksik USDT gerçekleşmemiş sonucu ve okuma sırasında UTC gün değişimi reddedildi. Ham TimeoutError enjekte edilen ayrı deneyde NEUTRAL gönderilmemiş emri sorguladı. Ürün taşıyıcısı bu hatayı dönüştürdüğünden bu gözlem READ_FAILED sonucu ile karıştırılmamalı.

### 45. tur · SINGLE teminat mahsubu

15 Aralık 2026 · `86e5264` ve yerel 44. tur üzerine ağsız WSL, sentetik borsa ve geçici SQLite. Standart SINGLE, web önizlemesinin kullandığı bağlı teminatı atlıyordu. Toplu önizleme de hesapları birleştirirken kanıtı kaybediyordu. İki tekil ve bir toplu karşı örnek düzeltme öncesi başarısız oldu. İlk değişiklikte 552 ve ayrı 53 test, toplu düzeltme sonrası örtüşen 184 odaklı test geçti. Dış kabul açık.

100 toplam, 40 bağlı, 60 serbest ve 25 yeni teminat deneyinde aynı modda doğrulanmış COMMITTED eşle rezerv alındı. İki modda da ücretler dahil 26,30 serbest tutar geçti, 26,29999999 reddedildi. Eksik kanıt, karışık mod, henüz gönderilmemiş eş ve önizleme sonrası kapasiteyi tüketen rakip rezerv reddedildi. BTC açıkken ETH için web önizlemesi, standart plan ve toplu önizleme altı durumda aynı kararı verdi. İki hedefli önizlemede ikinci görünüm değişince mahsup yapılmadı.

43. turdaki 25 serbest ve stop 85 örneği, bağlı 10 hesaba katılınca iki kontrolde de geçti. 15 serbest, 10 bağlı ve stop 86 ile tekil geçti, birleşik reddetti. 15 serbest, 50 bağlı ve stop 80 ile tekil reddetti, birleşik hesap geçti. İkinci örnekte doğrudan rezerv katmanı denendi, tekil reddi aşan ürün gönderimi yok. İki kontrol de korunuyor.

### 46. tur · Karışık marjin

15 Aralık 2026 · `86e5264` ve yerel 43–45. tur üzerine ağsız Ubuntu WSL, geçici SQLite ve sentetik broker. Önce iki karışık yönde hatalı teminat reddi üretildi. İlk düzeltmede test pozisyon sırasına bağımlıydı. Sembol bazında denetimle 17 dosyada 606 test geçti. Demo, tarayıcı ve dış kabul açık.

100/40/25 örneğinde iki yönde de 26,30 serbest bakiye ücretlerle yeterli, 26,29999999 yetersiz. 30 rezerv senaryosunda zarar, kâr, fazla bağlı tutar, eksik kanıt, limitler, rakip rezerv ve likidasyon tamponu sınandı. Yedi ek çapraz eş senaryosu bekleyen, kısmi ve iptal edilmiş girişlerle son kanıt kaybını kapsadı.

Web motoru önizlemesi, toplu önizleme ve standart yürütmede dört marjin eşleşmesi sınandı. ETH açılıp kapandı, ETH rezervi çözüldü ve BTC korumaları ile yönetimi sürdü. İki karışık yönde son okumada kanıt kaybı sıfır ETH gönderimiyle sonuçlandı. İzleyen yönetim adımında rezerv çözüldü, giriş kilidi oluşmadı. Önceden birden fazla marjin türünde açık eş varsa çapraz mahsup için tüm eşlerin çapraz olması koşulu sürüyor.

### 47. tur · Basamak sorguları ve GRID yenilemesi

15 Aralık 2026 · `86e5264` ve yerel 43–46. tur üzerine ağsız Ubuntu WSL, geçici SQLite ve sentetik broker. İlk karşı örneklerde web önizlemesi eş kaldıraç düşüşünü kaçırdı ve iki plan dört basamak sorgusu yaptı. İlk geniş koşuda 605 geçti, grafik testinin yardımcısı yeni parametreyi iletemedi. Yardımcı düzeltildikten sonra 17 dosyada 606 test geçti. Kaynak süresinin dolması yine sıfır gönderimle sonuçlandı.

Standart SINGLE önizlemesinde eş varken basamak sorgusu 2 → 1. Web önizlemesi tek sorguda kaldı ve güncel eş basamağını da doğruladı. 20 planlık önizlemede basamak sorgusu 40 → 21, sentetik GET toplamı 200 → 181. Bunlar ağ süresi ölçümü değildir. GRID tek oturumda yenileme başına portföy hesabı 2 → 1. Ayrı rezerv veya kapasite farkında iki karar korunuyor. SINGLE ve NEUTRAL gözleminde altışar hesap sürdü.

Üç önizleme yolunda 18 basamak deneyi ve altı rezerv deneyi geçti. Dört marjin eşleşmesinde ETH açılıp kapandı, BTC yönetimi sürdü. Önizleme kanıtı onay veya gönderime taşınmadı. Demo ve tarayıcı kabulü açık.

## Backend kabulü

[Organizasyon karşılaştırması](DEVELOPMENT_HISTORY.md#15-aralık-2026--backend-konsolidasyonu) ve dış arşivde `.tmp/R/backend-consolidation-20261215/inventory.json` dosya düzeyindeki kapsamı gösterir. SQLite ve sentetik broker ile yerel kabul yürütüldü. Finansal yürütme kapalı.

Ağsız Ubuntu 24.04 ortamında Python 2.729, frontend 614, güvenilirlik alt kümesi 316, grafik tekrarı 36 ve ayrı dağıtım testleri 34 geçti. 754 girdi doğrulandı. Geçici Git ağacı `2c589e7439b2c4e663b5494210d9f0a6a3d077b1` üzerinden iki derlemede wheel SHA-256 `21ab4898015e59d9aa3459c00c7daabc5db77d4f0d0a532cbff66e9d04914c47`. RECORD 244 üye, manifest 28 dosya. İki temiz kurulumda 239 dosya ve 24 paket doğrulandı. Paket deneyi son belge ve Git satır sonu denetimi güncellemesinden önceki ağaca aittir. Yayın revizyonu sabitlenmedi.

Chrome SINGLE 28/29. Yalnız [çevrimdışı kapanış](#single-çevrimdışı-kapanış-gecikmesi) özgün 10 saniyelik sınırda kaldı. Bu hata önceki kaynakta da kayıtlı. Ara koşumda iki NEUTRAL testi PLAN_TIME_INVALID verdi. Üç saniyelik yapay saat sıçraması test düzeneğindeki iki zaman kaynağının ayrışabildiğini gösterdi. Örnek plan ve doğrulama aynı sentetik saate bağlandığında iki test geçti. Ürün zamanı ve kabul sınırları değişmedi.

## Teslim 8 bütünsel kabul

15 Aralık 2026, `main` üzerinde `13813b4` tabanı. Önceki ürün kopyasıyla 1.166 dosya eşleşmişti. Yeni adayı ayrı bir Git index’inden satır sonu dönüşümü kapalı arşiv olarak çıkardık. Kabul için Ubuntu 24.04, Python 3.12, Node 24.21.0, npm 11.19.0, sentetik broker, geçici SQLite ve yalnız yerel döngüye izin veren ağ alanı kullanıldı.

İlk arşiv ve sürüm tanımı düzeltilen aday aynı 25 web çıktısını üretti. İlkinde alarm, kanal ve çizim için 70 Chrome kontrolü geçti. SINGLE 28/29. [Çevrimdışı kapanış](#single-çevrimdışı-kapanış-gecikmesi) her iki adayda da özgün 10 saniye sınırında başarısız oldu. Bu koşular makbuzun sonradan ne zaman kesinleştiğini ölçmedi. SINGLE tam kabulü ve mali yürütme kapalı.

Dağıtım sınırı 34/34. Ürün kodunu değiştirmeden grafik kanıtı yenilendi. Önceki kaynakta dört testin özeti eskiydi. Aynı lisans ve bildirim metinleri farklı dağıtım yolları için gerekli. Süreklilik makbuzunun kaynak özetlerine bağlı iki betik ve replay girdisi olan `run_chart_p7.py` korunuyor. [Dış arşiv](#kanıtların-konumu) altında `.tmp/R/consolidation-20261215` yerel deney ve dosya karşılaştırma kayıtlarını içerir.

İki ayrı kabul koşusunda 2.729 Python, 614 frontend, 316 güvenilirlik alt kümesi ve 36/36 grafik tekrarı geçti. Son raporun 751 girdisi temiz ağaçta tekrar doğrulandı. Yeniden üretim öncesinde 61 binding kaynağı ve 14 replay girdisi eşleşti. Değiştirilmiş binding replay’i engelledi. Eksik dağıtım modülü ve bozuk belge bağlantısı reddedildi. 545 Python dosyası, 3.095 yerel import, 237 taşıma hedefi, 566 yerel belge bağlantısı, 44 bölüm bağlantısı ve 305 JSON yol referansı doğrulandı.

Paket deneyi geçici Git deposunda `7d0e69f92b050c7ea9c60f4ecef1c62a334af549` ağacını kullandı. Sonraki değişiklik yalnız bu kabul kaydıdır. Windows kopyası ile Git arşivindeki 768 dosyada yalnız satır sonu farkı vardı. İki wheel özdeş çıktı. SHA-256 `1c1e3eccb2ce2de8a94b2d26cdcc7239961a432ffe6d57c6c85046c763de9d17`. RECORD 241 üye, manifest 28 dosya, iki çevrimdışı kurulumun her birinde 236 dosya ve 24 paket doğrulandı. Sonuç `LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING`. Bu deney kaynak sabitlemesi veya yayın değildir.

## Teslim 7 yerel kabul

15 Aralık 2026, `13813b4` üzerine çalışma ağacının ayrı Ubuntu 24.04 kopyası. Ağ izolasyonunda 31 eski ve 3 yeni dağıtım sınırı testi geçti. On servis ve zamanlayıcı tanımının sekiz yerel birim bağlantısı doğrulandı. Eksik, yanlış sürümlü, yinelenmiş ve sembolik bağlı bağımlılıklar ile eski günlük reddedildi. Windows kopyasındaki Bash sözdizimi hatası giderildi.

Eski ve yeni yöntem aynı girdilerle ve `1797283462` epoch değeriyle 241 üyeli, baytları özdeş wheel üretti. SHA-256 `e698dd3469603f8879f283bc96f05cb149a31473b6bc9e0a042bf91bb9c6be93`. İki temiz çevrimdışı kurulumda 236 dosya, 24 paket, CLI ve grafik tekrarı doğrulandı.

Tam koşuda 2.729 Python, 614 frontend, 316 güvenilirlik alt kümesi ve 36/36 grafik tekrarı geçti. 751 kaynak doğrulandı. Yanlış commit, finansal eylem, eksik kabul kapsamı ve atlanan frontend testi reddedildi.

Paketleme deneyinde geçici Git kimliği kullanıldı. Bu deneyin `1797299183` epoch değeriyle iki temiz derleme aynı SHA-256 değerini verdi (`776f0ab85af0b094d2f85e0f43503a2685fe15c7884e9e4ddc5648424f0041a6`). ZIP zamanları ilk karşılaştırmadan farklı, 241 üyenin içerikleri aynı. RECORD, 28 dosyalık manifest, sunucu arşiv okuyucusu, veri sözleşmesi ve bu wheel ile iki temiz kurulum geçti. Bu deney yayın revizyonunu sabitlemez.

İlk çevrimdışı npm kurulum denemesinde paket önbellekte yoktu. Kurulu 11.19.0 ile denetim geçti. Ağdan kurulum, GitHub Actions ve VPS çalıştırılmadı. [Dış arşivde](#kanıtların-konumu) `.tmp/github-deploy` eski koşunun dört dosyasını, `.tmp/R/package-acceptance-20261215` yerel deney kayıtlarını içerir.

## Teslim 6 yerel kabul

15 Aralık 2026, `13813b4` üzerine çalışma ağacı. Ayrı Ubuntu kopyasında alt süreçleri kapsayan ağ izolasyonu, sahte borsa ve geçici SQLite kullanıldı. 2726 eski pytest kimliği korundu. Yeni üç testle 2729 Python ve 614 frontend testi geçti. Dağıtım sınırı 31 yerel testle denetlendi. Geliştirme koşucusu boş, atlanmış ve başarısız deneyleri reddetti. Geçerli deneyde HTTP ve yeniden başlatma kontrolleri geçti.

[Yerel sürüm doğrulayıcısı](../scripts/acceptance/verify_local_release.py) 751 dosyayı doğruladı. Güvenilirlik alt kümesi 316 test, grafik tekrarı 36/36. Eksik betik, değiştirilmiş kaynak özeti ve atlanmış test içeren ayrı raporların üçü de reddedildi. Sürüm raporunun kapsamadığı tarayıcı araçları için ayrıca dosya özetleri saklandı. Sonuç `LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING`. Mali yürütme yetkisi vermez.

Beş alarm, kanal ailesi ve çizim etkileşimi senaryolarında toplam 70 Chrome kontrolü geçti. İlk alarm denemelerinde tanılama ve tercih kaydı eksikti. Çizim senaryosu ondalık kanıt olmadan canlı durumu bekliyordu. Sentetik girdiler düzeltildi. 3600 sentetik mum önceki üreticilerle eşleşti. Python Playwright paketlerinin tümü koşulmadı. SINGLE kapanış takibi bu kabulün dışında açık kaldı.

İlk yerleşim hatası, NEUTRAL saat farkı, başarısız tarayıcı deneyleri ve sonraki sonuçlar proje dışındaki `.tmp/R/scripts-acceptance-20261215` altında. [Önceki arşiv](#kanıtların-konumu) içinde `history/.ai_context`, `history/.tmp/local-run-e1715272` ve `history/.tmp/market-data-diagnostic` tarihsel kayıtlardır. Kaldırılan birebir rapor kopyalarının eşleri `history/.tmp/audit-447/reports` altında. `scripts-cleanup-20261215.json` dosya kararlarını ve özgün yolları içerir.

## Teslim 5 yerel kabul

15 Aralık 2026, `13813b4` üzerine sabitlenmemiş çalışma ağacı. İki ayrı kaynak kopyasında çevrimdışı bağımlılık kurulumu ve TypeScript/Vite derlemesi yapıldı. 25 web çıktısı bayt düzeyinde eşleşti. Önceki 613 test adı korundu. Silinmiş çizim, farklı sembol ve kayıtlı alarm kopyası kontrolüyle 614 frontend testi geçti. Python keşfi 2726, seçilen grafik, çizim, alarm, gösterge, koruma ve sınır testleri 465/465.

Ağsız Chrome’da altı mum ve hacim kurtarma senaryosu ile piyasa panelinin sayfalama, favori, seçim, gizleme ve yeniden deneme adımları geçti. İlk panel deneyi React modülünü yanlış yükledi. Deney düzeltildi, uygulama kodu değişmedi. SINGLE 28/29. Yalnız [çevrimdışı kapanış](#single-çevrimdışı-kapanış-gecikmesi) kaldı. Tam ürün kabulü, kaynak sabitlemesi ve Demo açık. Proje dışı kayıt dizini `.tmp/R/frontend-acceptance-20261215`.

## Web işlem alanı

15 Aralık 2026, `13813b4` üzerine çalışma ağacı. Ağsız Ubuntu’da sentetik broker ve geçici SQLite kullanıldı. TypeScript ve Vite derlemesi geçti. Önceki 609 test adı korundu. Kesintiye uğramış onay ve eşleştirme için iki yeni test, liste ve ayrıntı için iki entegrasyon testiyle 613 frontend testi geçti. Koruma görüntüsü, sağlamlaştırma ve oturum sınırı için 42 Python testi geçti.

### SINGLE çevrimdışı kapanış gecikmesi

15 Aralık kontrolü, değişiklik öncesi arayüzde de aynı hatayı verdi (`control.log`). [Chrome](../tests/browser/single_web.py) ilk çalışma alanı düzenlemesinde 28/29. `pending_close` ilk koşuda ve değişiklik öncesi karşılaştırmada kaldı, tekrarda ve son derlemede geçti. `pending_close_offline` önceki ve yeni kaynakta 10 saniyede `APPLIED` olamadı. Ayrı gözlemde 10. saniyede giriş iptal edilmiş, rezerv bırakılmış, komut `UNKNOWN` idi. 15. saniyede komut `APPLIED` oldu. 40. saniyeye kadar emir sayısı ikide kaldı. Ayrı 30 saniye bütçeli deneyde yeniden yükleme ve makbuz kontrolleri geçti. Özgün sınır ve başarısızlık korunuyor.

48. turda [işçi](../agentrader/application/bot_worker.py) ilk kontrolde UNKNOWN aldı ve taramayı 12 saniye erteledi. Oturum 11,101. saniyede sona erdiği halde 20,408. saniyede sonuç hâlâ UNKNOWN idi. Artık etkin SINGLE kümesinden bir oturum çıktığında mevcut kontrol ilk uygun çevrimde çalışıyor. Aynı komut ilk UNKNOWN sonrasında 2,200 saniyede APPLIED oldu. İki tekrarda 2,115 ve 2,113 saniye ölçüldü. Yeniden yükleme ve Kayıtlar, rezervin çözülmesi ve tek gönderim doğrulandı. İlk kayıtlar `.tmp/R/frontend-consolidation-20261215` altında.

## Kanıtların konumu

Tarihsel `.tmp/…` yolları geliştirme makinesinde proje dışındaki `../agentrader-archive/2026-12-15/artifacts/history/.tmp/…` altındadır. `moves.json` özgün yolları kaydeder. Önceki adımların dizin sayıları ve dosya yolları kendi ölçüm anına aittir. İlk kaynaklar, kişisel veriler ve açık kabul kayıtları yayın paketine eklenmez.

Üç tarihsel Git deposunda yedi bağlı ağaç onarıldı. Erişilebilen 18 kopyanın HEAD, çalışma durumu ve index girdileri eşleşti. Önceden eksik iki Linux hedefi hâlâ açıktır. İlk 7.624 kaydın karşılaştırmasında aşağıda açıklanan index metaverisi dışında fark bulunmadı. `R/test-layout-20261215/paths.json` önceki test adlarını yeni yollarla eşler.

447 ve 449 denetimlerinin dört kopyasında her sette 4.982 rapor ve 17.165 araç dosyası aynı göreli yol ve SHA-256 değerlerine sahipti. Ortak set dış arşivde `.tmp/audit-447` altında tutuldu. Diğer üç kopya kaldırıldı. Tarihli raporları geri bulmak için arşivdeki `report-locations.json` kaydını kullan.

### 15 Aralık · Test yerleşimi ve ortak yardımcılar

`13813b4` üzerine çalışma adayı, ağsız Ubuntu 24.04. Taşınan koruma grubunun 252 testi tek başına geçti. Nihai tam koşuda 2.726 Python ve 611 React/TypeScript testi geçti. Önceki test adları ve tekrar sayıları yol eşlemesinden sonra aynıydı. Ayrı 29 Chrome senaryosu yalnız keşfedildi. Koruma girdileri silindiğinde iki entegrasyon testi de beklenen eksik dosya hatasını verdi.

Güvenilirlik alt kümesi 316, replay 36/36 geçti. Derleme, iki performans kontrolü ve 747 kaynak doğrulandı. Test ve kabul kapsamındaki 311 dosyanın 31’i aynı baytlarda, 280’i yalnız satır sonu farkıyla eşleşti. `R/test-layout-20261215/final-release-validation.json` Linux adayına aittir. Bu turda bağımsız kabul ve kaynak sabitlemesi yapılmadı.

Araştırma verisi ayrı kopyada üretildi. Değerlendirme JSON’u üretim zamanı dışında eşleşti. Uyumlu beceri kopyası kabul edildi, eski kopya ve kaynağın kendisi reddedildi. Kişisel kurulum değiştirilmedi.

### 15 Aralık · Test keşfi ve kabul adayı

`13813b4` üzerine dört test ve koşucu dosyası, Ubuntu 24.04, Python 3.12, pytest 8.4.2, Node 24.21.0, npm 11.19.0. Ağ alanı izole, geçici veritabanları ve sentetik broker kullanıldı. İlk npm koşusunda gösterge referansı eksik olduğu için iki dosya hata verdi. Üretim adımı sonrası temel 608 test geçti. Önceki TAP adları ve tekrar sayıları korundu. Standart npm 609, tam koşu 611 geçti. Zaman kontrolü çıkarılınca yeni kapanış testi eski görüntüde hata verdi. Boş dizinle iki koruma testi de başarısız oldu.

Python keşfinin sıralı 2.726 kimliği değişmedi. Tümü geçti. Güvenilirlik alt kümesi hem varsayılan ayarlarla hem 314159 tohumu ve 3 × 5 deneyle 316 geçti. Replay 36/36, derleme, iki performans kontrolü ve 744 kaynak doğrulaması geçti. Chrome için ayrıca 29 senaryo keşfedildi, çalıştırılmadı. Bu turda bağımsız kabul ve dış ortam kontrolleri yapılmadı. İlk koşu ve karşı örnekler dahil yerel kayıtlar `.tmp/R/test-discovery-20261215/` altında.

### 15 Aralık · Yerel çıktı ayrımı

`13813b4` ve belge adayı üzerinde 127 deney dizini ve iki beta paketi arşivlendi. 173.089 girdide dizin kimlikleri, göreli yollar, boyut ve son yazma zamanları karşılaştırıldı. Bu bir içerik özeti veya paket kabulü değildir. 674 ve emir deneyleri ilk turda yerinde kaldı, sonraki turda aynı dizin yapısıyla dışarı alındı. Yerel arşivdeki `artifacts/moves.json` özgün yolları, `nested/manifest.json` ise 20 tarihsel Git kaydını gösterir. İki eksik Linux Git hedefi (`grid-claim-recovery/src`, `single-fd035bec-terminal/src`) için kaynak kopyaları saklandı. Revizyonları doğrulanamadı. Boş görünen iki başka ağacın index farkları geçici index içinde uygulanıp nesne kimlikleriyle karşılaştırıldı.

İlk arşivdeki 7.624 girdiden 7.623 tanesinin SHA-256 değeri eşleşti. `674-redesign/src/.git/index` baytları ve debug metaverisi farklıydı. Arşiv index’iyle güncel index’in 1.164 girişinde `git ls-files -s` ve `-v` aynı çıktı. Özgün index ayrı saklandı. 2.485 bağlantının hedef metinleri değişmedi. Temiz Git arşivi üzerine belge adayıyla yerleşim denetimi geçti.

### 15 Aralık · Belge ve beceri adayı

`13813b4` Git arşivinde yerleşim denetimi 146 eksik yerel çıktı bağlantısı buldu. Adayda 142 rapor, üç deney ve bir ilerleme dosyasının yolları metin olarak korundu. Temiz arşiv üzerine yalnız belge değişiklikleri eklenince yerleşim denetimi sıfır hatayla geçti. Bu sonuç rapor içeriklerini veya ürün davranışını doğrulamaz.

## Tarihli kabul kayıtları

Aşağıdaki her kayıt kendi kaynağı ve ortamıyla sınırlıdır. Yerel çıktı yolları temiz checkout ile gelmez.

## 15 Aralık 2026 · 42. tur, SINGLE onayı ve kapanış makbuzu

e1b9a8d tabanında yerel aday. Ağsız Ubuntu 24.04, geçici SQLite ve sentetik borsa. İlk tekrarda eş pozisyonun miktar farkı genel doğrulama hatasına düştü. PositionQuantityMismatch artık ön kontrol gerekçesi taşıyor. NEUTRAL aynı istisnayı yakalayıp kanıtını yenileyebiliyor. İlk odaklı deney gerekçeyi yalnız diagnostic içinde aradı. Gönderilmediği kanıtlanan emrin reason alanı ve iş özeti birlikte doğrulandı. Rezervden önceki okuma ve hazırlıkta açık bir ön kontrol reddi de artık web SINGLE için NOT_SENT dönüyor.

Eksik ve farklı miktar iki aşamada da sıfır gönderim ve sıfır hesap kilidiyle durdu. Son kontroldeki geçici uyuşmazlık sonrasında boş pozisyon doğrulandı, rezerv çözüldü ve yeni onay tek girişle iki koruma üretti. Dolumdan sonraki hata ise NEEDS_REVIEW oldu, rezerv ve kilit korundu. 430 odaklı kontrol, iki ek karşı örnek ve ikişer tam işlemli 60 başlangıç geçti. En yüksek dakika 2096/2400. Her iki kapanışın ilk UNKNOWN / FULL_FILL özetiyle son APPLIED ve RELEASED sonucu ayrı sınandı.

Tam yerel kabulde 744 kaynak dosyası, 2726 Python testi, ön yüz, güvenilirlik, grafik tekrarı ve performans kontrolleri geçti. Ardından yalnız arayüzde onaydan eski hesap görüntüsünün yeni makbuzu gizlemesi düzeltildi. Son derleme ve 608 proje testi geçti. İlk ayrı koşuda dosya adı nedeniyle atlanan geçici React deneyi de dahil edilince 609/609 geçti (verifiedui). Aynı deney zaman kontrolü kaldırıldığında başarısız oldu (stale-baseline). Özeti bozulmuş makbuzdan dolum bilgisi alınmıyor. Geçici senaryolar ve ilk başarısız çalışmalar .tmp/R/emir-engelleri-20261213/r42-* altında. Bu turda yayın ve Demo işlemi yapılmadı. Gerçek tarayıcıda kesintisiz kabul açık.

## 14 Aralık 2026 · 41. tur, VPS ve Binance Demo

[GitHub kabulü](https://github.com/uzeyireshref/agentrader/actions/runs/49321237960) geçti. O turda main ve etkin Demo VPS `e1b9a8d`. Arşiv ve wheel SHA-256 eşleşti. Geçişten önce ve sonra aynı BTC oturumu, aynı miktar ve açık emir yok.

### bookTicker maliyeti

41. turda gerçek VPS üzerinde geçiş öncesi eski sürümle deney hazırlanırken `bookTicker` okuması 934 yerel + 1.460 bildirilen birimde durdu. [Yerel maliyet hesabı](../agentrader/shared/rate_budget.py) bu yol için 100 birim varsayıyordu. Bu sayı borsanın ölçülmüş tarifesi değildir. İki deneyde referans fiyatını SINGLE ön kontrolünün de kullandığı `premiumIndex` sağladı. Özgün gözlem `git show 13813b4:docs/VERIFICATION_STATUS.md` içinde 41. turda kayıtlıdır. CI koşusu paket kabulünü gösterir.

Web iş kuyruğunda iki ETH MARKET açma ve kapatma, sekiz başarılı iş, sıfır emir tekrarı ve sıfır kilit müdahalesi. İki seferde de stop ve hedef kimlikleri açık Demo emirleriyle eşleşti. Giriş onayları 10,83 ve 10,58 sn, kapanış onayları 12,84 ve 14,38 sn. İki ilk kapanış yanıtı UNKNOWN / FULL_FILL, ardından kendi komutlarında APPLIED / FULL_FILL, CLOSED ve RELEASED. İlk deneyin gözlem betiği güncellenen BTC satırını da yeni saydı. Giriş tekrarlanmadı, oturum kimliğiyle devam edildi. İlk pozisyon bu yüzden daha uzun açık kaldı. İkinci döngünün başladığı dakika 174 yerel + 1164 bildirilen birimle tamamlandı. Bu örnek tüm dakika başlangıçlarını kanıtlamaz.

Son durumda yalnız BTC, açık emir ve giriş kilidi yok, işçi READY, izleme FRESH. Chrome Hesap ekranı elle yenilendi ve sayfa yeniden yüklendi. İki yeni kapanış makbuzu da VPS oturum ve rezervleriyle eşleşti. İki eski inceleme kaydı duruyor. Deneyler tarayıcıdan başlatılmadı. Aşama 2'nin bu SINGLE kabulü geçti. Kesintisiz otomasyon ve diğer stratejiler ayrıca sınanmalı.

## Açık takipler

| Kayıt ve durum | Eksik kanıt ve ele alınacağı yer | Kabul etkisi |
| --- | --- | --- |
| 4.2 / FILL-01 | `.tmp/54d`. ±1 ms sınır, yerel güvenli engel ve operatör incelemesi geçti. Altı günlük pencere dışı fill için yetkili eski broker kanıtı ve güvenli kapanış yolu Demo’da doğrulanmalı. | 4.2 koşullu kalır. |
| FILL-02 · Yerel kapalı | `.tmp/52`, `.tmp/54d`. Eski checkpoint v1→v2, yedi günlük aktif oturum, kapsama boşluğu reddi ve reverse sahipliği yerelde doğrulandı. Uzun gerçek oturum ve history sağlayıcısı FILL-04’e bağlı. | Yerel bulgu kapalı. Dış history kabulü ayrı. |
| FILL-03 / CANCEL-02 · Tarihsel iz açık | `.tmp/52`, `.tmp/54d`. Güncel yerel sahiplik ve donmuş iptal kapsamı kabul edildi. Özgün 4.2 ve 4.3 önce/sonra kaynak sınırları bulunursa assertion eşlemesi yapılır. | Kanıt kökeni açığı, güncel yerel davranış kararı korunur. |
| FILL-04 | `.tmp/52`. Demo’da gerçek ID/zaman sırası, fromId, geciken veya dolu sayfa, eski kayıt ve kesinti sonrası yeniden okuma. | Broker uzlaştırma kabulünü etkiler. |
| CANCEL-01 · Yerel kapalı | `.tmp/52`, `.tmp/54d`. Üç gerçek OS kesintisi ve yeni süreçte sıfır ek DELETE kanıtlandı. Demo’da kayıp yanıt ve geç terminal görünürlüğü ayrıca ölçülür. | Dış iptal kabulü açık. |
| AUTH-01 | `.tmp/54d`. Yerel hesap eşlemesi tek başına eski ve yeni API anahtarının gerçek Binance hesabını kanıtlamaz. Demo’da kontrollü rotasyon, aynı hesap ve yabancı hesabın reddi. | Kimlik rotasyonu için dış kabul. |
| LOCK-01 | `.tmp/54d`. VPS systemd UID/GID, ortak inbox, SQLite WAL/SHM, fiziksel sahiplik, restore/restart ve devir. | VPS dağıtım kabulü. |
| Cross margin, MARKET minimum altı ve fiyat kökeni | 6.2 R.10 ve 6.2.3 R.1. Cross tahsisi ve likidasyon broker paritesi, gerçek dust/close-all kapanışı ve sıfır olmayan fiyat kökeni Demo’da doğrulanır. Risk artırıcı sınırsız priceMatch yerelde kapalıdır. Ürün bazında gerçek priceMatch davranışı ayrı dış takipte. Yerel güvenli engel ve kalan rezerv korunur. | Canlı finansal kapsamı sınırlar. |
| Stratejiler ve gecikmeli broker kanıtı | 6.3 R.6 ve 6.3.3. Demo’da kısmi fill, conditional child görünürlüğü, kayıp yanıt, mark akış kesintisi, tekli/batch davranışı ve mutasyon tekrarı ölçülür. | 6.3 yerel PASS geçerli, dış kabul açık. |
| Fiziksel tarayıcı ve gerçek GPU | 6.1 R.6 ve eski B5 kayıtları. Gerçek tarayıcı, fiziksel trackpad/gesture ve GPU ile ölç. | Grafik dış ortam kabulü. |
| Tarihsel Windows ve WSL anomalileri | 5.5 R.1–R.4, 5.6, 6.1 R.4/R.6, 6.2 R.2/R.10 ve 6.3 R.6. Erken WSS 1008, Windows WinError 32/5 ve reliability fixture, WSL batch/guardian ve grafik saat/zamanlama ilk koşumlarını ilgili loglarıyla koru. Tekrar koşusunun geçtiği yerlerde sonuç ve ilk anomali ayrı kayıttır. | Gözlenen tarihsel kayıtlar, güncel koşum kanıtı ve gerçek ortam izlemesi ayrı. |
| B64-03 · Grafik risk profili | Grafik önizlemesi ve terminal profil yolu aynı ayarda ayrışabiliyor. Ayrı tüketici takibi sürüyor. Hash ve onay sınırı korunuyor. | 6.4 yerel kabulü geçerli. |
| B64-05 · Sağlık API kabiliyet etiketi | Eski strateji etiketi için API uyumluluğu takibi açık. Yürütme hazırlığı bot status üzerinden belirlenir. | 6.4 yerel kabulü geçerli. |
| AI entegrasyonu | [Yol haritası](ROADMAP.md). Tasarım hazırlığı 6.8, gerçek entegrasyon 7. | Mevcut yürütme yetkisini genişletmez. |

### 6.7 sonrası açık koşullar

| Kayıt | Durum ve kalan kapsam |
| --- | --- |
| F4.P2 | CONDITIONAL PASS / DEFER. Mevcut finansal okuyucu korunur. Yeni okuyucu için G03, SQLite ve recovery eşliği gerekir. |
| P3-672-01 / X1 | Açık. Eski GET tamamlanabilir. Eski görünür bakiye engellenir. Transport iptali ayrı doğrulama ister. |
| Batch/V2 sentinel | Açık. Yapay caller transaction’da erken commit. Caller yolu değişirse sınır ve normal girişler tekrar sınanır. |
| X2-RISK / X2-HEALTH | Açık. Grafik risk profili ve eski sağlık etiketi için yukarıdaki B64-03 / B64-05 kayıtları geçerli. |
| 6.7.2 / 6.7.3.A / G01 | Tarihsel CONDITIONAL PASS korunur. Etkilenen yerel yollar geçti. Geniş fiziksel finansal WS teslimi ile süreç kesintisinin birleşik kanıtı açık. |
| G02 legacy execution / G04 geniş UI | Dar kapılar PASS. Tüm eski depo ve çağrı kombinasyonları ile geniş arayüz yaşam döngüsü matrisi ayrı. |
| G03 / FILL-03 / CANCEL-02 ve 4.2 | Tarihsel köken açık. 4.2 CONDITIONAL PASS ve yukarıdaki eski fill/broker koşulları geçerli. |
| G05 / B-DEP-01 | DEFER. Dinamik kullanım ve bağımlılık kaldırma kanıtı gerektiğinde ayrıca ele alınır. |
| G06 | 24 saatlik çalışma, VPS, fiziksel tarayıcı/GPU, Binance Demo ve gerçek Binance ayrı kabul bekler. |

Yukarıdaki açık takipler, 6.7.8 taşıma matrisi ve önceki finansal kabul kapsamı birlikte geçerlidir.

## Önceki kabul kanıtları

Önceki deneylerin revizyonlarını, ilk başarısız koşularını ve kapanış koşullarını `git show 13813b4:docs/VERIFICATION_STATUS.md` ile incele. Tarihsel ortamda kaydedilen sonuçlar yeni kaynakta otomatik kabul sağlamaz.
