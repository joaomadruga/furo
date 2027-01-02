"""Client for Kapso, which proxies Meta's official API."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import time
from collections import defaultdict
from dataclasses import dataclass, field

import httpx

from . import language
from .config import Config

log = logging.getLogger(__name__)
CAROUSEL_BODY_LIMIT = 160
# A message with pictures takes seconds to leave, and a button sent right after it arrives first. So each message waits for the one before to leave.
CHECK_EVERY, PATIENCE = .6, 10.0  # seconds


@dataclass
class Incoming:
    phone: str
    id: str
    kind: str  # text | button | image | audio | other
    text: str = ""
    button: str = ""
    media: str = ""
    name: str | None = None
    forwarded: bool = False
    extra: dict = field(default_factory=dict)


def signature_ok(body: bytes, signature: str | None, secret: str) -> bool:
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.removeprefix("sha256="))


def parse_event(d: dict) -> Incoming | None:
    """Accepts Kapso's v2 format. Returns None for anything that is not an incoming message."""
    m, conversation = d.get("message") or {}, d.get("conversation") or {}
    k = m.get("kapso") or {}
    # the number also lives in the WhatsApp Business app: what is typed there and its old history are not for nino
    if not m.get("id") or k.get("direction", "inbound") != "inbound" or k.get("origin") in ("business_app", "history_sync"):
        return None
    phone = "".join(c for c in str(m.get("from") or conversation.get("phone_number") or "") if c.isdigit())
    if not phone:
        return None
    ctx = m.get("context") or {}
    e = Incoming(phone=phone, id=m["id"], kind="other", name=conversation.get("contact_name"),
                forwarded=bool(ctx.get("forwarded") or ctx.get("frequently_forwarded")))
    t = m.get("type")
    if t == "text":
        e.kind, e.text = "text", (m.get("text") or {}).get("body", "")
    elif t == "interactive":
        i = m.get("interactive") or {}
        r = i.get(i.get("type", ""), {}) if isinstance(i.get(i.get("type", "")), dict) else {}
        e.kind, e.button, e.text = "button", r.get("id", ""), r.get("title", "")
    elif t == "button":  # tap on a template button
        b = m.get("button") or {}
        e.kind, e.button, e.text = "button", b.get("payload", ""), b.get("text", "")
    elif t == "image":
        e.kind, e.text = "image", (m.get("image") or {}).get("caption") or ""
        e.media = (m.get("media_data") or k.get("media_data") or {}).get("url") or k.get("media_url") or ""
    elif t in ("audio", "voice"):
        e.kind = "audio"
        tr = k.get("transcript") or {}
        if (tr.get("confidence") or 1) >= 0.4:
            e.text = tr.get("text") or ""
    return e


def _buttons(bs: list[tuple[str, str]]) -> list[dict]:
    for _, title in bs:
        if not 1 <= len(title) <= 20:
            raise ValueError(f"button with {len(title)} characters: {title!r}")
    return [{"type": "reply", "reply": {"id": i, "title": t}} for i, t in bs]


def _link(title: str, url: str) -> dict:
    if not 1 <= len(title) <= 20:
        raise ValueError(f"button with {len(title)} characters: {title!r}")
    return {"name": "cta_url", "parameters": {"display_text": title, "url": url}}


class WhatsApp:
    def __init__(self, cfg: Config, http: httpx.AsyncClient):
        self.cfg, self.http = cfg, http
        self._approved: set[tuple[str, str]] = set()
        self._asked_at = 0.0
        self._turn: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._last: dict[str, tuple[str, float]] = {}  # phone: its last message and when it was handed over

    @property
    def _root(self) -> str:
        return f"{self.cfg.kapso_base_url}/meta/whatsapp/{self.cfg.kapso_graph_version}"

    async def _post(self, body: dict) -> dict:
        """Everything goes through here. Messages to the same person leave in the order they were written."""
        phone = body.get("to")
        if not phone:
            return await self._hand_over(body)
        async with self._turn[phone]:
            await self._left(phone)
            r = await self._hand_over(body)
            if id_ := next((m.get("id") for m in r.get("messages") or []), None):
                self._last[phone] = (id_, time.monotonic())
            return r

    async def _left(self, phone: str) -> None:
        """Waits until WhatsApp says the previous message left, or failed. Not until it was delivered: the phone may be off."""
        id_, at = self._last.pop(phone, ("", 0.0))
        while id_ and time.monotonic() - at < PATIENCE:
            try:
                r = await self.http.get(f"{self._root}/{self.cfg.kapso_phone_number_id}/messages/{id_}", timeout=5,
                                        headers={"X-API-Key": self.cfg.kapso_api_key}, params={"fields": "kapso(default,statuses)"})
                if r.is_success and (r.json().get("kapso") or {}).get("statuses"):
                    return
            except (httpx.HTTPError, ValueError) as ex:
                log.info("status of the last message unknown: %s", type(ex).__name__)
            await asyncio.sleep(CHECK_EVERY)
        if id_ and time.monotonic() - at < PATIENCE + 10:
            log.warning("the previous message did not confirm in %d s, going on", PATIENCE)

    async def _hand_over(self, body: dict) -> dict:
        r = await self.http.post(f"{self._root}/{self.cfg.kapso_phone_number_id}/messages", timeout=30,
                                 headers={"X-API-Key": self.cfg.kapso_api_key}, json={"messaging_product": "whatsapp", **body})
        if r.is_error:
            log.error("WhatsApp refused (%s): %s", r.status_code, r.text[:400])
        r.raise_for_status()
        return r.json()

    def _to(self, phone: str) -> dict:
        return {"recipient_type": "individual", "to": phone}

    async def mark_read(self, id_: str) -> None:
        """Marks as read and shows "typing". If it fails, the conversation goes on."""
        try:
            await self._post({"status": "read", "message_id": id_, "typing_indicator": {"type": "text"}})
        except httpx.HTTPError:
            pass

    async def text(self, phone: str, text: str) -> dict:
        return await self._post({**self._to(phone), "type": "text", "text": {"body": text[:4096], "preview_url": False}})

    async def image(self, phone: str, url: str, caption: str) -> dict:
        return await self._post({**self._to(phone), "type": "image", "image": {"link": url, "caption": caption[:1024]}})

    async def audio(self, phone: str, url: str) -> dict:
        """MP3, up to 16 MB. It takes no caption."""
        return await self._post({**self._to(phone), "type": "audio", "audio": {"link": url}})

    async def sticker(self, phone: str, url: str) -> dict:
        """WebP, 512×512, up to 500 KB when animated. It takes no caption."""
        return await self._post({**self._to(phone), "type": "sticker", "sticker": {"link": url}})

    async def topic_list(self, phone: str, text: str, button: str, topics: list[tuple[str, str]]) -> dict:
        rows = [{"id": key, "title": title} for key, title in topics]
        interactive = {"type": "list", "body": {"text": text},
                       "action": {"button": button, "sections": [{"rows": rows}]}}
        return await self._post({**self._to(phone), "type": "interactive", "interactive": interactive})

    async def buttons(self, phone: str, text: str, bs: list[tuple[str, str]], image: str | None = None) -> dict:
        i: dict = {"type": "button", "body": {"text": text[:1024]}, "action": {"buttons": _buttons(bs[:3])}}
        if image:
            i["header"] = {"type": "image", "image": {"link": image}}
        return await self._post({**self._to(phone), "type": "interactive", "interactive": i})

    async def link(self, phone: str, text: str, button: str, url: str, image: str | None = None) -> dict:
        """One button that opens a page. Tapping it is not a message, so it does not reopen the 24h window."""
        i: dict = {"type": "cta_url", "body": {"text": text[:1024]}, "action": _link(button, url)}
        if image:
            i["header"] = {"type": "image", "image": {"link": image}}
        return await self._post({**self._to(phone), "type": "interactive", "interactive": i})

    async def carousel(self, phone: str, text: str, cards: list[dict]) -> dict:
        """Interactive carousel, without a template. Only inside the 24h window.
        cards: [{image, text?, button, id | url}] or [{image, text?, buttons: [(id, title)]}]. Every card must have the same kind and number of buttons.
        Meta refuses the whole carousel when a card has more than two.
        WhatsApp crops the picture: with `text` in the card use the `wide` size (17:10), without it use `square`."""
        if any(len(c.get("buttons") or []) > 2 for c in cards):
            raise ValueError("a carousel card takes at most 2 buttons")
        cs = []
        for n, c in enumerate(cards):
            # Meta uses "cta_url" as the card type even when the buttons are quick replies
            item = {"card_index": n, "type": "cta_url", "header": {"type": "image", "image": {"link": c["image"]}},
                    "action": _link(c["button"], c["url"]) if c.get("url") else
                    {"buttons": [{"type": "quick_reply", "quick_reply": {"id": i["reply"]["id"], "title": i["reply"]["title"]}}
                                 for i in _buttons(c.get("buttons") or [(c["id"], c["button"])])]}}
            if c.get("text"):
                item["body"] = {"text": c["text"][:CAROUSEL_BODY_LIMIT]}
            cs.append(item)
        return await self._post({**self._to(phone), "type": "interactive",
                                 "interactive": {"type": "carousel", "body": {"text": text[:1024]}, "action": {"cards": cs}}})

    async def template_carousel(self, phone: str, name: str, body: list[str], cards: list[dict]) -> dict:
        comps: list[dict] = [{"type": "body", "parameters": [{"type": "text", "text": t} for t in body]}] if body else []
        comps.append({"type": "carousel", "cards": [
            {"card_index": n, "components": [
                {"type": "header", "parameters": [{"type": "image", "image": {"link": c["image"]}}]},
                {"type": "button", "sub_type": "quick_reply", "index": "0", "parameters": [{"type": "payload", "payload": c["id"]}]}]}
            for n, c in enumerate(cards)]})
        return await self._template(phone, name, comps)

    async def template_text(self, phone: str, name: str, body: list[str], *buttons: str) -> dict:
        """`buttons` are the ids that come back when each button is tapped."""
        comps: list[dict] = [{"type": "body", "parameters": [{"type": "text", "text": t} for t in body]}] if body else []
        comps += [{"type": "button", "sub_type": "quick_reply", "index": str(i), "parameters": [{"type": "payload", "payload": b}]}
                  for i, b in enumerate(buttons)]
        return await self._template(phone, name, comps)

    async def template_link(self, phone: str, name: str, body: list[str], url_suffix: str) -> dict:
        return await self._template(phone, name, [
            {"type": "body", "parameters": [{"type": "text", "text": text} for text in body]},
            {"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": url_suffix}]},
        ])

    async def approved(self, name: str) -> bool:
        """Whether Meta approved it in the reader's language. Asked at most once an hour, so a new one starts to be used on its own."""
        code = language.LOCALES[language.current()]
        if time.monotonic() - self._asked_at > 3600 or not self._asked_at:
            if not self.cfg.kapso_waba_id:
                return False
            try:
                r = await self.http.get(f"{self._root}/{self.cfg.kapso_waba_id}/message_templates", headers={"X-API-Key": self.cfg.kapso_api_key}, params={"limit": 100}, timeout=15)
                r.raise_for_status()
                self._approved = {(t["name"], t["language"]) for t in r.json().get("data", []) if t.get("status") == "APPROVED"}
                self._asked_at = time.monotonic()
            except (httpx.HTTPError, ValueError, KeyError) as ex:
                log.warning("templates not listed: %s", type(ex).__name__)
        return (name, code) in self._approved

    async def _template(self, phone: str, name: str, comps: list[dict]) -> dict:
        return await self._post({**self._to(phone), "type": "template", "template": {
            "name": name, "language": {"code": language.LOCALES[language.current()]}, "components": comps}})

    async def download(self, url: str, limit: int = 8_000_000) -> tuple[bytes, str]:
        if not url.startswith("https://"):
            raise ValueError("media without https")
        # the key goes only to Kapso itself, never to a third-party CDN
        from_kapso = (httpx.URL(url).host or "").endswith(".kapso.ai")
        async with self.http.stream("GET", url, headers={"X-API-Key": self.cfg.kapso_api_key} if from_kapso else {},
                                    follow_redirects=True, timeout=30) as r:
            r.raise_for_status()
            b = b""
            async for p in r.aiter_bytes():
                b += p
                if len(b) > limit:
                    raise ValueError("media too large")
            return b, r.headers.get("content-type", "image/jpeg").split(";")[0]
