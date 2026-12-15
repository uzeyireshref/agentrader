# AgentTrader

AgentTrader, tek kullanıcının tek Binance hesabı için geliştirdiği yerel analiz ve işlem terminalidir. Binance USD‑M Futures Demo hedefinde SINGLE, yönlü GRID ve iki taraflı NEUTRAL planları, hesap ve emir izleme, koruma ve kurtarma akışları bulunur. Yerel grafik terminali mumlar, göstergeler, çizimler, alarmlar ve replay sunar. Grafik bağlamı plan önizlemesine aktarılabilir. Yürütme ayrı bir onay ve yetki zincirine bağlıdır.

React/TypeScript arayüzü Python HTTP API’sini kullanır. API, worker ve bağımsız guardian ayrı yaşam döngülerine sahiptir. SQLite, planların, emir kanıtının, rezervasyonların ve grafik durumunun kalıcılığını sağlar. Ayrıntılar [proje bağlamında](docs/PROJECT_CONTEXT.md).

## Nereden başlamalı?

1. [Yol haritası](docs/ROADMAP.md) görev sırasını, [açık kabuller](docs/VERIFICATION_STATUS.md#açık-kabuller) doğrulanmamış davranışları gösterir. Yerel kontroller finansal işlem yetkisi vermez.
2. [Bileşen haritasından](docs/PROJECT_CONTEXT.md#bileşenler-ve-durum-sahipliği) ilgili kodu ve durumun sahibini bul. Ajanlar [çalışma rehberini](AGENTS.md) izler.
3. [Betik rehberinden](scripts/README.md#yerel-kontrol-seçimi) değişikliğe uygun kabulü seç. Alan belgeleri ve kararlar [belge dizininde](docs/README.md).

## Yerel çalışma

Geliştirme ortamı Windows ve Ubuntu 24.04 WSL. Python 3.12, Node 24.21.0 ve npm 11.19.0 ile çalış. Bağımlılık sürümleri için [Linux kilidini](deploy/beta/requirements-linux.lock), [arayüz kilidini](frontend/package-lock.json) ve [derleme adımlarını](deploy/github/build.sh) izle. Deneylerde kişisel ayarları ve gerçek veritabanlarını içermeyen ayrı bir kopya kullan.

Kurulu ortamda proje kökünden giriş noktalarını ve yerel bağlantıları kontrol et.

```sh
python -m agentrader --help
python -m agentrader web --help
python scripts/maintenance/check_project_layout.py
```

Arayüz için kökten `python scripts/chart/generate_indicator_reference.py`, ardından `frontend` dizininde `npm ci` ve `npm run dev` çalıştır. `npm run build` paketli arayüzü `agentrader/web_assets` altına yazar.

[Dağıtım iş akışı](.github/workflows/deploy-demo.yml) main dalına push ile tetiklenir. Yerel kabul, kaynak sabitlemesi ve dağıtım ayrı adımlardır.
