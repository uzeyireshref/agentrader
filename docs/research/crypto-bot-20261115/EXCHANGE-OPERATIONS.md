# USD-M REST işlem envanteri

95 işlem için güncel adaptör izinleri ve kaynak referansları. Kaynakta adresin bulunması komuttan uçtan uca kabulü kanıtlamaz. Aynı adresin GET ve POST işlemleri ayrı satırlardadır.

| Kimlik | İşlem | Yöntem ve yol | Adaptör | Kaynak referansı |
|---|---|---|---|---|
| UM-018 | Hesap özeti V2 | GET /fapi/v2/account | İzinli | agentrader/shared/query_routes.py#13 |
| UM-019 | Hesap özeti V3 | GET /fapi/v3/account | İzinli | agentrader/__main__.py#35, agentrader/acceptance/demo_readiness.py#40, agentrader/application/bot_analytics.py#14 |
| UM-020 | Bakiye V2 | GET /fapi/v2/balance | İzinli | agentrader/shared/query_routes.py#15 |
| UM-021 | Bakiye V3 | GET /fapi/v3/balance | İzinli | agentrader/shared/query_routes.py#16 |
| UM-022 | Hesap yapılandırması | GET /fapi/v1/accountConfig | İzinli | agentrader/__main__.py#36, agentrader/acceptance/demo_readiness.py#37, agentrader/application/bot_analytics.py#14 |
| UM-023 | İşlem kısıtları ve sayısal kurallar | GET /fapi/v1/apiTradingStatus | İzinli | agentrader/shared/query_routes.py#24 |
| UM-024 | BNB komisyon indirimi durumunu oku | GET /fapi/v1/feeBurn | İzinli | agentrader/bot/account_commands.py#35, agentrader/shared/query_routes.py#20 |
| UM-025 | BNB komisyon indirimi tercihini değiştir | POST /fapi/v1/feeBurn | İzinli | agentrader/bot/account_commands.py#35, agentrader/shared/query_routes.py#20 |
| UM-026 | Çoklu varlık modunu oku | GET /fapi/v1/multiAssetsMargin | İzinli | agentrader/bot/account_commands.py#34, agentrader/shared/query_routes.py#19 |
| UM-027 | Hedge veya one-way modunu oku | GET /fapi/v1/positionSide/dual | İzinli | agentrader/__main__.py#38, agentrader/acceptance/demo_readiness.py#37, agentrader/bot/account_commands.py#33 |
| UM-028 | Emir geçmişi indirme işini başlat | GET /fapi/v1/order/asyn | İzinli | agentrader/shared/query_routes.py#81 |
| UM-029 | Gerçekleşme geçmişi indirme işini başlat | GET /fapi/v1/trade/asyn | İzinli | agentrader/shared/query_routes.py#81 |
| UM-030 | Gelir geçmişi indirme işini başlat | GET /fapi/v1/income/asyn | İzinli | agentrader/shared/query_routes.py#81 |
| UM-031 | Emir geçmişi indirme bağlantısını sorgula | GET /fapi/v1/order/asyn/id | İzinli | İşlem referansı bulunamadı |
| UM-032 | Gerçekleşme geçmişi indirme bağlantısını sorgula | GET /fapi/v1/trade/asyn/id | İzinli | İşlem referansı bulunamadı |
| UM-033 | Gelir geçmişi indirme bağlantısını sorgula | GET /fapi/v1/income/asyn/id | İzinli | İşlem referansı bulunamadı |
| UM-034 | Gelir ve komisyon kayıtları | GET /fapi/v1/income | İzinli | agentrader/bot/history.py#429, agentrader/shared/query_routes.py#79 |
| UM-035 | Kaldıraç ve bakım marjı basamakları | GET /fapi/v1/leverageBracket | İzinli | agentrader/application/bot_analytics.py#15, agentrader/application/bot_engine.py#334, agentrader/bot/account_commands.py#199 |
| UM-036 | Kullanıcı istek limitlerini oku | GET /fapi/v1/rateLimit/order | İzinli | agentrader/shared/query_routes.py#17 |
| UM-037 | Sembolün kaldıraç ve teminat ayarları | GET /fapi/v1/symbolConfig | İzinli | agentrader/application/bot_analytics.py#15, agentrader/application/bot_engine.py#177, agentrader/bot/account_commands.py#109 |
| UM-038 | Kullanıcı komisyon oranları | GET /fapi/v1/commissionRate | İzinli | agentrader/shared/query_routes.py#25 |
| UM-082 | Çoklu varlık modunu değiştir | POST /fapi/v1/multiAssetsMargin | İzinli | agentrader/bot/account_commands.py#34, agentrader/shared/query_routes.py#19 |
| UM-083 | Hedge veya one-way modunu değiştir | POST /fapi/v1/positionSide/dual | İzinli | agentrader/__main__.py#38, agentrader/acceptance/demo_readiness.py#37, agentrader/bot/account_commands.py#33 |
| UM-084 | Hesabın gerçekleşmiş işlemlerini oku | GET /fapi/v1/userTrades | İzinli | agentrader/application/terminal_recovery.py#165, agentrader/bot/history.py#216, agentrader/shared/query_routes.py#78 |
| UM-085 | Normal emir geçmişi | GET /fapi/v1/allOrders | İzinli | agentrader/application/terminal_recovery.py#165, agentrader/shared/query_routes.py#78 |
| UM-086 | Normal emirler için zamanlayıcılı iptal | POST /fapi/v1/countdownCancelAll | İzinli | agentrader/bot/cancel_timers.py#15 |
| UM-087 | Koşullu emir sorgula | GET /fapi/v1/algoOrder | İzinli | agentrader/application/bot_engine.py#385, agentrader/application/bot_worker.py#533, agentrader/application/operations.py#23 |
| UM-088 | Koşullu emir oluştur | POST /fapi/v1/algoOrder | İzinli | agentrader/application/bot_engine.py#385, agentrader/application/bot_worker.py#533, agentrader/application/operations.py#23 |
| UM-089 | Tek koşullu emri iptal et | DELETE /fapi/v1/algoOrder | İzinli | agentrader/application/bot_engine.py#385, agentrader/application/bot_worker.py#533, agentrader/application/operations.py#23 |
| UM-090 | Sembolde tüm koşullu emirleri iptal et | DELETE /fapi/v1/algoOpenOrders | İzin listesinde yok | İşlem referansı bulunamadı |
| UM-091 | Sembolde tüm normal emirleri iptal et | DELETE /fapi/v1/allOpenOrders | İzin listesinde yok | İşlem referansı bulunamadı |
| UM-092 | Birden fazla limit emri değiştir | PUT /fapi/v1/batchOrders | İzinli | agentrader/bot/batch_cancel.py#75, agentrader/bot/batch_create.py#136, agentrader/bot/batch_create.py#138 |
| UM-093 | Birden fazla emir oluştur | POST /fapi/v1/batchOrders | İzinli | agentrader/bot/batch_cancel.py#75, agentrader/bot/batch_create.py#136, agentrader/bot/batch_create.py#138 |
| UM-094 | Birden fazla normal emri iptal et | DELETE /fapi/v1/batchOrders | İzinli | agentrader/bot/batch_cancel.py#75, agentrader/bot/batch_create.py#136, agentrader/bot/batch_create.py#138 |
| UM-095 | Normal emir sorgula | GET /fapi/v1/order | İzinli | agentrader/application/operations.py#94, agentrader/application/operations.py#94, agentrader/application/operations.py#108 |
| UM-096 | Limit emir fiyatı veya miktarı değiştir | PUT /fapi/v1/order | İzinli | agentrader/application/operations.py#94, agentrader/application/operations.py#94, agentrader/application/operations.py#108 |
| UM-097 | Normal emir oluştur | POST /fapi/v1/order | İzinli | agentrader/application/operations.py#94, agentrader/application/operations.py#94, agentrader/application/operations.py#108 |
| UM-098 | Tek normal emri iptal et | DELETE /fapi/v1/order | İzinli | agentrader/application/operations.py#94, agentrader/application/operations.py#94, agentrader/application/operations.py#108 |
| UM-099 | Sembol kaldıraç ayarını değiştir | POST /fapi/v1/leverage | İzinli | agentrader/bot/account_commands.py#28, agentrader/bot/grid.py#106 |
| UM-100 | Cross veya isolated teminat modu seç | POST /fapi/v1/marginType | İzinli | agentrader/bot/account_commands.py#30 |
| UM-101 | Açık koşullu emirleri oku | GET /fapi/v1/openAlgoOrders | İzinli | agentrader/acceptance/demo_readiness.py#41, agentrader/application/bot_engine.py#413, agentrader/application/terminal_recovery.py#60 |
| UM-102 | Açık normal emirleri oku | GET /fapi/v1/openOrders | İzinli | agentrader/__main__.py#37, agentrader/acceptance/demo_readiness.py#41, agentrader/application/bot_engine.py#413 |
| UM-103 | TradFi perpetual sözleşme işlemi | POST /fapi/v1/stock/contract | İzin listesinde yok | İşlem referansı bulunamadı |
| UM-104 | Emir değiştirme geçmişi | GET /fapi/v1/orderAmendment | İzinli | agentrader/shared/query_routes.py#79 |
| UM-105 | İzole teminat değişim geçmişi | GET /fapi/v1/positionMargin/history | İzinli | agentrader/shared/query_routes.py#80 |
| UM-106 | İzole pozisyon teminatını ekle veya azalt | POST /fapi/v1/positionMargin | İzinli | agentrader/bot/isolated_margin.py#24 |
| UM-107 | Hesaba ait ADL sırası göstergesi | GET /fapi/v1/adlQuantile | İzinli | agentrader/shared/query_routes.py#32 |
| UM-108 | Pozisyon bilgisi V2 | GET /fapi/v2/positionRisk | İzinli | agentrader/shared/query_routes.py#28 |
| UM-109 | Pozisyon bilgisi V3 | GET /fapi/v3/positionRisk | İzinli | agentrader/acceptance/demo_readiness.py#40, agentrader/application/bot_engine.py#412, agentrader/application/terminal_recovery.py#59 |
| UM-110 | Koşullu emir geçmişi | GET /fapi/v1/allAlgoOrders | İzinli | agentrader/bot/execution_runner.py#140, agentrader/shared/query_routes.py#78 |
| UM-111 | Tek açık normal emri sorgula | GET /fapi/v1/openOrder | İzinli | agentrader/shared/query_routes.py#33 |
| UM-112 | Gerçek emir oluşturmayan emir doğrulama | POST /fapi/v1/order/test | İzin listesinde yok | İşlem referansı bulunamadı |
| UM-113 | Likidasyon ve zorunlu kapatma kayıtları | GET /fapi/v1/forceOrders | İzinli | agentrader/shared/query_routes.py#79 |
| UM-045 | Sembol ADL risk göstergesi | GET /fapi/v1/symbolAdlRisk | İzinli | agentrader/shared/query_routes.py#69 |
| UM-046 | Vadeli ve spot fiyat farkı istatistiği | GET /futures/data/basis | İzinli | agentrader/shared/query_routes.py#63 |
| UM-047 | Sunucu zamanı | GET /fapi/v1/time | İzinli | agentrader/acceptance/demo_readiness.py#21, agentrader/bot/history_reconciliation.py#52, agentrader/bot/watchdog.py#397 |
| UM-048 | Bileşik endeks bileşenleri | GET /fapi/v1/indexInfo | İzinli | agentrader/shared/query_routes.py#64 |
| UM-049 | Birleştirilmiş işlem akışı | GET /fapi/v1/aggTrades | İzinli | agentrader/shared/query_routes.py#44 |
| UM-050 | Sürekli vadeli kontrat mumları | GET /fapi/v1/continuousKlines | İzinli | agentrader/shared/query_routes.py#46 |
| UM-051 | Sembol ve emir filtreleri | GET /fapi/v1/exchangeInfo | İzinli | agentrader/__main__.py#27, agentrader/application/bot_analytics.py#14, agentrader/bot/grid_runner.py#683 |
| UM-052 | Funding geçmişi | GET /fapi/v1/fundingRate | İzinli | agentrader/shared/query_routes.py#51 |
| UM-053 | Funding sözleşme bilgileri | GET /fapi/v1/fundingInfo | İzinli | agentrader/shared/query_routes.py#52 |
| UM-054 | Endeks fiyatı mumları | GET /fapi/v1/indexPriceKlines | İzinli | agentrader/shared/query_routes.py#47 |
| UM-055 | İşlem fiyatı mumları | GET /fapi/v1/klines | İzinli | agentrader/chart/chart_market.py#177, agentrader/shared/market_data.py#35, agentrader/shared/market_data.py#112 |
| UM-056 | Genel long ve short oranı | GET /futures/data/globalLongShortAccountRatio | İzinli | agentrader/shared/query_routes.py#61 |
| UM-057 | Mark fiyatı ve funding görünümü | GET /fapi/v1/premiumIndex | İzinli | agentrader/application/bot_analytics.py#15, agentrader/bot/account_ownership.py#449, agentrader/bot/exchange_commands.py#487 |
| UM-058 | Mark fiyatı mumları | GET /fapi/v1/markPriceKlines | İzinli | agentrader/shared/query_routes.py#48 |
| UM-059 | Çoklu varlık değerleme endeksi | GET /fapi/v1/assetIndex | İzinli | agentrader/application/bot_analytics.py#22, agentrader/bot/grid_runner.py#526, agentrader/bot/neutral_runner.py#315 |
| UM-060 | Tarihsel işlem kayıtları | GET /fapi/v1/historicalTrades | İzinli | agentrader/shared/query_routes.py#43 |
| UM-061 | Açık pozisyon büyüklüğü | GET /fapi/v1/openInterest | İzinli | agentrader/shared/query_routes.py#57 |
| UM-062 | Açık pozisyon istatistik geçmişi | GET /futures/data/openInterestHist | İzinli | agentrader/shared/query_routes.py#58 |
| UM-063 | Emir defteri derinliği | GET /fapi/v1/depth | İzinli | agentrader/shared/query_routes.py#40 |
| UM-064 | Premium endeks mumları | GET /fapi/v1/premiumIndexKlines | İzinli | agentrader/shared/query_routes.py#49 |
| UM-065 | Vadeli kontrat uzlaşma fiyatı | GET /fapi/v1/deliveryPrice | İzinli | agentrader/shared/query_routes.py#66 |
| UM-066 | Fiyat endeksinin bileşenlerini sorgula | GET /fapi/v1/constituents | İzinli | agentrader/shared/query_routes.py#67 |
| UM-067 | Sigorta fonu bakiye görünümü | GET /fapi/v1/insuranceBalance | İzinli | agentrader/shared/query_routes.py#68 |
| UM-068 | Son piyasa işlemleri | GET /fapi/v1/trades | İzinli | agentrader/shared/query_routes.py#42 |
| UM-069 | RPI emir defteri | GET /fapi/v1/rpiDepth | İzinli | agentrader/shared/query_routes.py#41 |
| UM-070 | En iyi alış ve satış fiyatı | GET /fapi/v1/ticker/bookTicker | İzinli | agentrader/bot/orders.py#43, agentrader/shared/query_routes.py#56 |
| UM-071 | Son fiyat V1 | GET /fapi/v1/ticker/price | İzinli | agentrader/shared/query_routes.py#54 |
| UM-072 | Son fiyat V2 | GET /fapi/v2/ticker/price | İzinli | agentrader/bot/order_send_guard.py#55, agentrader/shared/query_routes.py#55 |
| UM-073 | Taker alış ve satış hacmi | GET /futures/data/takerlongshortRatio | İzinli | agentrader/shared/query_routes.py#62 |
| UM-074 | Bağlantı testi | GET /fapi/v1/ping | İzinli | agentrader/__main__.py#24, agentrader/shared/query_routes.py#37 |
| UM-075 | Son 24 saat fiyat istatistiği | GET /fapi/v1/ticker/24hr | İzinli | agentrader/shared/query_routes.py#53 |
| UM-076 | Büyük hesapların long ve short oranı | GET /futures/data/topLongShortAccountRatio | İzinli | agentrader/shared/query_routes.py#59 |
| UM-077 | Büyük hesapların pozisyon oranı | GET /futures/data/topLongShortPositionRatio | İzinli | agentrader/shared/query_routes.py#60 |
| UM-078 | Sözleşme işlem takvimi | GET /fapi/v1/tradingSchedule | İzin listesinde yok | İşlem referansı bulunamadı |
| UM-115 | Kullanıcı akışını canlı tut | PUT /fapi/v1/listenKey | İzinli | agentrader/bot/user_stream.py#17 |
| UM-116 | Kullanıcı akışı oturumunu başlat | POST /fapi/v1/listenKey | İzinli | agentrader/bot/user_stream.py#17 |
| UM-117 | Kullanıcı akışı oturumunu kapat | DELETE /fapi/v1/listenKey | İzinli | agentrader/bot/user_stream.py#17 |
| UM-040 | Dönüşüm teklifini kabul et | POST /fapi/v1/convert/acceptQuote | İzin listesinde yok | İşlem referansı bulunamadı |
| UM-041 | Dönüştürülebilir varlık çiftleri | GET /fapi/v1/convert/exchangeInfo | İzin listesinde yok | İşlem referansı bulunamadı |
| UM-042 | Dönüşüm işlemi durumunu oku | GET /fapi/v1/convert/orderStatus | İzin listesinde yok | İşlem referansı bulunamadı |
| UM-043 | Dönüşüm fiyat teklifi al | POST /fapi/v1/convert/getQuote | İzin listesinde yok | İşlem referansı bulunamadı |
| UM-080 | Klasik portföy marjı hesap görünümü | GET /fapi/v1/pmAccountInfo | İzin listesinde yok | İşlem referansı bulunamadı |
