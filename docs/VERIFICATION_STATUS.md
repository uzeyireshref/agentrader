# Doğrulama durumu

Finansal yürütme yetkisi kapalıdır. Resmî yerel yayın `LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING` durumundadır. Yerel bağımsız kabul, kilitli çalışma ortamı ve sentetik deneylerle ilgili karardır. Linux VPS, Binance Demo ve ayrı gerçek Binance kabulü izleyen kapılardır.

## Sabit zincir ve kabul kökeni

Aşağıdaki satırlar doğrudan ebeveyn zincirinde sıralıdır. Kanıt yolları eldeki yerel arşivi gösterir. `.tmp/` yeni klonda bulunmayabilir.

| Aşama | Karar ve sabit Git revizyonu | Kanonik kaynak / wheel SHA-256 | Kanıt |
| --- | --- | --- | --- |
| 4.2 | CONDITIONAL PASS. Yerel davranış doğrulandı, eski fill ve broker geçmişi koşulları açık. | 4.1–4.6 birleşik ebeveyn `351a8b600d69b44783c78feee878aca83f737a34` | `.tmp/52/5.2-dogrulama.md`, `.tmp/54d/5.4-D-uygulama.md` |
| 5 | Bağımsız yerel PASS. `11afab2b29484e79d8546cbdff5a755d67c56f21` | 1107 / `c76a17b21c07e4f22bf7ce4ca1167a016bcfdb4821412e4d23f5a43ae79b285c` | `.tmp/55r4/5.5-R4-nihai-kapanis.md`, `.tmp/55freeze/commit-ve-temiz-wheel-raporu.md` |
| 5.6 | Yerel yayın altyapısı ve kaynak sabitlemesi PASS. `c587a303eae4ad3282635992b583ffc28a1be065` | 1107 / `2f506aa113d793a586d6c3632b64ebbf9c84bd76ce5cd2c732995e6316d4f45a` | `.tmp/56freeze/5.6-sabit-revizyon-raporu.md` |
| 6.1 / 6.1.3 | Bağımsız yerel ve kaynak sabitlemesi PASS. `e5e739c24d64fed9b33a01ddb1544032e7a0607a` | 1109 / `4ece5a1af13608cdbcaefd3a7e9ee262c7fe882a4b616f1f18ef2545c285f144` | `.tmp/612r6/6.1.2-R6-bagimsiz-kapanis.md`, `.tmp/613/6.1.3-sabit-revizyon-raporu.md` |
| 6.2 / 6.2.3 R.1 | Bağımsız yerel ve kaynak sabitlemesi PASS. `6b7b59064c5f4808842776db2252d53aad27dfd1` | 1119 / `65d8654f39ac3d1731a03fd84ac2b27d5791accc9e717323d69d51ea56b12cc1` | `.tmp/finance-6.2.2-r10/6.2.2-r10-nihai-bagimsiz-kapanis.md`, `.tmp/623-r1/6.2.3-r1-sabit-revizyon-raporu.md` |
| 6.3 / 6.3.3 | Bağımsız yerel F-01–F-03 ve kaynak sabitlemesi PASS. `6d311d36715a159b4a64e61078a639f26b180b82` | 1122 / `a441d124e372dccb11496f33a195198c6a75c393e43b130d929c287aeed345b3` | `.tmp/strategy-6.3.2-r6/6.3.2-r6-bagimsiz-kabul.md`, `.tmp/633/6.3.3-sabit-revizyon-raporu.md` |

- 5.5 R.4 adayı Windows ve kilitli WSL’de ayrı ayrı **2206/2206**, reliability **306/306** ve güvenlik **83/83**. 5.6 sabit WSL tam **2210/2210** ve yayın/bakım **42/42**. 5.6 Windows tam koşusu önceki adayın kanıtıdır.
- 6.1 R.5 adayı iki ortamda **2224/2224**. R.6 iki ortamda **92/92** taze odaklı, ayrıca **120/120** finansal koruma. 6.2 R.9 adayı iki ortamda **2320/2320** tam ve **616/616** odaklı koştu. R.10 bu sonuçları kaynak, artefakt ve ortam eşleşmesiyle kullandı. 6.2.3 R.1 sabitlemesinde yayın/bakım **42/42**.
- Son tam Python **2420/2420** her platformda 6.3.2 R.5 adayında çalıştı. **2378** resmî test ve **42** bağımsız vaka içerir. R.6 her platformda **468/468** ve üç ek terminal vakası çalıştırdı. 6.3.3 temiz Git arşivinde Windows ve kilitli Ubuntu 24.04 WSL’de ayrı ayrı **513/513** taze odaklı sonuç var. Önceki tam, 311 reliability ve 557 frontend testleri eşleşen kanıt üzerinden yeniden kullanıldı.
- 6.3.3 arşivinde 46 binding ve 14 replay kaynak referansı, taze replay **36/36**, iki eş wheel, 23 kilitli runtime bağımlılığı, offline wheel kurulumu ve kaynak dışı CLI/API geçti. Resmî doğrulama 713 kaynak, 251 yayın girdisi ve wheel ile 224 ortak dosya kaydetti. Bozuk kanıt `SOURCE_EVIDENCE_STALE` ile reddedildi. Kanıtlar `.tmp/633/source-manifest.json`, `release-proof.json`, `installed.json`, `windows-hedefli.log` ve `wsl-hedefli.log` altında.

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
| AI entegrasyonu | [Yol haritası](ROADMAP.md). Tasarım hazırlığı 6.7, özellik çalışması 7. | Mevcut yürütme yetkisini genişletmez. |

6.3.3 kanonik kaynak envanteri SHA-256 `330f6bb8185854fd7768a4bb53cb8e7c45a7d3473ee571dc02ed51c99b760995`.

## 6.3.4 dokümantasyon konsolidasyonu

6.3.4 tamamlandı. Üretim kabul referansı `6d311d36715a159b4a64e61078a639f26b180b82` ve üstteki wheel bu revizyona aittir. Belge revizyonunun envanteri, 6.3.3’ün 1122 dosyalık arşiv kaydından ayrı tutulur. Yeni bir beta paketi üretildiğinde kök README dahil paket manifesti ve ilgili yayın kanıtları o paketin girdilerinden yeniden oluşturulur.

Sıradaki çalışma 6.4 Backend mimarisi uzmanlık denetimidir.
