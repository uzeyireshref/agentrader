# Yol haritası

## Kalıcı konsolidasyon

Her teslimde değişen alanın dosyalarını, klasörlerini ve mekanizmalarını gerçek tüketici, güncellik, ad, konum ve sorumluluk açısından incele. Aynı sonucu üreten yolları normal ve olumsuz senaryolarıyla karşılaştır. Gereksizliği doğrulanan kodu, testi, talimatı ve çıktıyı kaldır. Tekrar üretilebilir geçici kopyaları arşivleme. Benzersiz geliştirmeyi, kullanıcı verisini ve geçerli kabul kanıtını koru. Yeni dosyayı sorumluluğunu taşıyan bileşene yerleştir. Adını ve doğrudan tüketicilerini kontrol et. Taşıma veya silme sonrasında importları, belge bağlantılarını ve kabul girdilerini doğrula. Güncel kararı [kanonik kaynağında](README.md) güncelle, diğer belgelerden oraya bağlantı ver. Tarihsel kararları [Git geçmişinden](README.md#tarihsel-kayıtlar) oku.

## Güncel sıra

**Önce risk motorunu kapsamlı denetle.** 43. tur kararı gereği diğer emir sadeleştirme aşamalarını beklet. Yerel deneyde yeniden üretilen [tek girişte altı değerlendirmeyi](VERIFICATION_STATUS.md#risk-motoru-denetim-girdisi) başlangıç ölçümü olarak kullan. Önizleme, rezerv ve son gönderim kararlarının girdilerini, tazeliğini, maliyetini ve hata davranışlarını SINGLE, GRID ve NEUTRAL için karşılaştır. Denetim açık.

**Ayrı görev — SINGLE çevrimdışı kapanış.** [Worker zamanlaması ve mutabakat](VERIFICATION_STATUS.md#single-çevrimdışı-kapanış-gecikmesi) için ilk UNKNOWN ile aynı komutun APPLIED sonucu arasını ölç. Tarayıcı kapalıyken 10 saniyelik sınırda kesinleşmeyi, yeniden yüklemede doğru makbuzu ve mükerrer gönderim olmadığını doğrula. Bu sorun risk değerlendirme sayısıyla açıklanmış değil.

[Konsolidasyon kabulü](VERIFICATION_STATUS.md#konsolidasyon-kabulü) tamamlandı ve kaynak yerel Git geçmişinde sabitlendi. Yayın öncesinde [açık kabulleri](VERIFICATION_STATUS.md#açık-kabuller) ve [ayrı koşuları](../scripts/README.md#test-keşfi-ve-ayrı-koşular) gözden geçir. [Paketleme](../deploy/github/README.md#yerel-paket-kabulü) ve dağıtım için yetki sınırlarını koru.

## Risk denetimi sonrasında web emri sadeleştirmesi

[Sekiz aşamalı planda](EMIR_SADELESTIRME.md) SINGLE için aşama 2 kabulü geçti. Aşama 1'in yeni onay ve kapanış sonucu gösterimini Demo ve Chrome'da doğrula. Kalan kabul geçince aşama 3'e dön.

## Uzun süreli Demo veya gerçek Binance öncesi

Kesintiye dayanıklı dağıtımı ilk uzun süreli Demo pozisyonundan ve gerçek hesap açılışından önce gözden geçir. Kısa Demo testinde açık pozisyonla manuel yeniden başlatma izni bu aşamalara taşınmaz. [Dağıtım kararı](ARCHITECTURE_DECISIONS.md#dağıtım-ve-oturum-devri)

## Dış takipler

GRID hücre açılışı, koruma ve kapanışı ile NEUTRAL dolum, azaltma, yenileme ve terminal mutabakatını ayrı doğrula. Teşhis kaydının [kabul kapsamını](ERROR_RECORDS.md), kesintisiz pilotu, sunucu dışı yedek ve restore deneyini açık tut. AI entegrasyonu için önce veri sözleşmesi, salt okunur yetki ve insan onayı sınırları değerlendirilecek. Bu takipler dış işlem izni vermez.
