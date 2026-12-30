"""Real photos from the page a story came from. Code finds and stores them; the Photo editor (an agent) looks and decides which are worth showing."""
from __future__ import annotations

import asyncio
import io
import ipaddress
import logging
import re
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx
from PIL import Image, ImageOps

log = logging.getLogger(__name__)
MAX_BYTES, MAX_CANDIDATES, LONGEST = 12_000_000, 5, 1400
MIN_WIDTH, RATIOS = 480, (0.6, 2.4)
_IMAGE = re.compile(r"!\[([^\]]*)\]\((https://(?:[^()\s]|\([^()\s]*\))+)[^)]*\)")
_CREDIT = re.compile(r"^\W*(?:imagens?|imagem|fotos?|photos?|images?|credit|crédito)\s*:?\s*(.+?)\W*$", re.I)
_JUNK = re.compile(r"\.(gif|svg)\b|logo|avatar|icon|sprite|banner|pixel|/ads?/", re.I)


@dataclass
class Found:
    url: str
    alt: str = ""
    around: str = ""  # the lines right after it, where the caption and the credit are


@dataclass
class Photo:
    found: Found
    webp: bytes
    width: int
    height: int


def find(markdown: str, cover: str = "") -> list[Found]:
    out: dict[str, Found] = {}
    for m in _IMAGE.finditer(markdown):
        after = re.sub(r"\[([^\[\]]*)\]\([^)]*\)", r"\1", _IMAGE.sub("", markdown[m.end(): m.end() + 1200]))
        lines = [x.strip().replace("\\|", "|") for x in after.split("\n") if x.strip(" \\)]([")]
        if not _JUNK.search(urlparse(m[2]).path):
            out.setdefault(m[2], Found(m[2], " ".join(m[1].split())[:300], "\n".join(lines[:2])[:300]))
    if cover.startswith("https://") and not _JUNK.search(cover) and not out:  # the page's own picture for social networks
        out[cover] = Found(cover)
    return list(out.values())[:MAX_CANDIDATES]


def credit(f: Found) -> str:
    """Only what the page says, never a guess."""
    for line in f.around.split("\n"):
        if (m := _CREDIT.match(line)) and len(m[1]) <= 80:
            return " / ".join(x.strip() for x in m[1].split("|") if x.strip())
        if len(line) <= 60 and re.search(r"getty|reuters|afp|associated press|\bap\b|shutterstock", line, re.I):
            return line
    return ""


async def _public(host: str) -> bool:
    """The address comes from a web page: it must not lead into our own network."""
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        return bool(found) and all(ipaddress.ip_address(x[4][0]).is_global for x in found)
    except (OSError, ValueError):
        return False


async def _download(http: httpx.AsyncClient, url: str) -> bytes:
    for _ in range(4):
        if urlparse(url).scheme != "https" or not await _public(urlparse(url).hostname or ""):
            raise ValueError("address not allowed")
        async with http.stream("GET", url, timeout=15, follow_redirects=False) as r:
            if r.is_redirect:
                url = urljoin(url, r.headers.get("location", ""))
                continue
            r.raise_for_status()
            b = b""
            async for part in r.aiter_bytes():
                b += part
                if len(b) > MAX_BYTES:
                    raise ValueError("picture too large")
            return b
    raise ValueError("too many redirects")


def _prepare(f: Found, raw: bytes) -> Photo | None:
    with Image.open(io.BytesIO(raw)) as opened:
        if getattr(opened, "is_animated", False):
            return None
        im = ImageOps.exif_transpose(opened).convert("RGB")
    if im.width < MIN_WIDTH or not RATIOS[0] <= im.width / im.height <= RATIOS[1]:
        return None
    im.thumbnail((LONGEST, LONGEST))
    out = io.BytesIO()
    im.save(out, "WEBP", quality=80)
    return Photo(f, out.getvalue(), im.width, im.height)


async def fetch(http: httpx.AsyncClient, found: list[Found]) -> list[Photo]:
    async def one(f: Found) -> Photo | None:
        try:
            return await asyncio.to_thread(_prepare, f, await _download(http, f.url))
        except Exception as ex:  # a story without a photo is still a story
            log.info("photo skipped (%s): %s", type(ex).__name__, f.url[:120])
            return None
    return [p for p in await asyncio.gather(*(one(f) for f in found)) if p]
