"""Yerel kalıcı tampon (SQLite).

İnternet/MQTT kopsa bile gateway PLC'den okumaya devam eder ve örnekleri buraya
yazar. Bağlantı gelince en eski kayıttan başlayarak sırayla gönderir ve
gönderilenleri işaretler. Böylece ERP'de veri kaybı olmaz (store-and-forward).

Not: Bu modül senkron `sqlite3` kullanır; kayıtlar küçük ve yereldir, olay
döngüsünü ölçülebilir biçimde bloklamaz. Yüksek örnekleme hızlarında
toplu yazma (batch insert) yapılmalıdır.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    furnace   TEXT    NOT NULL,
    ts        TEXT    NOT NULL,
    payload   TEXT    NOT NULL,
    created_at TEXT   NOT NULL,
    sent_at   TEXT,
    attempts  INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_samples_pending ON samples (furnace, sent_at, id);
CREATE INDEX IF NOT EXISTS ix_samples_created ON samples (created_at);
"""


class Spool:
    def __init__(self, path: str, max_samples: int = 500_000, keep_sent_hours: int = 48) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.max_samples = max_samples
        self.keep_sent_hours = keep_sent_hours
        self._lock = threading.Lock()
        self._closed = False
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock, self._conn:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(SCHEMA)

    # -- yazma --------------------------------------------------------------
    def add(self, furnace: str, payload: dict[str, Any]) -> int:
        now = datetime.now(UTC).isoformat()
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "INSERT INTO samples (furnace, ts, payload, created_at) VALUES (?, ?, ?, ?)",
                (
                    furnace,
                    payload.get("ts") or now,
                    json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                    now,
                ),
            )
            pending = self._conn.execute(
                "SELECT COUNT(*) AS c FROM samples WHERE sent_at IS NULL"
            ).fetchone()["c"]
            if pending > self.max_samples:
                # En eski gönderilmemiş kayıtları düşür (disk koruması)
                excess = pending - self.max_samples
                self._conn.execute(
                    "DELETE FROM samples WHERE id IN ("
                    "SELECT id FROM samples WHERE sent_at IS NULL ORDER BY id LIMIT ?)",
                    (excess,),
                )
            return int(cursor.lastrowid or 0)

    # -- okuma --------------------------------------------------------------
    def pending(self, furnace: str, limit: int) -> list[tuple[int, dict[str, Any]]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, payload FROM samples "
                "WHERE furnace = ? AND sent_at IS NULL ORDER BY id LIMIT ?",
                (furnace, limit),
            ).fetchall()
        return [(int(row["id"]), json.loads(row["payload"])) for row in rows]

    def mark_sent(self, ids: list[int]) -> None:
        if not ids:
            return
        now = datetime.now(UTC).isoformat()
        placeholders = ",".join("?" for _ in ids)
        with self._lock, self._conn:
            self._conn.execute(
                f"UPDATE samples SET sent_at = ? WHERE id IN ({placeholders})",
                [now, *ids],
            )

    def bump_attempts(self, ids: list[int]) -> None:
        if not ids:
            return
        placeholders = ",".join("?" for _ in ids)
        with self._lock, self._conn:
            self._conn.execute(
                f"UPDATE samples SET attempts = attempts + 1 WHERE id IN ({placeholders})",
                ids,
            )

    # -- bakım / istatistik -------------------------------------------------
    def purge(self) -> int:
        cutoff = (datetime.now(UTC) - timedelta(hours=self.keep_sent_hours)).isoformat()
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "DELETE FROM samples WHERE sent_at IS NOT NULL AND sent_at < ?", (cutoff,)
            )
            return int(cursor.rowcount or 0)

    def pending_count(self, furnace: str | None = None) -> int:
        if self._closed:
            return 0
        with self._lock:
            if furnace:
                row = self._conn.execute(
                    "SELECT COUNT(*) AS c FROM samples WHERE sent_at IS NULL AND furnace = ?",
                    (furnace,),
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT COUNT(*) AS c FROM samples WHERE sent_at IS NULL"
                ).fetchone()
        return int(row["c"])

    def stats(self) -> dict[str, Any]:
        if self._closed:
            return {}
        with self._lock:
            rows = self._conn.execute(
                "SELECT furnace, "
                "SUM(CASE WHEN sent_at IS NULL THEN 1 ELSE 0 END) AS pending, "
                "COUNT(*) AS total FROM samples GROUP BY furnace"
            ).fetchall()
        return {row["furnace"]: {"pending": row["pending"], "total": row["total"]} for row in rows}

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._conn.close()
