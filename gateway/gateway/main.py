"""Gateway komut satırı arayüzü.

Kullanım:
    python -m gateway run --config config.yaml     # servis olarak çalıştır
    python -m gateway check --config config.yaml   # PLC bağlantısını test et
    python -m gateway show-config --config config.yaml
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import logging
import sys
from pathlib import Path

from . import __version__
from .agent import run_agent
from .config import GatewayConfig, load_config
from .plc import build_adapter


def _setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )


async def _check(config: GatewayConfig) -> int:
    """Her fırın için PLC'ye bağlanıp tek bir okuma yapar (saha devreye alma testi)."""
    failures = 0
    print(f"Gateway: {config.id}  fabrika: {config.factory}")
    print(f"MQTT    : {config.cloud.mqtt.host}:{config.cloud.mqtt.port} "
          f"(TLS={'açık' if config.cloud.mqtt.tls else 'kapalı'})")
    for furnace in config.furnaces:
        adapter = build_adapter(furnace, timeout=config.plc.timeout_s)
        try:
            await adapter.connect()
            reading = await adapter.read()
            values = {m.tag: m.value for m in reading.measurements}
            print(f"\n[OK] {furnace.code} ({furnace.driver})")
            print("     " + json.dumps(values, ensure_ascii=False))
            if reading.alarms:
                print("     alarmlar: " + json.dumps([a.to_dict() for a in reading.alarms], ensure_ascii=False))
        except Exception as exc:
            failures += 1
            print(f"\n[HATA] {furnace.code} ({furnace.driver}): {exc}")
        finally:
            with contextlib.suppress(Exception):
                await adapter.close()
    return 1 if failures else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="furnace-gateway", description="Fırın veri toplama gateway'i")
    parser.add_argument("--version", action="version", version=f"gateway {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Ajanı çalıştır (servis)")
    run.add_argument("--config", default="config.yaml")

    check = sub.add_parser("check", help="PLC bağlantılarını test et")
    check.add_argument("--config", default="config.yaml")

    show = sub.add_parser("show-config", help="Etkin yapılandırmayı yazdır")
    show.add_argument("--config", default="config.yaml")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config_path = Path(args.config)
    if not config_path.exists():
        print(f"Yapılandırma bulunamadı: {config_path}", file=sys.stderr)
        return 2

    config = load_config(config_path)
    _setup_logging(config.log_level)

    if args.command == "show-config":
        print(config.model_dump_json(indent=2))
        return 0

    if args.command == "check":
        return asyncio.run(_check(config))

    if args.command == "run":
        try:
            asyncio.run(run_agent(config))
        except KeyboardInterrupt:
            return 130
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
