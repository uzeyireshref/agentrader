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

## Yerel paket kabulü

Linux üzerinde kilitli Python ortamında proje kökünden
`python -m unittest discover -s deploy/github -p test_deploy.py` çalıştır.
[Derleme](build.sh) bağımlılıkları bir kez indirir. Testler ve paket aynı
wheel dosyalarını kullanır. Test ve paketleme süreçlerinde yalnız yerel ağ
arayüzü açıktır. İlk bağımlılık indirme aşaması ağ gerektirir.

[Paketleyici](package.py) yerel kabul raporunu doğrular. İki temiz dizinde
aynı kaynak özetleri ve commit zamanı ile wheel üretir. Farklı wheel,
eksik veya fazla bağımlılık ve paket kökündeki beklenmeyen dosya yayını
durdurur. Kilit ad ve sürümü belirler. Bağımlılıkların kökeni için ayrıca
[onaylı SHA-256 kayıtlarını](../beta/README.md#linux-wheel-kaynağı-ve-yeniden-üretim)
karşılaştır. Geçici derleme dizinleri çıkışta temizlenir. İş akışına
yalnız `release.tgz` aktarılır. Bu kabul finansal yürütmeyi açmaz.

## Finansal servisler kilidi tutarken

Bot veya Guardian paylaşımlı kilit tutuyorsa araç paketi doğrular ve
`/opt/agentrader/pending-release.tgz` dosyasını atomik olarak değiştirir.
Yalnızca son doğrulanan paket saklanır. Araç servisleri durdurmaz, veritabanına
dokunmaz ve bekleyen paketi kendiliğinden etkinleştirmez. Etkinleştirme için
ayrı bir bakım işlemi gerekir. Eşzamanlı kurulum veya ikinci paket yazımı reddedilir.

Açık oturumla yetkili bakımda önce API kabulünü durdurup kuyruğun boşaldığını doğrulayın.
İşçiyi tek başına durdurmak Guardian devrini ve kalıcı giriş kilidini tetikleyebilir.
İşler bitince önce Guardian’ı, ardından işçiyi durdurun. Dönüşte işçinin yürütme
kilidini aldığını, ardından Guardian’ın ARMED olduğunu ve oturumların güncel
izlendiğini doğrulayın. Yeni kilidi otomatik kaldırmayın.

GitHub Actions, `STAGED_NOT_ACTIVE` yanıtındaki commit ve SHA-256 değerlerini
denetler ve iş özetinde manuel etkinleştirme gerektiğini bildirir. Etkin sürümü
`readlink /opt/agentrader/current` ile kontrol edin.
