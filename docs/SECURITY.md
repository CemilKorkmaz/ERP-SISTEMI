# Güvenlik

Bu sistem gerçek fırınlara bağlanır. Buradaki en önemli kural şudur:

> **ERP bir güvenlik sistemi değildir.** Brülör kontrolü, acil durdurma, aşırı sıcaklık
> koruması ve gaz kaçağı emniyeti PLC ve sertifikalı saha donanımında kalır. ERP yalnızca
> izler, kaydeder ve raporlar.

## 1. Temel ilkeler

1. **Salt-okunur**: Gateway'de yazma fonksiyonu, ERP'de PLC'ye komut yolu yoktur.
   `setpoint_deviation` gibi hesaplar yalnızca okuma verisinden türetilir. Arayüzdeki
   "plan hedefi" alanı ERP veritabanında tutulur, PLC'ye gönderilmez.
2. **Tek yönlü bağlantı**: Gateway buluta *dışarıya* bağlanır; fabrikada gelen port açılmaz.
3. **Ağ ayrımı**: OT (PLC) ağı ile IT (ofis/internet) ağı firewall ve VLAN ile ayrılır.
   PLC'ler internete açılmaz.
4. **En az yetki**: Broker kullanıcıları yalnızca kendi topic'lerine yazabilir; ERP
   kullanıcıları rollere göre yetkilidir.
5. **Varsayılanı güvenli**: Üretimde anonim MQTT kapalı, TLS açık, demo hesaplar kaldırılmış.

Bu ilkeler NIST SP 800-82 (endüstriyel kontrol sistemleri güvenliği) ve IEC 62443'in
savunduğu ağ segmentasyonu / en az ayrıcalık yaklaşımıyla uyumludur. (Uyumluluk iddiası
değil; tasarım yönü.)

## 2. Ağ mimarisi

```
İnternet
   │  (yalnızca giden bağlantı: TLS 8883)
   ▼
Firewall ── DMZ ── MQTT Broker ── ERP Backend / PostgreSQL
   ▲
   │  (yalnızca giden)
Fabrika ── Gateway ── OT switch ── PLC'ler
   (PLC'ler interneti görmez; gateway'de gelen port yok)
```

Öneriler:

- OT ve IT arasında **endüstriyel firewall** veya en azından ayrı VLAN + kural seti.
- Gateway'den PLC'ye yalnızca gerekli port (502 / 4840) izinli.
- Fabrika internet bağlantısında sabit IP/allowlist varsa broker'a yalnızca o IP'den izin.
- Yönetim erişimi (RDP/SSH) VPN + MFA arkasında.

## 3. Gateway sertleştirme

- Windows güncellemeleri açık, ayrı yerel kullanıcı hesabı (yetkisiz kullanıcı yok).
- Gateway yalnızca PLC okuma ve MQTT görevi yapar; ofis e-postası/tarayıcı ile kullanılmaz.
- Servis olarak **SYSTEM yerine ayrılmış düşük yetkili kullanıcı** ile çalıştırın.
- `config.yaml` dosya izinleri kısıtlanır (broker şifresi içerir).
- Antivirüs dışlaması yerine imzalı EXE tercih edin; imkan varsa kod imzalama sertifikası.
- Log dosyaları izlenir; tekrar eden bağlantı hataları ağ sorunu işaretidir.

## 4. MQTT güvenliği

- TLS 1.2+ zorunlu (`cloud.mqtt.tls: true`, `ca_cert`).
- Kullanıcı/şifre + topic ACL (bkz. `MQTT-PROTOCOL.md` §9); anonim erişim kapalı.
- Gateway başına ayrı kullanıcı: bir gateway ele geçirilirse diğer fabrikaların
  topic'lerine yazamaz.
- Broker yönetim arayüzü (EMQX dashboard) internete kapalı.
- `retain` yalnızca durum topic'inde; telemetride kullanılmaz (yanlış "son değer" riski).

## 5. Uygulama güvenliği

| Konu | Uygulama |
|---|---|
| Parola saklama | PBKDF2-HMAC-SHA256, 200.000 iterasyon, kullanıcı başına rastgele salt |
| Oturum | JWT (HS256), `JWT_SECRET` ortam değişkeni, süre `ACCESS_TOKEN_MINUTES` |
| Yetkilendirme | `admin` (kullanıcı yönetimi + tümü), `manager` (hedef/onay), `operator` (izleme/onay) |
| Denetim | Giriş, kullanıcı değişikliği, hedef değişikliği, alarm onayı `audit_logs` |
| Girdi doğrulama | Pydantic şemaları; tag regex, zaman dilimi zorunluluğu, değer aralığı |
| SQL injection | SQLAlchemy parametreli sorgular |
| XSS | React varsayılan kaçış; `dangerouslySetInnerHTML` yok |
| CORS | `ENV=prod` iken kısıtlı |
| Başlıklar | `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin` |

**Yapılması gerekenler (üretim):**

- İlk girişte şifre değiştirme zorunluluğu ve parola politikası.
- Giriş denemesi hız sınırı (rate limit) ve kilitleme.
- Yenileme token'ı / kısa erişim token'ı + refresh akışı.
- İki faktörlü doğrulama (müdür/admin için).

## 6. Veritabanı

- Güçlü şifre, yalnızca iç ağdan erişim, şifreli disk (VPS sağlayıcı özelliği).
- Günlük yedek + düzenli geri yükleme testi; yedekler şifreli saklanır.
- Ham telemetri kişisel veri içermez; yine de saklama süresi (`RETENTION_DAYS`) işletme
  politikasıyla uyumlu olmalı.

## 7. Olay müdahalesi

Bir gateway'in ele geçirildiğinden şüpheleniliyorsa:

1. Broker'da o gateway kullanıcısını devre dışı bırakın (topic ACL iptali).
2. Gateway'i ağdan ayırın; PLC tarafında değişiklik olmadığını doğrulayın (sistem
   salt-okunur olduğu için PLC programına yazma yapılamaz).
3. `telemetry_samples.received_at` ve broker loglarından anormal zaman damgalarını inceleyin.
4. Şifreleri ve `JWT_SECRET`'i yenileyin; tüm oturumları kapatın.
5. Gerekirse fırın başına `furnaces.is_active=false` ile ekranlardan gizleyin.

## 8. Bilinen sınırlar

- Demo varsayılan hesapları üretimde **kaldırılmalıdır**.
- JWT iptal listesi (revocation) yok; token süresi dolana kadar geçerlidir.
- MQTT istemci sertifikası (mTLS) henüz desteklenmiyor; kullanıcı/şifre + TLS kullanılıyor.
- İletişim şifrelemesi TLS'e dayanır; uçtan uca şifreleme yoktur (saha–bulut arası TLS yeterli).
