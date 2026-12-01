# Fırın ERP · Endüstriyel Fırın İzleme Sistemi

Çoklu fırının (ergitme, homojenleştirme…) PLC verilerini **salt-okunur** toplayan,
MQTT üzerinden buluta taşıyan, PostgreSQL'de saklayan ve telefon/tablet/masaüstünden
**canlı** izlemeye açan uçtan uca bir prototip.

> Felsefe: **Fırının güvenliği PLC'de kalır.** ERP yalnızca izler, kaydeder ve raporlar.
> İlk sürümde ERP'den PLC'ye hiçbir komut yazılmaz; internet kesilse bile fırın
> kontrol sistemi etkilenmez.

```
  FABRİKA (OT ağı)                        BULUT / SUNUCU
 ┌──────────────────────────┐          ┌──────────────────────────────┐
 │ PLC  ──OPC UA/Modbus──►  │          │  MQTT Broker (EMQX/Mosquitto)│
 │  ergitme-01, homojen-01  │          │        │                     │
 │        │                 │          │        ▼                     │
 │        ▼                 │  MQTT    │  FastAPI backend             │
 │  Gateway (Windows/Python)├─────────►│   • doğrula + normalize      │
 │  • yerel SQLite tampon   │  QoS 1   │   • PostgreSQL (ham + özet)  │
 │  • kopunca biriktirir    │          │   • WebSocket canlı yayın    │
 │  • gelince telafi eder   │          │        │                     │
 └──────────────────────────┘          │        ▼                     │
                                       │  React ERP (responsive)      │
                                       │  telefon · tablet · müdür PC │
                                       └──────────────────────────────┘
```

## Neler var?

**Saha tarafı (gateway)**
- PLC sürücüleri: **OPC UA** (`asyncua`), **Modbus TCP** (`pymodbus`) ve test için **fiziksel simülatör**
- İnternet/MQTT kopsa bile okumaya devam eden, veriyi yerel SQLite'a yazan **store-and-forward** tampon
- MQTT **QoS 1** yayın, **LWT (will)** ile "gateway öldü" bildirimi, otomatik yeniden bağlanma
- Canlılık/durum mesajı (retained), yerel `status.json`, `gateway check` ile saha testi
- Windows servisi (NSSM / `sc.exe`) ve PyInstaller ile **tek dosya EXE** betikleri

**Bulut tarafı (backend)**
- MQTT abonesi + idempotent ingest: aynı `(fırın, zaman, tag)` iki kez yazılmaz
- PostgreSQL (üretim) / SQLite (yerel geliştirme) uyumu, otomatik şema kurulumu
- JWT kimlik doğrulama, rol bazlı yetki (**admin / manager / operator**)
- WebSocket canlı yayın; REST API (`/docs` üzerinde OpenAPI)
- Alarm yaşam döngüsü (açılır/kapanır/onaylanır), durum değişimi olayları, üretim çevrimleri
- Saklama süresi (retention) temizliği, günlük tüketim/sıcaklık raporları

**Arayüz (React + Vite)**
- Koyu, endüstriyel, tamamen responsive ERP: telefon alt menüsü, tablet ve masaüstü
- Kontrol paneli: fırın kartları, sıcaklık göstergesi, hedef karşılaştırması, brülör, gaz debisi, mini trend
- Fırın detayı: canlı grafik (geçmiş + WebSocket akışı), alarmlar, olaylar, çevrimler, gateway bilgisi
- Alarmlar (onaylama), raporlar (günlük gaz/enerji + sıcaklık), gateway sağlığı, kullanıcı yönetimi
- "Veri gecikti" göstergesi: ekrandaki değerin **son ölçüm** mü yoksa bayat veri mi olduğu her zaman belli

## Hızlı başlangıç

### 1) Docker (en kolay)

```bash
cp .env.example .env          # JWT_SECRET değerini değiştirin
docker compose up -d --build
```

- ERP: <http://localhost:8000>
- API dokümantasyonu: <http://localhost:8000/docs>
- MQTT: `localhost:1883`

### 2) Docker olmadan (yerel demo)

Gereken: Python 3.11+, Node 20+.

```bash
make install     # venv + backend + gateway + arayüz bağımlılıkları
make demo        # broker + API + simülatör gateway birlikte
```

Arayüz: <http://localhost:8000> · loglar: `.dev-logs/`

Kendi parçalarınızı ayrı çalıştırmak isterseniz:

```bash
make broker    # MQTT broker (amqtt, 1883)
make api       # FastAPI (8000) - terminal 2
make gateway   # 3 sanal fırın (terminal 3)
make web-dev   # Vite (5173, /api ve /ws proxy) - terminal 4
```

### Demo hesapları

| Rol | Kullanıcı | Şifre | Yetki |
|---|---|---|---|
| Yönetici | `admin` | `admin123` | Her şey + kullanıcı yönetimi |
| Müdür | `mudur` | `mudur123` | Alarm onayı, plan hedefi |
| Operatör | `operator` | `operator123` | İzleme, alarm onayı |

> Üretime çıkmadan önce bu hesapları silin/değiştirin, `JWT_SECRET` üretin ve
> `SEED_DEMO=false` yapın.

## Ekranlar

| Ekran | Ne gösterir |
|---|---|
| **Kontrol Paneli** | Çalışan fırın sayısı, canlı ortalama sıcaklık, açık alarmlar, günlük gaz/enerji, gateway sağlığı, fırın kartları (gauge + trend) |
| **Fırın Detayı** | Büyük sıcaklık göstergesi, hedef/sapma, brülör, gaz debisi, günlük tüketim; metrik ve zaman aralığı seçilebilen canlı grafik; alarm/olay/çevrim/gateway sekmeleri; müdür için plan hedefi |
| **Alarmlar** | Açık/tüm alarmlar, önem derecesi, onaylama, onaylayan kullanıcı |
| **Raporlar** | Son 7/14/30 gün günlük gaz ve enerji tüketimi, sıcaklık ortalamaları, tablo + grafik |
| **Gateway** | Çevrimiçi/çevrimdışı, PLC bağlantısı, yerel tampon kayıt sayısı, son görülme |
| **Kullanıcılar** | Yalnızca yönetici: hesap ekleme, rol değiştirme, devre dışı bırakma |

## Veri akışı (özet)

1. Gateway, PLC'den her 2 saniyede bir ölçüm okur (`OPC UA` veya `Modbus TCP`).
2. Ölçümü **önce yerel SQLite tamponuna** yazar (internet olsa da olmasa da).
3. MQTT'ye `erp/v1/<fabrika>/<fırın>/telemetry` konusuna QoS 1 ile batch olarak yayınlar.
4. Backend mesajı doğrular, normalize eder, `telemetry_samples` + `furnace_snapshots` tablolarına yazar.
5. Aynı transaction'da alarm/durum olaylarını işler.
6. Commit sonrası **WebSocket** ile açık tüm ERP ekranlarına yeni değeri iter.
7. Bağlantı kopsa bile gateway okumaya devam eder; bağlantı gelince eski kayıtları **sırayla** gönderir.

Detaylar: [MQTT protokolü](docs/MQTT-PROTOCOL.md) · [Mimari](docs/ARCHITECTURE.md)

## Ölçülen büyüklükler

| Tag | Birim | Açıklama |
|---|---|---|
| `temperature` | °C | Fırın sıcaklığı |
| `target_temperature` | °C | PLC'deki hedef (setpoint) |
| `burner` | bool | Brülör açık/kapalı |
| `status` | enum | `heating` / `holding` / `tapping` / `idle` / `fault`… |
| `gas_flow` | m³/h | Anlık doğal gaz debisi |
| `gas_total_m3` | m³ | Kümülatif gaz sayacı |
| `energy_kwh` | kWh | Kümülatif enerji sayacı |
| `cycle_time_s` | s | Çevrim süresi |
| `setpoint_deviation` | °C | Hedef sapması |

Kümülatif sayaçlarda günlük tüketim, **pozitif farkların toplamı** olarak hesaplanır;
sayaç sıfırlansa bile rapor bozulmaz.

## Güvenlik ilkeleri

- ERP **salt-okunur**: PLC'ye yazma fonksiyonu yok. Brülör/acil durdurma/aşırı sıcaklık
  koruması PLC ve saha donanımında kalır.
- PLC'ler internete açılmaz; OT ağı ile ofis ağı firewall + segmentasyon ile ayrılır.
- Gateway **dışarıya** bağlanır (gelen port yok), MQTT TLS + kullanıcı/şifre ile çalışır.
- JWT + rol bazlı yetki; tüm kritik işlemler `audit_logs` tablosunda.
- Detaylar: [Güvenlik](docs/SECURITY.md)

## Proje yapısı

```
backend/            FastAPI + SQLAlchemy + MQTT abonesi + WebSocket
  app/api/          REST uçları (auth, furnaces, alarms, gateways, reports, users, ws)
  app/ingest.py     Telemetri işleme (idempotent, alarm diffleri, olaylar)
  tests/            pytest (19 test)
gateway/            Saha ajanı (PLC okuma + tampon + MQTT)
  gateway/plc/      simulator, modbus, opcua sürücüleri
  gateway/spool.py  SQLite store-and-forward
  tests/            pytest (7 test)
web/                React + TypeScript + Vite + Recharts
infra/              mosquitto (Docker) ve amqtt (yerel) yapılandırmaları
scripts/            dev.sh, demo_alarm.py, windows/ (EXE + servis kurulumu)
docs/               mimari, protokol, kurulum, güvenlik, yol haritası
```

## Test ve kalite

```bash
make test   # backend 19 + gateway 7 test
make lint   # ruff + TypeScript
```

CI (`.github/workflows/ci.yml`) her push/PR'da backend, gateway ve web işlerini çalıştırır.

## Gerçek fabrikaya geçiş

Sıra: **tek fırın, salt-okuma, doğrulama** → diğer fırınlar → raporlama → (opsiyonel) onaylı
setpoint gönderimi. Adım adım kontrol listesi: [PLC & Gateway](docs/PLC-GATEWAY.md) ve
[Yol haritası](docs/ROADMAP.md).

## Dokümanlar

- [Demo rehberi — neler yapabilirsiniz](docs/DEMO.md)
- [Mimari ve veri modeli](docs/ARCHITECTURE.md)
- [MQTT protokolü](docs/MQTT-PROTOCOL.md)
- [PLC bağlantısı ve gateway kurulumu](docs/PLC-GATEWAY.md)
- [Sunucuya kurulum (Docker/VPS)](docs/DEPLOYMENT.md)
- [Güvenlik](docs/SECURITY.md)
- [Yol haritası ve açık işler](docs/ROADMAP.md)
