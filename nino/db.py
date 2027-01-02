"""What must be exact lives in tables; what the agent reads lives in files (memory.py)."""
from __future__ import annotations

import json
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import language

SCHEMA = """
CREATE TABLE IF NOT EXISTS readers(
  phone TEXT PRIMARY KEY, id TEXT UNIQUE NOT NULL, name TEXT, active INTEGER NOT NULL DEFAULT 1,
  last_incoming TEXT, created TEXT NOT NULL,
  onboarding_status TEXT NOT NULL DEFAULT 'pending' CHECK(onboarding_status IN ('pending','done')),
  language TEXT NOT NULL DEFAULT 'en' CHECK(language IN ('en','pt')));
CREATE TABLE IF NOT EXISTS events(key TEXT PRIMARY KEY, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tasks(
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, reader TEXT, data TEXT NOT NULL, dedupe TEXT UNIQUE,
  status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0, run_after TEXT NOT NULL, error TEXT);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, reader TEXT NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS editions(
  id TEXT PRIMARY KEY, reader TEXT NOT NULL, day TEXT NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL, data TEXT, UNIQUE(reader, day));
CREATE TABLE IF NOT EXISTS games(
  id TEXT PRIMARY KEY, reader TEXT NOT NULL, edition TEXT, kind TEXT NOT NULL, data TEXT NOT NULL,
  sent TEXT, answer TEXT, correct INTEGER, created TEXT NOT NULL, answered TEXT);
CREATE TABLE IF NOT EXISTS fact_checks(
  id TEXT PRIMARY KEY, reader TEXT NOT NULL, claim TEXT NOT NULL, data TEXT NOT NULL DEFAULT '{}',
  verdict TEXT, status TEXT NOT NULL, checks INTEGER NOT NULL DEFAULT 0, next_check TEXT, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS onboarding(
  reader TEXT PRIMARY KEY, step TEXT NOT NULL, questions INTEGER NOT NULL DEFAULT 0, started TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS leads(seal TEXT PRIMARY KEY, phone TEXT NOT NULL, about TEXT NOT NULL, language TEXT NOT NULL, at TEXT NOT NULL, used TEXT);
CREATE INDEX IF NOT EXISTS leads_phone ON leads(phone);
CREATE TABLE IF NOT EXISTS seen(reader TEXT NOT NULL, url TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(reader, url));
CREATE TABLE IF NOT EXISTS held(
  id INTEGER PRIMARY KEY, reader TEXT NOT NULL, kind TEXT NOT NULL, data TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stories(
  id TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL, reader TEXT NOT NULL, edition TEXT NOT NULL, position INTEGER NOT NULL, day TEXT NOT NULL,
  topic TEXT NOT NULL, tags TEXT NOT NULL, data TEXT NOT NULL, sent TEXT, asked INTEGER NOT NULL DEFAULT 0, listened INTEGER NOT NULL DEFAULT 0,
  feedback TEXT CHECK(feedback IN ('more','less')), feedback_at TEXT, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS stories_reader ON stories(reader, sent);
CREATE INDEX IF NOT EXISTS stories_edition ON stories(edition);
CREATE TABLE IF NOT EXISTS podcasts(
  id TEXT PRIMARY KEY, url TEXT NOT NULL, format TEXT NOT NULL CHECK(format IN ('news','debate')), data TEXT NOT NULL,
  audio TEXT, seconds INTEGER, created TEXT NOT NULL, language TEXT NOT NULL DEFAULT 'pt', UNIQUE(url, format, language));
CREATE TABLE IF NOT EXISTS visits(
  id TEXT NOT NULL, story TEXT NOT NULL, active INTEGER NOT NULL, scroll INTEGER NOT NULL, finished INTEGER NOT NULL,
  source INTEGER NOT NULL, back INTEGER NOT NULL, at TEXT NOT NULL, PRIMARY KEY(id, story));
CREATE INDEX IF NOT EXISTS visits_story ON visits(story);
CREATE TABLE IF NOT EXISTS preferences(
  reader TEXT NOT NULL, topic TEXT NOT NULL, name TEXT NOT NULL, level TEXT NOT NULL CHECK(level IN ('more','keep','less','avoid')),
  at TEXT NOT NULL, PRIMARY KEY(reader, topic));
CREATE TABLE IF NOT EXISTS tastes(reader TEXT PRIMARY KEY, description TEXT NOT NULL, tags TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS traces(id INTEGER PRIMARY KEY, at TEXT NOT NULL, reader TEXT NOT NULL, kind TEXT NOT NULL, day TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS groups(
  id TEXT PRIMARY KEY, task INTEGER UNIQUE NOT NULL, topic TEXT NOT NULL, question TEXT NOT NULL, opening TEXT NOT NULL, invite TEXT NOT NULL,
  language TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('inviting','open','closed')), closes TEXT, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS interest_vectors(language TEXT NOT NULL, id TEXT NOT NULL, PRIMARY KEY(language, id));
CREATE TABLE IF NOT EXISTS group_invites(grp TEXT NOT NULL, reader TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(grp, reader));
CREATE TABLE IF NOT EXISTS group_people(grp TEXT NOT NULL, person TEXT NOT NULL, PRIMARY KEY(grp, person));
CREATE TABLE IF NOT EXISTS group_messages(
  id TEXT UNIQUE, grp TEXT NOT NULL, sender TEXT NOT NULL, name TEXT NOT NULL, text TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS llm_calls(
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, reader TEXT, task TEXT, task_id INTEGER, role TEXT NOT NULL, step TEXT NOT NULL,
  asked TEXT NOT NULL, model TEXT, status TEXT NOT NULL, seconds REAL NOT NULL, input INTEGER NOT NULL, cached INTEGER NOT NULL,
  written INTEGER NOT NULL, output INTEGER NOT NULL, reasoning INTEGER NOT NULL, cost REAL);
CREATE INDEX IF NOT EXISTS llm_calls_at ON llm_calls(at);
"""


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def new_id() -> str:
    return secrets.token_urlsafe(12)


class Database:
    timezone = "America/Sao_Paulo"  # where a day starts and ends; Core sets it from the configuration

    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._c = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._c.row_factory = sqlite3.Row
        self._t = threading.RLock()
        self._c.execute("PRAGMA journal_mode=WAL")
        self._c.execute("PRAGMA busy_timeout=5000")
        self._c.executescript(SCHEMA)
        if "onboarding_status" not in {c["name"] for c in self._c.execute("PRAGMA table_info(readers)")}:  # database from an older version
            self._c.execute("ALTER TABLE readers ADD COLUMN onboarding_status TEXT NOT NULL DEFAULT 'pending'")
        if "data" not in {c["name"] for c in self._c.execute("PRAGMA table_info(editions)")}:
            self._c.execute("ALTER TABLE editions ADD COLUMN data TEXT")
        if "listened" not in {c["name"] for c in self._c.execute("PRAGMA table_info(stories)")}:
            self._c.execute("ALTER TABLE stories ADD COLUMN listened INTEGER NOT NULL DEFAULT 0")

        if "answered" not in {c["name"] for c in self._c.execute("PRAGMA table_info(games)")}:
            self._c.execute("ALTER TABLE games ADD COLUMN answered TEXT")
        if "used" not in {c["name"] for c in self._c.execute("PRAGMA table_info(leads)")}:
            self._c.execute("ALTER TABLE leads ADD COLUMN used TEXT")
        if "language" not in {c["name"] for c in self._c.execute("PRAGMA table_info(readers)")}:
            self._c.execute("ALTER TABLE readers ADD COLUMN language TEXT NOT NULL DEFAULT 'en'")
            self._c.execute("UPDATE readers SET language='pt'")  # until then nino only spoke Portuguese
        self._c.execute("UPDATE messages SET role='nino' WHERE role='furo'")  # the old name of the product
        self._c.execute("UPDATE group_messages SET sender='nino' WHERE sender='furo'")
        if "language" not in {c["name"] for c in self._c.execute("PRAGMA table_info(podcasts)")}:  # it is part of the UNIQUE key: the table is rebuilt
            self._c.executescript("BEGIN; ALTER TABLE podcasts RENAME TO podcasts_old;" + SCHEMA[SCHEMA.index("CREATE TABLE IF NOT EXISTS podcasts"):].split(";", 1)[0]
                                  + "; INSERT INTO podcasts(id,url,format,data,audio,seconds,created) SELECT id,url,format,data,audio,seconds,created FROM podcasts_old;"
                                  "DROP TABLE podcasts_old; COMMIT;")

    def run(self, sql: str, *a: Any) -> sqlite3.Cursor:
        with self._t:
            return self._c.execute(sql, a)

    def one(self, sql: str, *a: Any) -> dict | None:
        with self._t:
            r = self._c.execute(sql, a).fetchone()
        return dict(r) if r else None

    def all(self, sql: str, *a: Any) -> list[dict]:
        with self._t:
            return [dict(r) for r in self._c.execute(sql, a).fetchall()]

    @contextmanager
    def transaction(self):
        with self._t:
            self._c.execute("BEGIN IMMEDIATE")
            try:
                yield
                self._c.execute("COMMIT")
            except BaseException:
                self._c.execute("ROLLBACK")
                raise

    # readers
    def reader(self, phone: str, name: str | None = None) -> tuple[dict, bool]:
        new = self.run("INSERT OR IGNORE INTO readers(phone,id,name,created,language) VALUES(?,?,?,?,?)",
                          phone, new_id(), name, iso(now()), language.initial(phone)).rowcount == 1
        return self.one("SELECT * FROM readers WHERE phone=?", phone), new  # type: ignore[return-value]

    def by_id(self, reader: str) -> dict | None:
        return self.one("SELECT * FROM readers WHERE id=?", reader)

    def set_language(self, reader: str, code: str) -> None:
        self.run("UPDATE readers SET language=? WHERE id=?", code, reader)

    def window_open(self, reader: str) -> bool:
        r = self.by_id(reader)
        # five minutes of slack, so the window does not close mid-send
        return bool(r and r["last_incoming"] and r["last_incoming"] > iso(now() - timedelta(hours=23, minutes=55)))

    # conversation
    def say(self, reader: str, role: str, text: str) -> None:
        self.run("INSERT INTO messages(reader,role,text,at) VALUES(?,?,?,?)", reader, role, text[:6000], iso(now()))

    def conversation(self, reader: str, n: int = 16) -> list[dict]:
        return self.all("SELECT role,text,at FROM messages WHERE reader=? ORDER BY id DESC LIMIT ?", reader, n)[::-1]

    def score(self, reader: str) -> tuple[int, int]:
        r = self.one("SELECT COALESCE(SUM(correct),0) a, COUNT(correct) t FROM games WHERE reader=?", reader)
        return r["a"], r["t"]  # type: ignore[index]

    # queue
    def enqueue(self, kind: str, reader: str | None, data: dict | None = None, *, dedupe: str | None = None,
                   after: datetime | None = None) -> bool:
        return self.run("INSERT OR IGNORE INTO tasks(kind,reader,data,dedupe,run_after) VALUES(?,?,?,?,?)", kind, reader,
                          json.dumps(data or {}, ensure_ascii=False), dedupe, iso(after or now())).rowcount == 1

    def take(self) -> dict | None:
        with self.transaction():
            r = self._c.execute("SELECT * FROM tasks WHERE status='pending' AND run_after<=? ORDER BY id LIMIT 1", (iso(now()),)).fetchone()
            if not r:
                return None
            self._c.execute("UPDATE tasks SET status='running', attempts=attempts+1 WHERE id=?", (r["id"],))
            return {**dict(r), "attempts": r["attempts"] + 1, "data": json.loads(r["data"])}

    def finish(self, id_: int) -> None:
        self.run("UPDATE tasks SET status='done', error=NULL WHERE id=?", id_)

    def fail(self, task: dict, error: str, limit: int = 3, wait: int | None = None) -> bool:
        """Returns True when it gave up for good. `wait`: seconds until the next attempt."""
        final = task["attempts"] >= limit
        self.run("UPDATE tasks SET status=?, error=?, run_after=? WHERE id=?", "failed" if final else "pending", error[:500],
                   iso(now() + timedelta(seconds=20 * task["attempts"] ** 2 if wait is None else wait)), task["id"])
        return final

    def resume(self) -> None:
        """The Sprite may have restarted in the middle of a task."""
        self.run("UPDATE tasks SET status='pending' WHERE status='running'")

    def cleanup(self) -> None:
        self.run("DELETE FROM tasks WHERE status='done' AND run_after<?", iso(now() - timedelta(days=7)))
        self.run("DELETE FROM events WHERE at<?", iso(now() - timedelta(days=7)))
        self.run("DELETE FROM messages WHERE at<?", iso(now() - timedelta(days=60)))
        self.run("DELETE FROM traces WHERE at<?", iso(now() - timedelta(days=30)))
        self.run("DELETE FROM group_messages WHERE at<?", iso(now() - timedelta(days=7)))
