# PLC Bağlantısı ve Gateway Kurulumu

Gateway, fabrika bilgisayarında (Windows) çalışan, PLC'den **yalnızca okuyan**, veriyi
yerel olarak tamponlayan ve MQTT ile buluta gönderen ajandır. Fırının web sayfası
yayınlaması gerekmez; arayüz tamamen sunucudadır.

## 1. Kurulum seçenekleri

### A) Python ile (önerilen: geliştirme ve ilk saha testleri)

```powershell
# Windows'ta Python 3.11+ kurulu olmalı
cd C:\
git clone <repo> FurnaceGateway
cd FurnaceGateway\gateway
py -m venv .venv
.venv\Scripts\pip install ".[plc]"
copy config.example.yaml config.yaml
```

Gerçek PLC için `config.yaml` içindeki fırınları `modbus` veya `opcua` sürücüsüne çevirin,
`simulator` bloklarını kaldırın.

### B) Tek dosya EXE

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\build-exe.ps1
```

`dist\furnace-gateway.exe` + `config.yaml` oluşur. EXE'yi istediğiniz klasöre kopyalayın.

### C) Windows servisi (otomatik başlatma)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows\install-service.ps1 `
  -Executable "C:\FurnaceGateway\furnace-gateway.exe" `
  -ConfigPath "C:\FurnaceGateway\config.yaml"
```

- **NSSM varsa** onu kullanır: otomatik yeniden başlatma, log dosyası, log rotasyonu.
- Yoksa yerleşik `sc.exe` ile `SERVICE_AUTO_START` oluşturur ve hata durumunda yeniden
  başlatma politikası tanımlar.

Kontrol:
```powershell
Get-Service FurnaceGateway
Get-Content C:\FurnaceGateway\gateway.log -Tail 50
```

## 2. Yapılandırma dosyası

Tam örnek: [`gateway/config.example.yaml`](../gateway/config.example.yaml)

| Alan | Açıklama |
|---|---|
| `id`, `factory` | Gateway kimliği ve topic'teki fabrika kodu |
| `cloud.mqtt.host/port` | Broker adresi (üretimde TLS 8883) |
| `cloud.mqtt.username/password` | Broker kimlik bilgileri (üretimde zorunlu) |
| `cloud.mqtt.tls`, `ca_cert` | TLS ve sertifika doğrulama |
| `cloud.publish_interval_s` | Tampon boşaltma turu (varsayılan 5 sn) |
| `cloud.batch_size` | Tek mesajdaki maksimum örnek (120) |
| `cloud.status_interval_s` | Canlılık mesajı sıklığı (30 sn) |
| `buffer.path` | Yerel SQLite tampon dosyası |
| `buffer.max_samples` | Disk koruması (aşılırsa en eski gönderilmemiş kayıt düşer) |
| `plc.poll_interval_s` | PLC okuma periyodu (2 sn) |
| `plc.reconnect_delay_s` | Hata sonrası bekleme |
| `demo.outage_*` | Demo ağ kesintisi simülasyonu (sahada kapatın) |
| `furnaces[].driver` | `simulator` / `modbus` / `opcua` |

Ortam değişkenleri YAML'i ezer: `MQTT_HOST`, `MQTT_PORT`, `MQTT_USERNAME`,
`MQTT_PASSWORD`, `MQTT_TLS`, `MQTT_CA_CERT`, `GATEWAY_ID`, `FACTORY_CODE`, `LOG_LEVEL`.

## 3. Modbus TCP örneği

```yaml
furnaces:
  - code: ergitme-03
    name: "Ergitme Fırını 3"
    driver: modbus
    modbus:
      host: 10.10.0.21        # OT ağındaki PLC
      port: 502
      unit: 1                 # slave/device id
      byte_order: big         # 32-bit değerlerde kelime sırası
      registers:
        temperature:        { address: 100, type: uint16, scale: 0.1,  unit: "°C" }
        target_temperature: { address: 101, type: uint16, scale: 0.1,  unit: "°C" }
        gas_flow:           { address: 120, type: uint32, scale: 0.01, unit: "m³/h" }
        burner:             { address: 110, type: uint16, bool_from: nonzero }
        status:             { address: 111, type: uint16 }
```

Desteklenen tipler: `uint16`, `int16`, `uint32`, `int32`, `float32`.
`scale` ve `offset` uygulanır: `gerçek = ham * scale + offset`.

> `status` sayısal bir register ise gateway onu sayı olarak gönderir; ERP'de anlamlı
> durum adına çevirmek için PLC tarafında string/opcua kullanın veya ingest katmanında
> eşleme ekleyin (yol haritasında).

**Okuma adresleri:** çoğu PLC'de `address` alanına ham adres yazılır (40001 → 0).
Marka/model ile doğrulayın.

## 4. OPC UA örneği

```yaml
furnaces:
  - code: homogen-02
    name: "Homojenleştirme Fırını 2"
    driver: opcua
    opcua:
      endpoint: "opc.tcp://10.10.0.31:4840"
      security: basic256sha256     # sertifika gerektirir
      username: opcuser
      password: "***"
      nodes:
        temperature: "ns=2;s=Channel1.Device1.Temperature"
        target_temperature: "ns=2;s=Channel1.Device1.SetPoint"
        burner: "ns=2;s=Channel1.Device1.Burner"
        status: "ns=2;s=Channel1.Device1.State"
        gas_flow: "ns=2;s=Channel1.Device1.GasFlow"
      units:
        temperature: "°C"
        gas_flow: "m³/h"
```

Notlar:

- Her PLC'de OPC UA sunucusu **bulunmaz**; marka/model ve lisans kontrol edilmelidir.
- OPC UA yoksa Modbus TCP veya bir OPC UA gateway kullanılabilir.
- Sertifikalı bağlantıda `cert.pem`/`key.pem` yolları uygulama dizinine göre verilir.

## 5. Komut satırı

```bash
python -m gateway check --config config.yaml   # her fırın için bağlan + tek okuma
python -m gateway run   --config config.yaml   # ajanı çalıştır
python -m gateway show-config --config config.yaml
```

`check` çıktısı saha devreye almada en hızlı doğrulama aracıdır: okunan etiketleri ve
alarmları JSON olarak yazar, hata varsa çıkış kodu 1'dir.

## 6. Dayanıklılık: internet kesilirse

1. Gateway PLC'den okumaya devam eder.
2. Her örnek `data/spool.sqlite3` dosyasına yazılır (`pending`).
3. Yayın başarılı olduğunda kayıt `sent_at` ile işaretlenir (silinmez, 48 saat sonra temizlenir).
4. Bağlantı gelince **eskiden yeniye** batch'ler halinde gönderilir.
5. ERP'de geçmiş grafikler kesintiyi "boşluk" olarak değil, gecikmeli de olsa tam veri olarak gösterir.

Demo ile doğrulama (`config.demo.yaml` içinde `demo.outage_enabled: true`):

```bash
python -m gateway run --config config.demo.yaml
# 240 sn'de bir 40 sn yayın durur; aynı anda:
watch -n 5 'python -c "import json;d=json.load(open(\"data/status.json\"));print(d[\"simulated_offline\"], d[\"spool_pending\"], d[\"published_total\"])"'
```

Kesinti sırasında `spool_pending` artar, kesinti bitince hızla 0'a düşer.

## 7. Gerçek PLC devreye alma kontrol listesi

1. **Ağ**: Gateway, OT ağındaki PLC'ye erişebiliyor mu? (`ping`, port testi). PLC internete
   açık değil.
2. **Salt-okuma**: Yalnızca read fonksiyonları kullanılıyor; PLC programına yazma yok.
3. **Adres doğrulama**: `gateway check` değerleri PLC operatör ekranı ve el terminaliyle
   karşılaştırılır (±0.5 °C tolerans).
4. **Ölçek**: `scale`/`offset` doğru mu? (0–1000 → 0.0–100.0 gibi tuzaklar)
5. **Zaman**: PLC saati ile gateway saati arasındaki fark ölçülür; NTP önerilir.
6. **Kalite**: Sensör arızasında PLC ne döndürüyor? (sabit değer, `bad` kalite, hata kodu)
7. **Alarm eşleme**: PLC alarm kodları → ERP `code`/`severity`/`message` tablosu.
8. **Kesinti testi**: Ağ kablosu çekilir, 5 dakika beklenir, geri takılır; ERP'de veri
   tamamlanıyor mu?
9. **Servis**: Windows açılışında otomatik başlıyor mu? (yeniden başlatma testi)
10. **Güvenlik**: Broker TLS, kullanıcı/şifre, topic ACL; gateway'in gelen portu kapalı.

## 8. Sorun giderme

| Belirti | Olası neden | Çözüm |
|---|---|---|
| `PLC bağlantı hatası: ...` | IP/port yanlış, firewall, PLC kapalı | `gateway check`, ağ testi |
| Değerler 10 kat büyük/küçük | `scale` hatası | Register haritasını düzelt |
| `Modbus yanıt hatası (adres 100)` | Adres tipi/aralığı yanlış | Holding register ve tipi doğrula |
| `asyncua kurulu değil` | Opsiyonel bağımlılık yok | `pip install ".[plc]"` |
| ERP'de veri yok ama gateway okuyor | MQTT bağlantısı yok | `status.json` → `mqtt_connected`, broker logu |
| `spool_pending` sürekli artıyor | Broker erişilemiyor / kimlik hatası | `MQTT_HOST`, kullanıcı/şifre, TLS sertifikası |
| Değerler "gecikti" görünüyor | PLC/gateway durdu | Servis durumu, `status.json` |
| Aynı veriler iki kez | Beklenen: QoS 1 | Backend idempotent; `duplicates` normaldir |

## 9. Paketleme notları

- EXE, `config.yaml` ve `data/` klasörünü yanında bekler.
- Log dosyaları NSSM tarafından döndürülür (`AppRotateBytes`).
- Antivirüs/kurumsal politika EXE'yi engelliyorsa Python + servis kurulumu kullanın.
- Uzaktan güncelleme için EXE'yi durdurup değiştirip servisi yeniden başlatmak yeterlidir;
  tampon dosyası korunur, gönderilmemiş veriler kaybolmaz.
