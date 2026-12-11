# Proje bağlamı

## İşlem bileti ve hesap ayarları

İşlem biletinin formdan hesaplanan brüt senaryosu, sunucunun güncel hesap ve sözleşme verileriyle yaptığı analizden bağımsızdır. İşlem uygunluğunu hesap ön kontrolü belirler. Kaldıraç, teminat ve pozisyon modu farkları bilet içinden mevcut hesap komutlarına bağlanır. Her ayarın kendi önizlemesi ve ayrı onayı vardır. [Doğrulama durumu](VERIFICATION_STATUS.md)

## Yeni işlem bileti

Bilet sözleşmeye ait güncel Mark'ı, mevcut hesap ayarlarını ve seçilen plan ayarlarını gösterir. Market önizlemesi boş referansı güncel Mark'tan doldurur. SINGLE planı Stop Loss ve Take Profit tercihlerini ayrı taşır. İzole marjinde koşulları karşılayan stopsuz SINGLE ayrı izleme durumuna sahiptir. Yönlü ve nötr gridin koruma gereklilikleri kendi yürütme sözleşmelerinden gelir.

AgentTrader kişisel grafik, planlama ve kontrollü işlem terminalidir. Ürün kapsamı tek kullanıcı, tek Binance hesabı ve hedefte tek Linux VPS’tir. Mevcut yürütme kapsamı Binance USD‑M Demo’dur. Borsa ürün araştırmaları ve katalogdaki operasyonlar kendi başlarına destek veya yürütme yetkisi vermez. Güncel kabul ve dış koşullar [doğrulama kaydında](VERIFICATION_STATUS.md).

## Bileşenler ve durum sahipliği

| Bileşen | Sorumluluk ve gerçek giriş |
| --- | --- |
| Python 3.12+, FastAPI ve CLI | HTTP uygulaması, oturum, chart ve bot rotaları `api/app.py` altında bağlanır. Bot işleri `api/bot.py` üzerinden uygulama servislerine ulaşır. CLI, `python -m agentrader` girişini sağlar. [API](../agentrader/api/app.py) · [CLI](../agentrader/__main__.py) |
| React/TypeScript, Vite ve Lightweight Charts | Grafik çalışma alanı, çizim ve gösterge araçları, koşul/alarm ayarları, plan formu ve Hesap görünümü. Backend sorgu ve iş sözleşmelerini kullanır. Production web çıktısı Python wheel’de taşınır. [Frontend](../frontend/package.json) · [Bot istemcisi](../frontend/src/botApi.ts) · [Paket](../pyproject.toml) |
| Uygulama ve worker | `bot_engine` iş ayrıştırma, plan inceleme, onay ve terminal komutlarını bağlar. `bot_inbox` ortak iş taşıma sınırıdır. `bot_worker` oturum izleme ve recovery sonuçlarını yayımlar. Readiness, heartbeat ve ilerleme farklı sinyallerdir. [İşler](../agentrader/application/bot_engine.py) · [Inbox](../agentrader/application/bot_inbox.py) · [Worker](../agentrader/application/bot_worker.py) · [Readiness](../agentrader/application/worker_readiness.py) |
| Guardian ve maintenance | Bağımsız guardian koruma ve recovery için mevcut yetki sınırlarını kullanır. Fiziksel owner kilidi ve nesil, ayrı süreçler arası mutasyon yetkisini belirler. Restore, DB ve oturum güvenliği için ayrı fence kullanır. [Guardian](../agentrader/bot/recovery_guardian.py) · [Owner](../agentrader/shared/execution_owner.py) · [Restore](../agentrader/shared/restore_fence.py) · [Bakım](../agentrader/maintenance/) |
| SQLite ve tekrar açılış | Plan, oturum, emir journal’ı ve alias, kanıt, hesap checkpoint’i, rezerv ve grafik durumları SQLite ile kalıcıdır. Yerel durum, bağlanmış broker gözlemleri ve transaction sınırlarıyla ilerler. Uygulama snapshot’ları gözlem yüzeyidir. [State](../agentrader/shared/state.py) · [Migration](../agentrader/migrations/) · [Journal](../agentrader/bot/order_journal.py) · [Rezerv](../agentrader/bot/reservations.py) |
| Broker ve piyasa verisi | REST ve emir WS adaptörleri, market feed, kullanıcı akışı ve geçmiş uzlaştırması ayrı sorumluluklar taşır. Kimlikler ortam, hesap, sembol ve emir bağlamıyla yorumlanır. Ticari WebSocket ve grafik WebSocket farklı otoritelerdir. [Exchange](../agentrader/shared/exchange.py) · [Transport](../agentrader/shared/transport.py) · [WS emirleri](../agentrader/shared/ws_orders.py) · [Market feed](../agentrader/shared/market_feed.py) · [Kullanıcı akışı](../agentrader/bot/user_stream.py) |
| Grafik ve bot köprüsü | Grafik tarafı exact OHLCV, periyot, çizim/revizyon, gösterge, alarm ve replay yönetir. Grafik uygunluğu ve kanıtı plan önizlemesine girdi olabilir. Ayrı onay yolu ve finansal guard uygulanır. [Mum](../agentrader/shared/market_data.py) · [Grafik sorguları](../agentrader/chart/chart_queries.py) · [Alarm sayıları](../agentrader/chart/alarm_numbers.py) · [Onay API’si](../agentrader/api/chart_approvals.py) · [Entegrasyon](../agentrader/integration/) |

## Trading sözleşmeleri

- **SINGLE** bir yön için giriş, gerçekleşen miktara bağlı koruma ve çıkış yönetir. Koşulu bekleyen plan ile claim edilmiş giriş ayrı durumlardır. Kısmi ve tam gerçekleşme, stop/hedef/trailing ve manuel kapanış aynı sahiplik ve uzlaştırma zincirine tabidir. [Derleme](../agentrader/bot/v2_preflight.py) · [Yürütme](../agentrader/bot/v2_runner.py) · [Terminal komutları](../agentrader/bot/single_commands.py).
- **GRID** yönlü hücre giriş ve azaltmalarını yönetir. Açıcı tekli ve batch yollarında son taze markın bant uygunluğunu ve aktif native stopu arar. Brokerın izin verdiği lotlar için temizlikte uzlaştırma sonrası parça seçilir. [Plan](../agentrader/bot/grid_plan.py) · [Runner](../agentrader/bot/grid_runner.py) · [Native stop](../agentrader/bot/grid_native_stop.py).
- **NEUTRAL** ayrı LONG ve SHORT tarafları, hedge kimlikleri ve taraf bazlı kapanış kapasitesiyle yönetir. Normal bant çıkışı yeni girişi erteler. Global stop kapanışa geçirebilir. Lotu engelli tarafın yanında kapatılabilir taraf ilerleyebilir, kalan miktar ve rezerv korunur. [Plan](../agentrader/bot/neutral_plan.py) · [Runner](../agentrader/bot/neutral_runner.py).
- **Ortak zincir.** Plan/claim ve strateji seçimi, sembol/hesap/risk derlemesi, son doğrulama, fiziksel gönderim ve journal, broker gözlemi ve finansal uzlaştırma birbirine bağlanır. `StrategyMark` ve recovery kontrolleri markın sırasını ve ilgili turdaki gözlemi ele alır. `OrderEvidence` emir ve conditional child kanıtını ortaklaştırır. [Dispatch](../agentrader/bot/plan_execution.py) · [Plan](../agentrader/bot/plans.py) · [Mark](../agentrader/bot/strategy_market.py) · [Son kontrol](../agentrader/bot/order_send_guard.py) · [Kanıt](../agentrader/bot/single_recovery.py).
- **Finansal kaynak.** Plan risk hesabı ve rezerv modeli yerel matematiği kullanır. Gerçekleşme, pozisyon ve gerçekleşmiş broker maliyetleri ilgili broker kayıtlarına dayanır. Açık pozisyon metrikleri ile önizleme tahmini ayrı yetkidir. [Maliyet](../agentrader/bot/stop_costs.py) · [Portföy](../agentrader/bot/portfolio.py) · [Analitik](../agentrader/application/bot_analytics.py).

## Replay ve strateji performansı

Grafik replay, kaynak kimliği, olay sırası, tekrar ve namespace davranışını sınar. Grafik sinyali kapalı mum, doğrulanmış bağlam ve hesaplama hash’iyle çalışır. Shadow önizleme sentetik maliyet varsayımları kullanır. Üç strateji için genel OHLC backtest, gerçek intrabar fill sırası modeli ve performans/kârlılık kabulü açık kapsamdır. Yürütme taze mark ve broker kanıtını kullanır. Bir mumun iki seviyeye dokunması gerçekleşme kanıtı sağlamaz. [Replay](../agentrader/chart/chart_replay.py) · [Grafik stratejisi](../agentrader/integration/chart_strategy.py) · [Önizleme](../agentrader/integration/signal_previews.py).

## İşletim ve kapsam dışı yetenekler

Yerel wheel, kilitli Linux ortamı ve çevrimdışı kurulumla doğrulanır. Linux taslağında systemd servisleri, API/worker kimlik ayrımı, salt okunur durum erişimi ve nginx bulunur. VPS servis yaşam döngüsü, fiziksel cihaz etkileşimi ve gerçek broker davranışı ayrı kabul ister. Yerel grafik–bot entegrasyonu deterministik sözleşmelerle çalışır. LLM/AI entegrasyonu ilerideki aşamadır. [Dağıtım](../deploy/beta/README.md) · [Yol haritası](ROADMAP.md).

## Güncel demo işletimi

Google Compute Engine üzerinde özel IAP SSH erişimiyle çalışan tek VPS kuruldu. main push sonrası GitHub Actions temiz runner'da izole kabul ve paket üretir; OIDC/IAP üzerinden yalnız salt okunur demo dağıtılır. Kalıcı DB ve root-only ortam dosyaları release dışında korunur. Günlük yerel yedek ve beş dakikalık sağlık kaydı etkindir. Bu kurulum finansal yürütme veya müşteri genel internet yayını yetkisi değildir. [Dağıtım sözleşmesi](../deploy/github/README.md) · [Gerçek koşu kabulü](VERIFICATION_STATUS.md#github-otomatik-dağıtım-ilk-uçtan-uca-pass--3-aralık-2026).
