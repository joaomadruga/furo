"""The pieces of the brand book, with its measures. Every picture is one of these: the logo and the name of the piece on top, one hero, and the source small at the bottom."""
from __future__ import annotations

from html import escape as e
from typing import Literal

from ..language import tr
from ..schemas import Artwork

Hero = Literal["photo", "drawing", "peek", "words"]  # what the reader sees beside a headline

# (English, Portuguese)
GAP = ("Fill the gap", "Manchete furada")
FAKE = ("Spot the fake", "Qual é a falsa?")
CHECKED = ("Checked for you", "Apurado para você")
SENT = ("You sent:", "Você mandou:")
FALSE = ("False", "Falso")
PHOTO = ("Photo:", "Foto:")


def labels() -> list[str]:
    return [tr(*x) for x in (GAP, FAKE, CHECKED, SENT, FALSE, PHOTO)]


def was_fake(letter: str) -> str:
    return tr(f"{letter} was the fake.", f"A falsa era a {letter}.")


_BASE = """
.top{position:absolute;left:60px;right:60px;top:52px;display:flex;justify-content:space-between;align-items:center}
.logo{width:232px}.tag{font:600 40px/1 var(--text)}
.h{font-family:var(--headline);font-weight:600;letter-spacing:-.034em;word-spacing:.02em;line-height:1;text-wrap:balance}
.panel{background:rgba(255,255,255,.95);border-radius:44px;box-shadow:0 24px 60px -30px rgba(40,30,70,.35)}
.source{font:500 32px/1.15 var(--text)}
.credit{font:500 30px/1.15 var(--mono);letter-spacing:-.04em}
.peek{position:absolute}
"""


def _fit(text: str, steps: list[tuple[int, int]], width: int = 0) -> int:
    """The size for this much text. With `width`, the longest word also has to fit in the column."""
    px = next((px for lim, px in steps if len(text) <= lim), steps[-1][1])
    return min(px, int(width / (.53 * max(map(len, text.split()), default=1)))) if width else px


def _lines(text: str, chars: float) -> int:
    lines, used = 1, 0
    for w in text.split():
        if used and used + 1 + len(w) > chars:
            lines, used = lines + 1, 0
        used += len(w) + (used > 0)
    return lines


def _beside(text: str, height: int, width: int, steps: tuple[int, ...], leading: float = 1) -> int | None:
    """The largest size at which the headline fits in the column beside the picture. None when no size does."""
    return next((px for px in steps if max(map(len, text.split())) * .55 * px <= width and _lines(text, width / (.53 * px)) * px * leading <= height), None)


def _top(label: str) -> str:
    return f'<div class="top"><div class="logo" data-logo="color"></div><span class="tag">{label}</span></div>'


def _signed(outlet: str, credit: str, width: int) -> str:
    """The source, small, and the credit of a photo that is not the outlet's own."""
    line = f'<p class="credit">{e(f"{tr(*PHOTO)} {credit}")}</p>' if credit else ""
    return f'<div class="f"><p class="source" style="font-size:{max(30, min(32, int(width / (.5 * len(outlet)))))}px">{e(outlet)}</p>{line}</div>'


def gap(before: str, after: str) -> Artwork:
    px = _beside(f"{before} ____ {after}", 390, 780, (112, 96, 84, 78, 72, 66, 60), 1.08) or 54
    return Artwork(size="card", alt=f"{tr(*GAP)}: {before} (...) {after}", css=_BASE + f"""
#stage{{--halo:.86 .72 .36}}
.h{{position:absolute;left:60px;right:340px;top:172px;font-size:{px}px;line-height:1.08}}
.hole{{display:inline-block;width:2.1em;height:.8em;border-radius:99px;background:var(--milk);box-shadow:inset 0 0 0 7px var(--ink);vertical-align:-.1em}}
.peek{{right:60px;bottom:52px;width:250px}}
""", html=_top(tr(*GAP)) + f'<h1 class="h">{_around(before, '<span class="hole"></span>', after)}</h1><div class="peek" data-peek="thinking"></div>')


def _around(before: str, hole: str, after: str) -> str:
    """The headline around its hole. A comma after the hole stays next to it."""
    before, after = before.strip(), after.strip()
    return f'{e(before)}{" " if before else ""}{hole}{"" if not after or after[0] in ",.:;!?" else " "}{e(after)}'


def _filled(before: str, answer: str, after: str) -> str:
    """The headline with the hole filled: the answer sits in the shape that was empty in the question.
    The shape is as tall as its own, smaller, letters. That keeps it clear of the lines above and below."""
    return _around(before, f'<span class="in"><b>{e(answer)}</b></span>', after)


def gap_reveal(before: str, answer: str, after: str, source: str, hero: Hero = "peek", credit: str = "") -> Artwork:
    """`credit` is only for a photo that does not belong to the outlet. A headline too long for the column beside the picture takes the width of the page."""
    sentence, look = " ".join(f"{before} {answer} {after}".split()), "background:var(--from-photo);--photo:580" if hero == "photo" else "--drawing:650 128 480 452;--halo:.77 .55 .4"
    px = _beside(sentence, 336 if credit else 370, 530, (92, 84, 78, 72, 66, 62), 1.2) if hero in ("photo", "drawing") else None
    if not px:
        hero, look, credit, px = "peek", "--halo:.86 .72 .36", "", _beside(sentence, 350, 800, (104, 92, 80, 76, 72, 68, 62, 56), 1.2) or 50
    beside = hero != "peek"
    return Artwork(size="card", alt=f"{tr(*GAP)}: {sentence}. {source}", css=_BASE + f"""
#stage{{{look}}}
.top{{right:{598 if hero == "photo" else 60}px;top:50px}}.top .logo{{width:{180 if beside else 232}px}}.top .tag{{font-size:{34 if beside else 40}px}}
.h{{position:absolute;left:60px;width:{542 if beside else 800}px;top:{150 if beside else 164}px;font-size:{px}px;line-height:1.2}}
.in{{font-size:.7em;background:var(--milk);border-radius:.4em;padding:.02em .2em;box-shadow:inset 0 0 0 .075em var(--ink);-webkit-box-decoration-break:clone;box-decoration-break:clone}}.in b{{font-size:1.4286em;font-weight:600}}
.f{{position:absolute;left:60px;width:530px;bottom:44px}}
.peek{{right:60px;bottom:52px;width:250px}}
""", html=_top(tr(*GAP)) + f'<h1 class="h">{_filled(before, answer, after)}</h1>{_signed(source, credit, 530)}' + ("" if beside else '<div class="peek" data-peek="you-called-it"></div>'))


def news(headline: str, outlet: str, light: str = "first-light", hero: Hero = "peek") -> Artwork:
    """The logo has the letters of the headline, so it needs air to not read as its first line.
    Wide: the news cards have text, and then WhatsApp crops the picture to 17:10. Nothing important in the margin it cuts.
    A real photo in the hole lights the page and goes all the way to the edges. Without one there is a drawing, or Peek. Heavy news (`overcast`) has no Peek, no drawing and no glow."""
    heavy = light == "overcast"
    if heavy and hero != "photo":
        hero = "words"
    width = {"photo": 471, "words": 1010}.get(hero, 500)
    px = _beside(headline, 384, width - 12, (120, 96, 84, 72) if hero == "words" else (96, 84, 78, 72, 62)) or 54
    look = f"--{light}" if heavy or hero != "photo" else "--from-photo"
    place = {"photo": ";--photo:640", "drawing": ";--drawing:606 84 514 532;--halo:.73 .5 .42", "peek": ";--halo:.73 .5 .42"}.get(hero, "")
    return Artwork(size="wide", alt=f"{headline} ({outlet})", css=_BASE + f"""
#stage{{background:var({look}){place}}}
.logo{{position:absolute;left:76px;top:58px;width:180px}}
.h{{position:absolute;left:76px;width:{width}px;top:182px;font-size:{px}px}}
.f{{position:absolute;left:76px;width:{width}px;bottom:62px}}
.peek{{right:84px;top:142px;width:396px}}
""", html=f'<div class="logo" data-logo="color"></div><h1 class="h">{e(headline)}</h1>{_signed(outlet, "", width)}' + ('<div class="peek" data-peek="reading"></div>' if hero == "peek" else ""))


def fake_template() -> Artwork:
    """Square: these cards have no text, and then WhatsApp shows the picture as a square."""
    return Artwork(size="square", alt=tr(*FAKE) + " {{letter}}: {{headline}}", css=_BASE + """
#stage{background:var(--clear);--halo:.84 .86 .2}
.box{position:absolute;left:44px;right:44px;top:184px;height:600px;padding:0 56px;display:flex;align-items:center}
.box .h{font-size:104px}
.letter{position:absolute;left:60px;bottom:52px;font-size:230px;line-height:.8}
.peek{right:60px;bottom:52px;width:200px}
""", html=_top(tr(*FAKE)) + '<div class="box panel"><h1 class="h">{{headline}}</h1></div><div class="letter h">{{letter}}</div><div class="peek" data-peek="not-sure"></div>')


def fake_reveal(letter: str, headline: str) -> Artwork:
    return Artwork(size="square", alt=f"{was_fake(letter)} {headline}", css=_BASE + f"""
#stage{{background:var(--clear);--halo:.83 .28 .2}}
.g{{position:absolute;left:60px;top:184px;width:680px;font-size:138px}}
.peek{{right:64px;top:186px;width:240px}}
.box{{position:absolute;left:44px;right:44px;bottom:44px;height:530px;padding:48px 56px;display:flex;flex-direction:column;justify-content:space-between}}
.said{{display:flex;align-items:center;gap:24px;font:700 60px/1 var(--text)}}.sign{{width:76px}}
.box .h{{font-size:{_fit(headline, [(60, 96), (200, 84)])}px}}
""", html=_top(tr(*FAKE)) + f'<h1 class="g h">{e(was_fake(letter))}</h1><div class="peek" data-peek="you-called-it"></div>'
          f'<div class="box panel"><div class="said"><div class="sign" data-sign="false"></div><p>{tr(*FALSE)}</p></div><p class="h">{e(headline)}</p></div>')


SIGNS = {"true": "true-or-settled", "false": "false", "missing_context": "waiting-or-missing-context",
          "unconfirmed": "cant-tell-yet"}
_LOOKS = {"true": "reading", "false": "not-sure", "missing_context": "thinking", "unconfirmed": "looking-up"}


def verdict(key: str, label: str, claim: str, source: str, reason: str = "", heavy: bool = False) -> Artwork:
    """In the order one reads it: the claim, one clear word, the reason, and small at the bottom the source and the time. Peek stays out of heavy subjects."""
    peek = "" if heavy else f'<div class="peek" data-peek="{_LOOKS[key]}"></div>'
    return Artwork(size="square", alt=f"{label}: {claim}. {reason} {source}", css=_BASE + f"""
#stage{{background:var(--overcast)}}
.q{{position:absolute;left:60px;right:60px;top:180px;font-size:{_fit(claim, [(100, 48), (115, 44), (300, 40)])}px;line-height:1.2;font-weight:500}}
.box{{position:absolute;left:44px;right:44px;top:412px;height:318px;padding:0 46px;display:flex;align-items:center;gap:40px}}
.sign{{width:150px;flex:none}}.box .h{{font-size:{_fit(label, [(5, 230), (8, 178), (30, 116)])}px;line-height:.95}}
.f{{position:absolute;left:60px;right:{60 if heavy else 330}px;bottom:56px;font-size:46px;line-height:1.2;font-weight:600}}.source{{margin-top:18px}}
.peek{{right:60px;bottom:56px;width:218px}}
""", html=_top(tr(*CHECKED)) + f'<p class="q">{tr(*SENT)} “{e(claim)}”</p><div class="box panel"><div class="sign" data-sign="{SIGNS[key]}"></div>'
          f'<h1 class="h">{e(label)}</h1></div><div class="f">{f"<p>{e(reason)}</p>" if reason else ""}<p class="source">{e(source)}</p></div>{peek}')
