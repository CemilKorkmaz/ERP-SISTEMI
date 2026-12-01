# Mimari ve Veri Modeli

## 1. Bileşenler

| Katman | Bileşen | Sorumluluk | Çalıştığı yer |
|---|---|---|---|
| Saha | **PLC** | Sıcaklık kontrolü, brülör güvenliği, acil durdurma, aşırı sıcaklık koruması | OT ağı |
| Saha | **Gateway ajanı** | PLC okuma, normalize etme, yerel tampon, MQTT yayını, canlılık bildirimi | Fabrika bilgisayarı (Windows) |
| Bulut | **MQTT Broker** | Mesaj dağıtımı, QoS 1, retained durum, LWT | Sunucu / yönetilen servis |
| Bulut | **ERP Backend** | MQTT aboneliği, doğrulama, PostgreSQL yazımı, REST + WebSocket | Sunucu |
| Bulut | **ERP Web** | Canlı izleme, alarm/rapor ekranları | Tarayıcı (telefon/tablet/PC) |

Katmanlar birbirinden bağımsızdır: gateway'in web sunucusu yoktur, backend'in PLC erişimi
yoktur. Bu ayrım, parçalardan biri güncellenirken diğerlerini etkilememeyi sağlar.

## 2. Veri akışı

```
PLC register/node
   │  (2 sn'de bir, yalnızca okuma)
   ▼
Gateway  ──►  SQLite spool (her örnek, WAL, kalıcı)
   │                 ▲
   │  QoS 1 publish  │  bağlantı yoksa burada birikir
   ▼                 │
MQTT broker ─────────┘  (broker yeniden başlasa da spool boşalır)
   │
   ▼
Backend MQTT abonesi
   │  pydantic doğrulama → ingest (tek transaction)
   ▼
PostgreSQL / SQLite
   ├── telemetry_samples   (ham, uzun format)
   ├── furnace_snapshots   (son değer, ekranlar için)
   ├── alarms              (açık/kapalı/onay)
   ├── furnace_events      (durum, brülör, hedef değişimleri)
   └── production_cycles   (üretim çevrimleri)
   │  commit sonrası
   ▼
WebSocket hub ──► açık ERP ekranları (push)
```

**Önemli:** WebSocket yayını yalnızca veritabanı commit edildikten **sonra** yapılır.
Böylece ekran, veritabanında olmayan bir değer göstermez.

## 3. Neden MQTT? (HTTP yerine)

| Konu | HTTP POST | MQTT |
|---|---|---|
| Bağlantı | Her istekte yeni TCP/TLS | Kalıcı bağlantı, düşük gecikme |
| Çoklu fırın | Her fırın için ayrı uç nokta/istek | Tek bağlantı, fırın başına topic |
| Kopma yönetimi | Uygulama katmanında yeniden deneme | QoS 1 + offline kuyruk |
| Cihaz ölü mü? | Ayrı heartbeat | LWT (retained will) |
| Yeni tüketici | Backend değişir | Yeni abone (ör. dış raporlama) aynı akışı dinler |

Prototip HTTP ile de başlatılabilirdi; çok fırın + saha kopmaları düşünüldüğünde MQTT
daha az özel kod ve daha iyi dayanıklılık sağlıyor. Backend'in MQTT katmanı tek dosyada
(`app/mqtt.py`) olduğu için ileride HTTP ingest ucu eklemek kolaydır.

## 4. Veritabanı şeması

### `factories`
Fabrika/saha. `code` MQTT topic'inde kullanılır (`istanbul-1`).

### `furnaces`
Fırın. `code` global benzersizdir (`ergitme-01`). `kind`: `melting` | `homogenizing` |
`tempering` | `other`. `target_temperature` alanı **ERP plan hedefidir**, PLC'ye yazılmaz.

### `gateways`
Saha ajanı. `online`, `plc_ok`, `buffered_samples`, `last_seen`, `version`.
`online` ayrıca `last_seen` tazeliğine göre hesaplanır (120 sn'den eski → çevrimdışı).

### `telemetry_samples` (ham veri)
| Kolon | Açıklama |
|---|---|
| `furnace_id`, `ts`, `tag` | **Benzersiz üçlü** → QoS 1 tekrarları idempotent |
| `value`, `unit` | Sayısal değer ve birim |
| `quality` | `good` / `bad` / `uncertain` (PLC sinyali geçersizse) |
| `gateway_id`, `seq` | İzlenebilirlik (hangi ajan, kaçıncı örnek) |
| `received_at` | Buluta ulaşma zamanı (gecikmeli telafi tespiti için) |

İndeksler: `(furnace_id, tag, ts)` ve `(ts)` (saklama süresi silmesi için).

### `furnace_snapshots` (anlık)
Fırın başına tek satır: son sıcaklık, hedef, brülör, durum, gaz debisi, sayaçlar,
alarm kodu, kalite. Panellerin ilk açılışını hızlandırır; geçmiş taraması gerekmez.

### `alarms`
`code`, `severity` (`info`/`warning`/`critical`), `message`, `started_at`,
`ended_at` (boşsa açık), `acknowledged_at/by`. Aynı anda aynı kod için tek **açık** alarm
tutulur.

### `furnace_events`
`status_change`, `burner_change`, `alarm_open`, `alarm_close`, `plan_target_change`.
İnsan tarafından yapılan değişiklikler `actor` alanında kullanıcı adını taşır.

### `production_cycles`
Çevrim numarası, başlangıç/bitiş, şarj kg, ürün, durum.

### `users`, `audit_logs`
PBKDF2-SHA256 şifre özeti, rol (`admin`/`manager`/`operator`), son giriş. Kritik işlemler
(kullanıcı ekleme, hedef değiştirme, alarm onayı) denetim kaydına yazılır.

## 5. Idempotency ve veri bütünlüğü

- MQTT QoS 1 "en az bir kez" teslim eder; ağ tekrarları normaldir.
- Backend, `(furnace_id, ts, tag)` üçlüsünü kontrol eder; varsa **yazmaz** (sonuç:
  `duplicates` sayacı artar).
- Batch içinde daha eski bir örnek (offline telafisi) gelirse `furnace_snapshots`
  **geriye sarılmaz**; yalnızca geçmişe yazılır. Böylece ekranda zaman zaman geri
  sıçraması olmaz.
- Gelecekten gelen mantıksız zaman damgaları ingest'te reddedilmez (PLC saat hatası
  olabilir) ancak `received_at` ile karşılaştırılarak izlenebilir.

## 6. "Bayat veri" (stale) kavramı

Sistemin en kritik arayüz kuralı: **742 °C değeri son ölçüm mü, yoksa internet kesildiğinde
kalan eski değer mi?**

- Her telemetri `ts` (ölçüm zamanı) taşır.
- Backend yaşı hesaplar: `now - ts`. `STALE_AFTER_SECONDS` (varsayılan 20 sn) aşılırsa
  `stale: true`.
- Arayüz bu durumda değeri grileştirir ve **"Veri gecikti"** uyarısı gösterir.
- Gateway durumu ayrıca `last_seen` üzerinden izlenir; 120 sn sessizlik → çevrimdışı.

## 7. Alarm semantiği

Gateway her telemetri örneğinde **o an aktif olan alarmların tam listesini** gönderir.
Backend farkı hesaplar:

- Listede olup veritabanında açık kaydı olmayan → **yeni alarm** (id, başlangıç zamanı).
- Açık kaydı olup listede olmayan → **kapanmış alarm** (`ended_at = örnek zamanı`).
- Onaylama (`ack`) alarmı kapatmaz; yalnızca "görüldü" işaretler. Kapanma fiziksel
  durumun düzelmesine bağlıdır.

Bu model, ağ kesintilerinde alarmın yanlışlıkla kapanmasını engeller: gateway mesaj
göndermediğinde backend alarmı kapatmaz (yalnızca yeni mesaj geldiğinde diff uygular).

## 8. Ölçekleme yol haritası

Prototip tek backend süreci + tek veritabanı ile çalışır. Büyümede sırayla:

1. **Ham veri hacmi**: PostgreSQL'de `telemetry_samples` → TimescaleDB hypertable +
   sıkıştırma; veya aylık partition. Saklama: 30 gün ham, sonrası saatlik/günlük rollup.
2. **Yazma yükü**: MQTT mesajlarını kuyruğa alıp (Redis Streams / Kafka) toplu yazma
   (`COPY`, `ON CONFLICT DO NOTHING`). Ingest fonksiyonu bunu destekleyecek şekilde
   transaction bazlı tasarlandı.
3. **Okuma yükü**: `furnace_snapshots` zaten hızlı yol; grafikler için rollup tablosu.
4. **Çoklu fabrika**: `factory_id` tüm tablolarda mevcut; kullanıcı-fabrika yetkilendirmesi
   eklenmeli. Broker'da topic ACL'i fabrika bazında tanımlanabilir.
5. **Yüksek erişilebilirlik**: broker kümesi (EMQX), backend birden fazla replika
   (WebSocket için sticky session veya Redis pub/sub fan-out), PostgreSQL replika.

## 9. Hata senaryoları

| Senaryo | Davranış |
|---|---|
| İnternet kesildi | Gateway okumaya devam eder, SQLite'a yazar; bağlantı gelince sırayla gönderir; ERP'de "veri gecikti" görünür |
| Gateway çöktü | MQTT LWT ile retained `online:false`; 120 sn sonra ERP çevrimdışı gösterir; servis otomatik yeniden başlar (NSSM `AppExit Restart`) |
| MQTT broker çöktü | Gateway tamponlar; backend bağlanınca abone olur; retained durum yeniden gelir |
| Veritabanı yavaş/kilitli | Backend mesajı işleyemez, MQTT QoS 1 tekrar gönderir; tekrar gelen örnekler idempotent |
| WebSocket koptu | Tarayıcı üstel geri çekilmeyle yeniden bağlanır; ilk mesajda tam `snapshot` alır |
| Disk doldu | Tampon `max_samples` ile sınırlıdır; en eski gönderilmemiş kayıtlar düşer (uyarı loglanır) |
| PLC koptu | Gateway yeniden bağlanmayı dener; `plc_ok=false`; fırın verisi "gecikti" görünür |

## 10. Bilinçli sınırlar (prototip)

- Ingest, mesaj başına ayrı transaction kullanır (saniyede birkaç yüz örneğe kadar rahat).
- Grafik downsample Python tarafında yapılır (taşınabilirlik için); milyonlarca satırda
  SQL/Timescale tarafına taşınmalı.
- Rapor hesapları son 30 gün için tasarlandı.
- Tek aktif MQTT abonesi vardır; yatay ölçeklemede paylaşımlı abonelik gerekir.
- ERP'den PLC'ye yazma **yoktur** (ürün gereği).
