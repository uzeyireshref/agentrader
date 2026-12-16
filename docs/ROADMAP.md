# Yol haritası

## Kalıcı konsolidasyon

Her teslimde değişen alanın dosyalarını, klasörlerini ve mekanizmalarını gerçek tüketici, güncellik, ad, konum ve sorumluluk açısından incele. Aynı sonucu üreten yolları normal ve olumsuz senaryolarıyla karşılaştır. Gereksizliği doğrulanan kodu, testi, talimatı ve çıktıyı kaldır. Tekrar üretilebilir geçici kopyaları arşivleme. Benzersiz geliştirmeyi, kullanıcı verisini ve geçerli kabul kanıtını koru. Yeni dosyayı sorumluluğunu taşıyan bileşene yerleştir. Adını ve doğrudan tüketicilerini kontrol et. Taşıma veya silme sonrasında importları, belge bağlantılarını ve kabul girdilerini doğrula. Güncel kararı [kanonik kaynağında](README.md) güncelle, diğer belgelerden oraya bağlantı ver. Tarihsel kararları [Git geçmişinden](README.md#tarihsel-kayıtlar) oku.

## Güncel sıra

[53. turda](VERIFICATION_STATUS.md#53-tur--izleme-ve-onay) duraklatılmış izleme ve [davranış incelemesindeki](VERIFICATION_STATUS.md#davranış-incelemesi) dört başarısız kontrol yerelde düzeltildi. NEUTRAL kalan emri, yabancı emir ve yanlış sembol bulguları ile seçili inceleme dışındaki testlerin elle doğrulanması açık.

[64. turda](VERIFICATION_STATUS.md#64-tur--limit-fiyatı) SINGLE fiyat politikası yerelde sınandı. Yönetim ve fiyat düzeltmeleri için [dış kabul](#risk-denetimi-sonrasında-web-emri-sadeleştirmesi) açık.

[Konsolidasyon kabulü](VERIFICATION_STATUS.md#konsolidasyon-kabulü) tamamlandı ve kaynak yerel Git geçmişinde sabitlendi. Yayın öncesinde [açık kabulleri](VERIFICATION_STATUS.md#açık-kabuller) ve [ayrı koşuları](../scripts/README.md#test-keşfi-ve-ayrı-koşular) gözden geçir. [Paketleme](../deploy/github/README.md#yerel-paket-kabulü) ve dağıtım için yetki sınırlarını koru.

## Risk denetimi sonrasında web emri sadeleştirmesi

[Sekiz aşamalı planda](EMIR_SADELESTIRME.md) SINGLE için aşama 1 ve 2 kabulü geçti. Aşama 3'te sonraki yayınla Chrome Demo'da açık fiyatlı uzak GTC emrinin kimliğini, gerçekleşen miktarı, iptal sonrası kalanı ve rezervi doğrula. Dolum olursa koruma ve kapanış kanıtı gerekir. Taslak ve oturum sembolleri farklıyken yönetim kapsamını tekrar doğrula. Ardından aşama 4'ün açık portföy ve teminat örneklerine dön.

## Uzun süreli Demo veya gerçek Binance öncesi

Kesintiye dayanıklı dağıtımı ilk uzun süreli Demo pozisyonundan ve gerçek hesap açılışından önce gözden geçir. Kısa Demo testinde açık pozisyonla manuel yeniden başlatma izni bu aşamalara taşınmaz. [Dağıtım kararı](ARCHITECTURE_DECISIONS.md#dağıtım-ve-oturum-devri)

## Dış takipler

GRID hücre açılışı, koruma ve kapanışı ile NEUTRAL dolum, azaltma, yenileme ve terminal mutabakatını ayrı doğrula. Teşhis kaydının [kabul kapsamını](ERROR_RECORDS.md), kesintisiz pilotu, sunucu dışı yedek ve restore deneyini açık tut. AI entegrasyonu için önce veri sözleşmesi, salt okunur yetki ve insan onayı sınırları değerlendirilecek. Bu takipler dış işlem izni vermez.
