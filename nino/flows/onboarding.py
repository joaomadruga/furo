"""One introduction, one preference question and two one-time follow-ups."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import shutil
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

import httpx

from .. import interest, language, leads, links
from ..agents import prompts
from ..db import iso, now
from ..language import tr
from ..memory import EMPTY_PROFILE
from ..render import onboarding as art
from ..schemas import ReadingQuestion
from ..whatsapp import Incoming

if TYPE_CHECKING:
    from .core import Core

log = logging.getLogger(__name__)

PAUSE = 1.5
HELLO = ("hi, i'm nino. get the news early and dive deeper into what matters to you.",
         "oi, eu sou o nino. te ajudo a ficar por dentro cedo e ir mais fundo no que te interessa.")
ASK = ("tell me a little about yourself and the news you like to follow. type, send a voice note or pick a topic.",
       "me conta um pouco de você e das notícias que gosta de acompanhar. pode escrever, mandar um áudio ou escolher um tema.")
PICK = ("Pick a topic", "Escolher tema")
TOPICS = {"politics": ("Politics", "Política"), "economy": ("Economy", "Economia"), "science": ("Science", "Ciência"),
          "ai": ("AI", "IA"), "tech": ("Technology", "Tecnologia")}
BAKING = ("i'll be back with your news shortly.", "já já te chamo com as notícias.")
CHECKS = ("oh, i forgot to mention… forward a message, screenshot or voice note and i'll check it for you.",
          "ah, esqueci de te falar… se quiser checar algo, pode me encaminhar uma mensagem, um print ou um áudio.")
SWITCHED = ("from now on, everything in english.", "pronto. daqui em diante, tudo em português.")
NOTED = ("got it. i'll look for news about {}.", "ahh, entendi. vou buscar notícias sobre {}.")
GENERAL = ("i'll look for today's top stories.", "vou buscar as principais notícias do dia.")
OPENED = ("i saw you opened", "vi que você abriu")
FROM_SITE = ("hi, i'm nino. i heard what you told me on the site.", "oi, eu sou o nino. ouvi o que você me contou no site.")
IN_PORTUGUESE = "\n\nprefere em português? é só me mandar “português”."
READ = ("i saw you read", "vi que você leu")


@lru_cache(maxsize=8)
def _pack(media: Path) -> dict[str, str]:
    """Copies the pictures to the public folder. The hash in the name keeps WhatsApp from showing an old version."""
    media.mkdir(parents=True, exist_ok=True)
    names = {}
    for f in sorted(f for f in art.FOLDER.rglob("*") if f.suffix in (".jpg", ".webp")):
        key = f.stem if f.parent == art.FOLDER else f"{f.parent.name}-{f.stem}"  # stickers have no words: they serve every language
        name = f"onboarding-{key}-{hashlib.sha256(f.read_bytes()).hexdigest()[:12]}{f.suffix}"
        if not (media / name).is_file():
            shutil.copyfile(f, media / name)
        names[key] = name
    return names


def picture(n: "Core", name: str) -> str:
    pack = _pack(n.cfg.media)
    return n.url(pack.get(f"{language.current()}-{name}") or pack[name])


async def _sticker(n: "Core", reader: dict, name: str) -> bool:
    """A sticker is a bonus: if it fails, the welcome goes on."""
    try:
        await n.whatsapp.sticker(reader["phone"], picture(n, f"sticker-{name}"))
        await asyncio.sleep(PAUSE)
        return True
    except httpx.HTTPError as ex:
        log.warning("sticker not sent: %s", type(ex).__name__)
        return False


def _row(n: "Core", reader: str) -> dict | None:
    return n.db.one("SELECT * FROM onboarding WHERE reader=?", reader)


def pending(n: "Core", reader: str) -> bool:
    r = n.db.by_id(reader)
    return bool(r and r["onboarding_status"] == "pending")


def waiting(n: "Core", reader: str) -> bool:
    """The welcome has not started yet."""
    return pending(n, reader) and not _row(n, reader)


async def start(n: "Core", reader: dict) -> None:
    image = None if await _sticker(n, reader, "hello") else picture(n, "hello")
    await n.whatsapp.buttons(reader["phone"], tr(*HELLO), [_language_button()], image)
    n.db.say(reader["id"], "nino", tr(*HELLO))
    await asyncio.sleep(PAUSE)
    await _subjects(n, reader)
    n.db.run("INSERT OR IGNORE INTO onboarding(reader,step,started) VALUES(?,?,?)", reader["id"], "topics", iso(now()))


def _language_button() -> tuple[str, str]:
    return f"lang:{language.other()}", language.LABELS[language.other()]


async def _subjects(n: "Core", reader: dict) -> None:
    text = tr(*ASK)
    rows = [(f"hi:topic:{key}", tr(*label)) for key, label in TOPICS.items()]
    try:
        await n.whatsapp.topic_list(reader["phone"], text, tr(*PICK), rows)
    except httpx.HTTPStatusError:
        await n.whatsapp.buttons(reader["phone"], text, rows[-3:])
    n.db.say(reader["id"], "nino", text)


async def switch(n: "Core", reader: dict, code: str) -> None:
    n.db.set_language(reader["id"], code)
    language.use(code)
    await n.whatsapp.buttons(reader["phone"], tr(*SWITCHED), [_language_button()])
    n.db.say(reader["id"], "nino", tr(*SWITCHED))
    if pending(n, reader["id"]) and _row(n, reader["id"]):
        await asyncio.sleep(PAUSE)
        await _subjects(n, reader)


async def message(n: "Core", reader: dict, text: str) -> None:
    id_ = reader["id"]
    if waiting(n, id_):
        return await start(n, reader)
    try:
        turn = await n.host.turn(await n.memory.read(id_, "/profile.md") or EMPTY_PROFILE, text)
    except Exception:
        log.exception("could not extract onboarding interests")
        return await _finish(n, reader, [])
    if turn.next == "handoff":
        await n.converse(reader)
        if not turn.interests:
            return
    for subject in turn.avoid:
        await n.memory.note_avoid(id_, subject)
        interest.prefer(n.db, id_, subject, "avoid")
    await _finish(n, reader, turn.interests, archive=turn.next != "handoff")


async def from_site(n: "Core", reader: dict, lead: dict, text: str) -> None:
    """They introduced themselves on the site: no presentation, no question. Straight to the first edition."""
    id_ = reader["id"]
    if pending(n, id_):
        n.db.set_language(id_, lead["language"])  # the one they read on the site, whatever the country of the number
        language.use(lead["language"])
    n.db.say(id_, "reader", f"[on the site] {lead['about']}")
    n.db.say(id_, "reader", text)
    if waiting(n, id_):
        n.db.run("INSERT OR IGNORE INTO onboarding(reader,step,started) VALUES(?,?,?)", id_, "topics", iso(now()))
        await _sticker(n, reader, "hello")
        await n.tell(reader, tr(*FROM_SITE) + (IN_PORTUGUESE if language.current() == "en" and reader["phone"].startswith("55") else ""))
        await asyncio.sleep(PAUSE)
    await message(n, reader, f"{lead['about']}\n\n{text}")
    leads.use(n.db, reader["phone"], lead)


async def button(n: "Core", reader: dict, e: Incoming) -> None:
    id_ = reader["id"]
    if e.button == "hi:no":
        n.db.run("UPDATE readers SET active=0 WHERE id=?", id_)
        leads.erase(n.db, reader["phone"])
        return await n.tell(reader, tr("i won't send anything else.", "não mando mais nada."))
    if e.button == "hi:start":
        if waiting(n, id_):
            await start(n, reader)
        return
    parts = e.button.split(":", 2)
    if len(parts) != 3:
        return
    _, kind, value = parts
    if kind == "demo":  # A card from the previous welcome.
        if pending(n, id_):
            await _subjects(n, reader)
        return
    if kind == "topic" and value in TOPICS:
        subject = tr(*TOPICS[value])
    elif kind == "topic" and value in art.TOPICS:
        subject = tr(*art.TOPICS[value].subject)
    elif kind == "pick":
        subject = e.text
    else:
        return
    await _finish(n, reader, [subject])


async def _finish(n: "Core", reader: dict, subjects: list[str], *, archive: bool = False) -> None:
    id_ = reader["id"]
    for subject in subjects:
        await n.memory.note_interest(id_, subject)
        interest.prefer(n.db, id_, subject, "more")
    names = tr(" and ", " e ").join(links.extract(s)[0].lower() for s in subjects)
    text = tr(*NOTED).format(names) if names else tr(*GENERAL)
    if not pending(n, id_):
        return await n.tell(reader, text)
    await n.tell(reader, f"{text} {tr(*BAKING)}")
    if archive:
        try:
            await n.archivist.archive(id_)
        except Exception:
            log.exception("could not save the introduction")
    with n.db.transaction():
        n.db.run("UPDATE onboarding SET step='preparing' WHERE reader=?", id_)
        n.db.run("UPDATE readers SET onboarding_status='done' WHERE id=?", id_)
        n.request_edition(id_, first=True)
        schedule_checks(n, id_)


def schedule_checks(n: "Core", reader: str) -> None:
    last = n.db.by_id(reader)["last_incoming"]
    due = datetime.fromisoformat(last).replace(tzinfo=timezone.utc) + timedelta(hours=23)
    n.db.enqueue("welcome_checks", reader, {"last": last}, after=due, dedupe=f"checks:{reader}:{last}")


async def follow_up(n: "Core", reader: dict, data: dict) -> None:
    id_ = reader["id"]
    if not n.db.window_open(id_):
        return
    if "last" in data:
        if reader["last_incoming"] != data["last"]:
            return schedule_checks(n, id_)
        if not n.db.one("SELECT 1 FROM fact_checks WHERE reader=?", id_):
            await n.tell(reader, tr(*CHECKS))
        return
    visit = n.db.one("SELECT s.data,v.finished FROM stories s JOIN visits v ON v.story=s.id "
                     "WHERE s.reader=? AND s.edition=? AND s.sent IS NOT NULL "
                     "ORDER BY v.finished DESC,v.active DESC,v.at DESC LIMIT 1", id_, data["edition"])
    if visit:
        item = json.loads(visit["data"])
        action = tr(*(READ if visit["finished"] else OPENED))
        question = tr("what did you think of the story?", "o que você achou da matéria?")
        try:
            detail = await n.llm.structured("agent", prompts.READING_QUESTION,
                                            f"<story>{json.dumps(item['article'], ensure_ascii=False)}</story>", ReadingQuestion, 180)
            clean, urls = links.extract(detail.question)
            if clean and not urls and clean.endswith("?"):
                question = clean
        except Exception:
            log.exception("using the default reading question")
        if n.db.window_open(id_):
            await n.tell(reader, f"{action} “{item['headline']}”. {question}")
