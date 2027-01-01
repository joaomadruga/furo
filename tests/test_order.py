"""Messages arrive in the order nino wrote them, and the stories always go together."""
import asyncio
import json

import httpx
import pytest

from nino import whatsapp
from nino.flows import edition
from nino.whatsapp import CAROUSEL_BODY_LIMIT, WhatsApp


class Kapso:
    """A message leaves only after `slow` checks."""
    def __init__(self, slow=2, broken=False):
        self.log, self.slow, self.broken, self.checks = [], slow, broken, 0

    def __call__(self, r):
        if r.method == "POST":
            b = json.loads(r.content)
            self.log.append(b.get("type") or "read")
            self.checks = 0
            return httpx.Response(200, json={"messages": [{"id": f"m{len(self.log)}"}]} if "to" in b else {})
        self.checks += 1
        self.asked = True
        if self.broken:
            return httpx.Response(500)
        out = self.checks > self.slow
        if out:
            self.log.append("left " + r.url.path.rsplit("/", 1)[1])
        return httpx.Response(200, json={"kapso": {"statuses": [{"status": "sent"}] if out else []}})


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(whatsapp, "CHECK_EVERY", .001)


async def test_the_buttons_wait_for_the_cards_to_leave(cfg):
    k = Kapso()
    async with httpx.AsyncClient(transport=httpx.MockTransport(k)) as h:
        w = WhatsApp(cfg, h)
        await asyncio.gather(w.image("55", "https://x/a.jpg", "a"), w.buttons("55", "ouvir?", [("a", "Ouvir")]), w.text("55", "fim"))
        assert k.log == ["image", "left m1", "interactive", "left m3", "text"]
        await w.mark_read("x")
        await w.text("66", "another person waits for nobody")
        assert k.log[5:] == ["read", "text"]


async def test_an_unknown_status_delays_but_never_loses_the_message(cfg, monkeypatch):
    monkeypatch.setattr(whatsapp, "PATIENCE", .03)
    k = Kapso(broken=True)
    async with httpx.AsyncClient(transport=httpx.MockTransport(k)) as h:
        w = WhatsApp(cfg, h)
        await w.text("55", "a")
        await w.text("55", "b")
    assert k.log == ["text", "text"] and k.asked


async def test_one_letter_too_many_does_not_send_the_stories_apart(n):
    long = {"story": "a", "token": "t", "image": "a.jpg", "headline": "Califórnia exigirá aviso sobre demissões por IA", "summary": "palavra " * 13 + "fim."}
    short = {**long, "story": "b", "summary": "Curta."}
    long["summary"] = (long["summary"] + "umapalavracomprida")[:161 - len(f"*{long['headline']}*\n")]
    assert len(f"*{long['headline']}*\n{long['summary']}") == 161
    await edition._send_news_cards(n, "55", [long, short], "e", "t")
    (kind, (_, cards), _), = n.whatsapp.sent
    assert kind == "carousel" and len(cards) == 2 and cards[1]["text"].endswith("Curta.")
    assert len(cards[0]["text"]) <= CAROUSEL_BODY_LIMIT and cards[0]["text"].endswith("…") and cards[0]["text"].startswith(f"*{long['headline']}*\n")
