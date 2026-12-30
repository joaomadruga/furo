"""Animated Peek stickers for the welcome, moved by the engine of the brand book (assets/peek.js, copied without changes).
Drawn once with `furo render-onboarding`: WebP, 512×512, under 500 KB and 10 seconds (WhatsApp's limits)."""
from __future__ import annotations

import asyncio
import io
from pathlib import Path
from typing import NamedTuple

from PIL import Image
from playwright.async_api import Browser

from .engine import ASSETS, Renderer

SIZE, FPS, MAX_BYTES = 512, 20, 500_000


INK = (0x16, 0x14, 0x1F)


def _levels(dark: int) -> list[int]:
    """Nine shades between a dark value and 255. A flat drawing needs no more in its edges, and the file is half the size."""
    return [round(dark + round(max(0, v - dark) / (255 - dark) * 8) * (255 - dark) / 8) for v in range(256)]


_LEVELS = [x for dark in (*INK, 0) for x in _levels(dark)]


class Sticker(NamedTuple):
    clip: str     # one of the movements of the brand book
    seconds: int  # a multiple of 4, the length of one breath, so that the end meets the beginning
    box: str      # what the picture shows


STICKERS = {
    "hello": Sticker("hole", 8, "-71 -86 146 146"),      # becomes a hole, peeks out and pops back up
    "correct": Sticker("done", 4, "-65 -78 136 136"),    # bounces and celebrates
    "wrong": Sticker("blocked", 4, "-60 -62 124 124"),   # shakes its head
}

# The engine expects the elements of the brand book's page
_PAGE = """<style>*{margin:0}svg{display:block}#grid>*{display:none}#big-marks{display:block!important}
.outline *{fill:#fff!important;stroke:#fff!important;stroke-width:7px!important;stroke-linejoin:round}</style>
<svg width="0" height="0" style="position:absolute"><path id="tmpPath"/></svg>
<div id="grid"><div id="big-marks"></div><div id="chat-marks"></div><div id="row"></div><div id="motions"></div><div id="pages"></div><div id="say"></div></div>"""

# One loop runs before the recording, so that nothing starts from rest. Glances and blinks at random would break the loop: only the clip's own stay.
_SETUP = """([box, clip, size]) => {
  const api = window.__peek, s = api.slots[0];
  api.manual = true;
  s.svg.setAttribute('viewBox', box); s.svg.setAttribute('width', size); s.svg.setAttribute('height', size);
  s.root.setAttribute('fill', '#16141F'); s.root.style.color = '#16141F';
  const outline = document.createElementNS('http://www.w3.org/2000/svg', 'g');  // Ink vanishes on dark mode
  outline.setAttribute('class', 'outline'); s.svg.insertBefore(outline, s.root);
  s.order = ['idle']; s.auto.x = s.auto.y = s.gx = s.gy = 0;
  const calm = () => { s.auto.next = s.eye.next = 1e9; s.eye.dbl = false; };
  window.loop = () => { s.fT = s.bT = 0; api.play(0, clip); calm(); };
  window.go = seconds => {
    for (let i = 0; i < Math.round(seconds * 100); i++) { api.tick(.01); calm(); if (s.sp.m.x > .98) s.fT = s.bT; }  // unseen inside the hole
    outline.setAttribute('transform', s.ch.getAttribute('transform')); outline.replaceChildren(s.artGroup.cloneNode(true));
  };
}"""


async def _record(browser: Browser, sticker: Sticker) -> list[Image.Image]:
    page = await browser.new_page(viewport={"width": SIZE, "height": SIZE})
    try:
        await page.set_content(_PAGE)
        await page.add_script_tag(content=(ASSETS / "peek.js").read_text())
        await page.evaluate(_SETUP, [sticker.box, sticker.clip, SIZE])
        await page.evaluate("s => { loop(); go(s); loop() }", sticker.seconds)
        frames = []
        for _ in range(sticker.seconds * FPS):
            frames.append(Image.open(io.BytesIO(await page.screenshot(omit_background=True))).convert("RGBA").point(_LEVELS))
            await page.evaluate("s => go(s)", 1 / FPS)
        return frames
    finally:
        await page.close()


async def build(folder: Path) -> list[Path]:
    r = Renderer()
    try:
        browser = await r._get_browser()
        recorded = await asyncio.gather(*(_record(browser, s) for s in STICKERS.values()))
    finally:
        await r.close()
    done = []
    for name, frames in zip(STICKERS, recorded):
        f = folder / f"sticker-{name}.webp"
        frames[0].save(f, save_all=True, append_images=frames[1:], duration=round(1000 / FPS), loop=0, lossless=True, method=4)
        if f.stat().st_size > MAX_BYTES:
            raise RuntimeError(f"{f.name} has {f.stat().st_size // 1000} KB; WhatsApp accepts {MAX_BYTES // 1000}")
        done.append(f)
    return done
