"""Photo editor: looks at the pictures of the source page and keeps only the ones that show the story."""
from __future__ import annotations

import base64

from ..llm import LLM
from ..photos import Photo
from ..schemas import PhotoChoice, Photos
from . import prompts

MAX_PHOTOS = 2


class PhotoEditor:
    def __init__(self, llm: LLM):
        self.llm = llm

    async def choose(self, headline: str, article: list[str], photos: list[Photo]) -> list[PhotoChoice]:
        if not photos:
            return []
        body = "\n".join(f"[{i}] {p}" for i, p in enumerate(article))
        user: list[dict] = [{"type": "text", "text": f"<article>\n{headline}\n{body}\n</article>"}]
        for i, p in enumerate(photos):
            user += [{"type": "text", "text": f"PHOTO {i}\n<page>\nalt: {p.found.alt or 'none'}\nnext to it: {p.found.around or 'nothing'}\n</page>"},
                     {"type": "image_url", "image_url": {"url": f"data:image/webp;base64,{base64.b64encode(p.webp).decode()}"}}]
        r = await self.llm.structured("agent", prompts.PHOTOS, user, Photos, 900)
        kept: dict[int, PhotoChoice] = {}
        for c in r.photos:
            if c.relevant and 0 <= c.photo < len(photos):
                kept.setdefault(c.photo, c.model_copy(update={"paragraph": max(0, min(c.paragraph, len(article) - 1))}))
        return list(kept.values())[:MAX_PHOTOS]
