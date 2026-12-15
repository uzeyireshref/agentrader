# Grafik geliştirme

Güncel giriş noktaları [bileşen haritasında](../PROJECT_CONTEXT.md#grafik-arayüzü), tarayıcı senaryoları [betik rehberinde](../../scripts/README.md#tarayıcı-kabulü). Görev seçimi için [yol haritasını](../ROADMAP.md) kullan.

- [Grafik ve bot girdisi](contracts/chart-bot-input-v1.json) ile [kuru çalışma senaryoları](contracts/chart-dry-run-v1.json) wheel içinde taşınır. [Tekrar koşusu](../../scripts/chart/run_chart_p7.py) yerel kanıtı üretir.
- [Periyotlar](contracts/intervals-v1.json) Python ve arayüz testlerinin ortak girdisidir.
- [Aday arşivleri](RELEASE.md) ve [QA01](QA01-ACCEPTANCE.md) ilgili derlemelerin geri yükleme ve masaüstü kanıtlarıdır.

Kasım planları ve araştırma kayıtları sürümlü [sözleşmelere](contracts/) bağlıdır. İçlerindeki görev sıraları yalnız o sürümü anlatır. Kaldırılan eski deneyler için [Git geçmişine](../README.md#tarihsel-kayıtlar) başvur.
