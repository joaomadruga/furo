"""Forward it and furo checks it. Unconfirmed claims stay open, and furo comes back when there is an answer."""
from __future__ import annotations

import json
import logging
from datetime import timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from .. import links
from ..db import now, iso, new_id
from ..render import ready_made
from ..language import tr
from ..schemas import Source, Ruling, verdict_label
from . import onboarding

if TYPE_CHECKING:
    from .core import Core

log = logging.getLogger(__name__)
WAITS = [3, 6, 12, 24, 24, 48, 48]  # hours between new checks: about seven days


def _data(a: dict) -> dict:
    return json.loads(a["data"])


async def _investigate(n: "Core", claim: str) -> tuple[Ruling, list[Source]]:
    sources = await n.reporter.evidence(claim)
    ruling = await n.checker.judge(claim, sources, n.today())
    return ruling, [sources[i] for i in ruling.evidence]


async def _artwork(n: "Core", claim: str, ruling: Ruling, sources: list[Source]) -> str:
    label, line = verdict_label(ruling.verdict), sources[0].outlet if sources else tr("Still on it.", "Sigo de olho.")
    sign = ready_made.SIGNS[ruling.verdict]
    pics, _, by_writer = await n.writer.design(
        f'Verdict on a claim that a reader forwarded. The verdict word is the hero, next to the sign <div data-sign="{sign}"></div>. '
        "The claim must read as a quote being checked, never as furo's own statement. If the subject is serious, be sober and leave Peek out.",
        "square", [f"“{claim}”", label, line], ready_made.verdict(ruling.verdict, label, claim, line), optional=[tr(*ready_made.CHECKED)])
    log.info("verdict %s (Writer's artwork: %s)", ruling.verdict, by_writer)
    return n.save_image(pics[0].png)


def _next_check(checks: int) -> str | None:
    return iso(now() + timedelta(hours=WAITS[checks])) if checks < len(WAITS) else None


async def _open_link(n: "Core", text: str) -> str:
    """A bare link says nothing by itself: triage needs the page."""
    s = text.strip()
    if s.startswith("http") and len(s.split()) == 1 and (page := await n.reporter.web.read(s)):
        return f"{s}\n{page[:5000]}"
    return text


async def _not_worth_it(n: "Core", reader: dict, text: str, asked: bool) -> None:
    if asked:  # Furo itself asked for the check: handing it back would go around in circles
        return await n.tell(reader, tr("On second thought, there is no fact here that a source could settle. If I missed something, tell me what the doubt is.",
                                          "Pensei melhor: aqui não tem um fato que uma fonte possa confirmar ou desmentir. Se eu perdi alguma coisa, me diga qual é a dúvida."))
    async with n.lock(reader["id"]):
        if onboarding.pending(n, reader["id"]):
            if onboarding.waiting(n, reader["id"]):
                return await onboarding.start(n, reader)
            return await n.tell(reader, tr("what would you like me to check?", "o que você quer que eu confira?"))
        await n.converse(reader)


async def start(n: "Core", reader: dict, text: str, task: int, asked: bool = False) -> None:
    """Triage → investigate → verdict. `asked` is True when the conversation agent requested it."""
    # the id comes from the task: if it repeats after a failure, the same fact-check continues
    id_ = f"t{task}"
    a = n.db.one("SELECT * FROM fact_checks WHERE id=?", id_)
    if not a:
        triage = await n.checker.triage(await _open_link(n, text))
        log.info("triage: %s (%s)", "check" if triage.worth_checking else "skip", triage.reason)
        if not triage.worth_checking or not triage.claim.strip():
            return await _not_worth_it(n, reader, text, asked)
        claim = triage.claim.strip()[:160]
        await n.tell(reader, tr(f"Checking: “{claim}”. Back soon.", f"Vou apurar: “{claim}”. Já volto."))
        n.db.run("INSERT INTO fact_checks(id,reader,claim,status,created) VALUES(?,?,?,?,?)", id_, reader["id"], claim, "checking", iso(now()))
    else:
        claim = a["claim"]
        if a["status"] not in ("checking", "ready"):
            return
    if not a or a["status"] == "checking":
        ruling, sources = await _investigate(n, claim)
        await _record(n, reader["id"], id_, claim, ruling, sources, 0)
    await report(n, reader, id_)


async def _record(n: "Core", reader: str, id_: str, claim: str, ruling: Ruling, sources: list[Source], checks: int) -> None:
    data = {"images": [await _artwork(n, claim, ruling, sources)], "explanation": ruling.explanation,
             "sources": [{"outlet": f.outlet, "url": f.url, "title": f.title} for f in sources[:3]], "followup": checks > 0}
    n.db.run("UPDATE fact_checks SET data=?, verdict=?, status='ready', checks=?, next_check=? WHERE id=?", json.dumps(data, ensure_ascii=False),
                  ruling.verdict, checks, _next_check(checks) if ruling.verdict == "unconfirmed" else None, id_)
    today = now().astimezone(ZoneInfo(n.cfg.timezone)).strftime("%d/%m/%Y")
    await n.memory.save_fact_check(reader, id_, claim, f"# {claim}\n\n- Quem pediu: o leitor\n- Veredito em {today}: {verdict_label(ruling.verdict)}\n"
                                      f"- {ruling.explanation}\n" + "".join(f"- Fonte: {f.outlet} {f.url}\n" for f in sources[:3]), verdict_label(ruling.verdict))


async def report(n: "Core", reader: dict, id_: str) -> None:
    a = n.db.one("SELECT * FROM fact_checks WHERE id=? AND reader=?", id_, reader["id"])
    current = n.db.by_id(reader["id"])
    if not a or a["status"] != "ready" or not current or not current["active"]:
        return
    d, is_open = _data(a), a["verdict"] == "unconfirmed"
    if not n.db.window_open(reader["id"]):
        # the template only invites; the result goes out when the person taps and the window opens
        n.hold(reader["id"], "followup", {"id": id_})
        if n.cfg.template_followup:
            await n.whatsapp.template_text(reader["phone"], n.cfg.template_followup, [a["claim"]], f"open:{id_}")
        return
    opening = tr(f"Remember asking me whether “{a['claim']}”? Now I have an answer.\n\n", f"Lembra que você me perguntou se “{a['claim']}”? Agora tenho resposta.\n\n") if d["followup"] else ""
    text = f"{opening}*{verdict_label(a['verdict'])}.* {d['explanation']}"
    await n.show(reader, text, [(f["url"], links.lead(f.get("title", ""))) for f in d["sources"]], n.url(d["images"][0]))
    n.db.run("UPDATE fact_checks SET status=? WHERE id=?", "open" if is_open else "closed", id_)
    if not d["followup"] and onboarding.waiting(n, reader["id"]):
        await onboarding.start(n, reader)
    if is_open:
        await n.whatsapp.buttons(reader["phone"], tr("I will keep an eye on it and come back with an answer.", "Fico de olho nessa e volto quando tiver resposta."),
                                 [(f"check:{id_}:drop", tr("No need", "Não precisa"))])


async def recheck(n: "Core", reader: dict, id_: str) -> None:
    a = n.db.one("SELECT * FROM fact_checks WHERE id=? AND reader=?", id_, reader["id"])
    if not a or a["status"] == "ready":
        return await report(n, reader, id_) if a else None
    if a["status"] != "open":
        return
    ruling, sources = await _investigate(n, a["claim"])
    k = a["checks"] + 1
    if ruling.verdict == "unconfirmed":  # nothing changed: stay quiet until the deadline
        upcoming = _next_check(k)
        n.db.run("UPDATE fact_checks SET checks=?, next_check=?, status=? WHERE id=?", k, upcoming, "open" if upcoming else "dropped", id_)
        return
    await _record(n, reader["id"], id_, a["claim"], ruling, sources, k)
    await report(n, reader, id_)


async def button(n: "Core", reader: dict, id_: str, action: str) -> None:
    a = n.db.one("SELECT * FROM fact_checks WHERE id=? AND reader=?", id_, reader["id"])
    if not a:
        return await n.tell(reader, tr("I cannot find that check anymore.", "Não achei mais essa apuração."))
    if action == "drop":
        n.db.run("UPDATE fact_checks SET status='dropped', next_check=NULL WHERE id=? AND status='open'", id_)
        return await n.tell(reader, tr("Done, I dropped it.", "Combinado, larguei essa."))
