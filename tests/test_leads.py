"""The site hears what the person wants. WhatsApp recognizes them, from any number, and asks nothing again."""
import sqlite3

import httpx
import pytest
from conftest import FakeEars, FakeLLM, FakeWeb, FakeWhatsApp
from fastapi.testclient import TestClient

from nino import leads
from nino import schemas as S
from nino.app import create_app
from nino.db import Database
from nino.transcribe import Whisper
from nino.whatsapp import Incoming

AUTH = {"authorization": "Bearer site"}
TYPED, OTHER = "5583999990000", "5511988887777"
ABOUT = "sou de recife e quero saber de energia solar"
HELLO = "oi, nino!{} te contei no site o que quero acompanhar."


def writes(n, phone, text, id_="a", **k):
    n.receive(Incoming(phone=phone, id=id_, kind=k.pop("kind", "text"), text=text, **k), id_)


def heard(n):
    return [u for _, kind, u in n.host.llm.requests if kind == "HostTurn"]


@pytest.mark.parametrize("phone,sealed", [(OTHER, True), (TYPED, True), (TYPED, False), ("558399990000", False)])
async def test_whoever_spoke_on_the_site_skips_the_questions(n, drain, phone, sealed):
    seal = leads.save(n.db, TYPED, ABOUT, "pt")
    writes(n, phone, HELLO.format(seal if sealed else ""))
    await drain(n)
    r = n.db.one("SELECT * FROM readers")
    assert r["phone"] == phone and r["onboarding_status"] == "done"
    assert "topic_list" not in n.whatsapp.kinds() and ABOUT in heard(n)[0]
    texts = [a[0] for k, a, _ in n.whatsapp.sent if k == "text"]
    assert "no site" in texts[0] and "espaço" in texts[1]  # what the fake host understood
    said = " ".join(m["text"] for m in n.db.conversation(r["id"], 50))
    assert ABOUT in said and not leads.unseal(said)[0]  # the agent knows what was said; the code never reaches it
    assert n.db.one("SELECT 1 FROM tasks WHERE kind='edition'")
    kept = n.db.one("SELECT * FROM leads")
    assert kept["about"] == ABOUT and kept["used"] and not leads.find(n.db, TYPED, seal)  # it stays saved, and is not heard twice


async def test_the_language_of_the_site_wins(n, drain):
    abroad = "14155550123"
    for i, (phone, language, hint) in enumerate([(TYPED, "en", True), (OTHER, "pt", False), (abroad, "en", False)]):
        n.whatsapp.sent.clear()
        writes(n, phone, HELLO.format(leads.save(n.db, phone, ABOUT, language)), str(i))
        await drain(n)
        first = next(a[0] for k, a, _ in n.whatsapp.sent if k == "text")
        assert n.db.one("SELECT language FROM readers WHERE phone=?", phone)["language"] == language
        assert ("on the site" in first) == (language == "en") and ("em português" in first) == hint


async def test_strangers_get_the_usual_welcome(n, drain):
    leads.save(n.db, TYPED, ABOUT, "pt")
    writes(n, OTHER, HELLO.format(""))
    await drain(n)
    assert "topic_list" in n.whatsapp.kinds() and not heard(n) and n.db.one("SELECT 1 FROM leads")


async def test_the_answer_to_the_invitation_also_skips_and_a_no_erases(n, drain):
    leads.save(n.db, TYPED, ABOUT, "pt")
    writes(n, TYPED, "Vamos", kind="button", button="hi:start")
    await drain(n)
    assert ABOUT in heard(n)[0] and "topic_list" not in n.whatsapp.kinds()
    leads.save(n.db, TYPED, ABOUT, "pt")
    writes(n, TYPED, "Não fui eu", "b", kind="button", button="hi:no")
    await drain(n)
    assert not n.db.one("SELECT 1 FROM leads")


async def test_a_forwarded_message_is_checked_first(n, drain):
    leads.save(n.db, TYPED, ABOUT, "pt")
    writes(n, TYPED, "O WhatsApp vai cobrar de quem não encaminhar", forwarded=True)
    n.whatsapp.sent.clear()
    await n.execute(n.db.take())
    assert n.db.one("SELECT 1 FROM tasks WHERE kind='check_claim'") and n.db.one("SELECT 1 FROM leads")


async def test_old_readers_can_speak_again(n, drain):
    r, _ = n.db.reader(TYPED)
    n.db.run("UPDATE readers SET onboarding_status='done'")
    writes(n, TYPED, HELLO.format(leads.save(n.db, TYPED, ABOUT, "pt")))
    await drain(n)
    assert n.whatsapp.kinds() == ["text"] and n.db.one("SELECT level FROM preferences WHERE reader=?", r["id"])["level"] == "more"


async def test_leads_never_expire(n):
    seal = leads.save(n.db, TYPED, ABOUT, "pt")
    n.db.run("UPDATE leads SET at='2020-01-01T00:00:00'")
    n.db.cleanup()
    assert leads.find(n.db, OTHER, seal)["about"] == leads.find(n.db, TYPED, "")["about"] == ABOUT


def test_a_database_from_before_keeps_its_leads(tmp_path):
    old = sqlite3.connect(tmp_path / "a.db")
    old.execute("CREATE TABLE leads(seal TEXT PRIMARY KEY, phone TEXT NOT NULL, about TEXT NOT NULL, language TEXT NOT NULL, at TEXT NOT NULL)")
    old.execute("INSERT INTO leads VALUES('s',?,?,'pt','2026-01-01T00:00:00')", (TYPED, ABOUT))
    old.commit()
    assert leads.find(Database(tmp_path / "a.db"), TYPED, "")["about"] == ABOUT


@pytest.fixture
def cli(cfg):
    cfg.site_secret, cfg.whatsapp_number = "site", "+55 11 9999"
    with TestClient(create_app(cfg, llm=FakeLLM(), web=FakeWeb(), whatsapp=FakeWhatsApp(), ears=FakeEars())) as c:
        yield c


def test_site_api(cli, cfg):
    def lead(phone="(83) 99999-0000", about=ABOUT, source="1", **k):
        return cli.post("/api/signup/lead", json={"phone": phone, "about": about, "source": source}, **({"headers": AUTH} | k))
    assert lead(headers={}).status_code == 401 and lead(phone="123").status_code == lead(about="  ").status_code == 422
    d = lead().json()
    assert d["whatsapp"] == "55119999"  # the site opens the number the server uses
    assert d["status"] == "saved" and not d["can_invite"] and leads.unseal(HELLO.format(d["seal"])) == (d["seal"], HELLO.format(""))
    assert [lead(source="2").status_code for _ in range(11)] == [200] * 10 + [429]
    cfg.template_welcome = "hello"
    assert [lead(p, source="4").json().get("can_invite") for p in ("83 99999-0000", "+55 83 99999-0000", "+1 (415) 555-0123")] == [True, True, False]
    assert cli.app.state.n.db.one("SELECT 1 FROM leads WHERE phone='14155550123'") and lead("+123", source="4").status_code == 422
    cfg.__dict__["allowed_phones"] = {"5511"}
    assert lead(source="3").json() == {"status": "closed"}

    def voice(kind="audio/webm;codecs=opus", body=b"x", source="1", **k):
        return cli.post(f"/api/signup/voice?source={source}", content=body, headers={**AUTH, "content-type": kind}, **k)
    assert voice().json() == {"text": FakeEars.text} and voice("text/html").status_code == 415 and voice(body=b"x" * 4_000_001).status_code == 413
    cli.post("/api/signup/voice?language=pt&source=8", content=b"x", headers={**AUTH, "content-type": "audio/webm"})
    assert cli.app.state.n.ears.languages[-2:] == ["en", "pt"]
    cfg.daily_voice_notes = 1
    assert voice(source="9").status_code == 429


async def test_whisper_drops_made_up_sentences_and_hands_over_when_it_is_gone(cfg):
    asked, gone = [], False
    seg = lambda t, silence, sure: {"text": t, "no_speech_prob": silence, "avg_logprob": sure}

    def answer(r):
        asked.append(r.content)
        if b"whisper-1" in r.content:
            return httpx.Response(404) if gone else httpx.Response(200, json={"text": "", "segments": [seg(" Quero ler sobre o Pix.", .1, -.2), seg(" Legendas pela comunidade", .9, -1.4)]})
        return httpx.Response(200, json={"text": "Quero ler sobre o Pix. "})
    cfg.openai_api_key = "k"
    ears = Whisper(cfg, httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    assert await ears.hear(b"audio", "audio/mp4") == "Quero ler sobre o Pix."
    assert len(asked) == 1 and b'filename="voice.mp4"' in asked[0] and b'name="language"' not in asked[0]
    await ears.hear(b"audio", "audio/mp4", "pt")
    assert b'name="language"' in asked[-1]
    gone = True
    assert await ears.hear(b"audio", "audio/mp4") == "Quero ler sobre o Pix."
    assert b"gpt-transcribe" in asked[-1] and b'name="languages[]"' in asked[-1] and b'name="language"\r' not in asked[-1]
