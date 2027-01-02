from __future__ import annotations

import json
import shutil
import subprocess
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # LLM: OpenAI directly. Effort: low, medium, high, xhigh or max (the model rejects none).
    openai_api_key: str = ""
    openai_base_url: str = ""
    writer_model: str = "gpt-6-luna"
    agent_model: str = "gpt-6-luna"
    checker_model: str = "gpt-6-luna"
    writer_effort: str = "medium"
    agent_effort: str = "low"
    checker_effort: str = "medium"
    # Who hears the voice notes and speaks the podcasts. original = Whisper and Kokoro
    speech_provider: Literal["deepgram", "original"] = "deepgram"
    deepgram_api_key: str = ""
    deepgram_base_url: str = ""
    # Only for the original provider. Voice notes recorded on the site, first choice first. OpenAI turns whisper-1 off on 26 February 2027
    transcribe_models: str = "whisper-1,gpt-transcribe"
    daily_voice_notes: int = 300

    # News
    firecrawl_api_key: str = ""
    firecrawl_base_url: str = ""
    google_factcheck_key: str = ""
    story_photos: bool = True  # the outlet's own photo on the covers. False = a drawing instead

    # WhatsApp (Kapso)
    kapso_api_key: str = ""
    kapso_webhook_secret: str = ""
    kapso_phone_number_id: str = ""
    kapso_waba_id: str = ""
    kapso_base_url: str = "https://api.kapso.ai"
    kapso_graph_version: str = "v24.0"
    # Approved templates. Empty = outside the 24h window nino holds the message and delivers it when the person writes.
    template_fake: str = ""
    template_followup: str = ""
    template_news_url: str = ""  # approved with SITE_URL/n/{{1}} as its URL button
    template_teaser: str = "nino_teaser"  # and nino_teaser_one. Used as soon as Meta approves them; until then, template_news_url
    template_welcome: str = ""  # the first message to who left a number on the site
    daily_invitations: int = 200

    # WhatsApp groups (bridge/), on a number of their own
    groups_url: str = "http://127.0.0.1:8090"
    groups_secret: str = ""
    group_hour: int = 19  # when nino looks for people to bring together, once a day. -1 = never on its own
    group_min_people: int = 2
    pinecone_api_key: str = ""
    pinecone_base_url: str = ""

    # Server
    public_url: str = "http://localhost:8080"
    tick_secret: str = ""
    # Our pages (web/)
    site_url: str = "http://localhost:3000"
    site_secret: str = ""
    whatsapp_number: str = ""  # the number readers write to, for the way back from the page
    data_dir: Path = Path("data")
    voice_dir: Path = Path("data/voice")  # the Kokoro model, from `nino get-voice`
    timezone: str = "America/Sao_Paulo"
    edition_hour: int = 8
    allowed_readers: str = ""  # phone numbers separated by commas; empty = anyone

    @cached_property
    def allowed_phones(self) -> set[str]:
        return {"".join(c for c in t if c.isdigit()) for t in self.allowed_readers.split(",") if t.strip()}

    @property
    def whatsapp_digits(self) -> str:
        """The only place that knows nino's number: the site asks for it here."""
        return "".join(c for c in self.whatsapp_number if c.isdigit())

    @property
    def db(self) -> Path:
        old = self.data_dir / "furo.db"  # from when the product was called furo: the data stays where it is
        return old if old.exists() else self.data_dir / "nino.db"

    @property
    def media(self) -> Path:
        return self.data_dir / "media"

    def service(self, name: str) -> tuple[str, dict[str, str]]:
        """URL and headers of a service. On a Sprite it uses the connector, which keeps the key off the machine."""
        key = getattr(self, f"{name}_api_key")
        base = getattr(self, f"{name}_base_url")
        if not base and not key:
            base = _connector(name) or ""
        default = {"openai": "https://api.openai.com/v1", "firecrawl": "https://api.firecrawl.dev", "deepgram": "https://api.deepgram.com", "pinecone": "https://api.pinecone.io"}[name]
        if not base and not key:
            raise RuntimeError(f"No access to {name}: set {name.upper()}_API_KEY or connect the connector on the Sprite.")
        return (base or default).rstrip("/"), ({"Authorization": f"{'Token' if name == 'deepgram' else 'Bearer'} {key}"} if key else {})


@lru_cache
def _connector(name: str) -> str | None:
    if not shutil.which("sprite-env"):
        return None
    r = subprocess.run(["sprite-env", "connectors", "find", name], capture_output=True, text=True, timeout=20)
    try:
        d = json.loads(r.stdout)
    except ValueError:
        return None
    return d["connector"]["gateway_base_url"] if d.get("match") == "connected" else None


@lru_cache
def config() -> Config:
    return Config()
