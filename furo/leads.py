"""What a person told the site before they wrote on WhatsApp, and how we recognize them when they do.

The message the site writes for them carries a code nobody sees, made of zero-width characters: wa.me forwards nothing but
the text, so a UTM in the link would be lost. The code finds the person even when they write from another number. Without
it, the number they typed does.
"""
from __future__ import annotations

import re
import secrets
from datetime import timedelta

from .db import Database, iso, now

_MARKS = "\u200b\u200c\u200d\u2060"  # two bits each
_LENGTH = 32  # 64 bits: nobody guesses the code of someone else
_SEAL = re.compile(f"[{_MARKS}]{{{_LENGTH}}}")
DAYS = 30


def save(db: Database, phone: str, about: str, language: str = "en") -> str:
    """Returns the invisible code to put in the message."""
    seal = "".join(secrets.choice(_MARKS) for _ in range(_LENGTH))
    db.run("INSERT INTO leads(seal,phone,about,language,at) VALUES(?,?,?,?,?)", seal, phone, about, language, iso(now()))
    return seal


def unseal(text: str) -> tuple[str, str]:
    """The code, or an empty string, and the text as the person sees it."""
    m = _SEAL.search(text)
    return (m[0], text[:m.start()] + text[m.end():]) if m else ("", text)


def _spellings(phone: str) -> tuple[str, str]:
    """WhatsApp knows many Brazilian numbers without the ninth digit. The site always saves it."""
    return phone, f"{phone[:4]}9{phone[4:]}" if phone.startswith("55") and len(phone) == 12 else phone


def find(db: Database, phone: str, seal: str) -> dict | None:
    since = iso(now() - timedelta(days=DAYS))
    return (db.one("SELECT * FROM leads WHERE seal=? AND at>?", seal, since) if seal else None) or \
        db.one("SELECT * FROM leads WHERE phone IN (?,?) AND at>? ORDER BY at DESC, rowid DESC LIMIT 1", *_spellings(phone), since)


def forget(db: Database, phone: str, lead: dict | None = None) -> None:
    """Each one is used once. What it said already lives in the conversation and in the memory."""
    db.run("DELETE FROM leads WHERE phone IN (?,?) OR seal=?", *_spellings(phone), lead["seal"] if lead else "")
