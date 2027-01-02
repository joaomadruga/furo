"""nino commands.

  nino serve                  start the server
  nino doctor                 say what is missing, without showing keys
  nino simulate               talk in the terminal, without WhatsApp
  nino costs [--days 7]       what OpenAI cost, by day, model, step and task
  nino match-groups [--send]  who Pinecone would bring together now, and invite them
  nino start-group TOPIC PHONES   invite these readers to a group about a subject
  nino render-onboarding      redraw the pictures a new reader gets
  nino get-voice              download the model that speaks the podcasts (350 MB)
  nino test-carousel PHONE    send a test carousel through Kapso
  nino register-webhook       connect Kapso to PUBLIC_URL
  nino trace --days 1          how each edition was made: searches, failures, credits, dropped stories
  nino create-templates       ask Meta for the templates used outside the 24h window
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging

import httpx

from .config import config


async def _doctor() -> int:
    c, ok = config(), True

    def line(name: str, good: bool, hint: str = "") -> None:
        nonlocal ok
        ok &= good
        print(f"{'ok   ' if good else 'MISS '} {name}{'' if good else ' → ' + hint}")

    for s in ("openai", "firecrawl", *(["deepgram"] if c.speech_provider == "deepgram" else [])):
        try:
            c.service(s)
            line(s, True)
        except RuntimeError as e:
            line(s, False, str(e))
    from .community import Community
    print(f"info  pinecone: {('direct key' if c.pinecone_api_key else 'connector') if Community(c, None).on else 'off, so nobody is brought together'}")
    for k in ("kapso_api_key", "kapso_webhook_secret", "kapso_phone_number_id", "tick_secret"):
        line(k.upper(), bool(getattr(c, k)), "fill it in .env")
    line("PUBLIC_URL", c.public_url.startswith("https://"), "WhatsApp only downloads images from a public https URL")
    line("SITE_URL", c.site_url.startswith("https://"), "the cards link to it, so it must be the public https address of the site")
    line("SITE_SECRET", bool(c.site_secret), "use the same value in the site")
    line("WHATSAPP_NUMBER", bool(c.whatsapp_number), "without it the page has no way back to WhatsApp")
    if not c.template_welcome:
        print("info  TEMPLATE_WELCOME is empty: who leaves a number on the site is asked to write first")
    print(f"info  speech: {c.speech_provider}")
    if c.speech_provider == "original":
        from . import voice
        line("voice", voice.installed(c.voice_dir), "run `nino get-voice`, or the podcasts will not be recorded")
    from .render import Renderer, ready_made
    r = Renderer()
    try:
        a = ready_made.gap("The test", "works")
        await r.render(a.html, a.css, a.size, allowed=ready_made.labels(), required=["The test", "works"])
        line("renderer", True)
    except Exception as e:
        line("renderer", False, f"{type(e).__name__}: run `playwright install --with-deps chromium`")
    finally:
        await r.close()
    print("info  models: " + ", ".join(f"{r}={getattr(c, f'{r}_model')}" for r in ("writer", "agent", "checker")))
    print(f"info  templates: fake={c.template_fake or 'none'}, followup={c.template_followup or 'none'}")
    return 0 if ok else 1


class TerminalWhatsApp:
    """Shows in the terminal what would go to WhatsApp."""

    def __init__(self, media):
        self.media, self.ids = media, []

    def _img(self, url: str) -> str:
        return f"[image: {(self.media / url.rsplit('/', 1)[1]).resolve()}]"

    def _options(self, bs) -> None:
        for i, t in bs:
            self.ids.append((i, t))
            print(f"   ({len(self.ids)}) {t}")

    async def mark_read(self, id_): ...
    async def text(self, phone, text): print(f"\nnino: {text}")
    async def sticker(self, phone, url): print(f"\nnino: {self._img(url).replace('image', 'sticker', 1)}")
    async def audio(self, phone, url): print(f"\nnino: {self._img(url).replace('image', 'audio', 1)}")
    async def image(self, phone, url, caption): print(f"\nnino: {self._img(url)}\n{caption}")

    async def buttons(self, phone, text, bs, image=None):
        print(f"\nnino: {self._img(image) + chr(10) if image else ''}{text}")
        self._options(bs)

    async def topic_list(self, phone, text, button, topics):
        print(f"\nnino: {text}\n   [{button}]")
        self._options(topics)

    async def carousel(self, phone, text, cards):
        print(f"\nnino: {text}")
        for c in cards:
            print("  ", self._img(c["image"]), c.get("text", ""))
            if c.get("url"):
                print(f"   [{c['button']}] {c['url']}")
            else:
                self._options(c.get("buttons") or [(c["id"], c["button"])])

    async def link(self, phone, text, button, url, image=None):
        print(f"\nnino: {self._img(image) + chr(10) if image else ''}{text}\n   [{button}] {url}")


async def _simulate() -> int:
    from .app import assemble
    from .db import new_id
    from .flows.core import work
    from .whatsapp import Incoming
    c = config().model_copy(update={"data_dir": config().data_dir / "simulation", "allowed_readers": ""})
    whatsapp = TerminalWhatsApp(c.media)
    async with assemble(c, whatsapp=whatsapp) as n:
        t = asyncio.create_task(work(n))
        print("Write to nino. A number taps that button. `fwd: text` forwards a message. Ctrl+D exits.")
        try:
            while True:
                s = (await asyncio.to_thread(input, "\nyou: ")).strip()
                if not s:
                    continue
                e = Incoming(phone="5500000000000", id=new_id(), kind="text", text=s)
                if s.isdigit() and 0 < int(s) <= len(whatsapp.ids):
                    e.kind, (e.button, e.text) = "button", whatsapp.ids[int(s) - 1]
                elif s.startswith("fwd:"):
                    e.text, e.forwarded = s[4:].strip(), True
                n.receive(e, e.id)
        except EOFError:
            t.cancel()
            await asyncio.gather(t, return_exceptions=True)
    return 0


async def _test_carousel(phone: str) -> int:
    from .app import assemble
    from .flows.edition import read_button
    from .render import ready_made
    from .agents.writer import _fill
    c = config()
    async with assemble(c) as n:
        cards, template = [], ready_made.fake_template()
        for letter, m in zip("ABC", ("Este é o primeiro cartão", "Este é o segundo cartão", "Este é o terceiro cartão")):
            pic = await n.render.render(_fill(template.html, {"letter": letter, "headline": m}, True), template.css, template.size, allowed=ready_made.labels(), required=[letter, m])
            cards.append({"image": n.url(n.save_image(pic.jpg)), "text": "Um cartão com o botão da edição.", **read_button(c.site_url)})
        try:
            print(json.dumps(await n.whatsapp.carousel(phone, "Teste do carrossel do nino.", cards), indent=2))
        except httpx.HTTPStatusError as e:
            print(f"refused ({e.response.status_code}): {e.response.text[:600]}")
            return 1
    return 0


async def _webhook() -> int:
    c = config()
    if not c.kapso_webhook_secret or not c.public_url.startswith("https://"):
        print("Fill in KAPSO_WEBHOOK_SECRET and an https PUBLIC_URL.")
        return 1
    async with httpx.AsyncClient() as h:
        r = await h.post(f"{c.kapso_base_url}/platform/v1/whatsapp/phone_numbers/{c.kapso_phone_number_id}/webhooks", headers={"X-API-Key": c.kapso_api_key},
                         json={"whatsapp_webhook": {"kind": "kapso", "url": f"{c.public_url.rstrip('/')}/webhook",
                                                    "events": ["whatsapp.message.received"], "secret_key": c.kapso_webhook_secret}})
    print("webhook connected" if r.is_success else f"refused ({r.status_code}): {r.text[:400]}")
    return 0 if r.is_success else 1


async def _get_voice() -> int:
    from . import voice
    await asyncio.to_thread(voice.download, config().voice_dir)
    print(f"voice ready in {config().voice_dir}")
    return 0


async def _render_onboarding() -> int:
    from .render import onboarding, stickers
    for f in await onboarding.build() + await stickers.build(onboarding.FOLDER):
        print(f"{f}  {f.stat().st_size // 1024} KB")
    return 0


def template_bodies(handle: str | None, site_url: str = "") -> list[dict]:
    """Each template goes to Meta once per language, under the same name. WhatsApp.template_* picks the reader's."""
    from . import language
    out = []
    for code in language.NAMES:
        with language.using(code):
            out += [{**t, "language": language.LOCALES[code]} for t in _bodies(handle, site_url)]
    return out


def _bodies(handle: str | None, site_url: str) -> list[dict]:
    from .flows import edition, signup
    from .language import tr
    out = [{"name": "nino_followup", "category": "UTILITY", "components": [
        {"type": "BODY", "text": tr("You asked me to check: {{1}}. Now I have an answer. Tap to see it.", "Você pediu para eu apurar: {{1}}. Agora tenho uma resposta. Toque para ver."),
         "example": {"body_text": [[tr("The airport will close until Friday", "O aeroporto vai fechar até sexta-feira")]]}},
        {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": tr("See the answer", "Ver resposta")}]}]},
        {"name": "nino_welcome", "category": "MARKETING", "components": [
            {"type": "BODY", "text": tr(*signup.INVITATION)},
            {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": tr(*t)} for _, t in signup.INVITATION_BUTTONS]}]}]
    examples = [tr("Museum opens free reservations Monday", "Museu abre reservas gratuitas na segunda"), tr("New robot learns to cook and City gets 20 parks", "Novo robô aprende a cozinhar e Cidade ganha 20 parques")]
    for name, text, k in (("nino_teaser", edition.TEASER, 2), ("nino_teaser_one", edition.TEASER_ONE, 1)):
        out.append({"name": name, "category": "MARKETING", "components": [
            {"type": "BODY", "text": tr(*text), "example": {"body_text": [examples[:k]]}},
            {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": tr(*edition.SHOW)}]}]})
    if site_url.startswith("https://"):
        out.append({"name": "nino_news_url", "category": "MARKETING", "components": [
            {"type": "BODY", "text": tr("Your news today\n\n*{{1}}*\n{{2}}\n\nRead more on nino.",
                                        "Sua notícia de hoje\n\n*{{1}}*\n{{2}}\n\nLeia mais no nino."),
             "example": {"body_text": [list(tr(
                 ("Museum opens free ticket reservations Monday", "Visitors can book up to two tickets each."),
                 ("Museu abre reservas gratuitas na segunda", "Cada visitante pode reservar até dois ingressos."),
             ))]}},
            {"type": "BUTTONS", "buttons": [{"type": "URL", "text": tr(*edition.NEWS_CTA),
                                              "url": f"{site_url.rstrip('/')}/n/{{{{1}}}}",
                                              "example": ["examplestorytoken"]}]}]})
    if handle:
        out.append({"name": "nino_spot_the_fake", "category": "MARKETING", "components": [
            {"type": "BODY", "text": tr(*edition.FAKE_TEXT).replace("*", "")},
            {"type": "CAROUSEL", "cards": [{"components": [
                {"type": "HEADER", "format": "IMAGE", "example": {"header_handle": [handle]}},
                {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": tr(f"{l} is the fake", f"A falsa é a {l}")}]}]} for l in "ABC"]}]})
    return out


async def _costs(days: int) -> int:
    from . import costs
    from .db import Database
    c = config()
    if not c.db.exists():
        print(f"There is no database in {c.db}.")
        return 1
    print(costs.report(Database(c.db), days, c.timezone))
    return 0


async def _trace(days: int) -> int:
    from . import trace
    from .db import Database
    print(trace.report(Database(config().db), days))
    return 0


async def _match_groups(send: bool) -> int:
    from . import community
    from .app import assemble
    if send:
        from .db import Database
        Database(config().db).enqueue("group_match", None)
        print("Requested. If there are people in common, the invitations go out in a minute or two.")
        return 0
    async with assemble(config()) as n:
        if await community.sync(n):
            await asyncio.sleep(20)  # until the search sees what was saved
        found = await community.find(n)
        print(f"“{found[0]}” brings {len(found[1])} readers together: {', '.join(n.db.by_id(r)['name'] or r for r in found[1])}" if found else "Nobody to bring together now.")
    return 0


async def _start_group(topic: str, phones: list[str]) -> int:
    """Leaves the task in the queue: the running server does the rest."""
    from .db import Database
    db = Database(config().db)
    readers = {p: (db.one("SELECT id FROM readers WHERE phone=?", p) or {}).get("id") for p in phones}
    if missing := [p for p, r in readers.items() if not r]:
        print(f"Not readers: {', '.join(missing)}")
        return 1
    db.enqueue("group_start", None, {"topic": topic, "readers": list(readers.values())})
    print("Requested. The invitations go out in about a minute.")
    return 0


async def _templates(handle: str | None, only: str = "") -> int:
    c, error = config(), 0
    if not c.kapso_waba_id:
        print("Fill in KAPSO_WABA_ID. Templates need your own number; the sandbox does not accept them.")
        return 1
    async with httpx.AsyncClient() as h:
        for t in template_bodies(handle, c.site_url):
            if not t["name"].startswith(only):
                continue
            r = await h.post(f"{c.kapso_base_url}/meta/whatsapp/{c.kapso_graph_version}/{c.kapso_waba_id}/message_templates", headers={"X-API-Key": c.kapso_api_key}, json=t)
            error |= not r.is_success
            print(f"{t['name']} ({t['language']}): {r.json().get('status', 'sent') if r.is_success else f'refused ({r.status_code}) {r.text[:400]}'}")
    if not handle:
        print("nino_spot_the_fake was not created: Meta requires a sample image. See Templates in the README.")
    if not c.site_url.startswith("https://"):
        print("nino_news_url was not created: set SITE_URL to the public HTTPS address of the site.")
    print("Once approved, set TEMPLATE_FOLLOWUP=nino_followup, TEMPLATE_NEWS_URL=nino_news_url, TEMPLATE_WELCOME=nino_welcome and TEMPLATE_FAKE=nino_spot_the_fake in .env.")
    return int(error)


def main() -> None:
    p = argparse.ArgumentParser(prog="nino", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    a = s.add_parser("serve")
    a.add_argument("--port", type=int, default=8080)
    s.add_parser("doctor")
    s.add_parser("simulate")
    s.add_parser("costs").add_argument("--days", type=int, default=7)
    s.add_parser("match-groups").add_argument("--send", action="store_true", help="invite them, instead of only showing the match")
    g = s.add_parser("start-group")
    g.add_argument("topic")
    g.add_argument("phones", nargs="+")
    s.add_parser("render-onboarding")
    s.add_parser("get-voice")
    s.add_parser("test-carousel").add_argument("phone")
    s.add_parser("register-webhook")
    s.add_parser("create-templates").add_argument("--handle", help="header_handle of the sample image")
    s.choices["create-templates"].add_argument("--only", default="", help="only the ones whose name starts with this")
    s.add_parser("trace").add_argument("--days", type=int, default=1)
    x = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # URLs may carry keys
    if x.cmd == "serve":
        import uvicorn
        uvicorn.run("nino.app:create_app", factory=True, host="0.0.0.0", port=x.port, access_log=False)
        return
    if x.cmd == "simulate":
        logging.getLogger().setLevel(logging.WARNING)
    raise SystemExit(asyncio.run({"doctor": _doctor, "match-groups": lambda: _match_groups(x.send), "start-group": lambda: _start_group(x.topic, x.phones), "costs": lambda: _costs(x.days), "simulate": _simulate, "get-voice": _get_voice, "render-onboarding": _render_onboarding, "register-webhook": _webhook,
                                  "test-carousel": lambda: _test_carousel(x.phone), "create-templates": lambda: _templates(x.handle, x.only), "trace": lambda: _trace(x.days)}[x.cmd]()))
