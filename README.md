# AgentTrader

AgentTrader, tek kullanıcının tek Binance hesabı için geliştirdiği yerel analiz ve işlem terminalidir. Binance USD‑M Futures Demo hedefinde SINGLE, yönlü GRID ve iki taraflı NEUTRAL planları, hesap ve emir izleme, koruma ve kurtarma akışları bulunur. Yerel grafik terminali mumlar, göstergeler, çizimler, alarmlar ve replay sunar. Grafik bağlamı plan önizlemesine aktarılabilir. Yürütme ayrı bir onay ve yetki zincirine bağlıdır.

React/TypeScript arayüzü Python HTTP API’sini kullanır. API, worker ve bağımsız guardian ayrı yaşam döngülerine sahiptir. SQLite, planların, emir kanıtının, rezervasyonların ve grafik durumunun kalıcılığını sağlar. Ayrıntılar [proje bağlamında](docs/PROJECT_CONTEXT.md).

## Yerel çalışma

Python 3.12+ ile depo kökünde:

```powershell
python -m pip install -e ".[web-test]"
python -m agentrader --help
python -m agentrader web --help
python -m agentrader web serve
```

Arayüz geliştirmede önce depo kökünden `python scripts/chart/generate_indicator_reference.py`, ardından `frontend` dizininde `npm ci` ve `npm run dev` çalıştırılır. Paketli arayüz için `npm run build` çıktısı `agentrader/web_assets` altına gider. Yerel kaynak ve belge bağlantılarını çevrimdışı denetlemek için `python scripts/maintenance/check_project_layout.py` kullanılır. Komutların kapsamı ve dağıtım girdileri [betik rehberinde](scripts/README.md) ve [Linux dağıtım taslağında](deploy/beta/README.md).

## Kabul ve teknik dokümantasyon

5, 6.1, 6.2 ve 6.3 bağımsız yerel PASS. 4.2 CONDITIONAL PASS. Resmî yerel yayın `LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING` durumundadır. Linux VPS, Binance Demo dış kabulü ve gerçek Binance kabulü açıktır. Finansal yürütme yetkisi kapalıdır. Sabit revizyon, testlerin kökeni ve takipler [doğrulama durumunda](docs/VERIFICATION_STATUS.md).

- [Belge dizini](docs/README.md)
- [Teknik geçmiş](docs/DEVELOPMENT_HISTORY.md)
- [Mimari kararlar ve invariantlar](docs/ARCHITECTURE_DECISIONS.md)
- [Yol haritası](docs/ROADMAP.md)
- [AI çalışma rehberi](AGENTS.md)
