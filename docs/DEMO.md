# Demo Rehberi — Neler Yapabilirsiniz?

Bu demo, **gerçek fabrikada çalışacak sistemin aynısıdır**; tek fark PLC yerine
bilgisayarınızda çalışan bir **fırın simülatörü** olmasıdır. Yani burada gördüğünüz her
ekran, alarm, grafik ve kesinti davranışı sahada da aynen çalışır.

Açılış: <http://localhost:8000> · Kullanıcı: `admin` / `admin123`

| Rol | Kullanıcı | Şifre | Ne yapabilir |
|---|---|---|---|
| Yönetici | `admin` | `admin123` | Her şey + kullanıcı yönetimi |
| Müdür | `mudur` | `mudur123` | Plan hedefi değiştirme, alarm onayı |
| Operatör | `operator` | `operator123` | İzleme, alarm onayı |

> Demo verisi hazır gelir: son **12 saatlik** sıcaklık/tüketim geçmişi, 3 fırın,
> tamamlanmış üretim çevrimleri ve kapanmış alarm kayıtları. Fırınlar açılışta
> ısınmaya başlar, hedefe ulaşınca "hedefte bekliyor" moduna geçer.

---

## 1. Kontrol paneli (ana ekran)

Göreceğiniz şeyler:

- **KPI'lar**: çalışan fırın sayısı, canlı ortalama sıcaklık, açık alarm sayısı,
  bugünkü gaz tüketimi (m³) ve enerji (kWh), saha gateway bağlantısı.
- **Fırın kartları**: her fırın için sıcaklık göstergesi (gauge), hedef, hedef sapması
  (+/- °C), brülör açık/kapalı, gaz debisi, bugünkü tüketim ve **son 30 dakikanın mini
  trendi**.
- **Saha gateway'i**: fabrika bilgisayarının bağlantısı, yerel tamponu, son görülme.

👆 **Deneyin:** Bir fırın kartına tıklayın. Kart üzerindeki değerler **sayfa
yenilenmeden** değişiyor (WebSocket canlı akış).

## 2. Fırın detayı

- Büyük sıcaklık göstergesi + hedef çizgisi, kalite bilgisi, "son veri X sn önce".
- **8 metrik kutusu**: hedef, sapma, brülör, gaz debisi, bugünkü gaz/enerji, ortalama
  sıcaklık, açık alarm.
- **Canlı grafik**: metrik seçin (sıcaklık, gaz debisi, gaz sayacı, enerji, hedef
  sapması) ve aralık seçin (1 saat / 6 saat / 24 saat / 3 gün). Geçmiş veri veritabanından
  gelir, yeni ölçümler grafiğe **anlık** eklenir.
- Sekmeler: **Alarmlar** (aktif + geçmiş), **Olaylar** (durum/brülör/hedef değişimleri),
  **Çevrimler** (üretim çevrimi geçmişi), **Gateway** (hangi ajan, sürüm, tampon).
- Sağda **plan hedefi**: müdür/yönetici değiştirebilir. Bu alan ERP'deki üretim planıdır,
  **PLC'ye yazılmaz** (güvenlik ilkesi).

👆 **Deneyin:** Grafikte "Gaz debisi" + "6 saat" seçin. Brülör açıkken ~12 m³/h,
kapalıyken 0 olduğunu göreceksiniz; bu, fırının gerçek çalışma ritmidir.

## 3. "Veri gecikti" — sistemin en önemli özelliği

Fırın ekranında 742 °C görüyorsanız, bunun **şu anki ölçüm** mü yoksa **internet kesikken
kalan eski değer** mi olduğunu bilmeniz gerekir. Demo bunu şöyle gösterir:

1. Gateway'i çalıştırdığınız terminalde **Ctrl+C** ile durdurun.
2. ~20 saniye bekleyin. Tüm kartlarda **"Veri gecikti"** etiketi çıkar, gauge grileşir,
   "Son veri 25 sn önce" yazar.
3. Gateway'i yeniden başlatın (`make gateway` veya `python -m gateway run --config
   config.demo.yaml`). 2 saniye içinde kartlar yeniden canlıya döner.

Bu davranış sahadaki gerçek senaryodur: PLC durursa veya gateway kapanırsa operatör
eski değeri yeni sanmaz.

## 4. İnternet kesintisi ve yerel tampon (store-and-forward)

En önemli dayanıklılık testi. Broker'ı durdurun:

1. Broker terminalinde **Ctrl+C** (veya `docker compose stop mqtt`).
2. Gateway logunda `MQTT koptu… (X s sonra tekrar)` mesajını görün.
3. `gateway/data/status.json` dosyasına bakın: `spool_pending` **artmaya başlar**
   (veriler silinmiyor, diske yazılıyor).
4. ERP'de değerler "gecikti" görünür — çünkü buluta ulaşan yeni veri yok.
5. Broker'ı yeniden başlatın. 10–20 saniye içinde `spool_pending` **0'a düşer**,
   grafikte **boşluk oluşmaz**; kesinti sırasında biriken tüm ölçümler sırayla buluta gider.

Demo yapılandırmasında bunun otomatik hali de var: **240 saniyede bir 40 saniyelik
kesinti** simüle edilir (`gateway/config.demo.yaml` → `demo.outage_enabled`). Bunu
kapatmak için `false` yapın.

> Yerel tamponu izlemek için: `python -c "import json;d=json.load(open('gateway/data/status.json'));print(d['spool_pending'], d['published_total'])"`

## 5. Alarm akışı

Simülatör gerçekçi alarmlar üretir:

- **DOOR_OPEN** — tahliye (tapping) fazının son yarısında, kapak açık uyarısı.
- **SENSOR_FAULT** — nadiren, sensör sinyali geçersiz (kalite `bad`).
- **OVER_TEMPERATURE** — hedefin 15 °C üzerine çıkarsa (normalde olmaz).

Beklemek istemiyorsanız test betiğiyle alarm enjekte edebilirsiniz:

```bash
# Gateway çalışırken kısa bir alarm (simülatör 2 sn içinde kapatır)
python scripts/demo_alarm.py --duration 8

# Kalıcı alarm + onay denemesi:
#   1) gateway terminalinde Ctrl+C
#   2) 60 saniyelik alarm üret:
python scripts/demo_alarm.py --code OVER_TEMPERATURE --severity critical --duration 60
#   3) ERP > Alarmlar > "Onayla" düğmesine basın (onaylayan kullanıcı görünür)
#   4) gateway'i yeniden başlatın; temiz veri gelince alarm kendiliğinden kapanır
```

Alarmlar sayfasında **Açık / Tümü** filtresi, önem derecesi, süre ve onay bilgisi var.
Onaylamak alarmı **kapatmaz**; kapanma ancak fiziksel durum düzelince (gateway temiz
liste gönderince) olur.

## 6. Rolleri deneyin

Aynı adresi farklı hesaplarla açın (gizli pencere kullanışlı):

| | Operatör | Müdür | Yönetici |
|---|---|---|---|
| Fırın/alarm/rapor görüntüleme | ✅ | ✅ | ✅ |
| Alarm onaylama | ✅ | ✅ | ✅ |
| Plan hedefi değiştirme | ❌ (form görünmez) | ✅ | ✅ |
| Kullanıcı yönetimi menüsü | ❌ | ❌ | ✅ |

👆 **Deneyin:** `operator` ile girin → fırın detayındaki "Plan hedefi" alanı yerine
yetki notu görünür, menüde "Kullanıcılar" yoktur. `admin` ile girin → Kullanıcılar
ekranından yeni kullanıcı oluşturun, rolünü değiştirin, devre dışı bırakın; o kullanıcıyla
giriş yapmayı deneyin.

## 7. Raporlar

Son 7 / 14 / 30 gün için günlük gaz ve enerji tüketimi, ortalama/maksimum sıcaklık.
Gaz ve enerji arasında geçiş yapın; tabloda fırın bazında günlük değerler var.

Not: Demo verisi 12 saatlik olduğu için önceki günler boş görünebilir; yeni günler
doldukça tablo zenginleşir. Tüketim, sayaç farklarından hesaplanır; sayaç sıfırlansa
bile rapor bozulmaz.

## 8. Gateway sağlığı

"Gateway" menüsünde: çevrimiçi/çevrimdışı, PLC bağlantısı, yazılım sürümü, **yerel
tampondaki kayıt sayısı**, son görülme. Altta sistemin akış şeması var.

## 9. API ve entegrasyon

### Swagger'da giriş yapmak (Authorize)

<http://localhost:8000/docs> → sağ üstteki **Authorize** düğmesi:

| Alan | Değer |
|---|---|
| `username` | `admin` |
| `password` | `admin123` |
| `client_id` / `client_secret` | **boş bırakın** (sistemde OAuth2 istemci kaydı yok) |
| Scopes | boş bırakın |
| Client credentials location | **Authorization header** (varsayılan) |

**Authorize** → **Close**. Kilit ikonları kapanır; artık her ucun **Try it out** düğmesi
çalışır. Token `ACCESS_TOKEN_MINUTES` (varsayılan 12 saat) boyunca geçerlidir.
Yeniden giriş için Authorize → **Logout**.

> Bu pencere OAuth2 "password" akışını kullanır: form verisi
> `POST /api/auth/token` ucuna gider. Web arayüzü ise JSON kullanan
> `POST /api/auth/login` ucunu kullanır; ikisi de aynı hesaplarla çalışır.

### Diğer araçlar

- Sağlık: <http://localhost:8000/api/health> (veritabanı, MQTT, sayaçlar)
- Gateway testi: `python -m gateway check --config gateway/config.demo.yaml`
  (her fırın için PLC'ye bağlanıp tek okuma yapar, değerleri yazar)
- Terminalden token almak:
  ```bash
  curl -s -X POST localhost:8000/api/auth/login \
    -H 'Content-Type: application/json' \
    -d '{"username":"admin","password":"admin123"}'
  ```

## 10. Bu demo ne DEĞİL?

- **Gerçek PLC yok**: veriler simülatörden geliyor. Gerçek PLC için `gateway/config.yaml`
  içindeki `driver: modbus` / `driver: opcua` blokları doldurulur; başka hiçbir şey
  değişmez (bkz. [PLC-GATEWAY.md](PLC-GATEWAY.md)).
- **PLC'ye yazma yok**: ERP'den fırına komut/setpoint gönderilmez. Fırın güvenliği
  PLC'de kalır ([SECURITY.md](SECURITY.md)).
- **Bildirim yok**: alarmlar yalnızca arayüzde; e-posta/SMS/Telegram yol haritasında.
- **Stok/sipariş/fatura yok**: bu bir izleme + üretim raporlama ERP'si; ticari ERP
  modülleri kapsam dışı.
- **Çoklu fabrika yetkilendirmesi yok**: şema hazır ama kullanıcı-fabrika kısıtı yok.
- Demo hesapları ve 12 saatlik demo geçmişi **varsayılan açıktır**; üretimde
  `SEED_DEMO=false` ve güçlü şifreler gerekir.

---

## Sırada ne var?

1. **PLC marka/modelini netleştirin** (OPC UA var mı, lisans? yoksa Modbus haritası).
2. Tek fırında **salt-okuma pilot**: `gateway check` ile değerleri operatör ekranıyla
   karşılaştırın, kesinti testini yapın.
3. Operatör geri bildirimiyle ekranları sadeleştirin (hangi metrikler önemli, hangi
   alarmlar kritik).
4. Sonra sırayla: diğer fırınlar → bildirim kanalları → rapor maliyet alanları.

Ayrıntılı kontrol listesi: [PLC-GATEWAY.md](PLC-GATEWAY.md) §7 ·
Yol haritası: [ROADMAP.md](ROADMAP.md)
