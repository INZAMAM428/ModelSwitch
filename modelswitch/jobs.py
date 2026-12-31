"""Persist benchmark state in SQLite locally or PostgreSQL in Compose."""

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .benchmark import measure
from .policy import decide


class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.url = os.getenv("MODELSWITCH_DATABASE_URL")
        self.file = self.root / ".modelswitch" / "jobs.db"
        if not self.url:
            self.file.parent.mkdir(exist_ok=True, mode=0o700)
        with self.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY, started TEXT NOT NULL, status TEXT NOT NULL,
            done INTEGER NOT NULL, total INTEGER NOT NULL, info TEXT NOT NULL, result TEXT)""")

            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS single_active ON runs ((1)) WHERE status IN ('running','queued')"
            )

    @contextmanager
    def connection(self):
        if self.url:
            import psycopg

            db = psycopg.connect(self.url, connect_timeout=8)
        else:
            db = sqlite3.connect(self.file, timeout=8)
        try:
            with db:
                yield db
        finally:
            db.close()

    def query(self, sql, *args):
        with self.connection() as db:
            cur = db.execute(sql.replace("?", "%s") if self.url else sql, args)
            return cur.fetchall() if cur.description else cur.rowcount

    def create(self):
        key = uuid.uuid4().hex
        inserted = self.query(
            "INSERT INTO runs VALUES(?,?,'queued',0,0,'',NULL) ON CONFLICT DO NOTHING",
            key,
            datetime.now(UTC).isoformat(timespec="seconds"),
        )
        return key if inserted else None

    def history(self):
        return [
            dict(zip(("id", "started", "status", "done", "total", "info"), r))
            for r in self.query(
                "SELECT id,started,status,done,total,info FROM runs ORDER BY started DESC,id DESC LIMIT 100"
            )
        ]

    def get(self, key):
        rows = self.query(
            "SELECT result FROM runs WHERE id=? AND status='completed'", key
        )
        if not rows:
            raise KeyError(key)
        return json.loads(rows[0][0])

    def stop(self, key):
        return self.query(
            "UPDATE runs SET status='cancelled' WHERE id=? AND status IN ('running','queued')",
            key,
        )

    def fail(self, key, error):
        self.query(
            "UPDATE runs SET status='failed',info=? WHERE id=? AND status IN ('running','queued')",
            type(error).__name__,
            key,
        )


class Stopped(Exception):
    pass


def execute(root, key):
    store = Store(root)
    if not store.query(
        "UPDATE runs SET status='running' WHERE id=? AND status='queued'", key
    ):
        return

    def update(done, total, name):
        if not store.query(
            "UPDATE runs SET done=?,total=?,info=? WHERE id=? AND status='running'",
            done,
            total,
            name,
            key,
        ):
            raise Stopped

    try:
        result = measure(root, update)
        decide(result)
        store.query(
            "UPDATE runs SET result=?,status='completed',info='' WHERE id=? AND status='running'",
            json.dumps(result),
            key,
        )
    except Stopped:
        return
    except Exception as exc:
        store.fail(key, exc)
        raise
