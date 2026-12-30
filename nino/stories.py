"""The stories each reader received, and what they did with them.

One row per reader and story: the token in it is the link to our page, so no login is needed. A forwarded link counts
as the original reader, which is why the page never shows personal data.
"""
from __future__ import annotations

import json
from typing import Any

from .db import Database, iso, new_id, now

FINISHED, BOUNCED = "finished", "bounced"
BOUNCE_SECONDS = 8


def new_token() -> str:
    return new_id() + new_id()


def save(db: Database, reader: str, edition: str, day: str, items: list[dict]) -> None:
    for i, x in enumerate(items):
        db.run("INSERT OR IGNORE INTO stories(id,token,reader,edition,position,day,topic,tags,data,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
               x["story"], x["token"], reader, edition, i, day, x["topic"], json.dumps(x["tags"], ensure_ascii=False),
               json.dumps(x, ensure_ascii=False), iso(now()))


def mark_sent(db: Database, edition: str) -> None:
    db.run("UPDATE stories SET sent=? WHERE edition=? AND sent IS NULL", iso(now()), edition)


def mark_item_sent(db: Database, story: str) -> None:
    db.run("UPDATE stories SET sent=? WHERE id=? AND sent IS NULL", iso(now()), story)


def _load(r: dict) -> dict:
    return {**r, "tags": json.loads(r["tags"]), "data": json.loads(r["data"])}


def by_token(db: Database, token: str) -> dict | None:
    r = db.one("SELECT * FROM stories WHERE token=?", token)
    return _load(r) if r else None


def get(db: Database, reader: str, id_: str) -> dict | None:
    r = db.one("SELECT * FROM stories WHERE id=? AND reader=?", id_, reader)
    return _load(r) if r else None


def mark_listened(db: Database, reader: str, id_: str) -> None:
    db.run("UPDATE stories SET listened=1 WHERE id=? AND reader=?", id_, reader)


def record_visit(db: Database, story: str, visit: str, v: dict[str, Any]) -> None:
    """The browser sends running totals, so a repeated or late message never counts twice."""
    db.run("INSERT INTO visits(id,story,active,scroll,finished,source,back,at) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id,story) DO UPDATE SET "
           "active=MAX(active,excluded.active), scroll=MAX(scroll,excluded.scroll), finished=MAX(finished,excluded.finished), "
           "source=MAX(source,excluded.source), back=MAX(back,excluded.back)",
           visit, story, v["active"], v["scroll"], int(v["finished"]), int(v["source"]), int(v["back"]), iso(now()))


def set_feedback(db: Database, reader: str, story: str, value: str | None) -> dict | None:
    db.run("UPDATE stories SET feedback=?, feedback_at=? WHERE id=? AND reader=?", value, iso(now()), story, reader)
    return get(db, reader, story)


def mark_asked(db: Database, reader: str, ids: list[str]) -> None:
    for i in ids:
        db.run("UPDATE stories SET asked=1 WHERE id=? AND reader=?", i, reader)


def activity(db: Database, reader: str) -> list[dict]:
    """Every story the reader received, newest first, with what they did."""
    rows = db.all(
        "SELECT s.*, COUNT(v.id) opens, COALESCE(SUM(v.active),0) active, COALESCE(MAX(v.scroll),0) scroll, COALESCE(MAX(v.finished),0) finished, "
        "COALESCE(MAX(v.source),0) source, g.correct quiz FROM stories s LEFT JOIN visits v ON v.story=s.id "
        "LEFT JOIN games g ON g.id='quiz-'||s.id WHERE s.reader=? AND s.sent IS NOT NULL GROUP BY s.id ORDER BY s.sent DESC, s.position", reader)
    out = [_load(r) for r in rows]
    active_editions = {r["edition"] for r in out if r["opens"] or r["asked"] or r["listened"]}
    for r in out:
        r["edition_opened"] = r["edition"] in active_editions
        r["bounced"] = bool(r["opens"]) and not r["finished"] and r["active"] < BOUNCE_SECONDS and r["quiz"] is None and not r["source"]
    return out
