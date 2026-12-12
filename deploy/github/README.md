# Salt okunur demo otomatik dağıtımı

## Dağıtımdan önce test kapsamını kontrol et

Uzun süreli Demo testi veya gerçek Binance için açık pozisyonla doğrudan yeniden başlatma uygulama. Oturum devri kanıtlanana kadar paketi beklet. [Üç dağıtım yolu](../../docs/ARCHITECTURE_DECISIONS.md#dağıtım-ve-oturum-devri)

Kabul matrisi: geçerli paket kabul; yanlış commit, finansal kapsam, bozuk hash,
manifest dışı dosya, traversal ve sembolik bağ ret. Finansal worker, guardian,
aktif oturum, belirsiz niyet, dolu kuyruk, HALT ve migration değişikliği otomatik
dağıtımı engeller. Sağlık başarısızsa araç eski salt okunur sürümü yalnız şema,
migration kayıtları, doğrulanmış backend ve bağımlılık kimliği eşleştiğinde
başlatır. Diğer durumlarda servisler operatör incelemesi için durur. Araç
veritabanlarını otomatik geri yüklemez.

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

`main` push'u öncesinde yayın kaynağı ve kabul edilen adayın eşitliğini denetle.
`[skip ci]` yalnız dokümantasyon değişikliklerine ayrılmıştır.

Offline sınır testi: `python3 deploy/github/test_deploy.py` (Linux).
Bu otomasyon yeni broker veya gerçek Binance kabulü yerine geçmez.

## Finansal servisler kilidi tutarken

Bot veya Guardian paylaşımlı kilit tutuyorsa araç paketi doğrular ve
`/opt/agentrader/pending-release.tgz` dosyasını atomik olarak değiştirir.
Yalnızca son doğrulanan paket saklanır. Araç servisleri durdurmaz, veritabanına
dokunmaz ve bekleyen paketi kendiliğinden etkinleştirmez. Etkinleştirme için
ayrı bir bakım işlemi gerekir. Eşzamanlı kurulum veya ikinci paket yazımı reddedilir.

GitHub Actions, `STAGED_NOT_ACTIVE` yanıtındaki commit ve SHA-256 değerlerini
denetler ve iş özetinde manuel etkinleştirme gerektiğini bildirir. Etkin sürümü
`readlink /opt/agentrader/current` ile kontrol edin.
