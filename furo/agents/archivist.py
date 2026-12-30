"""Archivist: after the conversation, decides what is worth remembering. The only agent whose output is saved to memory."""
from __future__ import annotations

from ..db import Database
from ..llm import LLM
from ..memory import Memory
from ..schemas import MemoryUpdate
from . import prompts


class Archivist:
    def __init__(self, llm: LLM, memory: Memory, db: Database):
        self.llm, self.memory, self.db = llm, memory, db

    async def archive(self, reader: str) -> None:
        conversation = [m for m in self.db.conversation(reader, 8) if not m["text"].startswith("[forwarded]")]
        if not any(m["role"] == "reader" for m in conversation):
            return
        stored = await self.memory.files(reader)
        current = "\n\n".join(f"## {k}\n{v['content']}" for k, v in sorted(stored.items()) if k == "/profile.md" or k.startswith("/topics/"))
        lines = "\n".join(f"{m['role']}: {m['text'][:1200]}" for m in conversation)
        m = await self.llm.structured("agent", prompts.ARCHIVIST,
                                       f"CURRENT FILES\n{current[:24_000]}\n\n<conversation>\n{lines}\n</conversation>", MemoryUpdate, 3000)
        await self.memory.apply(reader, m)
