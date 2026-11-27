# SINGLE emir kanıtı doğrulama matrisi

Sahiplik kontrolü ve son gönderim kontrolü aynı finansal alan karşılaştırmasını kullanır. Normal emirlerde tekil kaynak `order`, açık liste `openOrders`; stop ve hedefte kaynaklar `algoOrder` ve `openAlgoOrders` olur. Aşağıdaki gösterim her iki uç için geçerlidir. N normal emir veya normal alt emir, A ise koşullu stop veya hedeftir.

| Finansal anlam | Emir | Tekil ve liste alanları | Normalizasyon | Gerekli kanıt ve karara etkisi |
|---|---|---|---|---|
| Borsa ve istemci kimliği | N / A | orderId, clientOrderId / algoId, clientAlgoId | Pozitif tamsayı ve tam metin | Zorunlu. Başka emri sahiplenmeyi engeller. |
| Ürün ve yön | N, A | symbol, side, positionSide | Tam metin | Zorunlu. Sembol, işlem yönü ve pozisyon bacağı eşleşir. |
| Durum | N / A | status / algoStatus | Tam metin | Zorunlu. Etkin emrin listede tek karşılığı gerekir. Terminal emir listede görünürse karar bekler. |
| Yürütme türü | N / A | type, origType / type veya orderType, algoType | Tür takma adları tek değere indirilir | Tür ve A ailesi zorunlu. Bildirilen orijinal tür ayrıca karşılaştırılır. |
| Büyüklük | N / A | origQty / quantity; miktar gösterimi qty | Sonlu negatif olmayan ondalık | Normal emirde başlangıç miktarı zorunlu. Miktarlı koruma miktar ister. Tüm pozisyon koruması açık closePosition kanıtı ister. |
| Gerçekleşme ve bakiye | N | executedQty, remainingQty | Ondalık; kalan = origQty − executedQty | Gerçekleşme zorunlu. Bildirilen kalan hesapla uyuşmalıdır. Kalan pozisyon ayrıca pozisyon ve işlem geçmişiyle doğrulanır. |
| Kümülatif büyüklük ve değer | N, bildirildiğinde A | cumQty, cumBase, cumQuote, baseQty, quoteQty | Ondalık, her birim ayrı | Bildirilen tutarlar karşılaştırılır. İşlem geçmişi sahiplik hesabına ayrıca girer. |
| Fiyat ve görünür miktar | N, A | price, avgPrice, icebergQty | Ondalık | LIMIT fiyatı zorunlu. Ortalama gerçekleşme ve görünür miktar bildirildiğinde karşılaştırılır. |
| Tetik eşiği ve referansı | A; bildirildiğinde N | triggerPrice, workingType, stopPrice | Fiyat ondalık, yöntem tam metin | Stop ve hedef için triggerPrice ve workingType zorunlu. |
| Risk azaltma ve kapanış | N, A | reduceOnly, closePosition | Boolean veya büyük/küçük harften bağımsız true/false metni | Miktarlı BOTH koruması reduceOnly gerektirir. Çıkış niyeti ve etkin koruma ayrıca kayıtlı parametrelerle denetlenir. |
| Tetik koruması ve hareketli tetik parametreleri | Bildiren emir | priceProtect, activatePrice/activationPrice, callbackRate/priceRate | Boolean veya ondalık | Bildirilen koşul, fiyat veya oran farkı gönderimi engeller. |
| Alt emir ve gerçekleşmesi | A | actualOrderId, triggerTime, actualPrice, actualQty | Tamsayı kimlik/zaman ve ondalık değerler | Açıkça bildirilen boş alt kimlik ve sıfır, tetiklenmemiş emir gösterimleridir. Pozitif kimlik ayrı normal emir sorgusu ve işlem kanıtı gerektirir. |
| Geçerlilik süresi | N, A | timeInForce, goodTillDate | Tam metin, tamsayı zaman | LIMIT için süre türü, GTD için bitiş zorunlu. |
| Fiyat seçimi ve kendi emriyle eşleşme | N, A | priceMatch, selfTradePreventionMode | Tam metin | Bildirilen yürütme politikasındaki fark gönderimi engeller. |

Zorunlu değer iki tarafta da bulunmalıdır. İsteğe bağlı bir finansal alan yalnız bir tarafta varsa eşdeğerliğin kanıtlanması gerekir. Tablodaki takma adlar ve normal emrin hesaplanabilir kalanı bu eşdeğerliği sağlar. İki tarafta da bulunmayan isteğe bağlı alan finansal yetki sağlamaz. Güncelleme ve gözlem zamanları karşılaştırmaya girmez.

Son kontrolde tekil kayıt yeniden okunur, sahiplik kontrolündeki kayıtla karşılaştırılır ve açık liste yeniden alınır. Okuma hatası veya sorgular arasında durum değişimi o turdaki gönderimi durdurur. Sonraki tur güncel kanıtı baştan değerlendirir. Broker son okumadan sonra da değişebilir.

## 4.4.19 veri sözleşmesi

Yerel USD-M SDK model kaydında hem `query_algo_order_response` hem de `current_all_algo_open_orders_response_inner` için `algoId` tamsayıdır. `quantity` ve `triggerPrice` metindir. AgentTrader REST taşıyıcısı yanıtı `json.load` ile ayrıştırır. Rakam metniyle verilen kimlik ve `qty` takma adı, SINGLE kanıt okuyucusunun yerel uyumluluk biçimleridir. Bu biçimlerin borsadan geldiğine dair canlı gözlem yoktur.

Ondalık okuyucu ASCII rakamları, isteğe bağlı eksi işareti, rakam içeren kesir ve ondalık üs kabul eder. Değer sonlu ve negatif olmayan bir sayı olmalıdır. Normal başlangıç miktarı, miktarlı koruma büyüklüğü ve stop/hedef tetik fiyatı pozitiftir. Alt çizgi, boşluk, Unicode rakamı, boolean ve sonlu olmayan değer kanıtı geçersiz kılar. Kimlikler pozitif ASCII tamsayıya, mantıksal alanlar açık boolean değerine çevrilir. Alt emir kimliği için tablodaki tetiklenmemiş emir gösterimleri geçerlidir. Tüm pozisyonu kapatan koruma açık `closePosition=true` ister. Miktarlı koruma, eksik `closePosition` alanından tüm pozisyonu kapatma yetkisi edinemez.

## Karar tüketicileri

| Tüketici | Kararda kullanılan kanıt ve tür | Eksiklik, çelişki ve karar |
|---|---|---|
| Giriş, kademeli hedef ve azaltıcı çıkış | Normalleştirilmiş normal emir. Kimlik tamsayı, tür/yön/durum metin, ilk ve gerçekleşen miktar ondalık, azaltma bayrağı boolean. | Kayıtlı niyet ve gerçekleşmeler uyuşmalıdır. BOTH azaltıcı çıkışta açık azaltma kanıtı gerekir. Eksik veya çelişkili kanıt yeniden gönderimi durdurur. |
| Aktif miktarlı stop ve stop değişimi | Normalleştirilmiş algo kimliği, miktar, tetik, referans fiyat türü, yön ve azaltma bayrağı. | Aktif stop plan ve geçmiş kimlikle eşleşmeden hedef onarımı veya önceki stopun kaldırılması ilerlemez. |
| Tüm pozisyon stopu ve hedef | Normalleştirilmiş kimlik, tür, durum, tetik, referans, kapanış bayrağı ve alt kimlik. | Açık kapanış kanıtı ve kayıtlı niyet gerekir. Terminal koruma ve pozitif alt kimlik ayrıca gerçekleşme incelemesine girer. |
| Pozisyon ve hesap sahipliği | Normal ve koşullu emirlerin karar alanları, ilişkili normal alt emirler, pozisyon ve işlem geçmişi. | Tekil kayıt ve açık liste uyuşmazsa sahiplik onaylanmaz. Pozisyon ve rezervasyon doğrulaması ayrıca uygulanır. |
| Gönderim öncesi yeniden okuma | Aynı alan kurallarıyla önceki tekil kanıt, taze tekil kanıt ve taze açık liste. | Okuma hatası, biçim hatası, değişen finansal anlam veya eksik zorunlu alan o turdaki gönderimi durdurur. Sonraki yönetim turu güncel veriden başlar. |

Karar görünümü kimlik ve bayrakları türlerine çevirir, miktar ve fiyatları Decimal ile doğrular. Günlük gözlem özeti ve kalıcı broker yanıtı tekil okumanın ham içeriğini kullanır. Tarihsel kimlik ile güncel kimliğin karşılaştırılmasında aynı tamsayı kuralı uygulanır.
