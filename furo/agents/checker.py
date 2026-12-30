"""Checker: verifies in a separate call. Sees only the claim and the sources."""
from __future__ import annotations

from ..language import tr
from ..llm import LLM
from ..schemas import Check, Ruling, Source, SpeechCheck, Triage
from . import prompts


class Checker:
    def __init__(self, llm: LLM):
        self.llm = llm

    async def check(self, claim: str, source: Source) -> Check:
        return await self.llm.structured("checker", prompts.CHECK,
                                          f"<claim>{claim}</claim>\n<sources>\n{source.as_text()}\n</sources>", Check, 500)

    async def speech(self, line: str, said: str, sources: list[Source]) -> SpeechCheck:
        """A spoken line mixes facts and opinions: only the facts need a source."""
        listing = "\n\n".join(f.as_text() for f in sources)
        return await self.llm.structured("checker", prompts.CHECK_SPEECH, f"<conversation>\n{said}\n</conversation>\n<claim>{line}</claim>\n<sources>\n{listing}\n</sources>", SpeechCheck, 700)

    async def triage(self, message: str) -> Triage:
        """The first step of every fact-check: is it worth it?"""
        return await self.llm.structured("checker", prompts.TRIAGE, f"<message>\n{message[:6000]}\n</message>", Triage, 500)

    async def judge(self, claim: str, sources: list[Source], today: str) -> Ruling:
        if not sources:
            nothing = tr("I have not found a reliable source that confirms or denies this yet.", "Ainda não achei uma fonte confiável que confirme ou desminta isso.")
            # nobody read the claim, so it may be about someone in trouble: the picture stays sober
            return Ruling(reasoning="", verdict="unconfirmed", explanation=nothing, short=nothing, heavy=True)
        listing = "\n\n".join(f"[{i}] {f.as_text()}" for i, f in enumerate(sources))
        l = await self.llm.structured("checker", prompts.RULE, f"Today is {today}.\n<claim>{claim}</claim>\n<sources>\n{listing}\n</sources>", Ruling, 1200)
        l.evidence = [i for i in dict.fromkeys(l.evidence) if 0 <= i < len(sources)]
        # enforced in code: no evidence cited, no verdict
        if l.verdict != "unconfirmed" and not l.evidence:
            l.verdict, l.explanation = "unconfirmed", tr("I found reports on the subject, but none settles the question.", "Achei textos sobre o assunto, mas nenhum resolve a questão.")
            l.short = l.explanation
        return l
