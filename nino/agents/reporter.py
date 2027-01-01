"""Reporter: searches, reads and returns only facts whose quote was found in the page."""
from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta

from ..language import tr
from ..llm import LLM
from ..news import HOUSE_NAMES, KNOWN_OUTLETS, Hit, News, from_house, house, known, outlet, quote_exists
from ..schemas import NewsSelection, Selection, Source, Reading, SearchPlan
from . import prompts

log = logging.getLogger(__name__)


MAX_AGE = timedelta(days=7)
ENOUGH = 3  # stories in a full edition


def _age(happened: str, today: date) -> timedelta | None:
    for text, form in ((happened.strip()[:10], "%Y-%m-%d"), (happened.strip(), "%B %d, %Y")):
        try:
            return today - datetime.strptime(text, form).date()
        except ValueError:
            pass
    try:  # only the month: counted from its last day
        month = datetime.strptime(happened.strip(), "%Y-%m").date()
        return max(timedelta(0), today - ((month + timedelta(days=32)).replace(day=1) - timedelta(days=1)))
    except ValueError:
        return None


def _asked(subjects: list[str]) -> str:
    return "<asked>\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(subjects)) + "\n</asked>\n" if subjects else ""


def _in_turns(chosen: list[tuple[Source, int]]) -> list[Source]:
    """One story of each asked subject before the second of any, so that no subject takes the whole edition."""
    turn: dict[int, int] = {}
    order = []
    for f, k in chosen:
        if k >= 0:
            order.append((turn.get(k, 0), f))
            turn[k] = turn.get(k, 0) + 1
    return [f for _, f in sorted(order, key=lambda x: x[0])]


class Reporter:
    def __init__(self, llm: LLM, web: News):
        self.llm, self.web = llm, web

    async def plan(self, subject: str) -> list[str]:
        p = await self.llm.structured("agent", prompts.PLAN_SEARCH, subject, SearchPlan, 600)
        return p.queries[:4]

    async def read(self, a: Hit, subject: str) -> Source | None:
        found = await self.web.page(a.url)
        if not found:
            return None
        page = found.text
        l = await self.llm.structured("agent", prompts.READ, f"Subject: {subject}\nURL: {a.url}\n<page>\n{page}\n</page>", Reading, 5000)
        good = [t for t in l.excerpts if quote_exists(t.quote, page)]
        if len(good) < len(l.excerpts):
            log.info("%s: dropped %d of %d facts, quote not found", outlet(a.url), len(l.excerpts) - len(good), len(l.excerpts))
        if not l.useful or not good:
            return None
        return Source(url=a.url, outlet=outlet(a.url), title=l.title or a.title, date=l.date or a.date, happened=l.happened, excerpts=good,
                      photo=found.photo)

    async def _read_many(self, hits: list[Hit], subject: str) -> list[Source]:
        r = await asyncio.gather(*(self.read(a, subject) for a in hits), return_exceptions=True)
        for e in r:
            if isinstance(e, Exception):
                log.warning("reading lost: %s", type(e).__name__)
        return [f for f in r if isinstance(f, Source)]

    async def _merge(self, *lists) -> list[Hit]:
        r = await asyncio.gather(*lists)
        unique: dict[str, Hit] = {}
        for group in zip(*(l + [None] * (12 - len(l)) for l in (x[:12] for x in r))):  # interleave the searches
            for a in group:
                if a:
                    unique.setdefault(a.url, a)
        return list(unique.values())

    async def of_the_day(self, profile: str, seen: set[str], n: int = 4, today: date | None = None, asked: list[str] = [], explore: bool = False,
                         sent: list[str] = [], spare: int = 0, strict: bool = False) -> list[Source]:
        """The stories of the edition. Search engines call an old page new when it changes, so code checks when the event happened.
        `asked` are the subjects the reader wants: they come before whatever the house has on its front page.
        `sent` are the headlines they already received. `spare` asks for a few more stories, for when the Checker refuses some. `strict` brings only what was asked for."""
        today = today or date.today()
        subject = f"Today is {today}. Today's most interesting news for this reader. If the profile is empty, cover technology and science.\n{_asked(asked)}<profile>\n{profile}\n</profile>"
        queries = await self.plan(subject)
        front = [a for a in await self.web.front_page(queries, today) if a.url not in seen]
        if not asked:
            sources = [f for f, _ in await self._choose(front, profile, today, n, sent=sent)]
            log.info("%d stories from %s", len(sources), house())
            if len(sources) >= ENOUGH:
                return sources[:n]
            hits, from_today = await self._search_news(queries, seen | {f.url for f in sources})
            # known outlets complete the edition; the others only when it would have fewer than two stories
            for group, least in (([a for a in hits if known(a.url)], ENOUGH), ([a for a in hits if not known(a.url)], 2)):
                if len(sources) < least:
                    sources += [f for f, _ in await self._choose(group, profile, today, n - len(sources), from_today, sources, sent=sent)]
            return sources[:n]

        hits, from_today = await self._search_news(queries, seen, wide=False)
        chosen = await self._choose([*front[:30], *(a for a in hits if known(a.url))], profile, today, n + 2, from_today, asked=asked, sent=sent)
        if sum(k >= 0 for _, k in chosen) < ENOUGH:  # smaller outlets on what they want before known ones on anything else
            chosen += await self._choose([a for a in hits if not known(a.url)], profile, today, n, from_today, [f for f, _ in chosen], asked, sent)
        if len(chosen) < 2 and not strict:  # nothing on those subjects today: better the top stories than no edition
            chosen += await self._choose(front, f"Today there is little about what this reader follows. Choose the top stories of the day for anyone.\n{profile}", today, n, chosen=[f for f, _ in chosen], sent=sent)
        on, off = _in_turns(chosen), [f for f, k in chosen if k < 0]
        log.info("%d stories on what the reader asked for (%s), %d on something else", len(on), ", ".join(asked), len(off))
        if strict:
            return on[: n + spare]
        if explore and len(on) >= 2:
            on[2:2] = off[:1]  # the new subject takes the third place
        return (on + [f for f in off if f not in on][: max(0, ENOUGH - len(on))])[: n + spare]

    async def _search_news(self, queries: list[str], taken: set[str], wide: bool = True) -> tuple[list[Hit], set[str]]:
        """Each search costs Firecrawl credits. When it runs for most editions (wide=False), the week is searched only in known outlets."""
        day, week = await asyncio.gather(*(self._merge(*(self.web.search(q, period=p, domains=d) for q in queries)) for p, d in (("d", None), ("w", None if wide else KNOWN_OUTLETS))))
        if wide:
            week += await self._merge(*(self.web.search(q, period="w", domains=KNOWN_OUTLETS) for q in queries[:2]))
        return list({a.url: a for a in [*day, *week] if a.url not in taken and not from_house(a.url)}.values()), {a.url for a in day}

    async def _choose(self, hits: list[Hit], profile: str, today: date, n: int, from_today: set[str] = frozenset(),  # type: ignore[assignment]
                      chosen: list[Source] = [], asked: list[str] = [], sent: list[str] = []) -> list[tuple[Source, int]]:
        """Each story comes with the number of the asked subject it is about, or -1."""
        hits = hits[:80]
        if not hits:
            return []
        listing = "\n".join(f"[{i}] {a.title} ({outlet(a.url)}, {a.date}) {a.summary[:160]}" for i, a in enumerate(hits))
        already = "Already in the edition, so do not pick the same event again: " + "; ".join(f.title for f in chosen) + "\n" if chosen else ""
        before = "<sent>\n" + "\n".join(f"- {x}" for x in sent) + "\n</sent>\n" if sent else ""
        tie = f"For two reports of the same event, prefer {HOUSE_NAMES[house()]}.\n" if asked else ""
        e = await self.llm.structured("agent", prompts.SELECT, f"Today is {today}. Pick up to {n + 4}. Leave out anything that is not from the last 7 days, photo of the day pages and lists.\n{already}{tie}"
                                      f"{_asked(asked)}{before}<profile>\n{profile}\n</profile>\n<sources>\n{listing}\n</sources>", NewsSelection, 600)
        if again := [hits[p.index].title for p in e.picks if p.repeats and 0 <= p.index < len(hits)]:
            log.info("already sent to this reader: %s", "; ".join(again))
        e.picks = [p for p in e.picks if not p.repeats]
        picks = {p.index: p.asked if 0 <= p.asked < len(asked) else -1 for p in reversed(e.picks) if 0 <= p.index < len(hits)}
        idx = [i for i in dict.fromkeys(p.index for p in e.picks) if i in picks][: n + 4]
        about = {hits[i].url: picks[i] for i in idx}
        out = []
        for f in await self._read_many([hits[i] for i in idx], f"the main news event of the page. Today is {today}. The story will be told at length, so collect 10 to 16 facts when the page has them: "
                                       "numbers, names, places, causes, what came before, reactions, exceptions and what comes next"):
            age = _age(f.happened, today)
            if age is None and from_house(f.url):
                age = _age(f.date, today)
            if age is None and f.url not in from_today or age is not None and age > MAX_AGE:
                log.info("dropped, not recent (%s): %s", f.happened or "no date", f.title)
            else:
                out.append((f, about[f.url]))
        return out if asked else out[:n]  # with subjects asked for, the caller puts them in order before cutting

    async def deepen(self, story: Source, n: int = 2) -> Source:
        """One page is little for a long article. Reads who reported the same event: the outlets the page cites, or a search for it."""
        try:
            hits = await self.web.cited(story.url) if story.outlet in HOUSE_NAMES.values() else []
            if len(hits) < n:
                found = await self.web.search(story.title, period="w", limit=6)
                hits += [a for a in found if known(a.url) and not from_house(a.url) and outlet(a.url) != story.outlet]
            hits = list({outlet(a.url): a for a in reversed(hits)}.values())[::-1][: n + 1]  # one page of each outlet
            more = await self._read_many(hits, f"this event, and nothing else: {story.title}. Collect 6 to 10 facts that add to these: numbers, names, causes, "
                                               "what came before, reactions and what comes next. The page is not useful when it is about another event.\n"
                                               + "\n".join(f"- {t.fact}" for t in story.excerpts))
        except Exception as ex:
            log.warning("story with a single source: %s", type(ex).__name__)
            return story
        log.info("%s: %d facts, %d more from %s", story.title[:60], len(story.excerpts), sum(len(m.excerpts) for m in more[:n]), [m.outlet for m in more[:n]])
        return story.model_copy(update={"more": more[:n]})

    async def about(self, query: str, n: int = 3) -> list[Source]:
        """For questions in the conversation."""
        ours, hits = await asyncio.gather(self.web.search(query, period="w", limit=3, sources=("news", "web"), domains=[house()]),
                                          self.web.search(query, period="w", limit=6))
        hits = hits or await self.web.search(query, period=None, limit=6, sources=("web",))
        others = sorted((a for a in hits if not from_house(a.url)), key=lambda a: not known(a.url))
        return (await self._read_many([*ours[:2], *others[:n]], query))[:n]  # a page of the house that does not answer is dropped, so the others are read too

    async def background(self, story: Source, n: int = 5) -> list[Source]:
        """For a debate: other pages on the subject behind the story, not only on the event."""
        queries = await self.plan("Find background for a debate on the subject behind this story: data, studies, rules, and people for and against. "
                                  f"At most one query about the event itself.\n<sources>\n{story.as_text()}\n</sources>")
        hits = [a for a in await self._merge(*(self.web.search(q, period=None, limit=5, sources=("news", "web")) for q in queries[:3])) if a.url != story.url]
        if not hits:
            return []
        listing = "\n".join(f"[{i}] {a.title} ({outlet(a.url)}, {a.date}) {a.summary[:160]}" for i, a in enumerate(hits))
        e = await self.llm.structured("agent", prompts.SELECT, f"Pick up to {n + 1} pages that give a debate on the subject behind this story its facts: data, studies, rules, "
                                      "documented risks and benefits. Different angles, from outlets, official bodies and research. They do not need to be recent or to mention the story. "
                                      f"No company selling the product, no social network.\n<sources>\n{story.as_text()}\n\n{listing}\n</sources>", Selection, 400)
        chosen = [hits[i] for i in dict.fromkeys(e.indexes) if 0 <= i < len(hits)][: n + 1]
        return (await self._read_many(chosen, "facts for a debate on a wider subject: data, study results, rules, risks and benefits. The page is useful when it has any of "
                                      f"these, even if it never mentions the story that started the debate, which is: {story.title}"))[:n]

    async def evidence(self, claim: str, n: int = 6) -> list[Source]:
        """For a fact-check: published checks, news and official pages."""
        queries = await self.plan(f"Find evidence for or against this claim, including official sources.\n<claim>{claim}</claim>")
        hits = await self._merge(
            self.web.checks(claim),
            *(self.web.search(b, period=None, limit=5, sources=("news", "web")) for b in queries[:3]))
        return await self._read_many(sorted(hits, key=lambda a: not known(a.url))[:n], f"the claim: {claim}")

    async def rumor(self, seen: set[str]) -> tuple[Source, str] | None:
        """A light technology or science rumor that was already debunked."""
        hits = [a for a in await self._merge(
            self.web.checks(tr("false claim technology phone WhatsApp artificial intelligence", "é falso tecnologia celular WhatsApp inteligência artificial")),
            self.web.checks(tr("fake viral science space animals", "boato falso ciência espaço animais"))) if a.url not in seen]
        if not hits:
            return None
        listing = "\n".join(f"[{i}] {a.title} ({outlet(a.url)}) {a.summary[:160]}" for i, a in enumerate(hits))
        e = await self.llm.structured("agent", prompts.SELECT, "Pick up to 2 debunked rumors that are light and harmless: technology, "
                                       f"science, animals, everyday oddities. No politics, health, disasters, crimes, private lives or real people. Return an empty list if none fits.\n<sources>\n{listing}\n</sources>", Selection, 300)
        for i in e.indexes[:2]:
            if 0 <= i < len(hits):
                f = await self.read(hits[i], "the rumor that this fact-check page debunks, and what is true")
                if f:
                    return f, hits[i].title
        return None
