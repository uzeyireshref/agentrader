# Proje bağlamı

AgentTrader kişisel grafik, planlama ve kontrollü işlem terminalidir. Ürün kapsamı tek kullanıcı, tek Binance hesabı ve hedefte tek Linux VPS’tir. Mevcut yürütme kapsamı Binance USD‑M Demo’dur. Borsa ürün araştırmaları ve katalogdaki operasyonlar kendi başlarına destek veya yürütme yetkisi vermez. Güncel kabul ve dış koşullar [doğrulama kaydında](VERIFICATION_STATUS.md).

## Bileşenler ve durum sahipliği

[Geçmiş](../frontend/src/trading/BotRecords.tsx) eldeki hesap kimliğiyle elle istenen INCOME yanıtını gösterir. [Geçmiş sorgusu](../agentrader/bot/query_history.py) sayfalama, kayıt kimliği ve iki okumanın tutarlılığından sorumludur. Teknik makbuzlar Kayıtlar altında kalır.

[Grid hücreleri](../agentrader/bot/grid_cells.py) derlenmiş bant ve miktar özetini hesaplama, ön kontrol ve izlemeye sağlar. Yürütücüler doğrulanmış gerçekleşmeleri başarılı izleme raporuna özetler. [Grid görünümü](../frontend/src/trading/GridTicket.tsx) bu bilgiyi Hesap sekmesinde aynı oturuma ait güncel izleme süresince gösterir.

[Tek işlem formu](../frontend/src/trading/BotPlanForm.tsx) güncel bakiye payını teminat bütçesine aktarır. [Taslak](../frontend/src/trading/orderDraft.ts) sabit Limit referans miktarını nominal USDT tutarına dönüştürür. Analiz ve ön kontrol aynı dönüşümü kullanır. Uygulanabilir miktarı motorun fiyat ve lot kontrolleri belirler.

Ara hedeflerden sonra [pozisyon görünümü](../agentrader/application/position_view.py) giriş miktarı, tamamlanan hedef emirleri ve açık miktarı karşılaştırır. Kalan paylar [hedef sürümüyle](../agentrader/bot/target_revision.py) hesaplanır. Hesap ekranında kapanan ve kalan miktar ayrılır. Ön kontrolde yalnız kalan miktara ait brüt sonuç gösterilir. Sonraki hedefler ekranda birden başlar, motor emir kimliklerinde oturumun özgün sırasını sürdürür.

Hesap satırı SINGLE için geçerli takip ve hedef sonrası stop ayarlarını gösterir. Düzenleyici, analizden sonra maliyete çekme ve ayar değişikliği için ayrı ön kontrol ister. [Oturum sürümleri](../agentrader/bot/target_revision.py) ilk planı korur. SingleRunner ara hedef dolumlarını, güncel stopu ve takip durumunu değerlendirir. Takibi kapatmak son doğrulanan stopu korur.

[Koruma taslağı](../frontend/src/trading/ProtectionEditor.tsx) Hesap sekmesinden yalnız `ANALYZE_PROTECTION` okumasını ister. [Karşılaştırma](../agentrader/application/protection_analysis.py) kayıtlı planı ve borsa teyidini yeniden eşleştirir. Hedef miktarları mevcut lot bölücüsünden gelir. Girişten stopa ve her hedefe brüt sonuç USDT olarak gösterilir. Karşılaştırma plan deposuna yazılmaz ve onaylanamaz.

Stop sıkılaştırması ve hedef düzenlemesi ayrı PREVIEW_CONTROL işlemleridir. BotConnected işlem kapsamını karşılaştırır. Onayda BotEngine riski ve sahipliği tekrar kontrol eder. [SingleRunner](../agentrader/bot/single_runner.py) otomatik stop geçişiyle aynı miktarlı stop devir mekanizmasını kullanır. [Hedef sürümü](../agentrader/bot/target_revision.py) oturumda tutulur. Hesap ve ara hedef işlemleri güncel dağılımı kullanır. Borsanın izlediği son TP ve stop ayrıca gösterilir.

Üç strateji [ortak yürütücüyü](../agentrader/bot/execution_runner.py) doğrudan kullanır. SINGLE giriş ve düz pozisyona dönüş mantığı [SingleRunner](../agentrader/bot/single_runner.py) içindedir. [BotEngine](../agentrader/application/bot_engine.py) kapalı oturumların geç bildirimlerini [terminal_recovery](../agentrader/application/terminal_recovery.py) üzerinden ele alır. Demo hazırlık araçları `acceptance/`, ortak kayıt ve alan doğrulama kuralları `shared/records.py` ve `shared/validation.py` altındadır.

| Bileşen | Sorumluluk ve gerçek giriş |
| --- | --- |
| Python 3.12+, FastAPI ve CLI | HTTP uygulaması, oturum, chart ve bot rotaları `api/app.py` altında bağlanır. Bot işleri `api/bot.py` üzerinden uygulama servislerine ulaşır. CLI, `python -m agentrader` girişini sağlar. [API](../agentrader/api/app.py) · [CLI](../agentrader/__main__.py) |
| React/TypeScript, Vite ve Lightweight Charts | Grafik çalışma alanı, çizim ve gösterge araçları, koşul/alarm ayarları, plan formu ve Hesap görünümü. Backend sorgu ve iş sözleşmelerini kullanır. Production web çıktısı Python wheel’de taşınır. [Frontend](../frontend/package.json) · [İşlem alanı](../frontend/src/trading/TradingWorkspace.tsx) · [Bot istemcisi](../frontend/src/trading/botApi.ts) · [Paket](../pyproject.toml) |
| Uygulama ve worker | `bot_engine` iş ayrıştırma, plan inceleme, onay ve terminal komutlarını bağlar. `bot_inbox` ortak iş taşıma sınırıdır. `bot_worker` oturum izleme ve recovery sonuçlarını yayımlar. Readiness, heartbeat ve ilerleme farklı sinyallerdir. İşçi güncel değilken [yerel sorgu](../agentrader/application/queries.py) doğrulanmış kapanışları onay kimliğiyle eşleştirir. [İşler](../agentrader/application/bot_engine.py) · [Inbox](../agentrader/application/bot_inbox.py) · [Worker](../agentrader/application/bot_worker.py) · [Readiness](../agentrader/application/worker_readiness.py) |
| Guardian ve maintenance | Bağımsız guardian koruma ve recovery için mevcut yetki sınırlarını kullanır. Fiziksel owner kilidi ve nesil, ayrı süreçler arası mutasyon yetkisini belirler. Restore, DB ve oturum güvenliği için ayrı fence kullanır. [Guardian](../agentrader/bot/recovery_guardian.py) · [Owner](../agentrader/shared/execution_owner.py) · [Restore](../agentrader/shared/restore_fence.py) · [Bakım](../agentrader/maintenance/) |
| SQLite ve tekrar açılış | Plan, oturum, emir journal’ı ve alias, kanıt, hesap checkpoint’i, rezerv ve grafik durumları SQLite ile kalıcıdır. Yerel durum, bağlanmış broker gözlemleri ve transaction sınırlarıyla ilerler. Uygulama snapshot’ları gözlem yüzeyidir. [State](../agentrader/shared/state.py) · [Migration](../agentrader/migrations/) · [Journal](../agentrader/bot/order_journal.py) · [Rezerv](../agentrader/bot/reservations.py) |
| Broker ve piyasa verisi | REST ve emir WS adaptörleri, market feed, kullanıcı akışı ve geçmiş uzlaştırması ayrı sorumluluklar taşır. Kimlikler ortam, hesap, sembol ve emir bağlamıyla yorumlanır. Ticari WebSocket ve grafik WebSocket farklı otoritelerdir. [Exchange](../agentrader/shared/exchange.py) · [Transport](../agentrader/shared/transport.py) · [WS emirleri](../agentrader/shared/ws_orders.py) · [Market feed](../agentrader/shared/market_feed.py) · [Kullanıcı akışı](../agentrader/bot/user_stream.py) |
| Grafik ve bot köprüsü | Grafik tarafı exact OHLCV, periyot, çizim/revizyon, gösterge, alarm ve replay yönetir. Grafik uygunluğu ve kanıtı plan önizlemesine girdi olabilir. Ayrı onay yolu ve finansal guard uygulanır. [Mum](../agentrader/shared/market_data.py) · [Grafik sorguları](../agentrader/chart/chart_queries.py) · [Alarm sayıları](../agentrader/chart/alarm_numbers.py) · [Onay API’si](../agentrader/api/chart_approvals.py) · [Entegrasyon](../agentrader/integration/) |

### Geliştirme ve doğrulama

[Komut rehberi](../scripts/README.md#yerel-kontrol-seçimi) hangi kanıtın hangi koşudan geldiğini gösterir. [Yerleşim](../scripts/maintenance/check_project_layout.py), [geliştirme regresyonu](../scripts/acceptance/validate_development.py) ve [yerel sürüm kabulü](../scripts/acceptance/run_hardening.py) farklı kapsamları denetler. Tarayıcı deneylerini [paket listesinden](../scripts/chart/run_chart_acceptance_packages.py) seç.

### Grafik arayüzü

[App](../frontend/src/App.tsx) sembolü, favorileri, grafik yaşam döngüsünü ve panel seçimini yönetir. [Piyasa paneli](../frontend/src/chart/MarketPanel.tsx) arama, filtre ve sayfalamayı görünüm gizlendiğinde korur.

| Alan | Giriş ve sorumluluk |
| --- | --- |
| [Grafik](../frontend/src/chart/) | [Piyasa oturumu](../frontend/src/chart/chartMarketSession.ts), görünüm, klavye ve gezinme |
| [Çizimler](../frontend/src/drawings/) | [Model](../frontend/src/drawings/model.ts), düzenleme, çizim ve sürükleme. Mum süreleri [veri kanıtıyla](../frontend/src/evidence.ts) ortaktır. |
| [Göstergeler](../frontend/src/indicators/) | Yapılandırma, [seri hesabı](../frontend/src/indicators/series.ts) ve grafik katmanları |
| [Alarmlar](../frontend/src/alerts/) | [Kaynak seçimi](../frontend/src/alerts/OperandField.tsx) geçerli çizim ve gösterge ayarlarının kopyasını alır. [Editör](../frontend/src/alerts/Alerts.tsx) koşulları ve kayıt akışını yönetir. |

### Web işlem alanı

Bağlı Hesap sekmesinde [AccountPositions](../frontend/src/trading/AccountPositions.tsx) pozisyon listesini gösterir. BotConnected hesap görüntüsünün yaşını izler. Gösterilen yön tek başına sahiplik veya işlem yetkisi sağlamaz.

[Emir görünümü](../agentrader/application/order_view.py) aynı hesap görüntüsündeki açık emirleri oturum, kayıtlı emir ve borsa kimliğiyle eşleştirir. [OpenOrders](../frontend/src/trading/OpenOrders.tsx) düzenleme için tek üyeli BATCH_AMEND_ORDERS, iptal için yabancı emirleri dışlayan CANCEL_SELECTED_ORDERS ön kontrolünü açar. Komut hizmeti her iki işlemde yetkiyi yeniden denetler.

Uygun SINGLE satırında Azalt ve Kapat, [Yönetim ile aynı komut hazırlığını](../frontend/src/trading/BotLiveCommands.tsx) kullanır. BotConnected dönen ön kontrolü hesap, ürün, sembol, oturum ve istekle karşılaştırır. Uygulama için ayrıca onay gerekir. Kayıtlar ekranında kayıtlı ayrıntıyı yüklemek yeni emir göndermez.

[Pozisyon görünümü](../agentrader/application/position_view.py) aynı hesapta tek etkin oturumu plan sürümü, ürün, taraf ve son başarılı izlemedeki miktarla eşleştirir. SINGLE için koruma ayrıntısı ve açık liste birlikte denetlenir. Gridlerde kayıtlı emirle eşleşen açık liste ayrıca etiketlenir. Başlangıç teminatı pozisyon kaydından, kaldıraç ve marjin o sembolün hesap ayarından gelir. Plan fiyatları ayrı gösterilir. Bu bilgiler emir gönderme yetkisi vermez.

[App](../frontend/src/App.tsx) grafik, görünüm adresi ve sembolü yönetir. [TradingWorkspace](../frontend/src/trading/TradingWorkspace.tsx) seçili çizimi aktarır, tam ekran ve yan panel arasında aynı taslağı korur. Yalnız `mode=preview` [örnek terminali](../frontend/src/trading/preview/) ve örnek değerleri seçer. Bağlı ekranda fiyat ve bütçe boş başlar.

- [Taslak](../frontend/src/trading/orderDraft.ts) alanları ve geçişleri, [doğrulama](../frontend/src/trading/orderValidation.ts) form hatalarını ve fiyat adımını yönetir. Nihai uygunluğu sunucu belirler.
- [BotConnected](../frontend/src/trading/BotConnected.tsx) oturum ve hesap okumalarını yönetir. [Sonuç seçimi](../frontend/src/trading/botOutcome.ts) iş, komut, oturum ve izleme kanıtlarını eşleştirir. [Kayıt görünümü](../frontend/src/trading/BotRecords.tsx) bu sonucu gösterir. Grafik ve bot aynı [eşleştirme isteğini](../frontend/src/trading/botConnection.ts) kullanır.

## İşlem bileti ve hesap ayarları

Bilet sözleşmeye ait güncel Mark'ı, mevcut hesap ayarlarını ve seçilen plan ayarlarını gösterir. Market önizlemesi boş referansı güncel Mark'tan doldurur. SINGLE planı Stop Loss ve Take Profit tercihlerini ayrı taşır. İzole marjinde koşulları karşılayan stopsuz SINGLE ayrı izleme durumuna sahiptir. Yönlü ve nötr gridin koruma gereklilikleri kendi yürütme sözleşmelerinden gelir.

İşlem biletinin formdan hesaplanan brüt senaryosu, sunucunun güncel hesap ve sözleşme verileriyle yaptığı analizden bağımsızdır. İşlem uygunluğunu hesap ön kontrolü belirler. Kaldıraç, teminat ve pozisyon modu farkları bilet içinden mevcut hesap komutlarına bağlanır. Her ayarın kendi önizlemesi ve ayrı onayı vardır. [Doğrulama durumu](VERIFICATION_STATUS.md)

## Trading sözleşmeleri

- **SINGLE** bir yön için giriş, gerçekleşen miktara bağlı koruma ve çıkış yönetir. Koşulu bekleyen plan ile claim edilmiş giriş ayrı durumlardır. Kısmi ve tam gerçekleşme, stop/hedef/trailing ve manuel kapanış aynı sahiplik ve uzlaştırma zincirine tabidir. [Derleme](../agentrader/bot/v2_preflight.py) · [Yürütme](../agentrader/bot/single_runner.py) · [Terminal komutları](../agentrader/bot/single_commands.py).
- **GRID** yönlü hücre giriş ve azaltmalarını yönetir. Açıcı tekli ve batch yollarında son taze markın bant uygunluğunu ve aktif native stopu arar. Brokerın izin verdiği lotlar için temizlikte uzlaştırma sonrası parça seçilir. [Plan](../agentrader/bot/grid_plan.py) · [Runner](../agentrader/bot/grid_runner.py) · [Native stop](../agentrader/bot/grid_native_stop.py).
- **NEUTRAL** ayrı LONG ve SHORT tarafları, hedge kimlikleri ve taraf bazlı kapanış kapasitesiyle yönetir. Normal bant çıkışı yeni girişi erteler. Global stop kapanışa geçirebilir. Lotu engelli tarafın yanında kapatılabilir taraf ilerleyebilir, kalan miktar ve rezerv korunur. [Plan](../agentrader/bot/neutral_plan.py) · [Runner](../agentrader/bot/neutral_runner.py).
- **Ortak zincir.** Plan/claim ve strateji seçimi, sembol/hesap/risk derlemesi, son doğrulama, fiziksel gönderim ve journal, broker gözlemi ve finansal uzlaştırma birbirine bağlanır. `StrategyMark` ve recovery kontrolleri markın sırasını ve ilgili turdaki gözlemi ele alır. `OrderEvidence` emir ve conditional child kanıtını ortaklaştırır. [Dispatch](../agentrader/bot/plan_execution.py) · [Plan](../agentrader/bot/plans.py) · [Mark](../agentrader/bot/strategy_market.py) · [Son kontrol](../agentrader/bot/order_send_guard.py) · [Kanıt](../agentrader/bot/single_recovery.py).
- **Finansal kaynak.** Plan risk hesabı ve rezerv modeli yerel matematiği kullanır. Gerçekleşme, pozisyon ve gerçekleşmiş broker maliyetleri ilgili broker kayıtlarına dayanır. Açık pozisyon metrikleri ile önizleme tahmini ayrı yetkidir. [Maliyet](../agentrader/bot/stop_costs.py) · [Portföy](../agentrader/bot/portfolio.py) · [Analitik](../agentrader/application/bot_analytics.py).

## Replay ve strateji performansı

Grafik replay, kaynak kimliği, olay sırası, tekrar ve namespace davranışını sınar. Grafik sinyali kapalı mum, doğrulanmış bağlam ve hesaplama hash’iyle çalışır. Shadow önizleme sentetik maliyet varsayımları kullanır. Üç strateji için genel OHLC backtest, gerçek intrabar fill sırası modeli ve performans/kârlılık kabulü açık kapsamdır. Yürütme taze mark ve broker kanıtını kullanır. Bir mumun iki seviyeye dokunması gerçekleşme kanıtı sağlamaz. [Replay](../agentrader/chart/chart_replay.py) · [Grafik stratejisi](../agentrader/integration/chart_strategy.py) · [Önizleme](../agentrader/integration/signal_previews.py).

## İşletim ve kapsam dışı yetenekler

Yerel wheel, kilitli Linux ortamı ve çevrimdışı kurulumla doğrulanır. [GitHub derlemesi](../deploy/github/build.sh) kabulü çalıştırır. [Paketleyici](../deploy/github/package.py) doğrulanmış girdilerden iki temiz derleme yapar ve salt okunur paketi üretir. [Sunucu aracı](../deploy/github/server_deploy.py) ayrı kurulur. [Linux yerleşimi](../deploy/beta/README.md) systemd servislerini, API/worker kimlik ayrımını, salt okunur durum erişimini ve nginx yapılandırmasını tanımlar.

VPS servis yaşam döngüsü, fiziksel cihaz etkileşimi ve gerçek broker davranışı ayrı kabul ister. Yerel grafik–bot entegrasyonu deterministik sözleşmelerle çalışır. LLM/AI entegrasyonu ilerideki aşamadır. [Yol haritası](ROADMAP.md).

## Demo işletimi

[GitHub iş akışı](../.github/workflows/deploy-demo.yml) main dalına push ile salt okunur Demo dağıtımını tetikler. Paket, açık oturumlar ve kilitler nedeniyle etkinleştirme bekleyebilir. Son gözlenen VPS sürümünü ve yetki sınırlarını [kabul kaydından](VERIFICATION_STATUS.md#açık-kabuller) doğrula. Canlı servis durumu için ayrıca yetkili gözlem gerekir.
