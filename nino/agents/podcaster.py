"""The people of the podcast. Each one is its own agent, with its own prompt, and hears what was said so far.
A Producer plans; code decides whose turn it is (nino/flows/podcast.py)."""
from __future__ import annotations

from dataclasses import dataclass

from ..llm import LLM
from ..schemas import DebatePlan, Line, NewsPlan, Source
from . import prompts
from .writer import _numbered


@dataclass(frozen=True)
class Speaker:
    name: str
    part: str  # who reads it in voice.CAST
    persona: str


# Lia hosts every episode: she brings the topics. With Caio she tells the news; at the debate she asks the guests.
HOST = Speaker("Lia", "lia", prompts.HOST_NEWS)
CAIO = Speaker("Caio", "caio", prompts.COMMENTATOR)
MODERATOR = Speaker("Lia", "lia", prompts.HOST_DEBATE)


def guests(plan: DebatePlan) -> list[Speaker]:
    used = {"feminine": 0, "masculine": 0}
    out = []
    for g in plan.guests:
        out.append(Speaker(g.name, f"{g.voice}-{used[g.voice]}", prompts.GUEST.format(name=g.name, role=g.role, stance=g.stance)))
        used[g.voice] += 1
    return out


class Podcaster:
    def __init__(self, llm: LLM):
        self.llm = llm

    async def plan_news(self, sources: list[Source]) -> NewsPlan:
        return await self.llm.structured("writer", prompts.PRODUCE_NEWS, _numbered(sources), NewsPlan, 900)

    async def plan_debate(self, sources: list[Source]) -> DebatePlan:
        return await self.llm.structured("writer", prompts.PRODUCE_DEBATE, _numbered(sources), DebatePlan, 1500)

    async def speak(self, who: Speaker, cue: str, said: str, sources: list[Source], note: str = "") -> str:
        user = f"{_numbered(sources)}\n<conversation>\n{said}\n</conversation>\n\nYou are {who.name}. YOUR TURN: {cue}{note}"
        return (await self.llm.structured("writer", f"{who.persona}\n\n{prompts.ON_AIR}", user, Line, 900)).text.strip()
