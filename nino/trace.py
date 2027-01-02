"""What happened while an edition was made, one row per attempt: searches, failures, credits, stories on their subjects, and why a story was dropped.

The log has the same lines mixed with everybody else's. `nino trace` shows a day, reader by reader."""
from __future__ import annotations

import json
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import timedelta

from .db import Database, iso, now

_current: ContextVar[dict | None] = ContextVar("trace", default=None)


def start() -> dict:
    """Joins the trace in course, or starts one. Tasks created from here on write to the same one."""
    if (t := _current.get()) is None:
        _current.set(t := {})
    return t


def add(key: str, n: int = 1) -> None:
    if (t := _current.get()) is not None:
        t[key] = t.get(key, 0) + n


def note(key: str, text: str) -> None:
    if (t := _current.get()) is not None and len(t.setdefault(key, [])) < 40:
        t[key].append(text[:200])


@contextmanager
def record(db: Database, reader: str, kind: str, day: str):
    t: dict = {}
    token = _current.set(t)
    try:
        yield
    except Exception as ex:
        t["ended"] = f"{type(ex).__name__}: {ex}"[:200]
        raise
    finally:
        _current.reset(token)
        db.run("INSERT INTO traces(at,reader,kind,day,data) VALUES(?,?,?,?,?)", iso(now()), reader, kind, day, json.dumps(t, ensure_ascii=False))


def report(db: Database, days: int = 1) -> str:
    out = []
    for r in db.all("SELECT t.*,r.name,r.phone FROM traces t JOIN readers r ON r.id=t.reader WHERE t.at>=? ORDER BY t.id", iso(now() - timedelta(days=days))):
        d = json.loads(r["data"])
        out.append(f"{r['at']}  {r['name'] or ''} …{r['phone'][-4:]}  {r['kind']} {r['day']}")
        out += [f"    {k}: {v}" for k, v in d.items() if not isinstance(v, list)]
        out += [f"    {k}:" + "".join(f"\n      - {x}" for x in v) for k, v in d.items() if isinstance(v, list)]
    return "\n".join(out) or "No editions in this period."
