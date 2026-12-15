# AgentTrader belgeleri

| Konu | Kanonik kaynak |
| --- | --- |
| Ürün ve gerçek mimari | [Proje bağlamı](PROJECT_CONTEXT.md) |
| Teknik geçmiş ve değişiklik gerekçeleri | [Geliştirme geçmişi](DEVELOPMENT_HISTORY.md) |
| Gerekçeler, güvenlik ve otorite sözleşmeleri | [Mimari kararlar](ARCHITECTURE_DECISIONS.md) |
| Kabul, revizyonlar ve dış takipler | [Doğrulama durumu](VERIFICATION_STATUS.md) |
| Sıradaki aşamalar | [Yol haritası](ROADMAP.md) |
| AI ile çalışma | [AGENTS](../AGENTS.md) · [Borsa becerisi](../.agents/skills/agentrader-exchange-development/SKILL.md) · [Kabul yöntemi](../scripts/README.md#göreve-göre-kabul) |

Yerel çıktı olarak belirtilen yollar deneyin yapıldığı çalışma alanına aittir. Bir rapor eksikse kabul için ilgili kaynağı ve deney ortamını doğrula. Yolun belgede bulunması başarı kanıtı sağlamaz.

## İşletim ve alan kayıtları

- [Yerel kontroller](../scripts/README.md), [Linux servisleri](../deploy/beta/README.md), [paketleme ve dağıtım](../deploy/github/README.md).
- [SINGLE emir kanıtı](bot/single-broker-kaniti-4417.md), [grafik sözleşmeleri](chart/README.md) ve [borsa araştırmaları](research/crypto-bot-20261115/README.md).

## Tarihsel kayıtlar

Görev sırası için [yol haritasını](ROADMAP.md) kullan. Kasım planları, deney sonuçları ve araştırmalar ait oldukları sürümü anlatır. [Pilot işletim kaydı](development/customer-beta-20261121/OPERATIONS.md), [adaptör paketleri](development/exchange-operations-20261115/packages.json) ve [sağlamlaştırma kayıtları](development/hardening-20261117/README.md) ilgili kabullerin girdileridir.

İlk hedefleri, eski terminal tasarımlarını ve deneyleri tam Git geçmişinde `git ls-tree -r --name-only 13813b4 docs` ile bul. Örneğin `git show 13813b4:docs/project/DEVELOPMENT-HISTORY.md` ilk günlüğü, `git show 13813b4:docs/ROADMAP.md` önceki planı gösterir. [Kaynak yerleşim eşlemesi](project/REORGANIZATION-MAP.json) yalnız etkin dosyalar için [yerleşim denetiminde](../scripts/maintenance/check_project_layout.py) kullanılır.
