"""nino: the conversation agent, built on deepagents. Reads memory as files and reaches the others through tools."""
from __future__ import annotations

from typing import Literal

import json
from dataclasses import dataclass
from typing import Any

from deepagents import FilesystemPermission, create_deep_agent
from deepagents.backends import CompositeBackend, StateBackend, StoreBackend
from langchain.agents.middleware import ToolCallLimitMiddleware
from langchain.tools import ToolRuntime
from langchain_core.tools import tool

from .. import interest, language, streak, taste
from ..memory import namespace, slug
from . import prompts

EVERYTHING = {"todos", "todas", "tudo", "todos-esses", "todas-essas", "all", "everything", "all-of-them"}  # an answer, not a subject


@dataclass
class Context:
    reader: str
    core: Any  # Core; typed as Any because LangChain resolves this annotation at runtime


@tool
async def search_news(query: str, runtime: ToolRuntime[Context]) -> str:
    """Search recent news and return facts with their outlets. Input: a short query."""
    sources = await runtime.context.core.reporter.about(query)
    if not sources:
        return "Nothing found."
    return "<sources>\n" + "\n\n".join(f"{f.as_text()}\nURL: {f.url}" for f in sources) + "\n</sources>"


@tool
async def check_claim(claim: str, runtime: ToolRuntime[Context]) -> str:
    """Start checking whether a claim is true. Only for a public fact that sources could settle. The verdict is sent later as a separate message."""
    c = runtime.context
    return "Started." if c.core.db.enqueue("check_claim", c.reader, {"text": claim, "asked": True}) else "Could not start."


@tool
async def send_game(kind: Literal["gap", "fake"], runtime: ToolRuntime[Context]) -> str:
    """Send a game. Use it only when the reader asks to play. kind is the game the reader named:
    'gap': "Manchete furada" or "Fill the gap", also "a furada" or "a do buraco". One TRUE headline with missing words to fill in. Nothing in it is false.
    'fake': "Qual é a falsa?" or "Spot the fake", also "a falsa" or "a mentira". Three headlines, one of them false.
    If they named neither, pick the one they did not play last."""
    c = runtime.context
    c.core.db.enqueue("game", c.reader, {"kind": kind})
    return "It is being made and arrives in a moment."


@tool
async def send_edition(runtime: ToolRuntime[Context]) -> str:
    """Send today's edition: the news of the day for this reader."""
    c = runtime.context
    return "It is on its way." if c.core.request_edition(c.reader) else "Today's edition was already requested or sent. For other news now, use send_more_news."


@tool
async def send_more_news(subjects: list[str], runtime: ToolRuntime[Context]) -> str:
    """Make and send another set of news right now, besides today's edition, with stories this reader has not received.
    subjects: what they want to read about now, in their language, 1 to 5 words each, clear without the conversation. Empty to use everything they follow."""
    c = runtime.context
    return {"making": "The search started. What passes the check arrives by itself in a few minutes, or a message saying that nothing was found. So say that you will look for it, not that you will send it.",
            "edition": "Today's edition had not been sent: it is being made now and arrives in a few minutes.",
            "busy": "News for this reader is already being made and arrives in a few minutes. Nothing else was requested.",
            "limit": "Not sent: this reader already got all the extra news of today. The next one is tomorrow's edition.",
            }[c.core.request_more(c.reader, [" ".join(s.split())[:60] for s in subjects if s.strip()][:8])]


def _looking_for(c: Context) -> str:
    """What is really saved, so that the answer promises nothing else."""
    return f"Saved for the next editions, not for now. They look for: {', '.join(interest.asked(interest.of(c.core.db, c.reader))) or 'nothing in particular'}."


@tool
async def set_interest(subject: str, level: Literal["more", "less", "avoid", "keep"], runtime: ToolRuntime[Context]) -> str:
    """Change how much of a subject the next editions bring, when the reader asks.
    subject: the subject in the reader's language, 1 to 3 words, reusing a name from interests.md when it means the same.
    level: 'more', 'less', 'avoid' (none at all) or 'keep' (back to normal)."""
    c = runtime.context
    interest.prefer(c.core.db, c.reader, subject, level)
    await taste.update(c.core, c.reader, f"{subject}: {interest.LABEL[level]}")
    if level == "more" and slug(subject) in interest.BROAD:
        return f"{_looking_for(c)} This subject is broad: unless they already said which part of it they want, ask it now, in one short question."
    return _looking_for(c)


@tool
async def refine_interest(broad: list[str], specific: list[str], runtime: ToolRuntime[Context]) -> str:
    """Replace subjects that are too broad with the specific ones the reader just told you. The next searches look for the specific ones.
    broad: only the subjects this answer narrowed, with the names they have in interests.md. Asked for "IA e ciência" and then chose "chips e robôs": IA is replaced, ciência stays out of this list.
    specific: every subject the reader chose, up to 8, in their language, 1 to 5 words each, clear without the conversation ("chips de IA", not "chips").
    "todos esses" means each path you offered, by name. Without paths on offer there is nothing to refine: do not call this."""
    c, specific = runtime.context, [s for s in specific if s.strip() and slug(s) not in EVERYTHING][:8]
    if not specific:
        return "Nothing changed: no specific subject was given. Name each one."
    await interest.refine(c.core.db, c.core.memory, c.reader, broad, specific)
    await taste.update(c.core, c.reader, f"Em vez de {', '.join(broad) or 'temas amplos'}, quer: {', '.join(specific)}")
    return _looking_for(c)


@tool
async def update_taste(change: str, runtime: ToolRuntime[Context]) -> str:
    """Rewrite the description of the reader's taste and its tags, when they correct it or tell you more about what they like.
    change: what they said, complete and clear without the conversation, in their language. For how much of a subject to bring, use set_interest too."""
    t = await taste.update(runtime.context.core, runtime.context.reader, change)
    return f"Saved: {t['description']} Tags: {', '.join(t['tags'])}" if t else "Not saved. Say that it did not work and ask them to try again."


@tool
async def set_language(to: Literal["en", "pt"], runtime: ToolRuntime[Context]) -> str:
    """Change the language of everything nino sends to this reader, from now on. Only when the reader asks for it. en: English, pt: Portuguese."""
    c = runtime.context
    c.core.db.set_language(c.reader, to)
    return f"Saved. Write this answer in {language.NAMES[to]} already."


@tool
async def get_score(runtime: ToolRuntime[Context]) -> str:
    """How many games the reader got right, and their streak: days in a row answering a Manchete furada (Fill the gap)."""
    c = runtime.context
    a, t = c.core.db.score(c.reader)
    s = streak.of(c.core.db, c.reader)
    return json.dumps({"right": a, "played": t, "streak_days": s["days"], "best_streak": s["best"], "answered_today": s["today"]})


def create_nino(model: Any, store: Any) -> Any:
    """Its prompt carries the current language, so there is one agent per language."""
    return create_deep_agent(
        model=model,
        tools=[search_news, check_claim, send_game, send_edition, send_more_news, set_interest, refine_interest, update_taste, set_language, get_score],
        system_prompt=language.prompt(prompts.NINO),
        context_schema=Context,
        backend=CompositeBackend(default=StateBackend(), routes={
            "/memories/": StoreBackend(namespace=lambda rt: namespace(rt.context.reader), store=store)}),
        memory=["/memories/profile.md", "/memories/index.md", "/memories/interests.md", "/memories/taste.md"],
        permissions=[FilesystemPermission(operations=["write"], paths=["/memories/**"], mode="deny")],
        middleware=[ToolCallLimitMiddleware(run_limit=10, exit_behavior="continue")],
        store=store,
        name="nino",
    )


def _opened(messages: list[Any]) -> set[str]:
    return {str(c["args"].get("file_path", "")).removeprefix("/memories") for m in messages for c in getattr(m, "tool_calls", None) or [] if c["name"] == "read_file"}


async def converse(agent: Any, ctx: Context, history: list[dict]) -> tuple[str, set[str]]:
    """Returns the answer and the memory files it was based on."""
    while history and history[0]["role"] != "reader":  # the conversation must start with the reader
        history = history[1:]
    msgs = [{"role": "user" if m["role"] == "reader" else "assistant", "content": m["text"]} for m in history]
    r = await agent.ainvoke({"messages": msgs}, context=ctx, config={"recursion_limit": 60})
    c = r["messages"][-1].content
    text = (c if isinstance(c, str) else "".join(p.get("text", "") for p in c if isinstance(p, dict))).strip()
    return text, _opened(r["messages"])
