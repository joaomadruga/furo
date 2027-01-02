"""Searches and reads pages through Firecrawl, and rumors through Google's fact-check API."""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import random
import re
import socket
import time
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from urllib.parse import urldefrag, urljoin, urlparse

import httpx

from . import language, photos, trace
from .config import Config

log = logging.getLogger(__name__)
FACT_CHECKERS = ["aosfatos.org", "lupa.uol.com.br", "projetocomprova.com.br", "boatos.org", "g1.globo.com", "estadao.com.br",
              "checamos.afp.com", "e-farsas.com"]
FACT_CHECKERS_EN = ["snopes.com", "politifact.com", "factcheck.org", "fullfact.org", "factcheck.afp.com", "leadstories.com"]

# Newsrooms with an editor who signs for the text, and primary sources. Edit freely: a subdomain counts as its parent.
KNOWN_OUTLETS = [
    # Brazil
    "g1.globo.com", "oglobo.globo.com", "ge.globo.com", "valor.globo.com", "revistagalileu.globo.com", "folha.uol.com.br", "estadao.com.br",
    "uol.com.br", "cnnbrasil.com.br", "agenciabrasil.ebc.com.br", "metropoles.com", "correiobraziliense.com.br", "em.com.br", "gzh.com.br",
    "veja.abril.com.br", "super.abril.com.br", "exame.com", "infomoney.com.br", "poder360.com.br", "nexojornal.com.br", "piaui.folha.uol.com.br",
    "apublica.org", "tecnoblog.net", "canaltech.com.br", "tecmundo.com.br", "olhardigital.com.br", "revistapesquisa.fapesp.br", "jornal.usp.br",
    # World
    "bbc.com", "bbc.co.uk", "reuters.com", "apnews.com", "afp.com", "dw.com", "elpais.com", "rfi.fr", "theguardian.com", "nytimes.com",
    "washingtonpost.com", "ft.com", "bloomberg.com", "economist.com", "cnn.com", "npr.org", "euronews.com", "espn.com", "espn.com.br",
    # Technology and science
    "theverge.com", "arstechnica.com", "wired.com", "techcrunch.com", "technologyreview.com", "nature.com", "science.org", "scientificamerican.com",
    "newscientist.com", "quantamagazine.org", "space.com", "livescience.com", "phys.org", "nationalgeographic.com", "smithsonianmag.com", "eurekalert.org",
    # Official
    "esa.int", "eso.org", "cern.ch", "who.int", "un.org", "europa.eu", "ibge.gov.br"]
# Where the edition looks first, by the reader's language. the news prints many stories on one page; Morning Brew has a page for each.
HOUSE = {"pt": "thenewscc.beehiiv.com", "en": "morningbrew.com"}
HOUSE_NAMES = {"thenewscc.beehiiv.com": "the news", "morningbrew.com": "Morning Brew"}
ISSUES, ISSUE_AGE = 4, timedelta(days=3)
_MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
_NOT_NEWS = re.compile(r"apresentado|check-in|programa de|opinião do|quem somos|recado|rodapé|to eat|to watch|to click|around|retrospectiva|extra", re.I)
_NOT_A_STORY = re.compile(r"^(foto|aspas) do dia|games$|^sunday.s", re.I)
_OFFICIAL = re.compile(r"(^|\.)(gov|edu|jus|leg|mil)(\.[a-z]{2})?$")


@dataclass
class Hit:
    url: str
    title: str
    summary: str
    date: str = ""


@dataclass
class Page:
    text: str
    photo: str = ""  # the picture the outlet itself chose to represent the story when it is shared


_MONTHS_EN = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_UNITS = {"min": 0, "hour": 0, "hora": 0, "day": 1, "dia": 1, "week": 7, "semana": 7, "month": 30, "mês": 30, "mes": 30, "year": 365, "ano": 365}


def when(text: str, today: date) -> date | None:
    """The day in a date written by a page or by the search: "2026-12-27", "Dec 27, 2026", "27 de dezembro de 2026", "6 days ago", "há 6 dias"."""
    t = text.strip().casefold()
    try:
        if m := re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", t):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := re.fullmatch(r"(\d{4})-(\d{1,2})", t):  # only the month: counted from its last day
            return min(today, (date(int(m[1]), int(m[2]), 1) + timedelta(days=32)).replace(day=1) - timedelta(days=1))
        if (m := re.search(r"(\d{1,2})º? de (\w+) de (\d{4})", t)) and m[2] in _MONTHS:
            return date(int(m[3]), _MONTHS.index(m[2]) + 1, int(m[1]))
        if (m := re.search(r"([a-z]{3})[a-z]*\.? (\d{1,2}),? (\d{4})", t)) and m[1] in _MONTHS_EN:
            return date(int(m[3]), _MONTHS_EN.index(m[1]) + 1, int(m[2]))
        if (m := re.search(r"\b(\d{1,2}) ([a-z]{3})[a-z]*\.? (\d{4})", t)) and m[2] in _MONTHS_EN:
            return date(int(m[3]), _MONTHS_EN.index(m[2]) + 1, int(m[1]))
        if m := re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})", t):  # Brazilian order. The American one is refused when it cannot be a date, never guessed
            return date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError:
        return None
    if t in ("yesterday", "ontem", "today", "hoje"):
        return today - timedelta(days=t in ("yesterday", "ontem"))
    if (m := re.search(r"(\d+|an?|uma?) (min|hour|hora|day|dia|week|semana|month|mês|mes|year|ano)", t)) and ("ago" in t or "há" in t or "atrás" in t):
        return today - timedelta(days=_UNITS[m[2]] * (int(m[1]) if m[1].isdigit() else 1))
    return None


def day_in_address(url: str) -> date | None:
    """Most newspapers write it there: /2026/12/27/. It does not change when the page is updated."""
    m = re.search(r"/(20\d{2})[/-](\d{1,2})[/-](\d{1,2})(?!\d)", urlparse(url).path)
    try:
        return date(int(m[1]), int(m[2]), int(m[3])) if m else None
    except ValueError:
        return None


def _what(ex: Exception) -> str:
    return f"HTTP {ex.response.status_code}" if isinstance(ex, httpx.HTTPStatusError) else type(ex).__name__


def _host(url: str) -> str:
    return re.sub(r"^www\d*\.", "", urlparse(url).hostname or "").lower()


def outlet(url: str) -> str:
    return HOUSE_NAMES.get(_host(url), _host(url))


def house() -> str:
    return HOUSE[language.current()]


def from_house(url: str) -> bool:
    return _host(url) == house()


def known(url: str) -> bool:
    host = _host(url)
    return bool(_OFFICIAL.search(host)) or any(host == d or host.endswith("." + d) for d in (*KNOWN_OUTLETS, *HOUSE_NAMES, *FACT_CHECKERS, *FACT_CHECKERS_EN))


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFKC", t).casefold()
    t = re.sub(r"\]\([^)]*\)", " ", t)  # Markdown link targets
    return " ".join(re.findall(r"\w+", t))


def quote_exists(quote: str, page: str) -> bool:
    c = _normal(quote)
    return len(c.split()) >= 4 and f" {c} " in f" {_normal(page)} "


def _share_picture(metadata: dict, url: str) -> str:
    v = metadata.get("ogImage") or metadata.get("og:image") or ""
    v = v[0] if isinstance(v, list) and v else v
    return urljoin(url, v) if isinstance(v, str) and v else ""


async def _public_address(host: str) -> str | None:
    """The address to connect to, or None when any of them is inside our own network. The page chooses the link, so it is not trusted."""
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return None
    ips = [str(f[4][0]) for f in found]
    return min(ips, key=lambda i: ":" in i) if ips and all(ipaddress.ip_address(i).is_global for i in ips) else None  # IPv4 first


MAX_PHOTO = 12_000_000


def _plain(t: str) -> str:
    """Without pictures and link targets, which are most of the size of a newsletter."""
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"\[([^\[\]]*)\]\([^)]*\)", r"\1", t))


def _published(issue: str) -> date | None:
    top = issue[:1500].casefold()
    try:
        if m := re.search(r"(\d{1,2}) de (\w+) de (\d{4})", top):
            return date(int(m[3]), _MONTHS.index(m[2]) + 1, int(m[1]))
        if m := re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", top):
            return date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError:
        pass
    return None


def split_issue(url: str, markdown: str, plain: bool = True) -> list[tuple[Hit, str]]:
    """The stories of one issue of the news, each with its text. Ads, polls and lists stay out.
    Every story gets its own address, so one that was read does not hide the others. With plain=False the text keeps its pictures."""
    text, day = _plain(markdown) if plain else markdown, _published(markdown)
    out: list[tuple[Hit, str]] = []
    section, title, body = "", "", []

    def close() -> None:
        content = "\n".join(body).strip()
        if title and day and len(content) >= 400 and not _NOT_NEWS.search(section) and not _NOT_A_STORY.search(title):
            slug = "-".join(re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()))
            out.append((Hit(f"{url}#{slug}", title, " ".join(content.split())[:300], day.isoformat()), f"# {title}\nthe news, {day.isoformat()}\n\n{content}"))

    for line in text.split("\n"):
        m = re.match(r"(#{1,6}) (.*)", line)
        name = re.sub(r"[*_\\]", "", m[2]).strip() if m else ""
        words = len(re.findall(r"[^\W\d_]", name))
        if m and len(m[1]) == 1:
            close()
            title, body = name if words >= 5 else "", []
        elif m and len(m[1]) >= 5 and words >= 3:  # the name of the next section
            close()
            section, title, body = name, "", []
        else:
            body.append(line)
    close()
    return out


def _picture(issue: str, title: str) -> str:
    """The picture inside one story of an issue. The share picture of the page belongs to the whole issue, so it would be wrong for most stories."""
    inside = False
    for line in issue.split("\n"):
        if m := re.match(r"(#|#{5,6}) (.*)", line):
            if inside:
                break
            inside = len(m[1]) == 1 and re.sub(r"[*_\\]", "", _plain(m[2])).strip() == title
        elif inside and (m := re.search(r"!\[[^\]]*\]\((https://[^)\s]+)", line)):
            return m[1]
    return ""


TRIES, RETRY_AFTER = 4, 4  # attempts, and the seconds before the second one
SEARCH_GAP = .7  # seconds between two searches
SEARCH_KEPT = 60 * 60  # seconds


class News:
    def __init__(self, cfg: Config, http: httpx.AsyncClient):
        self.cfg, self.http = cfg, http
        self._slots = asyncio.Semaphore(4)
        self._kept: dict[str, tuple[float, dict]] = {}
        self._found: dict[tuple, tuple[float, list[Hit]]] = {}
        self._busy: dict[object, asyncio.Lock] = defaultdict(asyncio.Lock)  # two readers after the same thing: the second waits and gets it for free
        self._pace, self._next = asyncio.Lock(), 0.0

    async def _firecrawl(self, route: str, body: dict) -> dict:
        base, headers = self.cfg.service("firecrawl")
        for attempt in range(TRIES):
            await self._wait_turn(route)
            try:
                async with self._slots:
                    r = await self.http.post(f"{base}/v2/{route}", json=body, headers=headers, timeout=60)
            except httpx.TransportError as ex:
                if attempt:  # a page that hangs twice will hang again
                    raise
                log.info("%s: %s, trying again", route, type(ex).__name__)
                trace.add("retries")
                await asyncio.sleep(RETRY_AFTER)
                continue
            if r.status_code != 429 and r.status_code < 500 or attempt == TRIES - 1:
                break
            log.info("%s: HTTP %s, trying again", route, r.status_code)
            trace.add("retries")
            asked = r.headers.get("retry-after", "")
            # the plan limits how much is done at once and per minute. The random part keeps the readers of one morning from coming back together
            await asyncio.sleep(min(30, float(asked)) if asked.isdigit() else RETRY_AFTER * (attempt + 1) * random.uniform(1, 1.5))
        if r.status_code == 402:
            log.error("Firecrawl is out of credits: no news until the plan is renewed or upgraded")
        r.raise_for_status()
        d = r.json()
        if d.get("success") is False:
            raise RuntimeError(d.get("error") or "Firecrawl failed")
        trace.add("credits", d.get("creditsUsed") or (2 if route == "search" else 1))
        return d.get("data") or {}

    async def _wait_turn(self, route: str) -> None:
        """Spaces out the searches of a whole morning."""
        if route != "search":
            return
        async with self._pace:
            await asyncio.sleep(max(0.0, self._next - time.monotonic()))
            self._next = time.monotonic() + SEARCH_GAP

    async def search(self, query: str, *, period: str | None = "d", limit: int = 8, sources=("news",),
                     domains: list[str] | None = None) -> list[Hit]:
        body: dict = {"query": query, "limit": limit, "sources": list(sources), "location": language.COUNTRY[language.current()]}
        if period:
            body["tbs"] = f"qdr:{period}"
        if domains:
            body["includeDomains"] = domains
        key = (" ".join(query.casefold().split()), period, limit, tuple(sources), tuple(domains or ()), body["location"])
        async with self._busy[key]:
            at, known_hits = self._found.get(key, (0.0, []))
            if known_hits and time.monotonic() - at < SEARCH_KEPT:
                trace.add("searches reused")
                return list(known_hits)
            hits = await self._search(body, sources)
            if hits:
                self._found = {k: v for k, v in list(self._found.items())[-100:] if k != key} | {key: (time.monotonic(), hits)}
            return list(hits)

    async def _search(self, body: dict, sources) -> list[Hit]:
        trace.add("searches")
        try:
            d = await self._firecrawl("search", body)
        except (httpx.HTTPError, RuntimeError) as ex:
            log.warning("search failed (%s): %s", _what(ex), body["query"][:80])
            trace.add("searches failed")
            trace.note("errors", f"search, {_what(ex)}: {body['query']}")
            return []
        out = [Hit(i["url"], i.get("title") or "", i.get("snippet") or i.get("description") or "", i.get("date") or "")
               for f in sources for i in (d.get(f) or []) if i.get("url", "").startswith("http")]
        return list({a.url: a for a in out}.values())

    async def _keep(self, url: str, minutes: int) -> dict:
        """A page, scraped once for all readers."""
        async with self._busy[url]:
            at, d = self._kept.get(url, (0.0, {}))
            if d and time.monotonic() - at < minutes * 60:
                return d
            try:
                d = await self._firecrawl("scrape", {"url": url, "formats": ["markdown", "links"], "onlyMainContent": True})
            except (httpx.HTTPError, RuntimeError) as ex:
                log.warning("reading failed (%s): %s", _what(ex), url[:120])
                trace.note("errors", f"page, {_what(ex)}: {url}")
                return {}
            self._kept = {u: v for u, v in list(self._kept.items())[-80:] if u != url} | {url: (time.monotonic(), d)}
            return d

    async def front_page(self, queries: list[str], today: date) -> list[Hit]:
        """What the house published lately: the news for readers in Portuguese, Morning Brew in English."""
        base = f"https://{house()}"
        if language.current() == "pt":
            home = await self._keep(f"{base}/", 30)
            urls = list(dict.fromkeys(urldefrag(u)[0].split("?")[0] for u in home.get("links") or [] if u.startswith(f"{base}/p/")))[:ISSUES]
            issues = await asyncio.gather(*(self._keep(u, 6 * 60) for u in urls))
            return [h for u, d in zip(urls, issues) for h, _ in split_issue(u, d.get("markdown") or "") if today - date.fromisoformat(h.date) <= ISSUE_AGE]
        latest, *found = await asyncio.gather(self._keep(f"https://www.{house()}/stories", 30),
                                              *(self.search(q, period="w", sources=("news", "web"), domains=[house()]) for q in queries))
        hits = [a for f in found for a in f] + [Hit(u, "", "") for u in latest.get("links") or []]
        out: dict[str, Hit] = {}
        for a in hits:
            if m := re.match(r"https://(?:www\.)?morningbrew\.com/stories/([\w-]+)", a.url):
                out.setdefault(m[1], Hit(f"https://www.morningbrew.com/stories/{m[1]}", a.title or m[1].replace("-", " "), a.summary, a.date))
        return list(out.values())

    async def page(self, url: str) -> Page | None:
        issue, story = urldefrag(url)
        if _host(url) == HOUSE["pt"] and "/p/" in issue:
            markdown = (await self._keep(issue, 6 * 60)).get("markdown") or ""
            if story:
                return next((Page(t, _picture(markdown, h.title)) for h, t in split_issue(issue, markdown) if h.url == url), None)
            return Page(_plain(markdown)[:24_000]) if markdown else None
        d = await self._keep(url, 6 * 60)
        text = (d.get("markdown") or "")[:24_000]
        return Page(text, _share_picture(d.get("metadata") or {}, url)) if text else None

    async def read(self, url: str) -> str | None:
        page = await self.page(url)
        return page.text if page else None

    async def photo(self, url: str) -> bytes | None:
        """Downloads a picture whose link came from a page: https only, public addresses only, checked again at every redirect."""
        try:
            async with asyncio.timeout(30):
                for _ in range(4):
                    u = httpx.URL(url)
                    if u.scheme != "https" or u.port or not (ip := await _public_address(u.host)):
                        return None
                    # connects to the address that was checked, so the name cannot point somewhere else in between
                    async with self.http.stream("GET", u.copy_with(host=ip), headers={"Host": u.host, "User-Agent": "Mozilla/5.0 (compatible; photo-reader/1.0)", "Accept": "image/jpeg,image/png,image/webp"},
                                                extensions={"sni_hostname": u.host}, follow_redirects=False, timeout=20) as r:
                        if r.is_redirect:
                            url = urljoin(url, r.headers.get("location", ""))
                            continue
                        r.raise_for_status()
                        content = b""
                        async for part in r.aiter_bytes():
                            content += part
                            if len(content) > MAX_PHOTO:
                                return None
                        return content
        except (httpx.HTTPError, httpx.InvalidURL, TimeoutError, ValueError) as ex:
            log.warning("photo failed (%s): %s", type(ex).__name__, outlet(url))
        return None

    async def _marked(self, url: str) -> str:
        """A page that was just read, still with its links and pictures. Nothing is scraped again."""
        issue, story = urldefrag(url)
        if story and _host(url) == HOUSE["pt"]:
            markdown = (await self._keep(issue, 6 * 60)).get("markdown") or ""
            return next((t for h, t in split_issue(issue, markdown, plain=False) if h.url == url), "")
        return (await self._keep(url, 6 * 60)).get("markdown") or ""

    async def cited(self, url: str) -> list[Hit]:
        """The reports a story of the house was built on: known outlets linked from its text."""
        links = re.findall(r"(?<!!)\[([^\[\]]+)\]\((https://[^)\s]+)", await self._marked(url))
        out: dict[str, Hit] = {}
        for text, link in links:
            link = re.sub(r"[?&]utm_[^#]*", "", link)
            if known(link) and _host(link) not in HOUSE_NAMES and len(urlparse(link).path) > 12:
                out.setdefault(link, Hit(link, text, ""))
        return list(out.values())

    async def photos(self, url: str) -> list[photos.Photo]:
        if urldefrag(url)[1] and _host(url) == HOUSE["pt"]:
            return await photos.fetch(self.http, photos.find(await self._marked(url)))
        d = await self._keep(url, 6 * 60)
        cover = (d.get("metadata") or {}).get("ogImage") or ""
        return await photos.fetch(self.http, photos.find(d.get("markdown") or "", cover if isinstance(cover, str) else ""))

    async def checks(self, query: str, limit: int = 5) -> list[Hit]:
        """Published fact-checks. Uses Google's API when there is a key, otherwise searches the fact checkers' sites."""
        if self.cfg.google_factcheck_key:
            try:
                r = await self.http.get("https://factchecktools.googleapis.com/v1alpha1/claims:search", timeout=20, params={
                    "query": query, "languageCode": language.current(), "pageSize": limit, "key": self.cfg.google_factcheck_key})
                r.raise_for_status()
                out = [Hit(v["url"], c.get("text", ""), f"{v.get('textualRating', '')} {v.get('title', '')}".strip(), v.get("reviewDate", ""))
                       for c in r.json().get("claims", []) for v in c.get("claimReview", [])[:1] if v.get("url")]
                if out:
                    return out
            except httpx.HTTPError as ex:
                log.warning("fact-check API failed: %s", type(ex).__name__)  # the URL carries the key: do not log it
        return await self.search(query, period=None, limit=limit, sources=("web",), domains=language.tr(FACT_CHECKERS_EN, FACT_CHECKERS))
