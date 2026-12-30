"""Mediator: nino inside a group. Its job is that people talk to each other, so most of the time it says nothing."""
from __future__ import annotations

from ..llm import LLM
from ..schemas import GroupPlan, GroupSummary, MediatorTurn, Source, WrittenLanguage
from . import prompts


def transcript(messages: list[dict]) -> str:
    return "\n".join(f"{m['name']}: {m['text']}" for m in messages)


class Mediator:
    def __init__(self, llm: LLM):
        self.llm = llm

    async def language(self, messages: list[str]) -> str:
        listing = "\n".join(messages)
        return (await self.llm.structured("agent", prompts.WRITTEN_LANGUAGE, f"<message>\n{listing}\n</message>", WrittenLanguage, 100)).language

    async def plan(self, topic: str, sources: list[Source]) -> GroupPlan:
        listing = "\n\n".join(f"[{i}] {s.as_text()}" for i, s in enumerate(sources))
        return await self.llm.structured("agent", prompts.GROUP_PLAN, f"<interests>{topic}</interests>\n<sources>\n{listing}\n</sources>", GroupPlan, 700)

    async def turn(self, question: str, messages: list[dict], situation: str) -> MediatorTurn:
        return await self.llm.structured(
            "agent", prompts.MEDIATOR,
            f"question: {question}\nsituation: {situation}\n<conversation>\n{transcript(messages)}\n</conversation>", MediatorTurn, 700)

    async def summary(self, question: str, messages: list[dict]) -> str:
        r = await self.llm.structured("agent", prompts.GROUP_SUMMARY, f"question: {question}\n<conversation>\n{transcript(messages)}\n</conversation>", GroupSummary, 700)
        return r.text
