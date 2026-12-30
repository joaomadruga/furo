"""A group conversation, from the invitation to the summary.

The Mediator suggests a move; the limits on how often furo speaks are here, in code, because a prompt alone drifts into answering everyone.
inviting → open (the second person joined, or one waited a few minutes) → closed.
"""
from __future__ import annotations

import asyncio
import logging
import re
from collections import Counter
from datetime import timedelta
from typing import TYPE_CHECKING

from .. import community, language
from ..db import iso, now
from ..language import tr
from ..schemas import verdict_label
from . import fact_check

if TYPE_CHECKING:
    from .core import Core

log = logging.getLogger(__name__)
MAX_PEOPLE = 10
PAUSE = 8  # seconds of silence before furo reads what was said
GAP_MESSAGES, GAP_SECONDS = 6, 90  # between two times furo speaks on its own
QUIET_MINUTES = 8
WATCH_MINUTES = 5  # each look also keeps the Sprite awake
LASTS = timedelta(hours=1)
WAITS_FOR_PEOPLE = timedelta(hours=2)
CALLED = re.compile(r"\b(nino|furo)\b", re.I)  # furo is the old name, which some people still use
FREE = ("answer", "moderate")  # moves that do not wait for the gap


def _get(n: "Core", id_: str) -> dict | None:
    return n.db.one("SELECT * FROM groups WHERE id=?", id_)


def _messages(n: "Core", id_: str, limit: int = 40) -> list[dict]:
    return n.db.all("SELECT rowid,* FROM group_messages WHERE grp=? ORDER BY rowid DESC LIMIT ?", id_, limit)[::-1]


def _clean(text: str, limit: int) -> str:
    """One line per message, so nobody can write a line that looks like someone else's."""
    return " ".join(text.split())[:limit]


async def _say(n: "Core", id_: str, text: str) -> None:
    await n.groups.say(id_, text)
    n.db.run("INSERT INTO group_messages(grp,sender,name,text,at) VALUES(?,'furo','nino',?,?)", id_, text, iso(now()))


# ── invitation ──
def request(n: "Core", topic: str, readers: list[str]) -> bool:
    ok = n.db.enqueue("group_start", None, {"topic": topic, "readers": readers[:MAX_PEOPLE]})
    n.wake.set()
    return ok


async def _speaks(n: "Core", reader: dict, code: str) -> bool:
    """Everyone in a group shares a language. The setting starts in English and many people never change it, so what they write counts too."""
    if reader["language"] != code:
        return False
    wrote = [m["text"][:300] for m in n.db.conversation(reader["id"], 40) if m["role"] == "reader" and not m["text"].startswith("[")]
    return not wrote or await n.mediator.language(wrote[-10:]) in (code, "unclear")


async def start(n: "Core", topic: str, readers: list[str], task: int) -> None:
    people = [r for r in map(n.db.by_id, readers) if r and r["active"] and n.db.window_open(r["id"])]
    if not people:
        return log.info("group on %s not made: nobody can be written to", topic)
    code = Counter(r["language"] for r in people).most_common(1)[0][0]
    language.use(code)
    speaks = await asyncio.gather(*(_speaks(n, r, code) for r in people))
    people = [r for r, ok in zip(people, speaks) if ok]
    if len(people) < max(2, n.cfg.group_min_people):
        return log.info("group on %s not made: only %d people can be written to in %s", topic, len(people), code)
    g = n.db.one("SELECT * FROM groups WHERE task=?", task)  # a retry never makes a second group
    if not g:
        sources = await n.reporter.about(topic)
        if not sources:
            return log.info("group on %s not made: no news about it", topic)
        plan = await n.mediator.plan(topic, sources)
        if not plan.suitable:
            return log.info("group on %s not made: not a subject for strangers", topic)
        source = sources[plan.source] if 0 <= plan.source < len(sources) else sources[0]
        if (await n.checker.check(plan.news, source)).result != "supports":
            return log.info("group on %s not made: the opening did not pass the Checker", topic)
        made = await n.groups.create(f"nino: {plan.name}", tr(f"{plan.question}\n\nnino is an AI and hosts this conversation. It ends in an hour. Everyone here can see your number.",
                                                              f"{plan.question}\n\nO nino é uma AI e media esta conversa. Ela termina em uma hora. Todos aqui veem o seu número."))
        n.db.run("INSERT INTO groups(id,task,topic,question,opening,invite,language,status,created) VALUES(?,?,?,?,?,?,?,'inviting',?)", made["id"], task, topic,
                 plan.question, f"{plan.news}\n{source.url}\n\n*{plan.question}*", made["invite"], language.current(), iso(now()))
        g = _get(n, made["id"])
        _watch(n, made["id"])
    for r in people:
        if n.db.one("SELECT 1 FROM group_invites WHERE grp=? AND reader=?", g["id"], r["id"]):
            continue
        await n.show(r, tr(f"I found people who also follow {topic}, and I am opening a group to talk about it: {g['question']}\n\nIt lasts an hour. In the group, everyone sees your number.",
                           f"Achei gente que também acompanha {topic} e estou abrindo um grupo para conversar: {g['question']}\n\nDura uma hora. No grupo, todos veem o seu número."),
                     [(g["invite"], "")])
        n.db.run("INSERT INTO group_invites(grp,reader,at) VALUES(?,?,?)", g["id"], r["id"], iso(now()))


# ── what comes from the bridge ──
def receive(n: "Core", e: dict) -> bool:
    """Records and returns at once, like the private messages."""
    g = _get(n, str(e.get("group", "")))
    if not g or g["status"] == "closed":
        return False
    if e.get("type") == "add":
        for p in e.get("people", []):
            n.db.run("INSERT OR IGNORE INTO group_people(grp,person) VALUES(?,?)", g["id"], str(p))
        here = n.db.one("SELECT COUNT(*) c FROM group_people WHERE grp=?", g["id"])["c"]
        n.db.enqueue("group_open", None, {"group": g["id"]}, dedupe=f"group_open:{g['id']}:{min(here, 2)}", after=now() + timedelta(seconds=5 if here > 1 else 180))
    elif e.get("type") == "remove":
        for p in e.get("people", []):
            n.db.run("DELETE FROM group_people WHERE grp=? AND person=?", g["id"], str(p))
    elif e.get("type") == "message" and (text := _clean(str(e.get("text", "")), 1500)):
        name = _clean(str(e.get("name", "")), 30).replace(":", "") or tr("Someone", "Alguém")
        if name.casefold() == "nino":
            name = f"{name} (2)"
        row = n.db.run("INSERT OR IGNORE INTO group_messages(id,grp,sender,name,text,at) VALUES(?,?,?,?,?,?)", str(e["id"]), g["id"], str(e.get("sender")), name, text, iso(now()))
        if not row.rowcount:
            return False
        called = bool(e.get("called")) or bool(CALLED.search(text))
        n.db.enqueue("group_turn", None, {"group": g["id"], "message": row.lastrowid, "called": called}, after=now() + timedelta(seconds=2 if called else PAUSE))
    else:
        return False
    n.wake.set()
    return True


# ── the conversation ──
async def open_(n: "Core", id_: str) -> None:
    g = _get(n, id_)
    if g and g["status"] == "inviting":
        await _say(n, id_, g["opening"])
        n.db.run("UPDATE groups SET status='open', closes=? WHERE id=?", iso(now() + LASTS), id_)


def may_speak(messages: list[dict]) -> bool:
    """On its own, furo waits for enough people to talk and for some time to pass."""
    last = next((i for i in range(len(messages) - 1, -1, -1) if messages[i]["sender"] == "furo"), None)
    if last is None:
        return len(messages) >= GAP_MESSAGES
    return len(messages) - 1 - last >= GAP_MESSAGES and messages[last]["at"] <= iso(now() - timedelta(seconds=GAP_SECONDS))


async def turn(n: "Core", id_: str, message: int, called: bool) -> None:
    g, messages = _get(n, id_), _messages(n, id_)
    if not g or g["status"] != "open" or not messages or messages[-1]["sender"] == "furo":
        return
    if not called and messages[-1]["rowid"] != message:
        return  # they are still writing: the last message brings its own turn
    free = may_speak(messages)
    t = await n.mediator.turn(g["question"], messages, "someone called nino by name" if called else "people are talking" if free else "nino spoke a moment ago")
    if t.move == "silent" or not (free or t.move == "moderate" or (called and t.move in ("answer", "check"))):
        return log.info("group: silent (%s)", t.move)
    if t.move == "answer" and not called:
        return log.info("group: nobody asked furo")
    await _do(n, g, t, called)


async def _do(n: "Core", g: dict, t, called: bool) -> None:
    text = t.text.strip()
    if t.move == "check" and t.claim.strip():
        ruling, sources = await fact_check._investigate(n, t.claim.strip()[:160])
        if ruling.verdict == "unconfirmed" and not called:
            return log.info("group: nothing to say about the claim")
        text = f"“{t.claim.strip()}”\n*{verdict_label(ruling.verdict)}.* {ruling.explanation}" + (f"\n{sources[0].url}" if sources else "")
    if text and (_get(n, g["id"]) or {}).get("status") == "open":  # a check takes a minute: the group may have ended
        log.info("group: %s", t.move)
        await _say(n, g["id"], text)


def _watch(n: "Core", id_: str) -> None:
    n.db.enqueue("group_watch", None, {"group": id_}, after=now() + timedelta(minutes=WATCH_MINUTES))


async def watch(n: "Core", id_: str) -> None:
    """Every few minutes: wakes a conversation that went cold once, and ends it on time."""
    g = _get(n, id_)
    if not g or g["status"] == "closed":
        return
    if g["status"] == "inviting":
        if g["created"] <= iso(now() - WAITS_FOR_PEOPLE):
            n.db.run("UPDATE groups SET status='closed' WHERE id=?", id_)
            return
    elif g["closes"] <= iso(now()):
        return await close(n, g)
    else:
        messages = _messages(n, id_)
        if messages[-1]["sender"] != "furo" and messages[-1]["at"] <= iso(now() - timedelta(minutes=QUIET_MINUTES)):
            t = await n.mediator.turn(g["question"], messages, "nobody has written for a while")
            if t.move == "bridge":
                await _do(n, g, t, False)
    _watch(n, id_)


async def close(n: "Core", g: dict) -> None:
    messages = _messages(n, g["id"], 200)
    talked = len({m["sender"] for m in messages} - {"furo"})
    text = await n.mediator.summary(g["question"], messages) if talked > 1 else tr("Time is up. Thanks for coming.", "Deu a hora. Obrigado por virem.")
    await _say(n, g["id"], text)
    n.db.run("UPDATE groups SET status='closed' WHERE id=?", g["id"])


async def match(n: "Core") -> None:
    if await community.sync(n):  # what was just saved takes a moment to show up in the search
        n.db.enqueue("group_match", None, after=now() + timedelta(seconds=30))
    elif found := await community.find(n):
        log.info("group: %d people in common", len(found[1]))
        request(n, *found)
    else:
        log.info("group: nobody to bring together today")


async def execute(n: "Core", t: dict) -> None:
    d = t["data"]
    if t["kind"] == "group_match":
        return await match(n)
    if t["kind"] == "group_start":
        return await start(n, d["topic"], d["readers"], t["id"])
    async with n.lock(d["group"]):  # one move at a time in each group
        language.use((_get(n, d["group"]) or {}).get("language", language.DEFAULT))
        if t["kind"] == "group_open":
            await open_(n, d["group"])
        elif t["kind"] == "group_turn":
            await turn(n, d["group"], d["message"], d["called"])
        elif t["kind"] == "group_watch":
            await watch(n, d["group"])
