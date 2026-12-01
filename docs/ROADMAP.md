# Yol Haritası

## Tamamlananlar (bu prototip)

| Aşama | Durum | Ne yapıldı |
|---|---|---|
| 1. PLC simülasyonu | ✅ | Fiziksel modele dayalı sanal fırınlar (ısınma/tutma/tahliye), gaz/enerji sayaçları, alarmlar |
| 2. Gateway | ✅ | OPC UA / Modbus TCP / simülatör sürücüleri, SQLite store-and-forward, QoS 1, LWT, durum dosyası, CLI, Windows servis/EXE betikleri |
| 3. Bulut | ✅ | FastAPI + MQTT abonesi + idempotent ingest + PostgreSQL/SQLite + retention + sağlık ucu |
| 4. Canlı ERP | ✅ | React responsive arayüz, WebSocket canlı akış, fırın detayı, alarmlar, raporlar, gateway, kullanıcı yönetimi |
| 5. Gerçek fabrika | ⏳ | Sahada tek fırınla pilot: adres haritası, değer doğrulama, kesinti testi (kontrol listesi hazır) |

## Sıradaki adımlar (öncelik sırasıyla)

### 1. Sahada pilot (en kritik)
- [ ] PLC marka/modeli ve haberleşme yöntemini netleştir (OPC UA var mı, lisans?)
- [ ] Register/node haritasını çıkar; `gateway check` ile değerleri operatör ekranıyla karşılaştır
- [ ] Alarm kodlarını ERP'ye eşle (kod → önem → Türkçe mesaj)
- [ ] 24 saat kesintisiz çalıştır, veri boşluğu/tekrar oranını ölç
- [ ] Operatör geri bildirimiyle ekranları sadeleştir

### 2. Bildirimler
- [ ] Kritik alarmlarda e-posta/Telegram/WhatsApp bildirimi
- [ ] Vardiya bazlı alarm özeti
- [ ] Alarm susturma (snooze) ve yükseltme (escalation)

### 3. Veri yönetimi ve performans
- [ ] Alembic migration altyapısı
- [ ] TimescaleDB hypertable + sıkıştırma; saatlik/günlük rollup tabloları
- [ ] Toplu yazma (COPY / ON CONFLICT DO NOTHING) ile yüksek hacim
- [ ] Grafik downsample'ı SQL tarafına taşıma
- [ ] Veri dışa aktarma (Excel/CSV) ve planlı rapor e-postası

### 4. Üretim ve bakım modülü
- [ ] Çevrimlerin otomatik oluşturulması (şarj/tahliye olaylarından)
- [ ] Ürün reçetesi ve hedef sıcaklık şablonları
- [ ] Enerji/gaz maliyeti, birim ürün başına tüketim (KPI)
- [ ] Vardiya ve üretim miktarı girişi (operatör ekranı)

### 5. Güvenlik ve yönetişim
- [ ] Giriş hız sınırı, şifre politikası, zorunlu şifre değişimi
- [ ] Refresh token + iptal listesi
- [ ] MFA (müdür/admin)
- [ ] mTLS ile MQTT istemci sertifikası
- [ ] Fabrika bazlı kullanıcı yetkisi (çoklu fabrika)

### 6. Ölçekleme
- [ ] WebSocket fan-out için Redis pub/sub, çoklu backend replikası
- [ ] EMQX kümesi, fabrika başına topic ACL otomasyonu
- [ ] Gateway'e uzaktan yapılandırma dağıtımı (imzalı config)

### 7. (Opsiyonel) Kontrollü setpoint gönderimi
Bu adım ancak güvenlik gereksinimleri netleştikten sonra düşünülmelidir:
- PLC tarafında yazma izinli ayrı register bloğu
- ERP'de **çift onay** (müdür + yönetici) ve tam denetim kaydı
- Sınır kontrolü (min/max), rampa hızı, geri alma
- Fırın güvenlik zincirinin bu yoldan etkilenmediğinin yazılı doğrulanması

## Bilinen sınırlar

- Şema otomatik oluşturulur, kolon ekleme migration'ı yok.
- Tek backend süreci; yatay ölçekleme yok.
- Grafik downsample Python tarafında (30 güne kadar rahat).
- Demo hesapları ve demo verisi varsayılan açık (`SEED_DEMO=false` ile kapatılır).
- Windows servis betiği NSSM veya `sc.exe` gerektirir; MSI kurulum paketi yok.
- Bildirim kanalı yok (alarmlar yalnızca arayüzde).
- Mobil uygulama yok; responsive web yeterli kabul edildi (PWA'ya çevrilebilir).
