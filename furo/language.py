"""The language each reader chose: one setting (`readers.language`) that every agent and every fixed text obeys.

`Core.execute` calls `use()` at the start of each task. The value lives in a context variable, so tasks of two readers can
run side by side, each in its own language, and nobody has to pass it along. Agents get it from `prompt()`, applied in
one place for all of them (llm.py and the conversation agent). Texts written by us come in pairs: `tr(english, portuguese)`.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator, Literal, TypeVar

T = TypeVar("T")
Language = Literal["en", "pt"]
DEFAULT: Language = "en"
NAMES = {"en": "American English", "pt": "Brazilian Portuguese"}
LABELS = {"en": "English", "pt": "Português"}  # each language in its own words, so it can be found by who needs it
LOCALES = {"en": "en_US", "pt": "pt_BR"}  # WhatsApp templates
COUNTRY = {"en": "United States", "pt": "Brazil"}  # where the news search looks from
COMMANDS = {"english": "en", "in english": "en", "inglês": "en", "ingles": "en", "em inglês": "en", "em ingles": "en",
            "português": "pt", "portugues": "pt", "em português": "pt", "em portugues": "pt", "portuguese": "pt", "in portuguese": "pt"}

_current: ContextVar[str | None] = ContextVar("language", default=None)


def initial(phone: str) -> str:
    return "pt" if phone.startswith("55") else DEFAULT


def current() -> str:
    return _current.get() or DEFAULT


def use(code: str) -> None:
    _current.set(code if code in NAMES else DEFAULT)


@contextmanager
def using(code: str) -> Iterator[None]:
    token = _current.set(code)
    try:
        yield
    finally:
        _current.reset(token)


def name() -> str:
    return NAMES[current()]


def other() -> str:
    return "pt" if current() == "en" else "en"


def tr(en: T, pt: T) -> T:
    return pt if current() == "pt" else en


def prompt(system: str) -> str:
    """The last words of every system prompt, so they win over the language of the sources and of the examples above them."""
    return f"""{system}

OUTPUT LANGUAGE: {name()}. This is the reader's setting. Every text you write that a person could read or hear is in {name()}: natural, idiomatic,
with correct spelling and accents. That holds whatever the language of the sources, the profile, the earlier messages or the examples above.
The examples above mark a boundary: carry the idea into {name()}, never the foreign words.
Keep as they are: verbatim quotes from a page, proper names, required texts given to you, fixed values of the schema, ids, file names and code."""
