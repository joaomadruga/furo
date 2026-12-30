"""The daily edition, which is news: Reporter → Writer → Checker → cards. The order is fixed; no agent chooses the path.

Games are a side dish: made when the reader asks, or accepts the invitation that comes with every GAME_EVERY-th edition."""
from __future__ import annotations

import asyncio
import json
import logging
import random
from datetime import date
from typing import TYPE_CHECKING

import httpx

from .. import interest, photos, stories
from ..db import now, iso, new_id
from ..language import current, tr
from ..memory import EMPTY_PROFILE, slug
from ..agents import prompts
from ..render import ready_made
from ..render.engine import Picture
from . import podcast
from ..schemas import FakeStory, GapStory, NewsItem, Source

if TYPE_CHECKING:
    from .core import Core

log = logging.getLogger(__name__)
LETTERS = "ABC"
# (English, Portuguese)
NEWS_TEXT = ("*Your news today.*", "*Suas notícias de hoje.*")
LISTEN = ("Rather listen? Tap one.", "Prefere ouvir? Toque em uma.")
LISTEN_ONE = ("Rather listen?", "Prefere ouvir?")
MAX_NEWS = 3
COVER_LIGHTS = ["first-light", "clear", "blossom"]
COVER_LAYOUTS = ["headline in the left column with the outlet under it, the drawing filling the right side at almost full height",
                 "the drawing filling the left side at almost full height, headline in the right column with the outlet under it",
                 "headline in the left column, vertically centered; the drawing on the right, tilted, with the logo above the headline"]
GAME_EVERY = 3
EXPLORE = "Bring something new today: one story from a subject that is not listed here."
FAKE_TEXT = ("*Spot the fake.* Two are true, one is not. Swipe and tap the lie.", "*Qual é a falsa?* Duas são verdade, uma não. Passe os cartões e toque na mentira.")
GONE = ("I cannot find that story anymore. Tap one from the latest edition.", "Não achei mais essa notícia. Toque em uma da edição mais recente.")


class NoStory(Exception):
    pass


async def _brief(n: "Core", reader: str) -> str:
    """What the Reporter knows about the reader: what they said, and what they do."""
    interests = await interest.refresh(n.db, n.memory, reader)
    lines = [x for x in (interest.briefing(interests), EXPLORE if interests and _explores(n, reader) else "") if x]
    profile = await n.memory.read(reader, "/profile.md") or EMPTY_PROFILE
    return profile + ("\n<interests>\n" + "\n".join(lines) + "\n</interests>" if lines else "")


def _explores(n: "Core", reader: str) -> bool:
    """One new subject in three of every four editions of three stories: about one story in four."""
    return n.db.one("SELECT COUNT(*) c FROM editions WHERE reader=? AND status='sent'", reader)["c"] % 4 != 3  # type: ignore[index]


async def _sources(n: "Core", reader: str) -> list[Source]:
    seen = {v["url"] for v in n.db.all("SELECT url FROM seen WHERE reader=?", reader)}
    sources = await n.reporter.of_the_day(await _brief(n, reader), seen, today=date.fromisoformat(n.today()))
    if not sources:
        raise NoStory("no story with a verified fact")
    return sources


async def _write_gap(n: "Core", sources: list[Source]) -> tuple[GapStory, Source] | None:
    note = ""
    for _ in range(3):
        p = await n.writer.gap(sources, note)
        if not 0 <= p.source < len(sources):
            note = "\nThe story index does not exist."
            continue
        options = [p.answer, *p.wrong]
        if len({o.casefold() for o in options}) < 3 or len(p.sentence) > 90:
            log.warning("gap rejected (format): %s | %s", p.sentence, options)
            note = f"\nYour last headline was “{p.sentence}” with options {options}. Options must differ and the headline must be shorter."
            continue
        c = await n.checker.check(f"{p.sentence}. {p.context}", sources[p.source])
        if c.result == "supports":
            return p, sources[p.source]
        note = f"\nThe checker rejected “{p.sentence}”: {c.reason} Write another one."
        log.warning("gap rejected (%s): %s | %s | %s", c.result, p.sentence, p.context, c.reason)
    return None


async def _write_fake(n: "Core", sources: list[Source], seen: set[str]) -> tuple[FakeStory, Source | None] | None:
    if len(sources) < 2:
        return None
    rumor = await n.reporter.rumor(seen)
    note = ""
    for attempt in range(3):
        if attempt == 2:
            rumor = None  # the rumor did not pass: use the company that does not exist
        p = await n.writer.fake(sources, rumor, note)
        a, b = p.real
        if a.source == b.source or not all(0 <= r.source < len(sources) for r in p.real):
            note = "\nUse two different, existing stories for the true headlines."
            continue
        bad = [(r, c) for r in p.real if (c := await n.checker.check(f"{r.headline}. {r.context}", sources[r.source])).result != "supports"]
        if bad:
            note = "\n" + "\n".join(f"The checker rejected the true headline “{r.headline}”: {c.reason}" for r, c in bad)
            log.warning("fake rejected (true headline): %s", note.strip())
            continue
        if rumor:
            c = await n.checker.check(p.fake_headline, rumor[0])
            if c.result != "contradicts":
                note = f"\nThe fact-check page does not debunk “{p.fake_headline}” as written: {c.reason}"
                log.warning("fake rejected (rumor): %s", note.strip())
                continue
        elif "capivara ai" not in p.fake_headline.casefold():
            note = "\nThe false headline must name Capivara AI."
            continue
        return p, rumor[0] if rumor else None
    return None


async def create_gap(n: "Core", reader: str, sources: list[Source], edition: str | None = None) -> str | None:
    r = await _write_gap(n, sources)
    if not r:
        return None
    p, f = r
    before, after = p.before.strip(), p.after.strip()
    options = [p.answer, *p.wrong]
    random.shuffle(options)
    texts = [t for t in (before, after) if t]
    pics, _, a1 = await n.writer.design(
        "A true headline with a HOLE where words are missing. Draw the hole inline between the two texts, as wide as a word; "
        "it is the hero. Never write the answer or the options.\n"
        f"Reading order: {before!r} + HOLE + {after!r}", "card", texts, ready_made.gap(before, after), optional=[tr(*ready_made.GAP)])
    reveal, _, a2 = await n.writer.design(
        f"The reveal of the headline game: the complete headline, with “{p.answer}” highlighted by color or shape.", "card", [p.sentence, f.outlet],
        ready_made.gap_reveal(p.sentence, f.outlet), optional=[tr(*ready_made.FULL)])
    names = [n.save_image(pics[0].png), n.save_image(reveal[0].png)]
    log.info("gap ready (Writer's artwork: %s, %s)", a1, a2)
    return _save(n, reader, edition, "gap", {
        "images": names, "options": options, "correct_index": options.index(p.answer), "sentence": p.sentence, "context": p.context, "url": f.url, "outlet": f.outlet})


async def _fake_items(n: "Core", reader: str, sources: list[Source]) -> tuple[list[dict], int] | None:
    seen = {v["url"] for v in n.db.all("SELECT url FROM seen WHERE reader=?", reader)}
    r = await _write_fake(n, sources, seen)
    if not r:
        return None
    p, rumor = r
    items = [{"headline": x.headline, "context": x.context, "url": sources[x.source].url, "outlet": sources[x.source].outlet, "fake": False} for x in p.real]
    items.append({"headline": p.fake_headline, "context": p.fake_context, "url": rumor.url if rumor else "", "outlet": rumor.outlet if rumor else "", "fake": True})
    random.shuffle(items)
    if rumor:
        _mark_seen(n, reader, [rumor.url])
    return items, next(i for i, x in enumerate(items) if x["fake"])


async def create_fake(n: "Core", reader: str, sources: list[Source], edition: str | None = None) -> str | None:
    r = await _fake_items(n, reader, sources)
    if not r:
        return None
    items, k = r
    pics, _, a1 = await n.writer.design(
        "One card of a game with three headlines, two true and one false. The label must be impossible to miss, so a screenshot of a single card "
        "is never mistaken for news.", "square", [tr(*ready_made.FAKE), "{{letter}}", "{{headline}}"], ready_made.fake_template(),
        variants=[{"letter": LETTERS[i], "headline": x["headline"]} for i, x in enumerate(items)])
    title = ready_made.was_fake(LETTERS[k])
    reveal, _, a2 = await n.writer.design(
        "The reveal: which headline was false. Make it unmistakable that the quoted headline is FALSE. You may use the sign data-sign=\"false\".",
        "square", [title, items[k]["headline"]], ready_made.fake_reveal(LETTERS[k], items[k]["headline"]), optional=[tr(*ready_made.FAKE), tr(*ready_made.FALSE)])
    log.info("fake ready (Writer's artwork: %s, %s)", a1, a2)
    return _save(n, reader, edition, "fake", {"images": [n.save_image(i.png) for i in [*pics, *reveal]], "items": items, "correct_index": k})


def request_challenge(n: "Core", reader: str, edition: str) -> bool:
    """“Qual é a falsa?” on the page. Made when the reader opens the game, so nobody pays for one that is never played.
    Returns False when it could not be made."""
    key = f"challenge:{edition}"
    if n.db.enqueue("challenge", reader, {"edition": edition}, dedupe=key):
        n.wake.set()
    t = n.db.one("SELECT status FROM tasks WHERE dedupe=?", key)
    return bool(t and t["status"] in ("pending", "running"))


async def make_challenge(n: "Core", reader: str, edition: str) -> None:
    if n.db.one("SELECT id FROM games WHERE edition=? AND kind='challenge'", edition):
        return
    sources = await _sources(n, reader)  # other stories: today's news would give the answer away
    r = await _fake_items(n, reader, sources)
    if not r:
        raise NoStory("the challenge did not pass the Checker")
    _mark_seen(n, reader, [f.url for f in sources])
    _save(n, reader, edition, "challenge", {"language": current(), "items": r[0], "correct_index": r[1]})


def _save(n: "Core", reader: str, edition: str | None, kind: str, data: dict) -> str:
    id_ = new_id()
    n.db.run("INSERT INTO games(id,reader,edition,kind,data,created) VALUES(?,?,?,?,?,?)", id_, reader, edition, kind,
                  json.dumps(data, ensure_ascii=False), iso(now()))
    return id_


def _mark_seen(n: "Core", reader: str, urls: list[str]) -> None:
    for u in urls:
        n.db.run("INSERT OR IGNORE INTO seen(reader,url,at) VALUES(?,?,?)", reader, u, iso(now()))


async def send_game(n: "Core", reader: dict, id_: str) -> None:
    j = n.db.one("SELECT * FROM games WHERE id=? AND reader=?", id_, reader["id"])
    current = n.db.by_id(reader["id"])  # they may have been silenced while the game was being made
    if not j or j["sent"] or not current or not current["active"]:
        return
    d, phone = json.loads(j["data"]), reader["phone"]
    if j["kind"] == "gap":
        if not n.db.window_open(reader["id"]):
            return n.hold(reader["id"], "game", {"id": id_})
        text = tr("*Fill the gap.* What is missing here?", "*Manchete furada.* O que falta aqui?")
        await n.whatsapp.buttons(phone, text, [(f"game:{id_}:{i}", o) for i, o in enumerate(d["options"])], n.url(d["images"][0]))
    else:
        text = tr(*FAKE_TEXT)
        cards = [{"image": n.url(d["images"][i]), "id": f"game:{id_}:{i}", "button": tr(f"{LETTERS[i]} is the fake", f"A falsa é a {LETTERS[i]}")} for i in range(3)]
        if n.db.window_open(reader["id"]):
            await n.whatsapp.carousel(phone, text, cards)
        elif n.cfg.template_fake:
            await n.whatsapp.template_carousel(phone, n.cfg.template_fake, [], cards)
        else:
            return n.hold(reader["id"], "game", {"id": id_})
    n.db.run("UPDATE games SET sent=? WHERE id=?", iso(now()), id_)
    n.db.say(reader["id"], "furo", text + (" " + " / ".join(x["headline"] for x in d["items"]) if j["kind"] == "fake" else ""))


async def _write_news(n: "Core", sources: list[Source], profile: str, known_tags: list[str], avoided: set[str]) -> list[tuple[NewsItem, Source]]:
    approved: dict[int, NewsItem] = {}
    note = ""
    for _ in range(2):
        items = [i for i in (await n.writer.news(sources, profile, note, known_tags)).items if 0 <= i.source < len(sources) and i.source not in approved]
        checks = await asyncio.gather(*(n.checker.check("\n".join([f"{i.headline}. {i.summary}", *i.article]), sources[i.source]) for i in items))
        rejected = [(i, c) for i, c in zip(items, checks) if c.result != "supports"]
        approved |= {i.source: i for i, c in zip(items, checks) if c.result == "supports"}
        if len(approved) >= min(MAX_NEWS, len(sources)) or not rejected:
            break
        note = "\n" + "\n".join(f"The checker rejected story {i.source}, “{i.headline}”: {c.reason}" for i, c in rejected) + "\nWrite only these again."
        log.warning("news rejected: %s", note.strip())
    wanted = [i for i in approved.values() if not avoided & {slug(t) for t in (i.topic, *i.tags)}]
    if len(wanted) < len(approved):
        log.info("dropped %d stories on subjects the reader avoids", len(approved) - len(wanted))
    return [(i, sources[i.source]) for i in wanted[:MAX_NEWS]]


async def _quiz(n: "Core", i: NewsItem, source: Source) -> dict | None:
    """The quiz is a bonus: a bad one is dropped and the story goes on."""
    if not i.quiz or not i.quiz.playable() or (await n.checker.check(i.quiz.sentence, source)).result != "supports":
        return None
    options = i.quiz.options
    random.shuffle(options)
    return {"before": i.quiz.before.strip(), "after": i.quiz.after.strip(), "options": options, "correct_index": options.index(i.quiz.answer.strip()),
            "at": quiz_place(i.article, i.quiz.answer)}


def quiz_place(article: list[str], answer: str) -> int:
    """The block the game comes before: a little into the story, never after the answer was read and never inside a list."""
    at = max(1, round(len(article) * 0.35))
    told = next((k for k, p in enumerate(article) if answer.strip().casefold() in p.replace("**", "").casefold()), len(article))
    at = min(at, max(1, told), len(article))
    while 1 < at < len(article) and article[at].startswith("- "):
        at -= 1
    return at


async def _photos(n: "Core", i: NewsItem, source: Source) -> list[dict]:
    """A story without a photo is fine; one with the wrong photo is not."""
    try:
        pages = [source, *source.more]
        by_page = await asyncio.gather(*(n.reporter.web.photos(f.url) for f in pages))
        found, owner = [p for ps in by_page for p in ps[:3]], [f.outlet for f, ps in zip(pages, by_page) for _ in ps[:3]]
        chosen = await n.photo_editor.choose(i.headline, i.article, found)
    except Exception as ex:
        log.warning("no photos (%s): %s", type(ex).__name__, i.headline)
        return []
    log.info("%d of %d photos kept: %s", len(chosen), len(found), i.headline)
    return [{"name": n.save_media(p.webp, "webp"), "width": p.width, "height": p.height, "alt": c.alt, "credit": photos.credit(p.found) or owner[c.photo], "at": c.paragraph}
            for c in chosen for p in [found[c.photo]]]


async def _covers(n: "Core", news: list[tuple[NewsItem, Source]]) -> list[Picture]:
    """One drawing per story. Code deals the lights and the layouts, so two covers of the same carousel never look alike."""
    lights, layouts = random.sample(COVER_LIGHTS, len(COVER_LIGHTS)), random.sample(COVER_LAYOUTS, len(COVER_LAYOUTS))

    async def one(k: int, i: NewsItem, f: Source) -> Picture:
        light = lights[k % len(lights)]
        brief = prompts.NEWS_COVER.format(story="\n".join([i.headline, i.summary, *i.article]), light=f"--{light}", layout=layouts[k % len(layouts)])
        pics, _, by_writer = await n.writer.design(brief, "wide", [i.headline, f.outlet], ready_made.news(i.headline, f.outlet, light), review=True)
        log.info("cover ready (Writer's artwork: %s)", by_writer)
        return pics[0]

    return list(await asyncio.gather(*(one(k, i, f) for k, (i, f) in enumerate(news))))


async def create_news(n: "Core", reader: str) -> dict:
    sources = list(await asyncio.gather(*(n.reporter.deepen(f) for f in await _sources(n, reader))))
    interests = interest.of(n.db, reader)
    known = [i.name for i in interests][:40]
    news = await _write_news(n, sources, await n.memory.read(reader, "/profile.md") or EMPTY_PROFILE, known, interest.avoided(interests))
    if not news:
        raise NoStory("no news passed the Checker")
    pics, quizzes, shots = await asyncio.gather(_covers(n, news), asyncio.gather(*(_quiz(n, i, f) for i, f in news)), asyncio.gather(*(_photos(n, i, f) for i, f in news)))
    _mark_seen(n, reader, [f.url for _, f in news])
    return {"items": [{"story": new_id(), "language": current(), "token": stories.new_token(), "headline": i.headline, "summary": i.summary, "label": i.label, "topic": i.topic,
                       "tags": i.tags, "article": i.article, "quiz": q, "outlet": f.outlet, "url": f.url, "image": n.save_image(p.png), "photos": ph,
                       "facts": [x.model_dump() for s in (f, *f.more) for x in s.excerpts],
                       "also": [{"outlet": s.outlet, "url": s.url} for s in f.more]} for (i, f), p, q, ph in zip(news, pics, quizzes, shots)]}


async def make(n: "Core", reader: dict, day: str) -> None:
    """Safe to repeat: what was already created or sent is not redone."""
    id_ = reader["id"]
    await n.memory.ensure(id_)
    n.db.run("INSERT OR IGNORE INTO editions(id,reader,day,status,created) VALUES(?,?,?,?,?)", new_id(), id_, day, "making", iso(now()))
    row = n.db.one("SELECT * FROM editions WHERE reader=? AND day=?", id_, day)
    if row["status"] != "making":  # type: ignore[index]
        return
    if not row["data"]:  # type: ignore[index]
        data = await create_news(n, id_)
        with n.db.transaction():
            n.db.run("UPDATE editions SET data=? WHERE id=?", json.dumps(data, ensure_ascii=False), row["id"])  # type: ignore[index]
            stories.save(n.db, id_, row["id"], day, data["items"])  # type: ignore[index]
    await send_news(n, reader, row["id"])  # type: ignore[index]


def page(n: "Core", item: dict) -> str:
    return f"{n.cfg.site_url.rstrip('/')}/n/{item['token']}"


async def send_news(n: "Core", reader: dict, id_: str) -> None:
    row = n.db.one("SELECT * FROM editions WHERE id=? AND reader=?", id_, reader["id"])
    current = n.db.by_id(reader["id"])  # they may have been silenced while it was being made
    if not row or row["status"] == "sent" or not current or not current["active"]:
        return
    items, phone = json.loads(row["data"])["items"], reader["phone"]
    if not n.db.window_open(reader["id"]):
        if row["status"] == "held":
            return
        if n.cfg.template_news:
            await n.whatsapp.template_text(phone, n.cfg.template_news, [items[0]["headline"]], "open:news")
        n.hold(reader["id"], "news", {"id": id_})
        n.db.run("UPDATE editions SET status='held' WHERE id=?", id_)
        return
    listing = "\n\n".join(f"*{x['headline']}*\n{x['summary']}\n{tr('Source', 'Fonte')}: {x['outlet']}, {page(n, x)}" for x in items)
    cards = [{"image": n.url(x["image"]), "text": x["summary"], **read_button(page(n, x))} for x in items]
    if len(cards) == 1:  # a carousel needs at least two
        await n.whatsapp.link(phone, f"{tr('*Your story today.*', '*Sua notícia de hoje.*')} {items[0]['summary']}", cards[0]["button"], cards[0]["url"], cards[0]["image"])
    else:
        try:
            await n.whatsapp.carousel(phone, tr(*NEWS_TEXT), cards)
        except httpx.HTTPStatusError as ex:
            log.warning("news carousel refused (%s): sending one message per story", ex.response.status_code)
            try:
                for c in cards:
                    await n.whatsapp.link(phone, c["text"], c["button"], c["url"], c["image"])
            except httpx.HTTPStatusError:  # the picture may be the problem
                for x, c in zip(items, cards):
                    await n.whatsapp.link(phone, f"*{x['headline']}*\n{x['summary']}", c["button"], c["url"])
    n.db.run("UPDATE editions SET status='sent' WHERE id=?", id_)
    stories.mark_sent(n.db, id_)
    n.db.say(reader["id"], "furo", f"{tr(*NEWS_TEXT)}\n\n{listing}")
    if not await _maybe_invite(n, reader):
        try:
            await offer_audio(n, reader, items)
        except httpx.HTTPError as ex:  # the news already went out
            log.warning("audio not offered: %s", type(ex).__name__)


def read_button(url: str) -> dict:
    """Opens the page at once. A card takes one link or reply buttons, never both, so listening comes in the next message (offer_audio)."""
    return {"button": tr("Read the story", "Ler notícia"), "url": url}


async def open_story(n: "Core", reader: dict, story: str) -> None:
    """For the cards sent before the button became a link."""
    s = stories.get(n.db, reader["id"], story)
    if not s:
        return await n.tell(reader, tr(*GONE))
    await n.whatsapp.link(reader["phone"], f"*{s['data']['headline']}*", tr("Open the story", "Abrir notícia"), page(n, s))


async def offer_audio(n: "Core", reader: dict, items: list[dict]) -> None:
    """Opening a page does not count as a message. This tap is what keeps the 24h window open."""
    if len(items) == 1:
        text, bs = tr(*LISTEN_ONE), [(f"listen:{k}:{items[0]['story']}", tr(*label)) for k, label in podcast.BUTTONS.items()]
    else:
        labels = [x["label"].casefold() for x in items]
        text, bs = tr(*LISTEN), [(f"listen:{x['story']}", x["label"] if labels.count(x["label"].casefold()) == 1 else tr(f"Story {k}", f"Notícia {k}"))
                                 for k, x in enumerate(items, 1)]
    await n.whatsapp.buttons(reader["phone"], text, bs)
    n.db.say(reader["id"], "furo", f"{text} ({', '.join(b for _, b in bs)})")


async def listen_today(n: "Core", reader: dict) -> None:
    row = n.db.one("SELECT data FROM editions WHERE reader=? AND status='sent' ORDER BY created DESC", reader["id"])
    if not row:
        return await n.tell(reader, tr(*GONE))
    await offer_audio(n, reader, json.loads(row["data"])["items"])


async def react(n: "Core", reader: dict, story: str, value: str) -> None:
    s = stories.set_feedback(n.db, reader["id"], story, value)
    if not s:
        return await n.tell(reader, tr("I cannot find that story anymore. Tell me the subject and I will note it.", "Não achei mais essa notícia. Me diga o assunto que eu anoto."))
    subject = (s["tags"] or [s["topic"]])[0]
    await n.tell(reader, tr(f"Noted: {value} about *{subject}* in the next editions.", f"Anotado: {'mais' if value == 'more' else 'menos'} sobre *{subject}* nas próximas edições."))


async def _maybe_invite(n: "Core", reader: dict) -> bool:
    """Now and then, and only an invitation: nothing is made until they accept."""
    count = n.db.one("SELECT COUNT(*) c FROM editions WHERE reader=? AND status='sent'", reader["id"])["c"]  # type: ignore[index]
    if count % GAME_EVERY:
        return False
    kind, name = (("fake", tr(*ready_made.FAKE)), ("gap", tr(*ready_made.GAP)))[count // GAME_EVERY % 2]
    try:
        await n.whatsapp.buttons(reader["phone"], tr(f"Got a minute? Today there is *{name}*", f"Sobrou um minuto? Hoje tem *{name}*"),
                                 [(f"play:{kind}", tr("Let's play", "Bora jogar")), ("listen:today", tr("Listen to the news", "Ouvir as notícias"))])
    except httpx.HTTPError as ex:  # the news already went out
        log.warning("invitation not sent: %s", type(ex).__name__)
        return False
    return True


async def single_game(n: "Core", reader: dict, kind: str) -> None:
    ready = n.db.one("SELECT id FROM games WHERE reader=? AND kind=? AND edition IS NULL AND sent IS NULL ORDER BY created DESC", reader["id"], kind)
    if not ready:
        sources = await _sources(n, reader["id"])
        id_ = await (create_fake if kind == "fake" else create_gap)(n, reader["id"], sources)
        if not id_:
            raise NoStory("the game did not pass the Checker")
        _mark_seen(n, reader["id"], [f.url for f in sources])
        ready = {"id": id_}
    await send_game(n, reader, ready["id"])


async def respond(n: "Core", reader: dict, id_: str, choice: str) -> None:
    j = n.db.one("SELECT * FROM games WHERE id=? AND reader=?", id_, reader["id"])
    if not j or not choice.isdigit() or int(choice) > 2:
        return await n.tell(reader, tr("I cannot find that game anymore. Ask for another anytime.", "Não achei mais esse jogo. Peça outro quando quiser."))
    if j["answer"] is not None:
        return await n.tell(reader, tr("You already answered that one. The first answer counts.", "Essa você já respondeu. Vale a primeira."))
    d, e = json.loads(j["data"]), int(choice)
    correct = e == d["correct_index"]
    right_before, played_before = n.db.score(reader["id"])
    score = tr(f"Your score: {right_before + correct} of {played_before + 1}.", f"Seu placar: {right_before + correct} de {played_before + 1}.")
    if j["kind"] == "gap":
        answer = d["options"][d["correct_index"]]
        opening = tr("Spot on.", "Na mosca.") if correct else tr(f"Not this time. It was *{answer}*.", f"Não foi dessa vez. Era *{answer}*.")
        caption, urls = f"{opening}\n\n{d['context']}\n\n{score}", [(d["url"], "")]
        image = d["images"][1]
    else:
        f = d["items"][d["correct_index"]]
        real = "\n".join(f"{LETTERS[i]}: {tr('true', 'verdade')}. {x['context']}" for i, x in enumerate(d["items"]) if not x["fake"])
        opening = tr("You caught the lie.", "Você pegou a mentira.") if correct else tr("That one was true.", "Essa era verdade.")
        caption = (f"{opening} {ready_made.was_fake(LETTERS[d['correct_index']])}\n{f['context']}\n\n{real}\n\n{score}")
        urls = [(x["url"], f"{LETTERS[i]}: {x['headline']}") for i, x in sorted(enumerate(d["items"]), key=lambda p: not p[1]["fake"])]
        image = d["images"][3]
    await n.show(reader, caption, urls, n.url(image))
    # counts only once sent: if sending fails, the task repeats and the answer is not lost
    n.db.run("UPDATE games SET answer=?, correct=?, answered=? WHERE id=? AND answer IS NULL", str(e), int(correct), iso(now()), id_)
