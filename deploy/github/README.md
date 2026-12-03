# Salt okunur demo otomatik dağıtımı

Kabul matrisi: geçerli paket kabul; yanlış commit, finansal kapsam, bozuk hash,
manifest dışı dosya, traversal ve sembolik bağ ret. Finansal worker, guardian,
aktif oturum, belirsiz niyet, dolu kuyruk ve migration değişikliği otomatik
dağıtımı engeller. Sağlık başarısızsa servisler durur; veritabanı otomatik geri
alınmaz. Eski release ve yedek korunur, operatör incelemesi gerekir.

`main` push veya main üzerinde workflow_dispatch → izole yerel kabul → aynı
girdilerle iki wheel → hash manifestli paket → GitHub artifact → OIDC/IAP →
özel deploy kullanıcısı → yedek → kontrollü duruş → release seçimi → sağlık.
Build işi cloud kimliği almaz. Deploy işi build başarılı olmadan başlamaz.
PR ve fork olayları bu workflow'u tetiklemez. Google trust numeric repo/owner
ve main koşuluna bağlıdır. SSH host anahtarı sabittir. Binance anahtarları
GitHub'da tutulmaz. Demo SSH anahtarı GitHub environment secret olarak saklanır.

Sunucudaki `/usr/local/sbin/agentrader-deploy` root sahipliğindedir. Workflow
bu script'i güncellemez; değişiklikleri ayrıca kurulur. Uygulama release'leri
root sahipliğinde, kalıcı veriler ve `/etc/agentrader` ayrı kalır.

Offline sınır testi: `python3 deploy/github/test_deploy.py` (Linux).
Bu otomasyon yeni broker veya gerçek Binance kabulü yerine geçmez.
