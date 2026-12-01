#!/usr/bin/env python3
"""Demo / saha kabul testi: bir fırın için sahte telemetri ve alarm yayınlar.

Gerçek alarm zincirini (MQTT -> backend -> veritabanı -> WebSocket -> ERP -> onay)
PLC beklemeden test etmek için kullanılır.

Örnekler
--------
    # 60 saniye boyunca aşırı sıcaklık alarmı üret, sonunda temiz örnek gönder
    python scripts/demo_alarm.py --duration 60

    # Başka bir fırında sensör arızası uyarısı
    python scripts/demo_alarm.py --furnace ergitme-02 --code SENSOR_FAULT \
        --severity warning --message "Termokupl sinyali yok" --duration 30

    # Sadece tek bir temiz örnek gönder (alarmı kapatmak için)
    python scripts/demo_alarm.py --duration 0

Not: Simülatör gateway çalışırken kendi alarm listesini (genelde boş) gönderdiği
için üretilen alarm birkaç saniye içinde kapanır. Alarmı ekranda kalıcı görmek ve
onaylamak istiyorsanız önce gateway'i durdurun, betiği çalıştırın, sonra gateway'i
yeniden başlatın.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone

import aiomqtt


def build_payload(args: argparse.Namespace, seq: int, alarm_active: bool) -> dict:
    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    temperature = args.temperature if alarm_active else args.target - 2
    payload = {
        "schema": 1,
        "furnace": args.furnace,
        "gateway_id": args.gateway_id,
        "ts": now,
        "seq": seq,
        "quality": "good",
        "measurements": [
            {"tag": "temperature", "value": temperature, "unit": "°C"},
            {"tag": "target_temperature", "value": args.target, "unit": "°C"},
            {"tag": "burner", "value": True},
            {"tag": "status", "value": "heating"},
            {"tag": "gas_flow", "value": 12.5, "unit": "m³/h"},
        ],
        "alarms": [],
    }
    if alarm_active:
        payload["alarms"].append(
            {
                "code": args.code,
                "severity": args.severity,
                "message": args.message,
                "active": True,
            }
        )
    return payload


async def run(args: argparse.Namespace) -> int:
    topic = f"{args.topic_prefix}/{args.factory}/{args.furnace}/telemetry"
    print(f"→ Topic : {topic}")
    print(f"→ Broker: {args.host}:{args.port}")
    if args.duration > 0:
        print(f"→ {args.duration} sn boyunca '{args.code}' alarmı üretilecek\n")
    else:
        print("→ Tek temiz örnek gönderilecek (alarm varsa kapanır)\n")

    seq = 1
    try:
        async with aiomqtt.Client(hostname=args.host, port=args.port) as client:
            if args.duration <= 0:
                await client.publish(topic, json.dumps(build_payload(args, seq, False)), qos=1)
                print("[OK] Temiz örnek gönderildi.")
                return 0

            elapsed = 0.0
            while elapsed < args.duration:
                payload = build_payload(args, seq, True)
                await client.publish(topic, json.dumps(payload), qos=1)
                print(f"  [{elapsed:5.1f}s] {args.code} aktif · {args.temperature} °C")
                seq += 1
                await asyncio.sleep(args.interval)
                elapsed += args.interval

            await client.publish(topic, json.dumps(build_payload(args, seq, False)), qos=1)
            print("\n[OK] Alarm kapatıldı (temiz örnek gönderildi).")
    except aiomqtt.MqttError as exc:
        print(f"[HATA] MQTT bağlantısı kurulamadı: {exc}", file=sys.stderr)
        print("       Broker çalışıyor mu? (make broker / docker compose ps)", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Demo fırın alarmı / saha kabul testi")
    parser.add_argument("--host", default="127.0.0.1", help="MQTT broker (varsayılan 127.0.0.1)")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--topic-prefix", default="erp/v1")
    parser.add_argument("--factory", default="istanbul-1")
    parser.add_argument("--furnace", default="ergitme-01")
    parser.add_argument("--gateway-id", default="gw-istanbul-1")
    parser.add_argument("--code", default="OVER_TEMPERATURE", help="Alarm kodu")
    parser.add_argument(
        "--severity", default="critical", choices=["info", "warning", "critical"]
    )
    parser.add_argument("--message", default="Demo: fırın sıcaklığı hedefin üzerinde")
    parser.add_argument("--temperature", type=float, default=800.0, help="Alarm sırasındaki sıcaklık")
    parser.add_argument("--target", type=float, default=750.0, help="Hedef sıcaklık")
    parser.add_argument("--duration", type=float, default=60.0, help="Alarm süresi (sn, 0 = tek temiz örnek)")
    parser.add_argument("--interval", type=float, default=2.0, help="Yayın aralığı (sn)")
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
