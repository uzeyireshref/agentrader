# Yol haritası

## Kalıcı konsolidasyon

Her teslimde değişen alanın dosyalarını, klasörlerini ve mekanizmalarını gerçek tüketici, güncellik, ad, konum ve sorumluluk açısından incele. Aynı sonucu üreten yolları normal ve olumsuz senaryolarıyla karşılaştır. Gereksizliği doğrulanan kodu, testi, talimatı ve çıktıyı kaldır. Tekrar üretilebilir geçici kopyaları arşivleme. Benzersiz geliştirmeyi, kullanıcı verisini ve geçerli kabul kanıtını koru. Yeni dosyayı sorumluluğunu taşıyan bileşene yerleştir. Adını ve doğrudan tüketicilerini kontrol et. Taşıma veya silme sonrasında importları, belge bağlantılarını ve kabul girdilerini doğrula. Güncel kararı [kanonik kaynağında](README.md) güncelle, diğer belgelerden oraya bağlantı ver. Tarihsel kararları [Git geçmişinden](README.md#tarihsel-kayıtlar) oku.

## Güncel sıra

[53. turda](VERIFICATION_STATUS.md#53-tur--izleme-ve-onay) duraklatılmış izleme ve [davranış incelemesindeki](VERIFICATION_STATUS.md#davranış-incelemesi) dört başarısız kontrol yerelde düzeltildi. NEUTRAL kalan emri, yabancı emir ve yanlış sembol bulguları ile seçili inceleme dışındaki testlerin elle doğrulanması açık.

[57. tur koruma](VERIFICATION_STATUS.md#57-tur--koruma-ve-kota) ve [58. tur kota](VERIFICATION_STATUS.md#58-tur--kota-ve-izleme) düzeltmeleri için sırada ortak kaynak ve paket kabulü var. Yetkili yayın sonrası VPS'te kilitli ve hazır durumda boşta tüketimi ayrı ölç. İki ardışık Demo döngüsünde kapanış makbuzunu, rezervi, BTC izlemesini ve yeni girişe hazır olmayı doğrula. 56. tur kilidini ayrı yetki ve hesap kontrolü olmadan kaldırma.

[Konsolidasyon kabulü](VERIFICATION_STATUS.md#konsolidasyon-kabulü) tamamlandı ve kaynak yerel Git geçmişinde sabitlendi. Yayın öncesinde [açık kabulleri](VERIFICATION_STATUS.md#açık-kabuller) ve [ayrı koşuları](../scripts/README.md#test-keşfi-ve-ayrı-koşular) gözden geçir. [Paketleme](../deploy/github/README.md#yerel-paket-kabulü) ve dağıtım için yetki sınırlarını koru.

## Risk denetimi sonrasında web emri sadeleştirmesi

[Sekiz aşamalı planda](EMIR_SADELESTIRME.md) SINGLE için aşama 2 kabulü geçti. Aşama 1'in yeni onay ve kapanış sonucu gösterimini Demo ve Chrome'da doğrula. Kalan kabul geçince aşama 3'e dön.

## Uzun süreli Demo veya gerçek Binance öncesi

Kesintiye dayanıklı dağıtımı ilk uzun süreli Demo pozisyonundan ve gerçek hesap açılışından önce gözden geçir. Kısa Demo testinde açık pozisyonla manuel yeniden başlatma izni bu aşamalara taşınmaz. [Dağıtım kararı](ARCHITECTURE_DECISIONS.md#dağıtım-ve-oturum-devri)

## Dış takipler

GRID hücre açılışı, koruma ve kapanışı ile NEUTRAL dolum, azaltma, yenileme ve terminal mutabakatını ayrı doğrula. Teşhis kaydının [kabul kapsamını](ERROR_RECORDS.md), kesintisiz pilotu, sunucu dışı yedek ve restore deneyini açık tut. AI entegrasyonu için önce veri sözleşmesi, salt okunur yetki ve insan onayı sınırları değerlendirilecek. Bu takipler dış işlem izni vermez.
