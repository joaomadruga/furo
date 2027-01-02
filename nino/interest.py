"""What each reader likes, worked out by code from what they do. No LLM: the same actions always give the same answer.

Two kinds of evidence:
  explicit   a button on the page or a request in the conversation. The latest one decides, and reading never undoes it.
  behavior   finished, opened, ignored... Weak alone, so a level only changes after MIN_SIGNALS stories.

Opening nothing in a day says nothing about taste: the reader may only have been busy. `avoid` is never inferred.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import stories, streak
from .db import Database, iso, now
from .memory import Memory, slug

HALF_LIFE_DAYS = 21
MIN_SIGNALS = 3
MORE_AT, LESS_AT = 1.5, -0.5
LABEL = {"more": "mais", "keep": "manter", "less": "menos", "avoid": "evitar"}
RECENT = 12
SEARCHED = 4  # subjects with a search of their own in each edition
# Subjects so wide that a search for them brings anything. nino asks which part of them the person wants.
BROAD = {slug(x) for x in (
    "política", "politics", "economia", "economy", "ciência", "science", "ia", "ai", "inteligência artificial", "artificial intelligence", "tecnologia", "technology", "tech",
    "esporte", "esportes", "sport", "sports", "saúde", "health", "cultura", "culture", "negócios", "business", "mundo", "world", "brasil", "brazil", "ambiente", "meio ambiente",
    "environment", "educação", "education", "finanças", "finance", "entretenimento", "entertainment", "notícias", "news", "geral", "atualidades", "current events", "lazer", "leisure", "produto", "produtos", "product", "products", "internacional")}


@dataclass
class Interest:
    name: str
    level: str = "keep"
    explicit: bool = False
    received: int = 0
    opened: int = 0
    finished: int = 0
    _sum: float = 0
    _weight: float = 0
    _signals: int = 0
    _said_at: str = ""
    _said: str = field(default="")

    def why(self) -> str:
        seen = f"recebeu {self.received}, abriu {self.opened}, leu {self.finished} até o fim"
        return f"a pessoa pediu; {seen}" if self.explicit else seen


def signal(s: dict) -> float:
    """What one story says about its subjects. Zero means it says nothing."""
    if s["feedback"]:
        return 3 if s["feedback"] == "more" else -3
    if s["finished"] or s["asked"]:
        return 3
    if s["quiz"] is not None or s["source"] or s.get("listened"):
        return 2
    if s["bounced"]:
        return -1
    if s["opens"]:
        return 1
    return -1 if s["edition_opened"] else 0


def _age_days(at: str) -> float:
    return max(0.0, (now() - datetime.fromisoformat(at).replace(tzinfo=timezone.utc)).total_seconds() / 86400)


def compute(rows: list[dict], preferences: list[dict]) -> list[Interest]:
    found: dict[str, Interest] = {}

    def get(name: str) -> Interest:
        return found.setdefault(slug(name), Interest(name))

    def say(i: Interest, level: str, at: str) -> None:
        if at >= i._said_at:
            i._said, i._said_at = level, at

    for s in rows:
        value, weight = signal(s), 0.5 ** (_age_days(s["sent"]) / HALF_LIFE_DAYS)
        for name in dict.fromkeys([s["topic"], *s["tags"]]):
            i = get(name)
            i.received += 1
            i.opened += bool(s["opens"] or s["asked"] or s.get("listened"))
            i.finished += bool(s["finished"])
            if value:
                i._sum, i._weight, i._signals = i._sum + value * weight, i._weight + weight, i._signals + 1
        if s["feedback"]:  # it is about the specific subject: disliking one chip story is not disliking technology
            for name in s["tags"] or [s["topic"]]:
                say(get(name), s["feedback"], s["feedback_at"])
    for p in preferences:
        say(get(p["name"]), p["level"], p["at"])
    for i in found.values():
        if i._said and i._said != "keep":
            i.level, i.explicit = i._said, True
        elif i._signals >= MIN_SIGNALS:
            mean = i._sum / i._weight
            i.level = "more" if mean >= MORE_AT else "less" if mean <= LESS_AT else "keep"
    order = {"avoid": 0, "more": 1, "less": 2, "keep": 3}
    return sorted(found.values(), key=lambda i: (order[i.level], -i.received, i.name))


def of(db: Database, reader: str) -> list[Interest]:
    return compute(stories.activity(db, reader), db.all("SELECT * FROM preferences WHERE reader=?", reader))


def prefer(db: Database, reader: str, name: str, level: str) -> None:
    name = " ".join(name.split())[:60]
    db.run("INSERT INTO preferences(reader,topic,name,level,at) VALUES(?,?,?,?,?) ON CONFLICT(reader,topic) DO UPDATE SET level=excluded.level, at=excluded.at",
           reader, slug(name), name, level, iso(now()))


async def refine(db: Database, memory: Memory, reader: str, broad: list[str], specific: list[str]) -> None:
    """The specific subjects take the place of the broad ones in the searches. A broad one goes back to normal: it is not refused."""
    kept = {slug(s) for s in specific}
    for name in broad:
        if slug(name) not in kept:
            prefer(db, reader, name, "keep")
            await memory.drop_interest(reader, name)
    for name in specific:
        prefer(db, reader, name, "more")
        await memory.note_interest(reader, name)


def broad(interests: list[Interest]) -> list[str]:
    """What they asked for in words too wide to search, when they asked for nothing more specific."""
    said = [i.name for i in interests if i.level == "more" and i.explicit]
    return said if all(slug(x) in BROAD for x in said) else []


def unknown(interests: list[Interest]) -> bool:
    """They never said what they want."""
    return not any(i.explicit for i in interests)


def unasked(db: Database, reader: str) -> bool:
    """Whether nino never asked this reader to be more specific. It asks once."""
    return not db.one("SELECT 1 FROM onboarding WHERE reader=? AND questions>0", reader)


def mark_asked(db: Database, reader: str) -> None:
    db.run("INSERT INTO onboarding(reader,step,questions,started) VALUES(?,'sent',1,?) ON CONFLICT(reader) DO UPDATE SET questions=questions+1", reader, iso(now()))


def briefing(interests: list[Interest]) -> str:
    """For the Reporter and the Writer: only what changes the choice of stories."""
    groups = {k: [i.name for i in interests if i.level == k][:12] for k in ("more", "less", "avoid")}
    return "\n".join(f"- {LABEL[k]}: {', '.join(v)}" for k, v in groups.items() if v)


def asked(interests: list[Interest], turn: int = 0) -> list[str]:
    """The subjects to look for, those they named themselves first. An edition searches for the first SEARCHED, so when they named
    more than that, each `turn` starts from the next ones."""
    said, seen = ([i.name for i in interests if i.level == "more" and i.explicit is x] for x in (True, False))
    k = turn * SEARCHED % len(said) if len(said) > SEARCHED else 0
    return [*said[k:], *said[:k], *seen][:max(8, len(said))]


def avoided(interests: list[Interest]) -> set[str]:
    return {slug(i.name) for i in interests if i.level == "avoid"}


def did(s: dict) -> str:
    parts = []
    if s["finished"]:
        parts.append("leu até o fim")
    elif s["bounced"]:
        parts.append("abriu e saiu logo")
    elif s["opens"]:
        parts.append(f"abriu e leu {s['scroll']}%")
    if s["quiz"] is not None:
        parts.append("acertou o jogo" if s["quiz"] else "errou o jogo")
    if s["source"]:
        parts.append("foi à fonte")
    if s.get("listened"):
        parts.append("pediu para ouvir")
    if s["asked"]:
        parts.append("conversou sobre ela")
    if s["feedback"]:
        parts.append("pediu mais disso" if s["feedback"] == "more" else "pediu menos disso")
    return ", ".join(parts) or "recebeu e não abriu"


def path(s: dict) -> str:
    return f"/stories/{s['day']}-{slug(s['data']['headline'])}.md"


def _story_file(s: dict) -> str:
    d = s["data"]
    facts = "".join(f"- {f['fact']} [“{f['quote']}”]\n" for f in d.get("facts", []))
    return (f"# {d['headline']}\n\n- Enviada em: {s['day']}\n- Assuntos: {', '.join([s['topic'], *s['tags']])}\n- Fonte: {d['outlet']} {d['url']}\n"
            f"- O leitor: {did(s)}\n\n{d['summary']}\n\n" + "\n\n".join(d["article"]) + (f"\n\n## Fatos e citações da fonte\n\n{facts}" if facts else "\n"))


def _summary_file(interests: list[Interest], rows: list[dict], streak_note: str, wide: list[str], blank: bool = False) -> str:
    lines = "\n".join(f"- {i.name}: {LABEL[i.level]} ({i.why()})" for i in interests[:30]) or "Ainda não há sinais."
    recent = "\n".join(f"- {s['day']}: {s['data']['headline']} → {did(s)} (/memories{path(s)})" for s in rows[:RECENT]) or "Nenhuma notícia enviada ainda."
    ask = f"# Temas amplos demais\n\n{', '.join(wide)}. Ainda não se sabe que parte interessa.\n\n" if wide else "# Gosto desconhecido\n\nA pessoa nunca disse o que quer acompanhar.\n\n" if blank else ""
    return f"# Interesses, calculados pelo que a pessoa faz\n\n{lines}\n\n{ask}# Últimas notícias enviadas\n\n{recent}\n\n# Streak\n\n{streak_note}\n"


async def refresh(db: Database, memory: Memory, reader: str) -> list[Interest]:
    """Rewrites the files the agent reads from the tables. Called right before they are needed, so they are never stale."""
    rows = stories.activity(db, reader)
    interests = compute(rows, db.all("SELECT * FROM preferences WHERE reader=?", reader))
    ask = unasked(db, reader)
    await memory.publish(reader, {path(s): (_story_file(s), f"{s['data']['headline']} ({did(s)})") for s in rows}
                         | {"/interests.md": (_summary_file(interests, rows, streak.note(streak.of(db, reader)), broad(interests) if ask else [], ask and unknown(interests)), "")})
    return interests
