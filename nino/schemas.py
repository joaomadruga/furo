"""Contracts between the agents. Every LLM output goes through here."""
from __future__ import annotations

import re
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
    excerpts: list[Excerpt] = Field(default_factory=list, max_length=16)


class Selection(LLMOutput):
    indexes: list[int] = Field(description="Indexes of the chosen results, best first.")


class NewsPick(LLMOutput):
    index: int = Field(description="Index of the chosen result.")
    asked: int = Field(description="Number of the subject in <asked> that this story is about. -1 when it is about none of them.")
    repeats: bool = Field(default=False, description="True when <sent> already has this same event, even from another outlet or in other words. False when there is no <sent>.")


class NewsSelection(LLMOutput):
    picks: list[NewsPick] = Field(description="The chosen results, best first.")


class Fit(LLMOutput):
    index: int = Field(description="Number of the story.")
    reason: str = Field(description="One short sentence: what the main event is, and whether the subject is what it is about.")
    fits: bool = Field(description="True only when someone who follows that subject, in the sense this reader gave it, would say the story belongs there.")
    repeats: bool = Field(default=False, description="True when <sent> already has this same event.")


class FitReview(LLMOutput):
    stories: list[Fit]


class Taste(LLMOutput):
    description: str = Field(min_length=1, max_length=700, description="Two to four sentences in the third person, in the reader's language.")
    tags: list[str] = Field(max_length=12, description="Subjects this person follows, one per item, 1 to 4 words, lowercase, most important first.")


class Source(BaseModel):
    """A page that was read, with only the facts whose quote was found in it."""
    url: str
    outlet: str
    title: str
    date: str = ""
    happened: str = ""
    published: str = ""  # YYYY-MM-DD, worked out by code from the address, the page or the search
    subject: str = ""  # what the reader asked for and this story is about. Empty for a story of general interest
    photo: str = ""  # link to the photo the outlet shares the story with
    excerpts: list[Excerpt]
    more: list["Source"] = []  # other outlets on the same event

    def as_text(self) -> str:
        return f"{self.title}\n{self.outlet} {self.date}\n" + "\n".join(f"- {t.fact} [“{t.quote}”]" for t in self.excerpts) + "".join(
            f"\nThe same story, by {s.outlet} {s.date}\n" + "\n".join(f"- {t.fact} [“{t.quote}”]" for t in s.excerpts) for s in self.more)


# ── Checker ─────────────────────────────────────────────────────────────────
class Check(LLMOutput):
    reason: str = Field(description="One sentence comparing the claim with the source.")
    result: Literal["supports", "contradicts", "silent"]


class Ruling(LLMOutput):
    reasoning: str = Field(description="Short comparison between the claim and each piece of evidence, before the verdict.")
    verdict: Verdict
    explanation: str = Field(description="In the reader's language, up to 220 characters, plain words. What is known.")
    short: str = Field(default="", description="The reason in one line for the picture, in the reader's language, up to 80 characters. It says no more than `explanation`.")
    heavy: bool = Field(default=False, description="True when the subject is death, disaster, violence, serious illness or someone's suffering.")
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
class Artwork(BaseModel):
    """A picture written as code, by us. The renderer turns it into an image."""
    html: str
    css: str
    alt: str
    size: Literal["card", "square", "wide"] = "card"


class DrawingIdeas(LLMOutput):
    objects: list[str] = Field(min_length=3, max_length=3, description="Three different objects, in English, best first. Each in up to 40 words: the object, the angle it is seen from, its silhouette, "
                                                                       "and the two or three details that make it recognizable.")


class Drawing(LLMOutput):
    svg: str = Field(description="What goes inside <svg viewBox=\"0 0 600 600\">, without the <svg> tag.")


class DrawingCheck(LLMOutput):
    sees: str = Field(description="What a stranger names in half a second, looking only at the drawing, before thinking of the story. Say it honestly, even if it is “I cannot tell”.")
    usable: bool
    score: int = Field(ge=1, le=5, description="How good it is as the hero of this cover: 5 is clear, well built and unmistakably about this story; 1 is broken.")


class PhotoCheck(LLMOutput):
    shows: str = Field(description="What the photo shows, in the reader's language, up to 80 characters.")
    reason: str = Field(description="One sentence: whether it is a real photo, and what stands against using it, if anything does.")
    usable: bool
    x: float = Field(description="Where the middle of the subject is, from 0 (left edge) to 1 (right edge).")
    y: float = Field(description="The same, from 0 (top edge) to 1 (bottom edge). For a person, the face.")


# ── Archivist ───────────────────────────────────────────────────────────────
class Topic(LLMOutput):
    slug: str = Field(description="kebab-case file name without extension, e.g. 'ia' or 'carros-eletricos'.")
    description: str = Field(description="One line saying what is inside, for the index.")
    content: str = Field(description="Complete new Markdown of the file, up to 1500 characters.")


Subject = Literal["tecnologia", "ciência", "negócios", "política", "brasil", "mundo", "cultura", "esporte", "saúde", "ambiente"]


class Quiz(LLMOutput):
    """A sentence of the article with a hole, played before the reader gets to the answer. It moves the streak."""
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
    headline: str = Field(description="Up to 40 characters, 50 only when a name needs it. States what happened.")
    summary: str = Field(description="One sentence that completes the fact in the headline, at most 115 characters.")
    heavy: bool = Field(default=False, description="True when people died, were hurt or are in danger: death, disaster, violent crime, war, hunger, serious illness, "
                                                 "or allegations of serious harm. Not this: a forecast, a price, an ordinary lawsuit, a public service that fails, politics.")
    label: str = Field(description="Names this story on a button, 1 to 3 words, up to 20 characters.")
    topic: Subject = Field(description="The broad subject.")
    tags: list[str] = Field(max_length=3, description="Specific subjects, lowercase, in the reader's language, 1 to 3 words each.")
    article: list[str] = Field(min_length=1, max_length=16, description="The whole story, one block per item: a paragraph, or one bullet that starts with '- '. 1800 to 2600 characters in total when the facts allow. Only **bold** is allowed.")
    section_headings: list[str | None] | None = Field(default=None, description="Null, or one entry per article paragraph with up to two headings.")
    quiz: Quiz | None = Field(description="The game of this story. Null only when `heavy` is true.")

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

    @model_validator(mode="after")
    def _split_article(self) -> NewsItem:
        """One block per item: bullets that came together are split. A heading stays with the first block of its paragraph.
        It runs after the limits and the headings were checked on what the Writer sent."""
        blocks = [[re.sub(r"^[•*–]\s+", "- ", x.strip()) for x in re.split(r"\n\s*\n|\n(?=\s*[-•]\s)", b) if x.strip()] for b in self.article]
        if self.section_headings:
            self.section_headings = [h if k == 0 else None for h, b in zip(self.section_headings, blocks) for k in range(len(b))]
        self.article = [x for b in blocks for x in b]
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


# ── Photo editor ────────────────────────────────────────────────────────────
class PhotoChoice(LLMOutput):
    photo: int = Field(description="Number of the photo.")
    shows: str = Field(description="What is visible in it, in English, up to 25 words. Before deciding.")
    relevant: bool
    paragraph: int = Field(description="Number of the block of the article that this photo illustrates.")
    alt: str = Field(description="For someone who cannot see it: what is visible, in the reader's language, up to 120 characters.")


class Photos(LLMOutput):
    photos: list[PhotoChoice] = Field(description="One item for each photo received, the best for the story first.")


# ── Podcast ─────────────────────────────────────────────────────────────────
class NewsPlan(LLMOutput):
    beats: list[str] = Field(min_length=3, max_length=5, description="The parts of the story in telling order, one sentence each, naming the facts to use.")


class Guest(LLMOutput):
    name: str = Field(max_length=20, description="An invented Brazilian first name, no surname. Not Lia or Caio.")
    role: str = Field(max_length=60, description="Profession in the reader's language, matching the gender of the voice, as in “economista do trabalho”. No employer.")
    work: str = Field(max_length=60, description="Completes “Trabalho com …” (“I work with …”), 2 to 6 everyday words, as in “comportamento de animais marinhos”. No employer, no full stop.")
    specialty: str = Field(max_length=70, description="Completes “minha especialidade é …” (“my specialty is …”), 1 to 5 words: a field people really specialise in, that existed before this story, as in “ecologia de recifes”. Not this: the event of the story, a repeat of `work`. No full stop.")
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
    reason: str = Field(description="One sentence: what the people are doing now, and what would be lost if nino said nothing.")
    move: Literal["silent", "answer", "check", "bridge", "moderate"]
    text: str = Field(description="What nino writes in the group, up to 280 characters. Empty for silent and check.")
    claim: str = Field(description="For check: the one fact to verify, neutral and complete. Otherwise empty.")


class GroupSummary(LLMOutput):
    text: str = Field(description="The closing message, up to 600 characters.")


class ReadingQuestion(LLMOutput):
    question: str = Field(max_length=180)


class HostTurn(LLMOutput):
    reason: str = Field(description="One sentence: what the reader just told you, and what is still worth knowing.")
    interests: list[str] = Field(max_length=12, description="Every subject the reader asked for in the last message, one per item, in the reader's language, 1 to 5 words each. Empty if none.")
    avoid: list[str] = Field(max_length=12, description="Subjects the reader said they do not want. Usually empty.")
    replaces: list[str] = Field(default_factory=list, max_length=12, description="Only after your own question: the names in <broad> that `interests` now makes specific. Otherwise empty.")
    next: Literal["finish", "handoff", "deepen"]
    question: str = Field(default="", description="For deepen: one question, up to 160 characters. Otherwise empty.")


class MemoryUpdate(LLMOutput):
    changed: bool = Field(description="False when nothing durable was learned. Then leave the rest empty.")
    profile: str | None = Field(default=None, description="Complete new profile in Markdown, up to 1200 characters. Null keeps the current one.")
    topics: list[Topic] = Field(default_factory=list, max_length=4)
    forget: list[str] = Field(default_factory=list, description="Slugs of topics to delete.")
