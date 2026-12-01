# Sunucuya Kurulum

Hedef: bir VPS üzerinde MQTT broker + PostgreSQL + ERP (API/Web) + saha gateway'leri.

## 1. Docker Compose ile (önerilen)

```bash
git clone <repo> /opt/firin-erp && cd /opt/firin-erp
cp .env.example .env

# ZORUNLU: üretim sırları
python3 -c "import secrets;print('JWT_SECRET='+secrets.token_hex(32))" >> .env
# .env içinde: ENV=prod, SEED_DEMO=false, POSTGRES_PASSWORD=<güçlü>

docker compose up -d --build
docker compose ps
```

Erişim: `http://<sunucu>:8000` → ilk giriş `admin/admin123` **hemen değiştirin**
(Kullanıcılar ekranı veya `PATCH /api/users/1`).

Servisler:

| Servis | Port | Not |
|---|---|---|
| `backend` | 8000 | REST + WebSocket + React (tek port) |
| `mqtt` | 1883 | Dışarıya açmayın; TLS için 8883 kullanın |
| `db` | 5432 | Dışarıya açmayın (geliştirme dışında) |
| `gateway` | – | Yalnızca demo simülatörü; sahada kaldırın |

Sahada gerçek gateway çalışacaksa compose'dan `gateway` servisini kaldırın veya profille
ayırın (`docker compose up -d mqtt db backend`).

## 2. Ortam değişkenleri

| Değişken | Örnek | Açıklama |
|---|---|---|
| `ENV` | `prod` | `prod` olduğunda CORS kısıtlanır |
| `DATABASE_URL` | `postgresql+asyncpg://erp:***@db:5432/erp` | PostgreSQL (SQLite de desteklenir) |
| `JWT_SECRET` | 64 karakter hex | **Mutlaka değiştirin** |
| `ACCESS_TOKEN_MINUTES` | `720` | Oturum süresi |
| `MQTT_HOST` / `MQTT_PORT` | `mqtt` / `1883` | Broker |
| `MQTT_TLS` | `true` | Üretimde açık |
| `MQTT_CA_CERT` | `/certs/ca.pem` | CA sertifika yolu |
| `RETENTION_DAYS` | `30` | Ham veri saklama süresi |
| `STALE_AFTER_SECONDS` | `20` | "Veri gecikti" eşiği |
| `SEED_DEMO` | `false` | Demo fırın/geçmiş verisini kapatır |

## 3. HTTPS ve reverse proxy

WebSocket kullandığımız için proxy'de `Upgrade` başlıkları iletilmelidir.

**Caddy (en kısa yol):**

```
erp.ornekfabrika.com {
    reverse_proxy 127.0.0.1:8000
}
```

**Nginx:**

```nginx
server {
    listen 443 ssl http2;
    server_name erp.ornekfabrika.com;

    ssl_certificate     /etc/letsencrypt/live/erp.ornekfabrika.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/erp.ornekfabrika.com/privkey.pem;

    client_max_body_size 2m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /ws/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_read_timeout 3600s;
    }
}
```

Compose'da 8000 portunu dışarıya kapatıp yalnızca proxy'ye açmak için
`ports: ["127.0.0.1:8000:8000"]` kullanın.

## 4. MQTT güvenliği (üretim)

1. Anonim erişimi kapatın:
   ```
   allow_anonymous false
   password_file /mosquitto/config/passwd
   ```
2. Kullanıcıları oluşturun:
   ```bash
   docker compose exec mqtt mosquitto_passwd -b -c /mosquitto/config/passwd erp-backend '<şifre>'
   docker compose exec mqtt mosquitto_passwd -b /mosquitto/config/passwd gw-istanbul-1 '<şifre>'
   ```
3. TLS dinleyicisi ekleyin (8883) ve 1883'ü yalnızca iç ağa bırakın:
   ```
   listener 8883 0.0.0.0
   cafile   /mosquitto/certs/ca.crt
   certfile /mosquitto/certs/server.crt
   keyfile  /mosquitto/certs/server.key
   ```
4. Topic ACL için `docs/MQTT-PROTOCOL.md` §9.
5. Gateway `config.yaml` → `cloud.mqtt.tls: true`, `port: 8883`, `ca_cert: ...`.

Backend tarafında `MQTT_USERNAME`, `MQTT_PASSWORD`, `MQTT_TLS=true` ayarlanır.

## 5. Veritabanı yedekleme

```bash
# Günlük yedek (cron)
docker compose exec -T db pg_dump -U erp -d erp | gzip > /backup/erp-$(date +%F).sql.gz

# Geri yükleme
gunzip -c /backup/erp-2026-12-01.sql.gz | docker compose exec -T db psql -U erp -d erp
```

Yedekleri başka bir makineye/nesne depolamaya kopyalayın; yedeği geri yükleme testi yapın.

## 6. Güncelleme

```bash
git pull
docker compose up -d --build
docker compose logs -f backend --tail=50
```

Şema değişiklikleri: prototipte tablolar otomatik oluşturulur (`create_all`),
**mevcut tablolara kolon eklemez**. Üretimde Alembic migration eklenmesi önerilir
(yol haritasında).

## 7. İzleme ve sağlık

- `GET /api/health`: veritabanı, MQTT bağlantısı, mesaj/örnek sayaçları, açık WebSocket
  istemci sayısı. Docker healthcheck bu uca bakar.
- `docker compose logs -f backend` — MQTT tekrar bağlanmaları, alarm açılma/kapanmaları.
- Gateway tarafında `data/status.json` ve servis logu.
- Öneri: uptime izleme (Uptime Kuma / Healthchecks) + `/api/health` alarmı.

## 8. Boyutlandırma (başlangıç)

| Öğe | Öneri |
|---|---|
| VPS | 2 vCPU / 4 GB RAM / 40 GB SSD |
| Fırın | 1–20 fırın, 2 sn örnekleme rahat |
| Veri | Fırın başına ~9 tag × 43.200 örnek/gün ≈ 390 bin satır/gün |
| Saklama | 30 gün ham (~12 milyon satır) → sonrası rollup önerilir |
| Disk | 30 gün ham veri ≈ 2–4 GB (indekslerle) |

Daha yüksek hacimde: TimescaleDB, partition, `COPY` ile toplu yazma, rollup tabloları
(bkz. `docs/ARCHITECTURE.md` §8).

## 9. Yayına çıkış kontrol listesi

- [ ] `JWT_SECRET` üretildi, `.env` repoya eklenmedi
- [ ] Demo kullanıcıları silindi/şifreleri değişti, `SEED_DEMO=false`
- [ ] HTTPS aktif, HTTP yönlendirmesi var
- [ ] MQTT anonim kapalı, TLS açık, ACL tanımlı
- [ ] PostgreSQL dışarıya kapalı, güçlü şifre
- [ ] Yedekleme + geri yükleme testi yapıldı
- [ ] `RETENTION_DAYS` işletme politikasına uygun
- [ ] Gateway servisi otomatik başlıyor, kesinti testi geçildi
- [ ] İzleme/aları kuruldu, log rotasyonu var
