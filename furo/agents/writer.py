"""Writer: writes the news and the games, looks at the photos, and draws for the stories that have none."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from html import escape

from ..llm import LLM
from ..render import ArtworkRejected, Renderer, ready_made
from ..render.engine import Picture
from ..render.photo import Photo, thumbnail
from ..schemas import Artwork, Drawing, DrawingCheck, DrawingIdeas, FakeStory, GapStory, News, PhotoCheck, Source
from . import prompts

log = logging.getLogger(__name__)


def _numbered(sources: list[Source]) -> str:
    return "<sources>\n" + "\n\n".join(f"[{i}] {f.as_text()}" for i, f in enumerate(sources)) + "\n</sources>"


@dataclass
class _Try:
    seen_as: str
    png: bytes = b""
    usable: bool = False
    score: int = 0


class Writer:
    def __init__(self, llm: LLM, render: Renderer):
        self.llm, self.render = llm, render

    async def news(self, sources: list[Source], profile: str, note: str = "", known_tags: list[str] | None = None) -> News:
        tags = f"<known_tags>\n{', '.join(known_tags)}\n</known_tags>\n" if known_tags else ""
        return await self.llm.structured("writer", prompts.NEWS, f"<profile>\n{profile}\n</profile>\n{tags}{_numbered(sources)}{note}", News, 14000)

    async def gap(self, sources: list[Source], note: str = "") -> GapStory:
        return await self.llm.structured("writer", prompts.GAP, _numbered(sources) + note, GapStory, 900)

    async def fake(self, sources: list[Source], rumor: tuple[Source, str] | None, note: str = "") -> FakeStory:
        extra = f"\n<rumor>\n{rumor[1]}\n{rumor[0].as_text()}\n</rumor>" if rumor else ""
        return await self.llm.structured("writer", prompts.FAKE_RUMOR if rumor else prompts.FAKE_FICTIONAL,
                                          _numbered(sources) + extra + note, FakeStory, 1200)

    async def illustrate(self, story: str) -> bytes | None:
        """A drawing for a story without a photo, or None. Three different objects are drawn at the same time and the best one is used, because the
        first idea is often one that does not survive being drawn. When none is good, three others get a chance."""
        story, tried = f"<story>\n{story}\n</story>", ""
        for _ in range(2):
            try:
                ideas = (await self.llm.structured("writer", prompts.DRAWING_IDEAS, story + tried, DrawingIdeas, 700)).objects
            except Exception as ex:  # a drawing is never worth losing the edition
                log.warning("no drawing: %s: %s", type(ex).__name__, str(ex)[:200])
                return None
            done = await asyncio.gather(*(self._draw(story, i) for i in ideas))
            if good := [t for t in done if t.usable]:
                return max(good, key=lambda t: t.score).png
            tried += "\n\nALREADY TRIED, AND IT DID NOT WORK. Choose other objects, easier to recognize.\n" + "\n".join(f"- {i}\n  A stranger saw: {t.seen_as}" for i, t in zip(ideas, done))
        return None

    async def _draw(self, story: str, idea: str) -> _Try:
        """Draws one object. Code measures it, and a second look, which does not know what it was meant to be, says what a stranger would see."""
        try:
            d = await self.llm.structured("writer", prompts.DRAWING, f"{story}\n\nDRAW THIS\n{idea}", Drawing, 14000)
            png = await self.render.draw(d.svg)
            c = await self.llm.structured("writer", prompts.LOOK_AT_DRAWING, [{"type": "text", "text": story}, {"type": "image_url", "image_url": {"url": thumbnail(png)}}], DrawingCheck, 500)
        except ArtworkRejected as ex:
            log.info("drawing rejected: %s", "; ".join(ex.problems)[:300])
            return _Try("nothing: " + "; ".join(ex.problems))
        except Exception as ex:  # the other two may still work
            log.warning("drawing lost: %s: %s", type(ex).__name__, str(ex)[:200])
            return _Try("nothing: it was not finished")
        log.info("drawing %s (%d/5), seen as: %s", "approved" if c.usable else "refused", c.score, c.sees)
        return _Try(c.sees, png, c.usable, c.score)

    async def ready(self, artwork: Artwork, texts: list[str], photo: Photo | None = None, drawing: bytes | None = None, values: dict[str, str] | None = None) -> Picture:
        """Turns one of our templates into a picture. It brings its own labels. `values` fills its {{fields}}."""
        v = values or {}
        return await self.render.render(_fill(artwork.html, v, True), artwork.css, artwork.size, required=[_fill(t, v, False) for t in texts],
                                        allowed=ready_made.labels() + ([photo.credit] if photo else []), strict=False, photo=photo, drawing=drawing)

    async def look(self, content: bytes, story: str) -> PhotoCheck:
        """Code cannot tell a photo from a logo, or the story from something else."""
        user = [{"type": "text", "text": f"<story>\n{story}\n</story>"}, {"type": "image_url", "image_url": {"url": thumbnail(content)}}]
        return await self.llm.structured("writer", prompts.LOOK, user, PhotoCheck, 500)


def _fill(s: str, v: dict[str, str], html: bool) -> str:
    for k, x in v.items():
        s = s.replace("{{" + k + "}}", escape(x) if html else x)
    return s
