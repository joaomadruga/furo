"""Contracts between the agents. Every LLM output goes through here."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .language import tr

Verdict = Literal["true", "false", "missing_context", "unconfirmed"]
VERDICT_LABEL: dict[str, tuple[str, str]] = {"true": ("True", "Verdade"), "false": ("False", "Falso"), "missing_context": ("Missing context", "Fora de contexto"),
                                             "unconfirmed": ("Unconfirmed", "Sem confirmação")}


def verdict_label(verdict: str) -> str:
    return tr(*VERDICT_LABEL[verdict])


def _strip_defaults(schema: dict) -> None:
    for p in schema.get("properties", {}).values():
        p.pop("default", None)


class LLMOutput(BaseModel):
    """LLM output. OpenAI's strict mode does not accept `default` in the schema; it still applies in Python."""
    model_config = ConfigDict(json_schema_extra=_strip_defaults)


# ── Reporter ─────────────────────────────────────────────────────────────────
class SearchPlan(LLMOutput):
    queries: list[str] = Field(min_length=1, max_length=4, description="Search queries, most specific first.")


class Excerpt(LLMOutput):
    fact: str = Field(description="One fact in the reader's language, one sentence.")
    quote: str = Field(description="VERBATIM excerpt of the page that states the fact, 8 to 40 words, original language.")


class Reading(LLMOutput):
    useful: bool = Field(description="False when the page is not a news report or primary source about the subject.")
    title: str = Field(default="", description="Faithful headline in the reader's language, up to 90 characters.")
    date: str = Field(default="", description="Publication date as written on the page, or empty.")
    happened: str = Field(default="", description="YYYY-MM-DD when the main event took place or was announced, only if the page lets you tell. Not the date of the page itself when it covers something older. Otherwise empty.")
    excerpts: list[Excerpt] = Field(default_factory=list, max_length=8)


class Selection(LLMOutput):
    indexes: list[int] = Field(description="Indexes of the chosen results, best first.")


class Source(BaseModel):
    """A page that was read, with only the facts whose quote was found in it."""
    url: str
    outlet: str
    title: str
    date: str = ""
    happened: str = ""
    excerpts: list[Excerpt]

    def as_text(self) -> str:
        return f"{self.title}\n{self.outlet} {self.date}\n" + "\n".join(f"- {t.fact} [“{t.quote}”]" for t in self.excerpts)


# ── Checker ─────────────────────────────────────────────────────────────────
class Check(LLMOutput):
    reason: str = Field(description="One sentence comparing the claim with the source.")
    result: Literal["supports", "contradicts", "silent"]


class Ruling(LLMOutput):
    reasoning: str = Field(description="Short comparison between the claim and each piece of evidence, before the verdict.")
    verdict: Verdict
    explanation: str = Field(description="In the reader's language, up to 220 characters, plain words. What is known.")
    evidence: list[int] = Field(default_factory=list, description="Indexes of the sources that decide the verdict.")


class Triage(LLMOutput):
    reason: str = Field(description="One sentence: what the message asserts, and why it is or is not worth checking.")
    worth_checking: bool
    claim: str = Field(default="", description="When worth checking: the central factual claim, self-contained, in the reader's language, up to 130 characters. Otherwise empty.")


# ── Writer: content ────────────────────────────────────────────────────────
class GapStory(LLMOutput):
    source: int = Field(description="Index of the story used.")
    before: str = Field(description="Headline text before the hole. May be empty.")
    answer: str = Field(description="Exact words that fill the hole, up to 20 characters.")
    after: str = Field(description="Headline text after the hole. May be empty.")
    wrong: list[str] = Field(min_length=2, max_length=2, description="Two wrong options, up to 20 characters each, same grammatical shape.")
    context: str = Field(description="One or two sentences with what happened, up to 240 characters.")

    @field_validator("answer")
    @classmethod
    def _short(cls, v: str) -> str:
        if not 1 <= len(v.strip()) <= 20:
            raise ValueError("answer must have 1 to 20 characters (WhatsApp button limit)")
        return v.strip()

    @field_validator("wrong")
    @classmethod
    def _all_short(cls, v: list[str]) -> list[str]:
        if any(not 1 <= len(x.strip()) <= 20 for x in v):
            raise ValueError("each wrong option must have 1 to 20 characters")
        return [x.strip() for x in v]

    @property
    def sentence(self) -> str:
        return " ".join(f"{self.before.strip()} {self.answer} {self.after.strip()}".split()).replace(" ,", ",").replace(" .", ".")


class RealCard(LLMOutput):
    source: int = Field(description="Index of the story used.")
    headline: str = Field(max_length=80, description="Up to 70 characters. True exactly as written.")
    context: str = Field(max_length=220)


class FakeStory(LLMOutput):
    real: list[RealCard] = Field(min_length=2, max_length=2)
    fake_headline: str = Field(max_length=80, description="Up to 70 characters. Same register as the real ones.")
    fake_context: str = Field(max_length=220, description="Why it is false, for the reveal.")


# ── Writer: artwork ────────────────────────────────────────────────────────────
class Artwork(LLMOutput):
    """An image written as code. This is what the renderer turns into a PNG."""
    idea: str = Field(default="", description="Before any code, in English, up to 80 words: the ONE thing the picture shows, how it departs from the obvious icon, and where drawing and text sit.")
    html: str = Field(description="Inner HTML of the canvas. No <html>, <style>, <script>, <img> or links.")
    css: str = Field(description="Stylesheet for that HTML. No url(), @import, @font-face or animations.")
    alt: str = Field(description="Alt text in the reader's language: the news first, then the design.")
    size: Literal["card", "square", "wide"] = "card"


# ── Archivist ───────────────────────────────────────────────────────────────
class Topic(LLMOutput):
    slug: str = Field(description="kebab-case file name without extension, e.g. 'ia' or 'carros-eletricos'.")
    description: str = Field(description="One line saying what is inside, for the index.")
    content: str = Field(description="Complete new Markdown of the file, up to 1500 characters.")


Subject = Literal["tecnologia", "ciência", "negócios", "política", "brasil", "mundo", "cultura", "esporte", "saúde", "ambiente"]


class Quiz(LLMOutput):
    """A sentence of the article with a hole, played at the end of the page."""
    before: str = Field(description="Sentence text before the hole. May be empty.")
    answer: str = Field(description="Exact words that fill the hole, up to 24 characters.")
    after: str = Field(description="Sentence text after the hole. May be empty.")
    wrong: list[str] = Field(min_length=2, max_length=2, description="Two wrong options, same grammatical shape and similar length.")

    @property
    def sentence(self) -> str:
        return " ".join(f"{self.before.strip()} {self.answer.strip()} {self.after.strip()}".split()).replace(" ,", ",").replace(" .", ".")

    @property
    def options(self) -> list[str]:
        return [x.strip() for x in (self.answer, *self.wrong)]

    def playable(self) -> bool:
        return all(self.options) and len({o.casefold() for o in self.options}) == 3 and len(self.sentence) > len(self.answer)


class NewsItem(LLMOutput):
    source: int = Field(description="Index of the story.")
    headline: str = Field(description="States what happened. Aim for 40 characters, at most 65.")
    summary: str = Field(description="One sentence that completes the fact in the headline, at most 115 characters.")
    heavy: bool = Field(default=False, description="True for death, disasters, violence, war, serious illness, hunger or allegations of serious harm.")
    label: str = Field(description="Names this story on a button, 1 to 3 words, up to 20 characters.")
    topic: Subject = Field(description="The broad subject.")
    tags: list[str] = Field(max_length=3, description="Specific subjects, lowercase, in the reader's language, 1 to 3 words each.")
    article: list[str] = Field(min_length=1, max_length=6, description="The story in short paragraphs, plain text, up to 1400 characters in total.")
    section_headings: list[str | None] | None = Field(default=None, description="Null, or one entry per article paragraph with up to two headings.")
    quiz: Quiz | None = Field(description="Null when no fact in the article makes a good question.")

    @field_validator("headline")
    @classmethod
    def _headline(cls, v: str) -> str:
        if not 1 <= len(v.strip()) <= 65:
            raise ValueError("headline must have 1 to 65 characters")
        return v.strip()

    @field_validator("summary")
    @classmethod
    def _summary(cls, v: str) -> str:
        if not 1 <= len(v.strip()) <= 115:
            raise ValueError("summary must have 1 to 115 characters")
        return v.strip()

    @model_validator(mode="after")
    def _headings(self) -> NewsItem:
        if self.section_headings is None:
            return self
        headings = [h.strip() if h is not None else None for h in self.section_headings]
        titles = [h for h in headings if h is not None]
        if len(headings) != len(self.article) or len(titles) > 2 or any(not 1 <= len(h) <= 65 or "\n" in h for h in titles):
            raise ValueError("section_headings must align with article and have at most two headings of 1 to 65 characters")
        if len({h.casefold() for h in titles}) != len(titles):
            raise ValueError("section headings must be distinct")
        self.section_headings = headings if titles else None
        return self

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        if not 1 <= len(v.strip()) <= 20:
            raise ValueError("label must have 1 to 20 characters (WhatsApp button limit)")
        return v.strip()

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(" ".join(x.casefold().split())[:40] for x in v if x.strip()))


class News(LLMOutput):
    items: list[NewsItem] = Field(min_length=1, max_length=4, description="One per story, most important for this reader first.")


# ── Podcast ─────────────────────────────────────────────────────────────────
class NewsPlan(LLMOutput):
    beats: list[str] = Field(min_length=3, max_length=5, description="The parts of the story in telling order, one sentence each, naming the facts to use.")


class Guest(LLMOutput):
    name: str = Field(max_length=20, description="An invented Brazilian first name, no surname. Not Lia or Caio.")
    role: str = Field(max_length=60, description="Profession in the reader's language, matching the gender of the voice, as in “economista do trabalho”. No employer.")
    voice: Literal["feminine", "masculine"] = Field(description="The three guests cannot all have the same.")
    stance: str = Field(description="The position defended all through the debate and the value behind it, up to 40 words.")


class DebatePlan(LLMOutput):
    tension: str = Field(description="One sentence: what reasonable people really disagree about here.")
    guests: list[Guest] = Field(min_length=3, max_length=3)
    questions: list[str] = Field(min_length=3, max_length=4, description="One per block, from what happened to what comes next.")

    @field_validator("guests")
    @classmethod
    def _different(cls, v: list[Guest]) -> list[Guest]:
        if len({g.name.casefold() for g in v} | {"lia", "caio"}) < 5:
            raise ValueError("guests need three different names, and none is Lia or Caio")
        if len({g.voice for g in v}) < 2:  # there are two voices of each kind for guests
            raise ValueError("guests need both feminine and masculine voices")
        return v


class Line(LLMOutput):
    move: str = Field(description="Before the line, one sentence: whom you answer and what NEW point you add.")
    text: str = Field(description="Only the words spoken aloud, in the reader's language. No name, no stage directions, no symbols.")


class SpeechCheck(LLMOutput):
    reason: str = Field(description="One or two sentences: the factual statements in the line, and where each one is in the sources.")
    unsupported: list[str] = Field(max_length=5, description="Factual statements that no source supports. Empty when there are none.")


class WrittenLanguage(LLMOutput):
    language: Literal["en", "pt", "other", "unclear"]


class GroupPlan(LLMOutput):
    suitable: bool = Field(description="False when the subject itself is religion, health, sexual life, party politics or a crime, or when no story fits.")
    source: int = Field(description="Index of the story the group will talk about.")
    news: str = Field(description="What happened, in one or two sentences with the outlet named. Only facts from that source.")
    question: str = Field(description="The question for the group, up to 120 characters.")
    name: str = Field(description="Name of the group, 2 to 4 words.")


class MediatorTurn(LLMOutput):
    reason: str = Field(description="One sentence: what the people are doing now, and what would be lost if furo said nothing.")
    move: Literal["silent", "answer", "check", "bridge", "moderate"]
    text: str = Field(description="What furo writes in the group, up to 280 characters. Empty for silent and check.")
    claim: str = Field(description="For check: the one fact to verify, neutral and complete. Otherwise empty.")


class GroupSummary(LLMOutput):
    text: str = Field(description="The closing message, up to 600 characters.")


class HostTurn(LLMOutput):
    reason: str = Field(description="One sentence: what the reader just told you, and what is still worth knowing.")
    interests: list[str] = Field(max_length=3, description="Subjects the reader asked for in the last message, in the reader's language, 1 to 5 words each. Usually one; empty if none.")
    avoid: list[str] = Field(max_length=3, description="Subjects the reader said they do not want. Usually empty.")
    next: Literal["ask", "show_topics", "finish", "handoff"]
    message: str = Field(description="What the reader sees, up to 220 characters. Empty for show_topics.")
    options: list[str] = Field(max_length=3, description="For ask and handoff: 2 or 3 tappable answers, up to 20 characters each. Otherwise empty.")

    @field_validator("options")
    @classmethod
    def _fit_buttons(cls, v: list[str]) -> list[str]:
        v = list(dict.fromkeys(x.strip() for x in v if x.strip()))
        if any(len(x) > 20 for x in v):
            raise ValueError("each option must have at most 20 characters (WhatsApp button limit)")
        return v


class MemoryUpdate(LLMOutput):
    changed: bool = Field(description="False when nothing durable was learned. Then leave the rest empty.")
    profile: str | None = Field(default=None, description="Complete new profile in Markdown, up to 1200 characters. Null keeps the current one.")
    topics: list[Topic] = Field(default_factory=list, max_length=4)
    forget: list[str] = Field(default_factory=list, description="Slugs of topics to delete.")
