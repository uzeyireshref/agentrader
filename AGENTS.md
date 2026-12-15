# AgentTrader çalışma rehberi

Önce `git status -sb`, `git rev-parse HEAD` ve `git diff --cached --stat` ile çalıştığın kaynağı doğrula. [Teslim sırasının](docs/ROADMAP.md) ve [açık kabullerin](docs/VERIFICATION_STATUS.md#açık-kabuller) ilk bölümlerini oku. Tarihli çalışma ağaçlarından yalnız kaynağı ve koruduğu davranış belirlenmiş değişiklikleri al.

Göreve göre [bileşen haritasından](docs/PROJECT_CONTEXT.md#bileşenler-ve-durum-sahipliği) giriş noktasını bul. Davranış değişikliğinde [kalıcı kuralları](docs/ARCHITECTURE_DECISIONS.md#kalıcı-mühendislik-invariantları) ve [teknik geçmişte](docs/DEVELOPMENT_HISTORY.md) ilgili olayı incele. Yerel deney arşivi veya kişisel beceri kurulumu başlangıç için gerekmez.

Emir, koruma, mutabakat ve hesap ayarlarında [depo becerisini](.agents/skills/agentrader-exchange-development/SKILL.md) ve [göreve göre kabulü](scripts/README.md#göreve-göre-kabul) kullan. Kullanıcı eylemini ve ekranda doğrulanacak mali sonucu belirt. Ortak karar değişirse SINGLE, GRID ve NEUTRAL tüketicilerini ve açık oturumları koru.

[Kalıcı konsolidasyon ilkesini](docs/ROADMAP.md#kalıcı-konsolidasyon) her teslimde uygula. Gereksizliği kanıtlanan kopyaları sil. Korunan davranışları, kaldırma gerekçesini, önceki ve yeni kapsamı, açık sorunları bildir.

## Kapsam ve ortam

Tek kullanıcı, tek Binance hesabı ve hedefte tek Linux VPS. Geliştirme ortamı Windows ve kilitli Ubuntu 24.04 WSL. İlgili kabul için belirtilen Python, Node, build araçları ve hash kilitli bağımlılıkları kullan. Yerel deneylerde sentetik broker, geçici SQLite ve gerektiğinde alt süreçleri de kapsayan ağ izolasyonu kullan. Gerçek DB, kullanıcı oturumları, kimlik bilgileri ve broker yazma yolları yerel doğrulamanın dışındadır. Binance Demo, VPS ve gerçek Binance işlemleri ayrı açık yetki ve kabul kapsamı gerektirir. Finansal yürütmeyi kapalı tut.

## Geliştirme ve kabul

1. Mevcut kaynağı denetle ve gözlemleri somut karşı örneklerle bağımsız doğrula.
2. Kök nedeni, ortak sözleşmeyi ve doğrudan tüketicileri belirle. Çözümden önce sonlu pozitif ve negatif kabul matrisi yaz.
3. Mevcut ortak mekanizmayı kullanarak sınırları belirli implementasyon yap. Önceki assertion’ları koru, hatalı ilk koşumları sakla, normal ve olumsuz girişlerden çağrı sonuna kadar sonuçları doğrula.
4. Implementasyon, bağımsız kabul ve kaynak sabitlemesi ayrı teslimlerdir. Kanıtı kaynak, ortam, artefakt ve ilgili assertion eşleşmesiyle yeniden kullan. Teorik riski gözlenen kusurdan ayır. Yeni somut P0/P1 bulgusunu kabul ölçütleriyle ele al. Etkilenmeyen kanıt için gereksiz tekrar ve tek karşı örneğe özgü yamalardan kaçın.
5. Önceki kabulleri ve dış takipleri koru. Yalnız yetki verilmiş kesin kapsamı stage et. Kanonik Git arşivini, çalışma ağacı baytlarını, satır sonlarını, wheel/RECORD, binding ve replay kanıtlarını ayrı doğrula. Kaynak ve yayın sözleşmesini kontrol ettikten sonra sıradaki alana geç.

## GitHub yayın politikası

Her ana uzmanlık aşamasında nihai bağımsız kabul, kaynak sabitlemesi ve kanonik dokümantasyon güncellemesi başarıyla tamamlandıktan sonra ilgili commit’leri GitHub’a normal push ile gönder. Ara implementasyon ve başarısız kabul turlarında push yapma. Push öncesinde kapsamı, hassas içeriği, temiz Git durumunu ve uzak dalın geçmişini denetle. [main iş akışı](.github/workflows/deploy-demo.yml) push ile Demo dağıtımını da tetikler. Dağıtım yetkisi yoksa bu akışı tetikleyen push yapma. Finansal yürütme ayrıca yetki gerektirir.

## Dokümantasyonu güncelleme

Tamamlanan uzmanlık denetimi, önemli düzeltme veya kaynak sabitlemesinden sonra [teknik geçmişi](docs/DEVELOPMENT_HISTORY.md), [doğrulama durumunu](docs/VERIFICATION_STATUS.md) ve [yol haritasını](docs/ROADMAP.md) güncelle. Ürün veya bileşen ilişkisi değiştiğinde [proje bağlamını](docs/PROJECT_CONTEXT.md), önemli karar değiştiğinde [karar kaydını](docs/ARCHITECTURE_DECISIONS.md) güncelle. Tarihsel FAIL’in kapanışını yeni kanıt ve revizyona bağla. Ham log, finansal veri veya gizli değerleri belgeye taşıma. Küçük değişikliklerde yalnız etkilenen kanonik bilgiyi güncelle.
