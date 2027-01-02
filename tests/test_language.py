"""The reader's language: English by default, one tap to change, and every agent obeys."""
import re
import sqlite3

import pytest
import test_flows
from test_flows import reader, says

from nino import language
from nino.db import Database
from nino.flows import onboarding

ACCENTS = re.compile("[ãõçáéíóúâêô]", re.I)


@pytest.fixture(autouse=True)
def _english(_portuguese, monkeypatch):
    monkeypatch.setattr("nino.language.DEFAULT", "en")
    monkeypatch.setattr(test_flows, "PHONE", "12125550123")


def texts(n):
    """Everything sent, without what the fake LLM wrote and the name of the other language."""
    return str(n.whatsapp.sent).replace("Português", "")


async def test_english_by_default_and_one_tap_to_portuguese(n, drain):
    says(n, "hi")
    await drain(n)
    assert reader(n)["language"] == "en" and not ACCENTS.search(texts(n))
    hello = n.whatsapp.sent[1]
    assert hello[1][1] == [("lang:pt", "Português")] and "dive deeper" in hello[1][0]
    says(n, "Português", "button", button="lang:pt")
    await drain(n)
    assert reader(n)["language"] == "pt" and reader(n)["onboarding_status"] == "pending"
    switched, topics = n.whatsapp.sent[-2:]
    assert "português" in switched[1][0] and switched[1][1] == [("lang:en", "English")]
    assert topics[1][1] == "Escolher tema"


async def test_brazilian_number_starts_in_portuguese(n):
    assert n.db.reader("5583999990000")[0]["language"] == "pt"


async def test_whole_welcome_in_english(n, drain):
    await test_flows.onboard(n, drain)
    assert "Pick a topic" in n.whatsapp.sent[2][1]
    assert "news about science" in n.whatsapp.sent[3][1][0]
    assert "which one is fake" in n.whatsapp.sent[4][1][0]
    assert n.whatsapp.sent[5][1][0] == "*Your news today.*\n\nBecause you follow Science."
    assert n.whatsapp.sent[5][1][1][0]["button"] == "See more"
    assert n.whatsapp.sent[6][1][0] == "Rather listen? Tap one."


async def test_switch_after_the_welcome_by_text(n, drain):
    says(n, "hi")
    await drain(n)
    n.db.run("UPDATE readers SET onboarding_status='done'")
    n.whatsapp.sent.clear()
    says(n, "Português")
    await drain(n)
    assert reader(n)["language"] == "pt" and n.whatsapp.kinds() == ["buttons"]
    says(n, "?", "button", button="old")
    await drain(n)
    assert "Esse botão" in n.whatsapp.sent[-1][1][0]


def test_every_agent_gets_the_rule():
    for code, name in language.NAMES.items():
        with language.using(code):
            assert f"OUTPUT LANGUAGE: {name}" in language.prompt("x")
    assert all(len(t) <= 20 for t in language.LABELS.values())


def test_pairs_have_both_languages():
    pairs = [v for k, v in vars(onboarding).items() if k.isupper() and isinstance(v, tuple)]
    assert len(pairs) >= 10 and all(len(p) == 2 and p[0] != p[1] for p in pairs)


def test_readers_from_before_keep_portuguese(tmp_path):
    f = tmp_path / "old.db"
    c = sqlite3.connect(f)
    c.executescript("""CREATE TABLE readers(phone TEXT PRIMARY KEY, id TEXT, name TEXT, active INTEGER DEFAULT 1, last_incoming TEXT, created TEXT, onboarding_status TEXT DEFAULT 'done');
        INSERT INTO readers(phone,id,created) VALUES('1','a','2026');
        CREATE TABLE podcasts(id TEXT PRIMARY KEY, url TEXT NOT NULL, format TEXT NOT NULL, data TEXT NOT NULL, audio TEXT, seconds INTEGER, created TEXT NOT NULL, UNIQUE(url, format));
        INSERT INTO podcasts VALUES('p','u','news','{}',NULL,NULL,'2026');""")
    c.close()
    for _ in range(2):  # opening it again changes nothing
        db = Database(f)
        assert db.by_id("a")["language"] == "pt" and db.one("SELECT language FROM podcasts")["language"] == "pt"
    db.run("INSERT INTO podcasts(id,url,format,language,data,created) VALUES('q','u','news','en','{}','2026')")
    assert db.reader("2")[0]["language"] == "en"
