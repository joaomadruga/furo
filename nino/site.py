"""The API behind our pages. Only the site's server calls it, with a shared secret; the browser never does."""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import time
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from . import leads, stories, streak, tones
from .db import iso, new_id, now
from .flows import edition, signup
from .transcribe import FILE

log = logging.getLogger(__name__)


class Visit(BaseModel):
    visit: str = Field(pattern=r"^[\w-]{8,64}$")
    active: int = Field(ge=0, le=7200)
    scroll: int = Field(ge=0, le=100)
    finished: bool = False
    source: bool = False
    back: bool = False


class Choice(BaseModel):
    choice: int = Field(ge=0, le=2)


class Feedback(BaseModel):
    value: Literal["more", "less"] | None


class Signup(BaseModel):
    phone: str = Field(max_length=30)
    source: str = Field(default="", max_length=64)  # the visitor's address, kept only in memory


class Lead(Signup):
    about: str = Field(min_length=2, max_length=3000)
    language: Literal["en", "pt"] = "en"


def _authorized(req: Request) -> None:
    given, secret = req.headers.get("authorization", "").removeprefix("Bearer "), req.app.state.cfg.site_secret
    if not secret or not hmac.compare_digest(given.encode(), secret.encode()):
        raise HTTPException(401)


def _story(token: str, req: Request) -> dict:
    s = stories.by_token(req.app.state.n.db, token)
    if not s:
        raise HTTPException(404)
    return s


router = APIRouter(prefix="/api/stories/{token}", dependencies=[Depends(_authorized)])


def _quiz_result(q: dict, choice: int) -> dict:
    return {"choice": choice, "correct": choice == q["correct_index"], "correct_index": q["correct_index"]}


def _quiz_place(article: list[str], q: dict) -> int:
    """Worked out on every visit, so the stories from before the game followed its fact are right too."""
    answer = q["options"][q["correct_index"]]
    at = edition.quiz_place(article, f"{q['before']} {answer} {q['after']}", answer)
    return len(article) if at is None else at  # at the end, everything was told


def _score(n, reader: str) -> dict:
    right, played = n.db.score(reader)
    return {"right": right, "played": played}


@router.get("")
async def read(req: Request, s: dict = Depends(_story)):
    n, d = req.app.state.n, s["data"]
    q, played = d.get("quiz"), n.db.one("SELECT answer FROM games WHERE id=?", f"quiz-{s['id']}")
    picture = next((p["name"] for p in d.get("photos", []) if p["at"] == 0), d.get("image"))
    return {"headline": d["headline"], "summary": d["summary"], "article": d["article"], "section_headings": d.get("section_headings"),
            "outlet": d["outlet"], "url": d["url"], "also": d.get("also", []), "day": s["day"],
            "topic": s["topic"], "feedback": s["feedback"], "language": d.get("language", "pt"), "whatsapp": n.cfg.whatsapp_digits,
            # the answer leaves the server only after the reader plays
            "streak": streak.of(n.db, s["reader"]),
            "tones": await asyncio.to_thread(tones.of_file, n.cfg.media / picture) if picture else None,
            "photos": [{**{k: p[k] for k in ("width", "height", "alt", "credit", "at")}, "src": n.url(p["name"])} for p in d.get("photos", [])],
            "quiz": q and {"at": _quiz_place(d["article"], q), "before": q["before"], "after": q["after"], "options": q["options"],
                           "result": _quiz_result(q, int(played["answer"])) if played else None}}


@router.post("/visit", status_code=204)
async def visit(v: Visit, req: Request, s: dict = Depends(_story)):
    n = req.app.state.n
    stories.record_visit(n.db, s["id"], v.visit, v.model_dump())


@router.post("/quiz")
async def quiz(c: Choice, req: Request, s: dict = Depends(_story)):
    n, q, id_ = req.app.state.n, s["data"].get("quiz"), f"quiz-{s['id']}"
    if not q:
        raise HTTPException(404)
    n.db.run("INSERT OR IGNORE INTO games(id,reader,edition,kind,data,sent,answer,correct,created,answered) VALUES(?,?,?,?,?,?,?,?,?,?)", id_, s["reader"], s["edition"],
             "quiz", "{}", iso(now()), str(c.choice), int(c.choice == q["correct_index"]), iso(now()), iso(now()))
    first = n.db.one("SELECT answer FROM games WHERE id=?", id_)  # the first answer counts
    return {**_quiz_result(q, int(first["answer"])), "streak": streak.of(n.db, s["reader"])}


@router.post("/feedback", status_code=204)
async def feedback(f: Feedback, req: Request, s: dict = Depends(_story)):
    stories.set_feedback(req.app.state.n.db, s["reader"], s["id"], f.value)


def _challenge(n, s: dict) -> dict | None:
    return n.db.one("SELECT * FROM games WHERE reader=? AND edition=? AND kind='challenge'", s["reader"], s["edition"])


def _challenge_view(n, g: dict, reader: str) -> dict:
    d, answered = json.loads(g["data"]), g["answer"] is not None
    out = {"status": "ready", "language": d.get("language", "pt"), "headlines": [x["headline"] for x in d["items"]], "result": None}
    if answered:
        out["result"] = {"choice": int(g["answer"]), "correct": bool(g["correct"]), "correct_index": d["correct_index"], "score": _score(n, reader),
                         "items": [{k: x[k] for k in ("headline", "context", "outlet", "url", "fake")} for x in d["items"]]}
    return out


@router.get("/challenge")
async def challenge(req: Request, s: dict = Depends(_story)):
    n = req.app.state.n
    if g := _challenge(n, s):
        return _challenge_view(n, g, s["reader"])
    return {"status": "making" if edition.request_challenge(n, s["reader"], s["edition"]) else "unavailable"}


@router.post("/challenge")
async def answer_challenge(c: Choice, req: Request, s: dict = Depends(_story)):
    n = req.app.state.n
    g = _challenge(n, s)
    if not g:
        raise HTTPException(404)
    n.db.run("UPDATE games SET answer=?, correct=?, answered=? WHERE id=? AND answer IS NULL", str(c.choice), int(c.choice == json.loads(g["data"])["correct_index"]), iso(now()), g["id"])
    return _challenge_view(n, _challenge(n, s), s["reader"])


signups = APIRouter(prefix="/api/signup", dependencies=[Depends(_authorized)])
PER_HOUR = 10  # from the same address


def _too_many(recent: dict[str, list[float]], source: str) -> bool:
    limit = time.monotonic() - 3600
    for k in [k for k, v in recent.items() if v[-1] < limit]:
        del recent[k]
    times = [t for t in recent.get(source, []) if t >= limit]
    if len(times) >= PER_HOUR:
        return True
    recent[source] = [*times, time.monotonic()]
    return False


@signups.post("")
async def sign_up(s: Signup, req: Request):
    phone = signup.mobile(s.phone)
    if not phone:
        raise HTTPException(422)
    if _too_many(req.app.state.signups, s.source):
        raise HTTPException(429)
    return {"status": await signup.invite(req.app.state.n, phone)}


@signups.post("/lead")
async def lead(l: Lead, req: Request):
    """Phone and interests, before the first message. `seal` goes, unseen, in the text the person sends."""
    n, phone = req.app.state.n, signup.anywhere(l.phone)
    if not phone:
        log.info("lead refused: %d digits, %s country code", sum(c.isdigit() for c in l.phone), "with" if "+" in l.phone else "without")  # never the number
    if not phone or not l.about.strip():
        raise HTTPException(422)
    if _too_many(req.app.state.leads, l.source):
        raise HTTPException(429)
    if signup.closed(n, phone):
        return {"status": "closed"}
    return {"status": "saved", "seal": leads.save(n.db, phone, l.about.strip(), l.language), "can_invite": bool(n.cfg.template_welcome and signup.mobile(phone)),
            "whatsapp": n.cfg.whatsapp_digits}


LONGEST = 4_000_000  # bytes. The page stops at 90 seconds, well below this


@signups.post("/voice")
async def voice(req: Request, source: str = "", language: Literal["en", "pt"] = "en"):
    """The body is the audio itself. It becomes text and is thrown away."""
    n, kind = req.app.state.n, req.headers.get("content-type", "").split(";")[0].strip()
    if kind not in FILE:
        raise HTTPException(415)
    if int(req.headers.get("content-length") or 0) > LONGEST or len(audio := await req.body()) > LONGEST:
        raise HTTPException(413)
    today = f"voice:{n.today()}:"
    if _too_many(req.app.state.voices, source) or n.db.one("SELECT COUNT(*) c FROM events WHERE key LIKE ?", f"{today}%")["c"] >= n.cfg.daily_voice_notes:
        raise HTTPException(429)
    n.db.run("INSERT INTO events(key,at) VALUES(?,?)", today + new_id(), iso(now()))
    try:
        return {"text": (await n.ears.hear(audio, kind, language))[:3000]}
    except httpx.HTTPStatusError as ex:
        raise HTTPException(422 if ex.response.status_code == 400 else 502)
    except httpx.HTTPError:
        raise HTTPException(502)


def mount(app: FastAPI) -> None:
    app.state.signups, app.state.leads, app.state.voices = {}, {}, {}
    app.include_router(signups)
    app.include_router(router)
