# Bot düzeltmeleri — 22 Kasım 2026

Referans: [17 bulguluk inceleme](DEEP-AUDIT-20261122.md).
Mevcut Demo oturumu, tek yürütücü, risk sınırları, kesin emir kimlikleri ve
belirsiz finansal isteği tekrar göndermeme sözleşmesi korunur.

| Bulgu | Yapılacak iş | Durum |
|---|---|---|
| B01 | Snapshot komut sonuçlarını özet/referansa dönüştür | Tamam: sonuçsuz özet + ayrı COMMAND_DETAIL |
| B02 | Gereksiz ikinci tam izleme turunu azalt | Tamam: boş kuyrukta tek tur; gerçek iş bariyerleri korunuyor |
| B03 | Okuma ve yönetim çekişmesini azalt | Tamam: yazıcı beklemeyen doğrulanmış snapshot GET görünümü + okumaları birleştirme |
| B04 | GRID/NEUTRAL son fingerprint bağı | Tamam: reserve/claim/POST öncesi ret; kullanılmayan yetki iptali |
| B05 | Geçici okuma ve kalıcı halt ayrımı | Tamam: mutation sayacı + belirsiz niyet kapısı; alakasız halt korunuyor |
| B06 | Timer toplam iş bütçesi | Tamam: istekler arası paylaşılan deadline, thread aktarımı, timer tick ve güvenli erteleme |
| B07 | Artımlı geçmiş/checkpoint | Tamam: v2 hesap/plan bağlı kalıcı fill ID cursor; adapter açık destek gerektirir |
| B08 | Planları tek senkronizasyonla toplu listele | Tamam: 100 planda 10.300 yerine 203 SELECT |
| B09 | Snapshot ve UI tazelik zamanlaması | Tamam: finished_at, 12 sn salt okuma bütçesi, adaptif yenileme ve negatif yaş reddi |
| B10 | Aynı okuma taleplerini birleştir | Tamam: aynı uçuşan okuma; aynı senaryo için en fazla 5 sn doğrulanmış cache |
| B11 | Süreç canlılığı ve izleme sağlığını ayır | Tamam: worker fazı + son başarılı oturum kontrolü + yaş uyarısı |
| B12 | Güvenli tanı bilgilerini arayüze taşı | Tamam: pause/retry DTO; sır içermeyen sınıf/stack-konum kaydı |
| B13 | Kuyruk/yürütme/bekleme aşamalarını ayır | Tamam: ayrı zamanlar, UI süreleri ve monotonic tarayıcı bekleme |
| B14 | Uzun oturum geçmişini güvenli devral | Tamam: sürekli checkpoint ile uzun v2 oturum; kanıtsız eski oturum/gap reddi sürüyor |
| B15 | Okuma arşivi/temizlik politikası | Tamam: başarılı ephemeral okumalar 24 saat / 200 satırlık temizlik; finansal kayıtlar korunuyor |
| B16 | Plan giriş yetkisi süresini açık göster | Tamam: onay ekranında giriş yetkisi tarihi; süre uzatılmadı |
| B17 | Faz süreleri ve performans ölçümleri | Tamam: migration 16; kuyruk/yürütme süreleri ve ayrı worker ilerlemesi |

Her değişiklik anlamlı regresyonlarla doğrulanır. Üretim veritabanında
silme/compact veya yeni işlem onayı bu düzeltmelerin testi olarak kullanılmaz.

Teslim ve ölçümler: [Uygulama sonuçları](FIX-DELIVERY-20261122.md).
