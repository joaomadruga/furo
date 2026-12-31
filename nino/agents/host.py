"""Host: receives a new reader. Works only during onboarding, then hands the reader over to nino."""
from __future__ import annotations

from ..llm import LLM
from ..schemas import HostTurn
from . import prompts


class Host:
    def __init__(self, llm: LLM):
        self.llm = llm

    async def turn(self, profile: str, text: str, asked: str = "", broad: list[str] = []) -> HostTurn:
        """`asked` is the question already made about the `broad` subjects, which `text` answers."""
        before = f"<conversation>\nnino: {asked}\n</conversation>\n<broad>{', '.join(broad)}</broad>\n" if asked else ""
        return await self.llm.structured(
            "agent", prompts.HOST,
            f"<profile>{profile}</profile>\n{before}<message>{text[:6000]}</message>", HostTurn, 500)
