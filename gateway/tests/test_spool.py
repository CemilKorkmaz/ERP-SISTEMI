"""Yerel tampon (store-and-forward) davranış testleri."""

from __future__ import annotations

import json

from gateway.spool import Spool


def _payload(ts: str, value: float = 740.0) -> dict:
    return {
        "schema": 1,
        "furnace": "ergitme-01",
        "ts": ts,
        "seq": 1,
        "quality": "good",
        "measurements": [{"tag": "temperature", "value": value, "unit": "°C"}],
        "alarms": [],
    }


def test_fifo_ve_isaretleme(tmp_path):
    spool = Spool(str(tmp_path / "spool.sqlite3"))
    spool.add("ergitme-01", _payload("2026-12-01T10:00:00.000Z", 700))
    spool.add("ergitme-01", _payload("2026-12-01T10:00:02.000Z", 705))
    spool.add("homojen-01", _payload("2026-12-01T10:00:02.000Z", 540))

    pending = spool.pending("ergitme-01", 10)
    assert [row[1]["measurements"][0]["value"] for row in pending] == [700, 705]
    assert spool.pending_count() == 3

    spool.mark_sent([pending[0][0]])
    assert spool.pending_count("ergitme-01") == 1
    assert len(spool.pending("ergitme-01", 10)) == 1
    spool.close()


def test_tampon_siniri_asilinca_en_eski_duser(tmp_path):
    spool = Spool(str(tmp_path / "spool.sqlite3"), max_samples=5)
    for index in range(8):
        spool.add("ergitme-01", _payload(f"2026-12-01T10:00:{index:02d}.000Z", float(index)))
    pending = spool.pending("ergitme-01", 100)
    assert len(pending) == 5
    assert pending[0][1]["measurements"][0]["value"] == 3.0  # 0,1,2 düştü
    spool.close()


def test_gonderilen_kayitlar_temizlenir(tmp_path):
    spool = Spool(str(tmp_path / "spool.sqlite3"), keep_sent_hours=0)
    spool.add("ergitme-01", _payload("2026-12-01T10:00:00.000Z"))
    ids = [row[0] for row in spool.pending("ergitme-01", 10)]
    spool.mark_sent(ids)
    spool.purge()
    assert spool.pending_count() == 0
    spool.close()


def test_payload_json_olarak_saklanir(tmp_path):
    spool = Spool(str(tmp_path / "spool.sqlite3"))
    row_id = spool.add("ergitme-01", _payload("2026-12-01T10:00:00.000Z"))
    assert row_id > 0
    _, payload = spool.pending("ergitme-01", 1)[0]
    assert json.dumps(payload)  # serileştirilebilir
    spool.close()
