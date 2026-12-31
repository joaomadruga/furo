"""One answer, several messages: people text in short bursts, not in blocks.

The agent decides where one thought ends, with a blank line. Code makes sure of the rest: no message is a wall of text, a list
stays whole with the line that introduces it, and nobody gets a burst of ten."""
from __future__ import annotations

import re

MOST = 5  # messages in a row
LONGEST = 320  # characters; a paragraph above it is divided at the end of a sentence
_LIST = re.compile(r"\s*(?:[-•]\s|\*\s|\d+[.)]\s)")
# not after a one-letter or common abbreviation, as in "J. Silva", "Dr. Ana", "U.S. officials"
_SENTENCE = re.compile(r"(?<=[.!?…])(?<!\b\w\.)(?<!\b(?:Dr|Sr|Mr|Ms|St|vs)\.)(?<!\b(?:Dra|Sra|Mrs|etc)\.)\s+")


def _divide(paragraph: str) -> list[str]:
    if len(paragraph) <= LONGEST or "\n" in paragraph:  # lines on purpose: a list or a poem
        return [paragraph]
    out = [""]
    for sentence in _SENTENCE.split(paragraph):
        if out[-1] and len(out[-1]) + len(sentence) >= LONGEST:
            out.append("")
        out[-1] = f"{out[-1]} {sentence}".strip()
    return out


def split(text: str) -> list[str]:
    out: list[str] = []
    for paragraph in (p.strip("\n ") for p in re.split(r"\n\s*\n", text)):
        if not paragraph:
            continue
        if out and _LIST.match(paragraph):
            out[-1] += "\n" + paragraph
        else:
            out += _divide(paragraph)
    while len(out) > MOST:  # the two neighbours that make the shortest message
        k = min(range(len(out) - 1), key=lambda i: len(out[i]) + len(out[i + 1]))
        out[k:k + 2] = ["\n\n".join(out[k:k + 2])]
    return out
