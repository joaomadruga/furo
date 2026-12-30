"""Writer: writes the games and designs each image in HTML/CSS."""
from __future__ import annotations

import base64
import logging
from html import escape

from ..llm import LLM
from ..render import ArtworkRejected, Renderer, ready_made
from ..render.engine import Picture
from ..schemas import News, Artwork, Source, FakeStory, GapStory
from . import prompts

log = logging.getLogger(__name__)


def _numbered(sources: list[Source]) -> str:
    return "<sources>\n" + "\n\n".join(f"[{i}] {f.as_text()}" for i, f in enumerate(sources)) + "\n</sources>"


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

    async def design(self, brief: str, size: str, texts: list[str], fallback: Artwork, *, optional: list[str] | None = None,
                       variants: list[dict[str, str]] | None = None, review: bool = False) -> tuple[list[Picture], str, bool]:
        """Asks for the artwork, renders it, sends the problems back to the Writer and tries again.

        `variants` is for the carousel: one artwork with its {{fields}} swapped, so style never gives the answer away.
        Returns (images, alt, made_by_the_writer).
        """
        vs = variants or [{}]
        base = (f"PIECE: {brief}\nFORMAT: {size}\nREQUIRED TEXTS (exact):\n" + "\n".join(f"- {t}" for t in texts)
                + ("\nOPTIONAL TEXTS (exact):\n" + "\n".join(f"- {t}" for t in optional) if optional else ""))
        if variants:
            base += ("\nThis is ONE template rendered several times. Write the {{fields}} literally in the HTML and make the layout hold every value:\n"
                     + "\n".join(str(v) for v in vs))
        user, artwork = base, None
        for attempt in range(3):
            try:
                artwork = await self.llm.structured("writer", prompts.ARTWORK, user, Artwork, 14000)
                pics = [await self._render_one(artwork, size, texts, optional, v) for v in vs]
                if review:
                    pics, artwork = await self._review(base, artwork, pics, size, texts, optional)
                return pics, artwork.alt, True
            except ArtworkRejected as ex:
                log.info("artwork rejected (%d/3): %s", attempt + 1, "; ".join(ex.problems)[:600])
                user = (f"{base}\n\nYOUR LAST VERSION\n<html>\n{artwork.html}\n</html>\n<css>\n{artwork.css}\n</css>\n\nPROBLEMS MEASURED IN THE RENDERED IMAGE\n"  # type: ignore[union-attr]
                          + "\n".join(f"- {p}" for p in ex.problems[:12]))
            except Exception as ex:  # an LLM outage must not block delivery
                log.warning("Writer unavailable for artwork: %s: %s", type(ex).__name__, str(ex)[:200])
                break
        log.info("using the ready-made artwork")
        # ready-made artwork brings its own labels, written by us
        return [await self._render_one(fallback, size, texts, (optional or []) + ready_made.labels(), v, strict=False) for v in vs], fallback.alt, False

    async def _review(self, base: str, artwork: Artwork, pics: list[Picture], size: str, texts: list[str],
                      optional: list[str] | None) -> tuple[list[Picture], Artwork]:
        """The Writer sees its own picture once and corrects it. If the new version fails, the first one stands."""
        image = base64.b64encode(pics[0].png).decode()
        user = [{"type": "text", "text": f"{base}\n\n{prompts.COVER_REVIEW.format(html=artwork.html, css=artwork.css)}"},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image}"}}]
        try:
            better = await self.llm.structured("writer", prompts.ARTWORK, user, Artwork, 14000)
            return [await self._render_one(better, size, texts, optional, {})], better
        except ArtworkRejected as ex:
            log.info("review rejected, keeping the first version: %s", "; ".join(ex.problems)[:300])
        except Exception as ex:
            log.warning("review failed, keeping the first version: %s", type(ex).__name__)
        return pics, artwork

    async def _render_one(self, artwork: Artwork, size: str, texts: list[str], optional: list[str] | None, v: dict[str, str], strict: bool = True) -> Picture:
        return await self.render.render(_fill(artwork.html, v, True), artwork.css, size, required=[_fill(t, v, False) for t in texts],
                                        allowed=[_fill(t, v, False) for t in (optional or [])], strict=strict)


def _fill(s: str, v: dict[str, str], html: bool) -> str:
    for k, x in v.items():
        s = s.replace("{{" + k + "}}", escape(x) if html else x)
    return s
