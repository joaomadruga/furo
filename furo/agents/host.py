"""Host: receives a new reader. Works only during onboarding, then hands the reader over to Furo."""
from __future__ import annotations

from ..llm import LLM
from ..schemas import HostTurn
from . import prompts


class Host:
    def __init__(self, llm: LLM):
        self.llm = llm

    async def turn(self, profile: str, text: str) -> HostTurn:
        return await self.llm.structured(
            "agent", prompts.HOST,
            f"<profile>{profile}</profile>\n<message>{text[:6000]}</message>", HostTurn, 500)
