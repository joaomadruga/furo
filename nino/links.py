"""Links leave as buttons, never as text. WhatsApp takes one link button per message, so Core.show sends one message per link."""
from __future__ import annotations

import re

from .language import tr
from .news import outlet

_MARKDOWN = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)")
_BARE = re.compile(r"<?(https?://[^\s<>]+)>?")


def button(url: str, ours: str = "") -> str:
    """The title of the button, up to 20 characters. It names the outlet, so the text does not have to."""
    if ours and url.startswith(ours):
        return tr("See more", "Ver mais")
    if url.startswith("https://chat.whatsapp.com/"):
        return tr("Join the group", "Entrar no grupo")
    name = outlet(url)
    options = (tr(f"Read on {name}", f"Ler em {name}"), name, tr("Open the source", "Abrir fonte"))
    return next(o for o in options if name and len(o) <= 20 or o is options[-1])


def lead(title: str = "") -> str:
    """The text over a link that comes after the main message: the headline of the page, so the reader knows what is behind the button."""
    title = extract(title.replace("*", ""))[0]
    title = " ".join(re.sub(r"\s+\|\s[^|]*$", "", title).split())  # "Headline | Outlet": the button already names the outlet
    if not title:
        return tr("More on this:", "Mais sobre isso:")
    return f"*{title if len(title) <= 160 else title[:159].rsplit(' ', 1)[0] + '…'}*"


def _trim(url: str) -> str:
    """Leaves the punctuation of the sentence out, and keeps the parentheses that belong to the address."""
    while url and (url[-1] in ".,;:!?*_\"'”’]" or url[-1] == ")" and url.count(")") > url.count("(")):
        url = url[:-1]
    return url


def extract(text: str) -> tuple[str, list[str]]:
    """The text without its links, and the links in order."""
    urls: list[str] = []

    def bare(m: re.Match) -> str:
        url = _trim(m[1])
        urls.append(url)
        return m[1][len(url):]

    lines = []
    for line in text.split("\n"):
        without = _BARE.sub(bare, _MARKDOWN.sub(lambda m: f"{m[1]} {m[2]}", line))
        if without != line:
            without = re.sub(r"\(\s*\)|\[\s*\]", "", without)
            without = re.sub(r"\s+([.,;!?)])", r"\1", re.sub(r"[ \t]{2,}", " ", without)).strip()
            without = re.sub(r"\s*[:\-–(]+\s*([.]?)$", r"\1", without)
            if not re.search(r"\w", without):
                continue
        lines.append(without)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip(), list(dict.fromkeys(urls))
