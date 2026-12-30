"""The streak: days in a row answering a "Manchete furada", right or wrong.

It is computed from the games every time, so there is no counter to get out of step. A day when nino sent no headline to fill
is neutral: it neither adds nor breaks. Today never breaks it, because the day is not over."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .db import Database, now

KINDS = "('quiz','gap')"  # on the page and in the chat


def _local(at: str, tz: ZoneInfo) -> date:
    return datetime.fromisoformat(at).replace(tzinfo=timezone.utc).astimezone(tz).date()


def of(db: Database, reader: str) -> dict:
    """{days, best, today, week}: week has the last seven days, oldest first, each 'done', 'missed', 'free' or 'open' (today, still to play)."""
    tz = ZoneInfo(db.timezone)
    today = now().astimezone(tz).date()
    done = {_local(r["at"], tz) for r in db.all(f"SELECT COALESCE(answered,sent,created) at FROM games WHERE reader=? AND answer IS NOT NULL AND kind IN {KINDS}", reader)}
    asked = {_local(r["sent"], tz) for r in db.all("SELECT sent FROM stories WHERE reader=? AND sent IS NOT NULL AND json_extract(data,'$.quiz') IS NOT NULL", reader)}
    days = best = 0
    d = min(done, default=today)
    while d <= today:
        days = days + 1 if d in done else 0 if d in asked and d != today else days
        best, d = max(best, days), d + timedelta(days=1)
    state = lambda d: "done" if d in done else "open" if d == today else "missed" if d in asked else "free"
    return {"days": days, "best": best, "today": today in done, "week": [state(today - timedelta(days=i)) for i in range(6, -1, -1)]}


def note(s: dict) -> str:
    """One line for the conversation agent."""
    if not s["best"]:
        return "ainda não começou; começa ao responder a primeira Manchete furada"
    return f"{s['days']} dia(s) seguidos, recorde de {s['best']}; hoje {'já respondeu' if s['today'] else 'ainda não respondeu'}"
