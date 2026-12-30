import hashlib
import hmac
import json
import time

import httpx
import pytest
from conftest import FakeLLM, FakeWeb, FakeWhatsApp
from fastapi.testclient import TestClient

from nino.app import create_app
from nino.cli import template_bodies
from nino.config import Config
from nino.db import Database
from nino.flows.group import CALLED
from nino.language import using
from nino.news import News, quote_exists
from nino.whatsapp import WhatsApp, parse_event


def event(id_="wamid.1", **m):
    return {"message": {"id": id_, "from": "5583999990000", "type": "text", "text": {"body": "hi"}, "kapso": {"direction": "inbound"}, **m},
            "conversation": {"contact_name": "Ana"}, "phone_number_id": "1"}


@pytest.fixture
def cli(cfg):
    whatsapp = FakeWhatsApp()
    with TestClient(create_app(cfg, llm=FakeLLM(), web=FakeWeb(), whatsapp=whatsapp)) as c:
        c.whatsapp = whatsapp
        yield c


def post_event(cli, d, secret="s", **h):
    b = json.dumps(d).encode()
    return cli.post("/webhook", content=b, headers={"x-webhook-signature": hmac.new(secret.encode(), b, hashlib.sha256).hexdigest(),
                                                    "x-webhook-event": "whatsapp.message.received", **h})


def test_signed_webhook_end_to_end(cli):
    assert post_event(cli, event(), "errado").status_code == 401
    assert cli.post("/webhook", content=b"{}").status_code == 401
    assert post_event(cli, event()).json()["added"] == 1
    assert post_event(cli, event()).json()["added"] == 0
    for _ in range(50):
        if len(cli.whatsapp.sent) == 3:
            break
        time.sleep(0.1)
    assert cli.whatsapp.kinds() == ["sticker", "buttons", "topic_list"]


def test_batch_and_ignored_events(cli):
    assert post_event(cli, {"batch": True, "data": [event("a"), event("b")]}, **{"x-idempotency-key": "l"}).json()["added"] == 2
    assert "added" not in post_event(cli, event("c"), **{"x-webhook-event": "whatsapp.message.sent"}).json()
    assert post_event(cli, event("d", kapso={"direction": "outbound"})).json()["added"] == 0


def test_tick_and_media_are_protected(cli, cfg):
    assert cli.post("/tick").status_code == 401
    assert cli.post("/tick", headers={"authorization": "Bearer t"}).status_code == 202
    assert cli.get("/media/..%2Fnino.db").status_code == 404
    assert cli.get("/media/nino.db").status_code == 404
    cfg.media.mkdir(exist_ok=True)
    (cfg.media / ("a" * 32 + ".png")).write_bytes(b"x")
    (cfg.media / ("b" * 32 + ".jpg")).write_bytes(b"x")
    assert cli.get("/media/" + "b" * 32 + ".jpg").headers["content-type"] == "image/jpeg"
    assert cli.get("/media/" + "a" * 32 + ".png").headers["content-type"] == "image/png"


def test_incoming_formats():
    b = parse_event(event(type="interactive", interactive={"type": "button_reply", "button_reply": {"id": "game:x:1", "title": "B"}}))
    assert (b.kind, b.button) == ("button", "game:x:1")
    t = parse_event(event(type="button", button={"payload": "open:x", "text": "Ver"}))
    assert (t.kind, t.button) == ("button", "open:x")
    assert parse_event(event(context={"forwarded": True})).forwarded
    a = event(type="audio")
    a["message"]["kapso"]["transcript"] = {"text": "resmungo", "confidence": 0.2}
    assert parse_event(a).text == ""


async def test_carousel_uses_meta_format():
    seen = []

    def h(req):
        seen.append(req)
        return httpx.Response(200, json={})
    async with httpx.AsyncClient(transport=httpx.MockTransport(h)) as c:
        z = WhatsApp(Config(_env_file=None, kapso_api_key="k", kapso_phone_number_id="9"), c)
        await z.carousel("55", "hi", [{"image": f"https://x/{i}", "id": f"i{i}", "button": "A falsa é a A"} for i in range(3)])
        with pytest.raises(ValueError):
            await z.buttons("55", "hi", [("a", "um título comprido demais para o botão")])
    d = json.loads(seen[0].content)
    assert str(seen[0].url) == "https://api.kapso.ai/meta/whatsapp/v24.0/9/messages" and seen[0].headers["x-api-key"] == "k"
    card = d["interactive"]["action"]["cards"][1]
    assert card["card_index"] == 1 and card["type"] == "cta_url"
    assert card["action"]["buttons"] == [{"type": "quick_reply", "quick_reply": {"id": "i1", "title": "A falsa é a A"}}]


async def test_link_cards_use_meta_format():
    seen = []

    def h(req):
        seen.append(json.loads(req.content)["interactive"])
        return httpx.Response(200, json={})
    async with httpx.AsyncClient(transport=httpx.MockTransport(h)) as c:
        z = WhatsApp(Config(_env_file=None, kapso_api_key="k", kapso_phone_number_id="9"), c)
        await z.carousel("55", "hi", [{"image": "https://x/i", "url": f"https://s/n/{i}", "button": "Ler notícia", "text": "t"} for i in range(2)])
        await z.link("55", "hi", "Ler notícia", "https://s/n/1", "https://x/i")
    action = {"name": "cta_url", "parameters": {"display_text": "Ler notícia", "url": "https://s/n/1"}}
    assert seen[0]["action"]["cards"][1]["action"] == action and seen[0]["action"]["cards"][1]["type"] == "cta_url"
    assert seen[1]["type"] == "cta_url" and seen[1]["action"] == action


async def test_news_url_template_uses_each_locale_and_token():
    templates = [t for t in template_bodies(None, "https://site.test/") if t["name"] == "nino_news_url"]
    assert [(t["language"], t["components"][1]["buttons"][0]["text"]) for t in templates] == [
        ("en_US", "See more"), ("pt_BR", "Ver mais"),
    ]
    assert all(t["components"][1]["buttons"][0]["url"] == "https://site.test/n/{{1}}" for t in templates)
    sent = []

    def handle(request):
        sent.append(json.loads(request.content)["template"])
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        whatsapp = WhatsApp(Config(_env_file=None), http)
        for language in ("en", "pt"):
            with using(language):
                await whatsapp.template_link("55", "nino_news_url", ["Headline", "Summary"], "story-token")
    assert [t["language"]["code"] for t in sent] == ["en_US", "pt_BR"]
    assert all(t["components"] == [
        {"type": "body", "parameters": [{"type": "text", "text": "Headline"}, {"type": "text", "text": "Summary"}]},
        {"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": "story-token"}]},
    ] for t in sent)


async def test_firecrawl():
    def h(req):
        d = json.loads(req.content)
        assert d["tbs"] == "qdr:d" and d["sources"] == ["news"] and req.headers["authorization"] == "Bearer k"
        return httpx.Response(200, json={"success": True, "data": {"news": [{"url": "https://a", "title": "T", "snippet": "S", "date": "2 hours ago"}]}})
    async with httpx.AsyncClient(transport=httpx.MockTransport(h)) as c:
        r = await News(Config(_env_file=None, firecrawl_api_key="k"), c).search("x")
    assert r[0].date == "2 hours ago"


def test_quote():
    assert quote_exists("vai abrir o “código” do [robô](http://x)", "Ela vai abrir o código do robô hoje")
    assert not quote_exists("vai fechar o código do robô", "Ela vai abrir o código do robô hoje")
    assert not quote_exists("código", "código")


def test_only_new_messages_to_our_number_count(cli, cfg):
    cfg.kapso_phone_number_id = "1"
    for n, origin in enumerate(("business_app", "history_sync")):
        assert post_event(cli, event(f"old.{n}", kapso={"direction": "inbound", "origin": origin})).json()["added"] == 0
    assert post_event(cli, {**event("wamid.other"), "phone_number_id": "2"}).json()["added"] == 0
    assert post_event(cli, event("wamid.ours")).json()["added"] == 1


async def test_native_topic_list_and_reply(cfg):
    sent = []

    async def post(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(post)) as client:
        await WhatsApp(cfg, client).topic_list("55", "temas?", "Escolher tema", [("hi:topic:ai", "IA")])
    interactive = sent[0]["interactive"]
    assert interactive["type"] == "list"
    row = interactive["action"]["sections"][0]["rows"][0]
    assert row == {"id": "hi:topic:ai", "title": "IA"}
    incoming = parse_event(event(type="interactive", interactive={"type": "list_reply", "list_reply": row}))
    assert (incoming.kind, incoming.button, incoming.text) == ("button", "hi:topic:ai", "IA")


def test_data_from_when_the_product_was_called_furo(tmp_path):
    cfg = Config(_env_file=None, data_dir=tmp_path)
    assert cfg.db.name == "nino.db"
    old = tmp_path / "furo.db"
    db = Database(old)
    assert cfg.db == old  # an existing database keeps its file
    db.run("INSERT INTO messages(reader,role,text,at) VALUES('r','furo','oi','2026')")
    db.run("INSERT INTO group_messages(grp,sender,name,text,at) VALUES('g','furo','nino','oi','2026')")
    db = Database(old)
    assert db.one("SELECT role FROM messages")["role"] == "nino" and db.one("SELECT sender FROM group_messages")["sender"] == "nino"
    assert CALLED.search("furo, é verdade?") and CALLED.search("Nino, é verdade?")
