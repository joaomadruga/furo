"""Someone left a phone number on the site. nino writes first, which Meta only allows with an approved template.

Anyone can type anyone's number: one invitation a day per phone, a daily limit, and a "Não fui eu" button that stops everything.
"""
from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Literal

import httpx

from .. import language
from ..db import iso, now
from ..language import tr
from . import onboarding

if TYPE_CHECKING:
    from .core import Core

log = logging.getLogger(__name__)

# sent: look at WhatsApp. write: we could not start, the person has to. closed: not on ALLOWED_READERS.
Outcome = Literal["sent", "write", "closed"]

INVITATION = ("Hi, I am nino, your news kid on WhatsApp. You left your number on our site to get the news. Shall we start?",
              "Oi, eu sou o nino, seu jornaleiro no WhatsApp. Você deixou seu número no nosso site para receber notícias. Vamos começar?")
INVITATION_BUTTONS = [("hi:start", ("Let's go", "Vamos")), ("hi:no", ("It wasn't me", "Não fui eu"))]
ALREADY = ("I am already here. Your news comes in the morning, and you can call me anytime.", "Já estou por aqui. Suas notícias chegam de manhã, e você pode me chamar quando quiser.")


def _coded(raw: str) -> bool:
    """Written with a country code. Contacts copied from other apps may start with an invisible mark."""
    return bool(re.match(r"[^\d+]*(\+|00)", raw))


def mobile(raw: str) -> str | None:
    """A Brazilian mobile number as 55 + area code + 9 digits, or None. The site has the same rules in web/lib/phone.ts."""
    digits = "".join(c for c in raw if c.isdigit())
    d = digits.removeprefix("00")
    if _coded(raw) and d.startswith("55"):
        d = d[2:]
    while len(d) > 11 and d.startswith("55"):  # +55 typed over a number that already had it
        d = d[2:]
    d = d.removeprefix("0")
    if len(digits) > len(d) + 1 and re.fullmatch(r"[1-9]{2}[6-9]\d{7}", d):  # with +55, but as WhatsApp shows it: without the ninth digit
        d = f"{d[:2]}9{d[2:]}"
    return f"55{d}" if re.fullmatch(r"[1-9]{2}9\d{8}", d) else None


def anywhere(raw: str) -> str | None:
    """Someone who will write first can be from any country, if the number says which one: +1 415 555 0123."""
    d = "".join(c for c in raw if c.isdigit()).removeprefix("00")
    if _coded(raw) and not d.startswith("55"):
        return d if re.fullmatch(r"[1-9]\d{7,14}", d) else None
    return mobile(raw)


def _spellings(phone: str) -> tuple[str, str]:
    """WhatsApp still knows many Brazilian numbers without the ninth digit."""
    return phone, phone[:4] + phone[5:] if phone.startswith("55") else phone


def closed(n: "Core", phone: str) -> bool:
    return bool(n.cfg.allowed_phones) and not n.cfg.allowed_phones.intersection(_spellings(phone))


async def invite(n: "Core", phone: str) -> Outcome:
    spellings = _spellings(phone)
    if closed(n, phone):
        return "closed"
    reader = n.db.one("SELECT * FROM readers WHERE phone IN (?,?)", *spellings)
    language.use(reader["language"] if reader else language.initial(phone))
    if reader and not reader["active"]:
        return "write"  # they said it was not them: only they can undo it, by writing
    in_window = bool(reader and n.db.window_open(reader["id"]))
    if not in_window and not n.cfg.template_welcome:
        return "write"
    day = n.today()
    key = f"invite:{day}:{phone}"
    if n.db.one("SELECT COUNT(*) c FROM events WHERE key LIKE ?", f"invite:{day}:%")["c"] >= n.cfg.daily_invitations:
        log.warning("daily limit of invitations reached")
        return "write"
    if not n.db.run("INSERT OR IGNORE INTO events(key,at) VALUES(?,?)", key, iso(now())).rowcount:
        return "sent"
    try:
        if in_window:
            await (onboarding.start(n, reader) if onboarding.waiting(n, reader["id"]) else n.tell(reader, tr(*ALREADY)))
            return "sent"
        r = await n.whatsapp.template_text(phone, n.cfg.template_welcome, [], *(id_ for id_, _ in INVITATION_BUTTONS))
    except httpx.HTTPError as ex:
        log.warning("invitation not sent: %s", type(ex).__name__)
        n.db.run("DELETE FROM events WHERE key=?", key)
        return "write"
    if not reader:
        # their answer will come from this id, not always the number they typed
        contact = (r.get("contacts") or [{}])[0].get("wa_id")
        reader, _ = n.db.reader(contact or phone)
    n.db.say(reader["id"], "nino", tr(*INVITATION))
    return "sent"
