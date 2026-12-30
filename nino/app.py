from __future__ import annotations

import asyncio
import hmac
import json
import logging
import re
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from langgraph.store.sqlite.aio import AsyncSqliteStore

from . import costs, site
from .community import Community
from .config import Config, config
from .db import Database
from .deepgram import DeepgramEars, DeepgramVoice
from .flows import group
from .flows.core import Core, work
from .llm import OpenAI
from .groups import Groups
from .memory import Memory
from .news import News
from .render import Renderer
from .transcribe import Whisper
from .voice import Kokoro
from .whatsapp import WhatsApp, signature_ok, parse_event

log = logging.getLogger(__name__)
MEDIA_TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp", "mp3": "audio/mpeg"}


@asynccontextmanager
async def assemble(cfg: Config, *, llm=None, web=None, whatsapp=None, voice=None, groups=None, ears=None):
    """Starts every part. Tests swap the LLM, news and WhatsApp for fakes."""
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    render = Renderer()
    async with httpx.AsyncClient() as http, AsyncSqliteStore.from_conn_string(str(cfg.data_dir / "memory.db")) as store:
        await store.setup()
        try:
            db = Database(cfg.db)
            if cfg.speech_provider == "deepgram":
                ears, voice = ears or DeepgramEars(cfg, http), voice or DeepgramVoice(cfg, http)
            else:
                ears, voice = ears or Whisper(cfg, http), voice or Kokoro(cfg.voice_dir)
            yield Core(cfg, db, Memory(store), llm or OpenAI(cfg, costs.save_to(db)), web or News(cfg, http), whatsapp or WhatsApp(cfg, http), render, voice, groups or Groups(cfg, http), Community(cfg, http), ears)
        finally:
            await render.close()


async def _clock(n: Core) -> None:
    while True:
        try:
            n.tick()
        except Exception:
            log.exception("tick failed")
        await asyncio.sleep(300)


def create_app(cfg: Config | None = None, **parts) -> FastAPI:
    cfg = cfg or config()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        missing = [c for c in ("kapso_api_key", "kapso_webhook_secret", "kapso_phone_number_id", "tick_secret") if not getattr(cfg, c)]
        if missing and not parts:
            log.warning("missing from .env: %s", ", ".join(f.upper() for f in missing))
        async with assemble(cfg, **parts) as n:
            app.state.n = n
            loops = [asyncio.create_task(work(n)), asyncio.create_task(_clock(n))]
            yield
            for l in loops:
                l.cancel()
            await asyncio.gather(*loops, return_exceptions=True)

    app = FastAPI(title="nino", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.cfg = cfg
    site.mount(app)

    @app.get("/")
    async def root():
        return {"nino": "awake"}

    @app.post("/webhook")
    async def webhook(req: Request):
        body = await req.body()
        if not signature_ok(body, req.headers.get("x-webhook-signature"), cfg.kapso_webhook_secret):
            raise HTTPException(401)
        d = json.loads(body)
        if req.headers.get("x-webhook-event", d.get("event") or "whatsapp.message.received") != "whatsapp.message.received":
            return {"ok": True}
        key = req.headers.get("x-idempotency-key", "")
        n = 0
        for i, item in enumerate(d["data"] if d.get("batch") else [d]):
            if cfg.kapso_phone_number_id and item.get("phone_number_id", cfg.kapso_phone_number_id) != cfg.kapso_phone_number_id:
                continue  # another number of the same Kapso project: the answer would leave from the wrong one
            if e := parse_event(item):
                n += app.state.n.receive(e, f"{key}:{i}" if key else e.id)
        return {"ok": True, "added": n}

    @app.post("/tick", status_code=202)
    async def tick(req: Request):
        """The alarm clock: the Sprite sleeps, so something outside has to call every hour."""
        given = req.headers.get("authorization", "").removeprefix("Bearer ")
        if not cfg.tick_secret or not hmac.compare_digest(given.encode(), cfg.tick_secret.encode()):
            raise HTTPException(401)
        return app.state.n.tick()

    @app.post("/groups")
    async def groups(req: Request):
        """What happens in the groups, from the bridge on this same machine."""
        given = req.headers.get("authorization", "").removeprefix("Bearer ")
        if not cfg.groups_secret or not hmac.compare_digest(given.encode(), cfg.groups_secret.encode()):
            raise HTTPException(401)
        return {"added": group.receive(app.state.n, await req.json())}

    @app.get("/media/{name}")
    async def media(name: str):
        stored = cfg.media / name
        if not re.fullmatch(r"[\w-]{20,64}\.(jpg|png|webp|mp3)", name) or not stored.is_file():
            raise HTTPException(404)
        return FileResponse(stored, media_type=MEDIA_TYPES[name.rsplit(".", 1)[1]], headers={"X-Robots-Tag": "noindex"})

    return app
