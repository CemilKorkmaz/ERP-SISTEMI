# MQTT Protokolü

Sürüm: **v1** · Prefix: `erp/v1` (`MQTT_TOPIC_PREFIX` ile değiştirilebilir)

## 1. Topic ağacı

| Topic | Yön | Retained | Açıklama |
|---|---|---|---|
| `erp/v1/<fabrika>/<fırın>/telemetry` | Gateway → Bulut | hayır | Ölçüm (tek örnek veya batch) |
| `erp/v1/<fabrika>/gateway/<gateway_id>/status` | Gateway → Bulut | **evet** | Canlılık, sürüm, tampon, PLC durumu |
| `erp/v1/<fabrika>/gateway/<gateway_id>/status` (LWT) | Broker → Bulut | evet | Gateway koptuğunda `online:false` |

QoS 1 kullanılır. Retained durum sayesinde backend geç başlasa bile son gateway durumunu alır.

Örnek:
```
erp/v1/istanbul-1/ergitme-01/telemetry
erp/v1/istanbul-1/gateway/gw-istanbul-1/status
```

`<fırın>` değeri ERP'deki `furnaces.code` ile eşleşir. Kayıtlı olmayan bir kod gelirse
backend fırını otomatik oluşturur (adı = kod, tipi = `other`) ve uyarı loglar.

## 2. Telemetri — tek örnek

```json
{
  "schema": 1,
  "furnace": "ergitme-01",
  "gateway_id": "gw-istanbul-1",
  "ts": "2026-12-01T17:50:00.000Z",
  "seq": 12877,
  "quality": "good",
  "measurements": [
    { "tag": "temperature", "value": 742.5, "unit": "°C" },
    { "tag": "target_temperature", "value": 750.0, "unit": "°C" },
    { "tag": "burner", "value": true },
    { "tag": "status", "value": "heating" },
    { "tag": "gas_flow", "value": 12.5, "unit": "m³/h" },
    { "tag": "gas_total_m3", "value": 2380.41, "unit": "m³" },
    { "tag": "energy_kwh", "value": 23090.0, "unit": "kWh" }
  ],
  "alarms": [
    {
      "code": "OVER_TEMPERATURE",
      "severity": "critical",
      "message": "Fırın sıcaklığı hedefin 15 °C üzerinde",
      "active": true
    }
  ]
}
```

Kurallar:

- `ts` **saat dilimi içermelidir** (ISO-8601, `Z` veya `+03:00`). Aksi halde mesaj reddedilir.
- `tag`: `^[a-z0-9_.]{1,48}$` (küçük harfe çevrilir, boşluk/`-` yerine `_`).
- Sayısal olmayan değerler yalnızca bilinen durum etiketlerinde kullanılır:
  `burner`, `status`, `door`, `mode`, `alarm_code`.
- `quality`: `good` | `bad` | `uncertain`. Sensör arızasında `bad` gönderilir; değer
  yine kaydedilir ama "geçersiz" olarak işaretlenir.

## 3. Telemetri — batch (gateway varsayılanı)

Gateway, her yayında tamponundaki en eski kayıtları (en fazla `batch_size`, varsayılan 120)
tek mesajda gönderir. Alanlar tek örnekle aynıdır, `samples` dizisi içindedir:

```json
{
  "schema": 1,
  "gateway_id": "gw-istanbul-1",
  "factory": "istanbul-1",
  "sent_at": "2026-12-01T17:50:06.120Z",
  "samples": [
    { "furnace": "ergitme-01", "ts": "...", "seq": 12877, "measurements": [...], "alarms": [...] },
    { "furnace": "ergitme-01", "ts": "...", "seq": 12878, "measurements": [...], "alarms": [...] }
  ]
}
```

Batch içinde farklı fırınların örnekleri **bulunmamalıdır** (topic fırın bazlıdır).

## 4. Gateway durumu (retained)

```json
{
  "gateway_id": "gw-istanbul-1",
  "name": "Fabrika Bilgisayarı - İstanbul",
  "factory": "istanbul-1",
  "online": true,
  "version": "1.0.0",
  "plc_ok": true,
  "buffered_samples": 0,
  "ts": "2026-12-01T17:50:06.120Z",
  "details": {
    "furnaces": ["ergitme-01", "ergitme-02", "homojen-01"],
    "published_total": 12877
  }
}
```

Varsayılan olarak 30 saniyede bir yayınlanır (`status_interval_s`). Backend, durum
mesajını aldıkça `gateways` kaydını günceller.

**LWT (will):** Gateway bağlanırken broker'a şu mesajı bırakır; bağlantı habersiz koparsa
broker bunu retained olarak yayınlar:

```json
{ "gateway_id": "gw-istanbul-1", "online": false, "reason": "connection_lost", "ts": "..." }
```

## 5. Idempotency

Aynı `(furnace, ts, tag)` tekrar gelirse backend yazmaz. Bu nedenle:

- QoS 1 tekrarları güvenlidir.
- Gateway `wait_for_publish` sonrası kaydı "gönderildi" işaretler; arada kopma olursa
  kayıt yeniden gönderilir ve yine çiftlenmez.
- Yeniden gönderim sırasında `seq` değişmez (orijinal örnek korunur).

## 6. Alarm bildirimi

Her örnekte **o an aktif alarmların tam listesi** gönderilir (`active: true`). Backend:

1. Gelen listede olup DB'de açık olmayan kodlar için alarm açar.
2. DB'de açık olup listede olmayan kodların `ended_at` alanını örneğin `ts` değeriyle kapatır.
3. Aynı anda aynı kod için ikinci açık alarm oluşturmaz.

`active: false` gönderilen bir alarm da kapanmış sayılır (gateway "aaldı" mantığı
kullanıyorsa). Önerilen: yalnızca aktifleri göndermek.

## 7. Sürümleme ve uyumluluk

- `schema: 1` alanı ileride kırıcı değişiklikler için ayrılmıştır.
- Yeni ölçüm etiketleri geriye dönük uyumludur (bilinmeyen sayısal tag'ler kaydedilir).
- Kırıcı değişiklikte topic prefix `erp/v2` olarak açılır; iki sürüm bir süre birlikte çalışır.

## 8. Elle test

```bash
# Durum dinle
mosquitto_sub -h localhost -t 'erp/v1/#' -v

# Tek örnek yayınla
mosquitto_pub -h localhost -q 1 \
  -t 'erp/v1/istanbul-1/ergitme-01/telemetry' \
  -m '{"furnace":"ergitme-01","ts":"2026-12-01T10:00:00Z","measurements":[{"tag":"temperature","value":744.2,"unit":"°C"},{"tag":"status","value":"holding"},{"tag":"burner","value":false}],"alarms":[]}'

# Retained gateway durumunu oku
mosquitto_sub -h localhost -t 'erp/v1/istanbul-1/gateway/+/status' -C 1
```

`mosquitto_pub`/`sub` gateway'in `check` komutuyla aynı işi yapar; saha devreye almada
broker'a erişim testleri için kullanışlıdır.

## 9. Broker ACL önerisi (üretim)

```
# Gateway yalnızca kendi fırınlarına yazar
user gw-istanbul-1
topic write erp/v1/istanbul-1/ergitme-01/telemetry
topic write erp/v1/istanbul-1/ergitme-02/telemetry
topic write erp/v1/istanbul-1/homojen-01/telemetry
topic write erp/v1/istanbul-1/gateway/gw-istanbul-1/status
topic read  erp/v1/istanbul-1/gateway/gw-istanbul-1/status

# Backend tüm fabrikayı okur
user erp-backend
topic read erp/v1/#
```

Ayrıca TLS zorunlu tutulmalı, anonim erişim kapatılmalıdır (bkz. `DEPLOYMENT.md`).
