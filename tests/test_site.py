import json
import time

import httpx
import pytest
from conftest import FakeLLM, FakeWeb, FakeWhatsApp
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from test_agent import ScriptedModel, call
from test_flows import onboard, reader, says

from nino import interest, schemas, stories
from nino.flows import edition
from nino.app import create_app
from nino.flows import signup
from nino.whatsapp import Incoming

AUTH = {"authorization": "Bearer site"}


def visit(n, s, **k):
    stories.record_visit(n.db, s["id"], k.pop("visit", "visit-0001"), {"active": 30, "scroll": 100, "finished": True, "source": False, "back": False, **k})


async def test_cards_open_our_page_and_one_tap_keeps_the_window(n, drain):
    n.cfg.site_url = "https://site.test/"
    await onboard(n, drain)
    assert n.whatsapp.kinds()[-2:] == ["carousel", "buttons"]
    cards, rows = n.whatsapp.sent[-2][1][1], n.db.all("SELECT * FROM stories ORDER BY position")
    assert [(c["button"], c["url"]) for c in cards] == [("Ver mais", f"https://site.test/n/{s['token']}") for s in rows]
    assert [key for key, _ in n.whatsapp.sent[-1][1][1]] == [f"listen:{s['id']}" for s in rows]
    for card, s in zip(cards, rows, strict=True):
        data = json.loads(s["data"])
        assert card["text"] == f"*{data['headline']}*\n{data['summary']}" and s["sent"]
    says(n, f"ouvir: {rows[0]['token']}")
    await drain(n)
    assert n.whatsapp.sent[-1][1][1][0][0] == f"listen:news:{rows[0]['id']}"
    says(n, "Ler notícia", "button", button=f"read:{rows[0]['id']}")
    await drain(n)
    assert n.whatsapp.sent[-1][0] == "link" and n.whatsapp.sent[-1][1][2] == f"https://site.test/n/{rows[0]['token']}"
    says(n, "Polvos", "button", button=f"like:{rows[1]['id']}")
    await drain(n)
    assert "*animais*" in n.whatsapp.sent[-1][1][0]
    assert {i.name: i.level for i in interest.of(n.db, reader(n)["id"])}["animais"] == "more"


async def test_news_fallback_retries_only_unsent_stories(n, drain, monkeypatch):
    await onboard(n, drain)
    r = reader(n)
    issue = n.db.one("SELECT id FROM editions WHERE reader=?", r["id"])["id"]
    n.db.run("UPDATE editions SET status='making' WHERE id=?", issue)
    n.db.run("UPDATE stories SET sent=NULL WHERE edition=?", issue)
    n.whatsapp.sent.clear()
    link = n.whatsapp.link

    async def refuse_carousel(*args):
        request = httpx.Request("POST", "https://wa.test")
        raise httpx.HTTPStatusError("refused", request=request, response=httpx.Response(400))

    async def fail_second(*args):
        if n.whatsapp.sent:
            raise httpx.ConnectError("offline")
        return await link(*args)

    monkeypatch.setattr(n.whatsapp, "carousel", refuse_carousel)
    monkeypatch.setattr(n.whatsapp, "link", fail_second)
    with pytest.raises(httpx.ConnectError):
        await edition.send_news(n, r, issue)
    assert len(n.db.all("SELECT id FROM stories WHERE sent IS NOT NULL")) == 1
    monkeypatch.setattr(n.whatsapp, "link", link)
    await edition.send_news(n, r, issue)
    links = [args for kind, args, _ in n.whatsapp.sent if kind == "link"]
    assert len(links) == 2 and links[0][2] != links[1][2]
    assert all("\n" in body and "http" not in body for body, *_ in links)
    assert n.db.one("SELECT status FROM editions WHERE id=?", issue)["status"] == "sent"


async def test_editorial_check_includes_headings_and_skips_quiz_for_sensitive_news(n, monkeypatch):
    original = (await n.writer.news([], "")).items[0].model_dump()
    source = schemas.Source(url="https://site.test/report", outlet="Veículo", title="A Lumen anunciou uma mudança", excerpts=[])
    with pytest.raises(ValueError, match="section_headings"):
        schemas.NewsItem.model_validate({**original, "section_headings": ["O que muda?"]})
    attempts = []

    async def draft(*args):
        heading = "A regra já vale" if not attempts else "Quando a regra passa a valer?"
        attempts.append(args[2])
        return schemas.News(items=[schemas.NewsItem.model_validate({
            **original, "section_headings": [None, heading], "heavy": True,
        })])

    async def check(text, _):
        if "A regra já vale" in text:
            return schemas.Check(result="silent", reason="A fonte não informa que a regra já vale.")
        assert "Quando a regra passa a valer?" in text
        return schemas.Check(result="supports", reason="A regra ainda vai entrar em vigor.")

    monkeypatch.setattr(n.writer, "news", draft)
    monkeypatch.setattr(n.checker, "check", check)
    [(item, _)] = await edition._write_news(n, [source], "", [], set())
    assert len(attempts) == 2 and "não informa" in attempts[1]
    assert item.quiz and await edition._quiz(n, item, source) is None


async def test_received_stories_become_files_the_agent_can_grep(n, drain):
    await onboard(n, drain)
    id_ = reader(n)["id"]
    s = stories.activity(n.db, id_)[0]
    visit(n, s)
    m = ScriptedModel(seen=[], messages=iter([call("grep", pattern="abrir o código", path="/memories/stories"),
                                              call("read_file", file_path="/memories" + interest.path(s)),
                                              call("set_interest", subject="futebol", level="avoid"), AIMessage("Vale para universidades.")]))
    n.llm.chat = lambda role, max_tokens=0: m
    says(n, "me explica a do robô")
    await drain(n)
    assert n.whatsapp.sent[-1][1][0] == "Vale para universidades."
    assert "leu até o fim" in str(m.seen[0][0].content)  # interests.md is always in context
    results = {x.name: str(x.content) for x in m.seen[-1] if x.type == "tool"}
    assert "lumen" in results["grep"] and "Fatos e citações" in results["read_file"]
    after = stories.activity(n.db, id_)
    assert [x["asked"] for x in after] == [1, 0]
    assert "- evitar: futebol" in interest.briefing(interest.of(n.db, id_))
    n.db.run("INSERT INTO stories SELECT 'unsent','t',reader,edition,9,day,topic,tags,data,NULL,0,0,NULL,NULL,created FROM stories LIMIT 1")
    assert len(stories.activity(n.db, id_)) == 2  # only what was received


def story(edition, tag, **k):
    from nino.db import iso, now
    return {"topic": "tecnologia", "tags": [tag], "sent": iso(now()), "edition": edition, "feedback": None, "feedback_at": None, "finished": 0, "asked": 0,
            "quiz": None, "source": 0, "bounced": False, "opens": 0, "edition_opened": False, **k}


def test_interest_levels():
    levels = lambda rows, prefs=(): {i.name: i.level for i in interest.compute(rows, list(prefs))}
    read = dict(opens=1, finished=1, edition_opened=True)
    assert levels([story("1", "chips", **read), story("2", "chips", **read)])["chips"] == "keep"  # two stories are not a habit
    assert levels([story(str(i), "chips", **read) for i in range(3)])["chips"] == "more"
    assert levels([story(str(i), "chips") for i in range(9)])["chips"] == "keep"  # opened nothing: only busy
    assert levels([story(str(i), "chips", edition_opened=True) for i in range(3)])["chips"] == "less"  # never "avoid" on its own
    said = [{"name": "Chips", "level": "avoid", "at": "2026-01-01T00:00:00"}]
    assert levels([story(str(i), "chips", **read) for i in range(9)], said)["chips"] == "avoid"  # reading does not undo a request
    assert levels([story("1", "chips", feedback="more", feedback_at="2026-02-01T00:00:00", opens=1)], said)["chips"] == "more"  # the latest one wins


async def test_avoided_subject_is_never_sent(n, drain):
    await onboard(n, drain)
    id_ = reader(n)["id"]
    interest.prefer(n.db, id_, "Robôs", "avoid")
    n.db.run("DELETE FROM seen")
    n.db.enqueue("edition", id_, {"day": "d2"})
    await drain(n)
    assert [s["data"]["label"] for s in stories.activity(n.db, id_) if s["day"] == "d2"] == ["Polvos"]


async def test_index_keeps_notes_when_news_pile_up(n):
    await n.memory.save_fact_check("r", "x", "o céu é verde", "t", "Falso")
    await n.memory.publish("r", {f"/stories/2026-01-{i:02d}-x.md": ("t", "d") for i in range(1, 29)})
    index = await n.memory.read("r", "/index.md")
    assert "o céu é verde" in index and index.count("/memories/stories/2026") == 15 and "2026-01-28" in index and "use grep" in index


@pytest.fixture
def cli(cfg):
    cfg.site_url, cfg.site_secret, cfg.whatsapp_number = "https://site.test", "site", "+55 11 9999"
    with TestClient(create_app(cfg, llm=FakeLLM(), web=FakeWeb(), whatsapp=FakeWhatsApp())) as c:
        n = c.app.state.n
        r, _ = n.db.reader("5511", "Ana")
        n.db.run("UPDATE readers SET onboarding_status='done', last_incoming='2999' WHERE id=?", r["id"])
        c.portal.call(n.memory.ensure, r["id"])
        n.request_edition(r["id"])
        wait(lambda: n.db.one("SELECT 1 FROM editions WHERE status='sent'"))
        c.reader = r["id"]
        yield c


def wait(f):
    for _ in range(150):
        if r := f():
            return r
        time.sleep(0.1)
    raise AssertionError("timeout")


def test_page_api(cli):
    db = cli.app.state.n.db
    s = stories.activity(db, cli.reader)[0]
    url = f"/api/stories/{s['token']}"
    assert cli.get(url).status_code == 401 and cli.get("/api/stories/nope", headers=AUTH).status_code == 404
    d = cli.get(url, headers=AUTH).json()
    assert d["article"] and d["quiz"]["result"] is None and "correct_index" not in str(d) and len(d["tones"]) == 5 and d["whatsapp"] == "55119999"
    data = s["data"]
    data.pop("section_headings", None)
    db.run("UPDATE stories SET data=? WHERE id=?", json.dumps(data), s["id"])
    assert cli.get(url, headers=AUTH).json()["section_headings"] is None
    data["section_headings"] = ["O que muda?", *([None] * (len(data["article"]) - 1))]
    db.run("UPDATE stories SET data=? WHERE id=?", json.dumps(data), s["id"])
    assert cli.get(url, headers=AUTH).json()["section_headings"] == data["section_headings"]

    v = {"visit": "abcdefgh1", "active": 12, "scroll": 60}
    assert cli.post(f"{url}/visit", json=v, headers=AUTH).status_code == 204
    cli.post(f"{url}/visit", json={**v, "active": 25, "scroll": 100, "finished": True}, headers=AUTH)
    cli.post(f"{url}/visit", json=v, headers=AUTH)  # arrives late: nothing goes back
    a = stories.activity(db, cli.reader)[0]
    assert (a["opens"], a["active"], a["scroll"], a["finished"]) == (1, 25, 100, 1)
    assert cli.post(f"{url}/visit", json={**v, "scroll": 900}, headers=AUTH).status_code == 422

    q = next(x for x in (s["data"]["quiz"], stories.activity(db, cli.reader)[1]["data"]["quiz"]) if x)
    right = q["correct_index"]
    r = cli.post(f"{url}/quiz", json={"choice": right}, headers=AUTH).json()
    assert r["correct"] and r["streak"]["days"] == 1 and r["streak"]["today"] and r["streak"]["week"][-1] == "done"
    again = cli.post(f"{url}/quiz", json={"choice": (right + 1) % 3}, headers=AUTH).json()
    assert again["correct"] and again["streak"]["days"] == 1  # the first answer counts

    assert cli.post(f"{url}/feedback", json={"value": "less"}, headers=AUTH).status_code == 204
    assert cli.get(url, headers=AUTH).json()["feedback"] == "less"
    cli.post(f"{url}/feedback", json={"value": None}, headers=AUTH)
    assert cli.get(url, headers=AUTH).json()["feedback"] is None


def test_challenge_is_made_only_when_opened(cli):
    db = cli.app.state.n.db
    url = f"/api/stories/{stories.activity(db, cli.reader)[0]['token']}"
    db.run("DELETE FROM seen")  # the fake web has only two stories
    assert not db.one("SELECT 1 FROM tasks WHERE kind='challenge'")
    cli.post(f"{url}/visit", json={"visit": "abcdefgh1", "active": 2, "scroll": 10}, headers=AUTH)
    assert not db.one("SELECT 1 FROM tasks WHERE kind='challenge'")  # reading a story does not pay for a game
    assert cli.get(f"{url}/challenge", headers=AUTH).json()["status"] == "making"
    wait(lambda: db.one("SELECT 1 FROM games WHERE kind='challenge'"))
    d = cli.get(f"{url}/challenge", headers=AUTH).json()
    assert d["status"] == "ready" and len(d["headlines"]) == 3 and d["result"] is None and "fake" not in str(d)
    r = cli.post(f"{url}/challenge", json={"choice": 0}, headers=AUTH).json()["result"]
    assert r["items"][r["correct_index"]]["fake"] and r["score"]["played"] == 1


def test_mobile():
    for raw in ("(83) 99999-0000", "+55 83 99999-0000", "083999990000", "5583999990000"):
        assert signup.mobile(raw) == "5583999990000"
    # the ways of writing +55 that used to be refused: without the ninth digit, with a zero, twice, with 00, copied with an invisible mark
    for raw in ("+55 83 9999-0000", "558399990000", "+55 083 99999-0000", "+55 +55 83 99999-0000", "0055 83 99999-0000", "\u202a+55 83 99999-0000\u202c"):
        assert signup.mobile(raw) == signup.anywhere(raw) == "5583999990000"
    assert signup.mobile("+55 55 99999-0000") == signup.mobile("(55) 99999-0000") == "5555999990000"  # 55 is also an area code
    assert signup.anywhere("+1 917 555 0123") == signup.anywhere("001 917 555 0123") == "19175550123"
    for raw in ("", "99999-0000", "+55 99999-0000", "+55 83 3333-0000", "917 555 0123", "(83) 3333-0000", "+1 415 555 0100", "00 99999-0000"):
        assert signup.mobile(raw) is None


async def test_number_left_on_the_site_starts_the_welcome(n, drain):
    phone = "5583999990000"
    assert await signup.invite(n, phone) == "write" and not n.whatsapp.sent  # no template: only they can start
    n.cfg.template_welcome = "nino_welcome"
    assert await signup.invite(n, phone) == "sent" and await signup.invite(n, phone) == "sent"
    assert [(k, a) for k, a, _ in n.whatsapp.sent] == [("template_text", ("nino_welcome", [], "hi:start", "hi:no"))]  # once a day
    assert not n.tick()["editions"]
    n.receive(Incoming(phone=phone, id="a", kind="button", text="Vamos", button="hi:start"), "a")
    await drain(n)
    assert n.whatsapp.sent[-1][0] == "topic_list" and n.db.one("SELECT COUNT(*) c FROM readers")["c"] == 1
    n.receive(Incoming(phone=phone, id="b", kind="button", text="Não fui eu", button="hi:no"), "b")
    await drain(n)
    n.db.run("DELETE FROM events")
    assert await signup.invite(n, phone) == "write"  # whoever said no is never invited again
    n.cfg.daily_invitations = 0
    assert await signup.invite(n, "5583988880000") == "write"


async def test_signup_uses_the_id_whatsapp_knows(n, monkeypatch):
    async def template(*a):
        return {"contacts": [{"wa_id": "558399990000"}]}
    n.cfg.template_welcome = "nino_welcome"
    monkeypatch.setattr(n.whatsapp, "template_text", template, raising=False)
    assert await signup.invite(n, "5583999990000") == "sent"
    assert n.db.one("SELECT phone FROM readers")["phone"] == "558399990000"

    async def refused(*a):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(n.whatsapp, "template_text", refused, raising=False)
    assert await signup.invite(n, "5583988880000") == "write"
    assert not n.db.one("SELECT 1 FROM events WHERE key LIKE '%5583988880000'")  # they can try again
    n.cfg.__dict__["allowed_phones"] = {"5511"}
    assert await signup.invite(n, "5583977770000") == "closed"


def test_signup_api(cli):
    ask = lambda phone, **k: cli.post("/api/signup", json={"phone": phone, "source": "1.1.1.1"}, **k).status_code
    assert ask("83999990000") == 401 and ask("123", headers=AUTH) == 422
    assert [ask("83999990000", headers=AUTH) for _ in range(11)] == [200] * 10 + [429]
