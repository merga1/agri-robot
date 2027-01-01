"""Persistent SQLite queue for buffering MQTT messages when the network drops."""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Callable


class OfflineBuffer:
    def __init__(self, db_path: str = "./gateway_queue.db", max_rows: int = 10_000) -> None:
        self._db_path = db_path
        self._max_rows = max_rows
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS queued_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                payload TEXT NOT NULL,
                qos INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        self._conn.commit()

    def enqueue(self, topic: str, payload: dict[str, Any], qos: int = 0) -> None:
        self._conn.execute(
            "INSERT INTO queued_messages (topic, payload, qos) VALUES (?, ?, ?)",
            (topic, json.dumps(payload, separators=(",", ":")), int(qos)),
        )
        count = self._conn.execute("SELECT COUNT(*) FROM queued_messages").fetchone()[0]
        if count > self._max_rows:
            excess = count - self._max_rows
            self._conn.execute(
                "DELETE FROM queued_messages WHERE id IN "
                "(SELECT id FROM queued_messages ORDER BY id ASC LIMIT ?)",
                (excess,),
            )
        self._conn.commit()

    def count(self) -> int:
        return int(self._conn.execute("SELECT COUNT(*) FROM queued_messages").fetchone()[0])

    def drain(
        self,
        publish_fn: Callable[[str, str, int], bool],
        limit: int = 100,
    ) -> int:
        rows = self._conn.execute(
            "SELECT id, topic, payload, qos FROM queued_messages ORDER BY id ASC LIMIT ?",
            (limit,),
        ).fetchall()
        sent_ids: list[int] = []
        for row_id, topic, payload, qos in rows:
            if not publish_fn(topic, payload, qos):
                break
            sent_ids.append(row_id)
        if sent_ids:
            placeholders = ",".join("?" for _ in sent_ids)
            self._conn.execute(
                f"DELETE FROM queued_messages WHERE id IN ({placeholders})",
                sent_ids,
            )
            self._conn.commit()
        return len(sent_ids)

    def close(self) -> None:
        self._conn.close()
