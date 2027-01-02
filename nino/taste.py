"""The reader's taste in words: a short description for the agents, and tags for the similarity search.

interest.py counts what they do and says how much of each subject to bring. This says what they meant: "cultura pop" from someone who wants trends is
not the same as from someone who follows award shows. An LLM writes it at the end of the welcome, and again whenever the reader corrects it."""
from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from . import interest
from .agents import prompts
from .db import Database, iso, now
from .memory import slug
from .schemas import Taste

if TYPE_CHECKING:
    from .flows.core import Core

log = logging.getLogger(__name__)
MAX_TAGS = 12


def of(db: Database, reader: str) -> dict | None:
    r = db.one("SELECT description,tags FROM tastes WHERE reader=?", reader)
    return {"description": r["description"], "tags": json.loads(r["tags"])} if r else None


async def update(n: "Core", reader: str, said: str = "") -> dict | None:
    """Writes it again from what was there, the subjects they chose, and `said`. When it fails, what was there stays."""
    old, interests = of(n.db, reader), interest.of(n.db, reader)
    chosen = interest.briefing([i for i in interests if i.explicit])
    messages = "" if old else "\n".join(m["text"][:800] for m in n.db.conversation(reader, 30) if m["role"] == "reader" and not m["text"].startswith(("[forwarded]", "[tapped")))
    if not (said or chosen or old):
        return None
    current = f"{old['description']}\nTags: {', '.join(old['tags'])}" if old else ""
    try:
        t = await n.llm.structured("agent", prompts.TASTE, f"<current>\n{current}\n</current>\n<chosen>\n{chosen}\n</chosen>\n<message>\n{said or messages}\n</message>", Taste, 900)
    except Exception as ex:  # it helps the choice, but nothing waits for it
        log.warning("taste not written: %s", type(ex).__name__)
        return old
    avoided = interest.avoided(interests)
    tags = list({slug(x): " ".join(x.split())[:60] for x in t.tags if x.strip() and slug(x) not in avoided}.values())[:MAX_TAGS]
    n.db.run("INSERT INTO tastes(reader,description,tags,at) VALUES(?,?,?,?) ON CONFLICT(reader) DO UPDATE SET description=excluded.description, tags=excluded.tags, at=excluded.at",
             reader, t.description.strip(), json.dumps(tags, ensure_ascii=False), iso(now()))
    await n.memory.publish(reader, {"/taste.md": (f"# Gosto\n\n{t.description.strip()}\n\nTags: {', '.join(tags)}\n", "")})
    return of(n.db, reader)


async def ensure(n: "Core", reader: str) -> dict | None:
    """For who arrived before this existed."""
    return of(n.db, reader) or await update(n, reader)
