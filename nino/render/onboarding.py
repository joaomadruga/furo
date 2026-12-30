"""The pictures a new reader gets. They are drawn once with `nino render-onboarding` and shipped with the code."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import NamedTuple

from .. import language
from ..language import tr
from ..schemas import Artwork
from . import ready_made
from .engine import Renderer
from .photo import Photo

FOLDER = Path(__file__).parent / "assets" / "onboarding"
PHOTOS = Path(__file__).parent / "assets" / "photos"


class Topic(NamedTuple):
    name: tuple[str, str]     # on the card and on the button, in (English, Portuguese)
    subject: tuple[str, str]  # how it reads in the profile
    credit: str
    focus: tuple[float, float]  # where the subject is in the photo

    @property
    def label(self) -> str:
        return tr(*self.name)

    @property
    def button(self) -> str:
        return tr(f"I want {self.label}", f"Quero {self.label}")  # 20 characters at most


# Each one is a real photo in assets/photos, with its source in assets/photos/README.md
TOPICS: dict[str, Topic] = {
    "tech": Topic(("Tech", "Tecnologia"), ("technology", "tecnologia"), "U.S. Dept. of Energy", (.62, .5)),
    "ai": Topic(("AI", "IA"), ("artificial intelligence", "inteligência artificial"), "OLCF at ORNL, CC BY 2.0", (.5, .5)),
    "science": Topic(("Science", "Ciência"), ("science", "ciência"), "NASA/John Kraus", (.48, .5)),
    "brazil": Topic(("Brazil", "Brasil"), ("Brazil", "Brasil"), "Luciola Vilella/MTur", (.66, .45)),
    "culture": Topic(("Culture", "Cultura"), ("culture", "cultura"), "V. Platonow/Ag. Brasil, CC BY 3.0 BR", (.5, .5)),
    "sports": Topic(("Sports", "Esporte"), ("sports", "esporte"), "Agência Brasil, CC BY 3.0 BR", (.56, .45)),
}
OCTOPUS = "Paola Ayotte/NOAA"


def _photo(name: str, credit: str, focus: tuple[float, float] = (.5, .5)) -> Photo:
    return Photo((PHOTOS / f"{name}.jpg").read_bytes(), credit, focus)


_BASE = ready_made._BASE + """
.logo{position:absolute;left:60px;top:52px}
.t{position:absolute;left:60px}
"""


def _topic(t: Topic) -> Artwork:
    """Square: these cards have no text, and then WhatsApp shows the picture as a square."""
    return Artwork(size="square", alt=t.label, css=_BASE + """
#stage{background:var(--from-photo);--photo:790}
.logo{width:180px}
.t{bottom:128px;font-size:150px;line-height:.8}
.credit{position:absolute;left:62px;bottom:40px;font-size:30px;line-height:1}
""", html=f'<div class="logo" data-logo="color"></div><h1 class="t h">{t.label}</h1><p class="credit">{tr(*ready_made.PHOTO)} {t.credit}</p>')


_READY = ("Your first edition is in the oven.", "Sua primeira edição está no forno.")


def _hello() -> Artwork:
    return Artwork(size="square", alt=tr("Hi, I am nino.", "Oi, eu sou o nino."), css=_BASE + """
#stage{background:var(--clear);--halo:.71 .75 .38}
.t{top:190px;font-size:176px}
.peek{width:450px;right:76px;bottom:52px}
""", html='<div class="logo" data-logo="color"></div><h1 class="t h">' + tr("Hi, I am<br>nino.", "Oi, eu sou<br>o nino.") + '</h1><div class="peek" data-peek="hello"></div>')


def _question() -> Artwork:
    return Artwork(size="card", alt=tr("Tell me more.", "Me conta mais."), css=_BASE + """
#stage{--halo:.8 .52 .5}
.t{bottom:64px;font-size:150px}
.peek{width:400px;right:70px;bottom:60px}
""", html='<div class="logo" data-logo="color"></div><h1 class="t h">' + tr("Tell me<br>more.", "Me conta<br>mais.") + '</h1><div class="peek" data-peek="looking-up"></div>')


def _ready() -> Artwork:
    return Artwork(size="square", alt=tr(*_READY), css=_BASE + """
#stage{--halo:.74 .77 .34}
.t{right:60px;top:196px;font-size:136px}
.peek{width:400px;right:76px;bottom:52px}
""", html='<div class="logo" data-logo="color"></div><h1 class="t h">' + tr(*_READY) + '</h1><div class="peek" data-peek="reading"></div>')


def _checks() -> Artwork:
    return Artwork(size="square", alt=tr("Suspicious? Forward it. A chain message with the sign False.", "Desconfiou? Me encaminha. Exemplo de corrente: Urgente, repassem, com o sinal de falso."), css=_BASE + """
#stage{background:var(--overcast)}
.t{top:196px;font-size:134px}
.msg{position:absolute;left:44px;top:520px;width:640px;padding:44px 48px 48px}
.msg .u{font:700 60px/1.1 var(--text)}
.bar{height:22px;border-radius:99px;background:var(--ink);opacity:.14;margin-top:28px}.short{width:58%}
.said{position:absolute;left:44px;bottom:44px;width:400px;height:150px;border-radius:99px;display:flex;align-items:center;gap:26px;padding:0 44px}
.sign{width:80px}.said .h{font-size:92px}
.peek{width:330px;right:60px;bottom:52px}
""", html='<div class="logo" data-logo="color"></div><h1 class="t h">' + tr("Suspicious?<br>Forward it.", "Desconfiou?<br>Me encaminha.") + '</h1>'
          '<div class="msg panel"><p class="u">' + tr("URGENT!<br>Share now!", "URGENTE!<br>Repassem!") + '</p><div class="bar"></div><div class="bar short"></div></div>'
          '<div class="said panel"><div class="sign" data-sign="false"></div><p class="h">' + tr(*ready_made.FALSE) + '</p></div><div class="peek" data-peek="not-sure"></div>')


def pictures() -> dict[str, tuple[Artwork, list[str], Photo | None]]:
    """Every picture with words, in the current language: artwork, its texts and its photo."""
    gap = tr(("Octopuses", "fish"), ("Polvos dão", "em peixes"))
    answer = tr("punch", "socos")
    reveal = [tr("Octopuses punch fish", "Polvos dão socos em peixes"), "Live Science", tr(*ready_made.GAP)]
    photo = tr(*ready_made.PHOTO)
    return {
        "hello": (_hello(), [tr("Hi, I am nino.", "Oi, eu sou o nino.")], None),
        "demo": (ready_made.gap(*gap), [tr(*ready_made.GAP), *gap], None),
        "demo-reveal": (ready_made.gap_reveal(gap[0], answer, gap[1], reveal[1], "photo", OCTOPUS), [*reveal, f"{photo} {OCTOPUS}"], _photo("octopus", OCTOPUS, (.5, .42))),
        "question": (_question(), [tr("Tell me more.", "Me conta mais.")], None),
        "ready": (_ready(), [tr(*_READY)], None),
        "checks": (_checks(), [tr("Suspicious? Forward it.", "Desconfiou? Me encaminha."), tr("URGENT! Share now!", "URGENTE! Repassem!"), tr(*ready_made.FALSE)], None),
        **{f"topic-{k}": (_topic(t), [t.label, f"{photo} {t.credit}"], _photo(k, t.credit, t.focus)) for k, t in TOPICS.items()},
    }


async def build(folder: Path = FOLDER) -> list[Path]:
    """Renders everything, and stops at the first defect."""
    r = Renderer()

    async def one(code: str, name: str) -> Path:
        with language.using(code):
            art, texts, photo = pictures()[name]
        try:
            p = await r.render(art.html, art.css, art.size, allowed=texts, required=texts, photo=photo)
        except Exception as ex:
            raise RuntimeError(f"{code}/{name}: {ex}") from ex
        (folder / code).mkdir(parents=True, exist_ok=True)
        (folder / code / f"{name}.jpg").write_bytes(p.jpg)
        return folder / code / f"{name}.jpg"

    try:
        done = await asyncio.gather(*(one(c, x) for c in language.NAMES for x in pictures()), return_exceptions=True)
    finally:
        await r.close()
    if bad := [str(d) for d in done if isinstance(d, BaseException)]:
        raise RuntimeError("\n".join(bad))
    return done  # type: ignore[return-value]
