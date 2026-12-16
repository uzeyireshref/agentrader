# Yol haritası

## Kalıcı konsolidasyon

Her teslimde değişen alanın dosyalarını, klasörlerini ve mekanizmalarını gerçek tüketici, güncellik, ad, konum ve sorumluluk açısından incele. Aynı sonucu üreten yolları normal ve olumsuz senaryolarıyla karşılaştır. Gereksizliği doğrulanan kodu, testi, talimatı ve çıktıyı kaldır. Tekrar üretilebilir geçici kopyaları arşivleme. Benzersiz geliştirmeyi, kullanıcı verisini ve geçerli kabul kanıtını koru. Yeni dosyayı sorumluluğunu taşıyan bileşene yerleştir. Adını ve doğrudan tüketicilerini kontrol et. Taşıma veya silme sonrasında importları, belge bağlantılarını ve kabul girdilerini doğrula. Güncel kararı [kanonik kaynağında](README.md) güncelle, diğer belgelerden oraya bağlantı ver. Tarihsel kararları [Git geçmişinden](README.md#tarihsel-kayıtlar) oku.

## Güncel sıra

[53. turda](VERIFICATION_STATUS.md#53-tur--izleme-ve-onay) duraklatılmış izleme ve [davranış incelemesindeki](VERIFICATION_STATUS.md#davranış-incelemesi) dört başarısız kontrol yerelde düzeltildi. NEUTRAL kalan emri, yabancı emir ve yanlış sembol bulguları ile seçili inceleme dışındaki testlerin elle doğrulanması açık.

[65. turda](VERIFICATION_STATUS.md#65-tur--gtc-ve-iptal) uzak GTC ve yönetim kapsamı Demo kabulünü geçti. [67. turda](VERIFICATION_STATUS.md#67-tur--rezerv-reddi) SINGLE portföy ve rezerv reddi yerelde doğrulandı.

[Konsolidasyon kabulü](VERIFICATION_STATUS.md#konsolidasyon-kabulü) tamamlandı ve kaynak yerel Git geçmişinde sabitlendi. Yayın öncesinde [açık kabulleri](VERIFICATION_STATUS.md#açık-kabuller) ve [ayrı koşuları](../scripts/README.md#test-keşfi-ve-ayrı-koşular) gözden geçir. [Paketleme](../deploy/github/README.md#yerel-paket-kabulü) ve dağıtım için yetki sınırlarını koru.

## Risk denetimi sonrasında web emri sadeleştirmesi

[Sekiz aşamalı planda](EMIR_SADELESTIRME.md) SINGLE için ilk üç aşamanın hedeflenen kabulleri ve aşama 4 yerel kabulü geçti. [Aşama 5](VERIFICATION_STATUS.md#70-tur--kilitte-geç-dolum) için yerel kabul geçti. [71. tur](VERIFICATION_STATUS.md#71-tur--stop-yenilemesi) ile aşama 6 SINGLE yerel kabulü geçti. Aşama 7'de [stop yenileme ve alt emir kapanışı](VERIFICATION_STATUS.md#72-tur--stop-testleri) denetlendi. [Manuel kapanış](VERIFICATION_STATUS.md#73-tur--manuel-kapanış-testleri) ile seçili SINGLE test denetimi geçti. [Aşama 8 yerel deneyleri](VERIFICATION_STATUS.md#74-tur--işçi-devri) çalışan işçiyle geçti. [75. turda](VERIFICATION_STATUS.md#75-tur--işçi-durduğunda-kapanış-kaydı) işçi kapalıyken kapanış kaydı ve iki karma hesap ekranı geçti. [76. turda](VERIFICATION_STATUS.md#76-tur--iptal-günlüğü) paket geçti. API, eski iptal günlüğü ve iki MARKET kapanışı doğrulandı. Kalıcı düzeltmenin kabul ve yayınından sonra tek GTC iptalini, iki kimlik kaydını ve sağlık durumunu doğrula. Sonraki yayında 65. turun seçili emir iptal nedenini eski kayıttan Chrome'da doğrula.

## Uzun süreli Demo veya gerçek Binance öncesi

Kesintiye dayanıklı dağıtımı ilk uzun süreli Demo pozisyonundan ve gerçek hesap açılışından önce gözden geçir. Kısa Demo testinde açık pozisyonla manuel yeniden başlatma izni bu aşamalara taşınmaz. [Dağıtım kararı](ARCHITECTURE_DECISIONS.md#dağıtım-ve-oturum-devri)

## Dış takipler

GRID hücre açılışı, koruma ve kapanışı ile NEUTRAL dolum, azaltma, yenileme ve terminal mutabakatını ayrı doğrula. Teşhis kaydının [kabul kapsamını](ERROR_RECORDS.md), kesintisiz pilotu, sunucu dışı yedek ve restore deneyini açık tut. AI entegrasyonu için önce veri sözleşmesi, salt okunur yetki ve insan onayı sınırları değerlendirilecek. Bu takipler dış işlem izni vermez.
