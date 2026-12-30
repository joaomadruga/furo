"""Turns the voice note recorded on the site into text, with OpenAI's Whisper. The audio is never saved."""
from __future__ import annotations

import logging
from typing import Protocol

import httpx

from .config import Config

log = logging.getLogger(__name__)
FILE = {"audio/webm": "webm", "audio/mp4": "mp4", "audio/ogg": "ogg", "audio/mpeg": "mp3", "audio/wav": "wav"}
GONE = (400, 403, 404, 410)  # OpenAI's answers for a model that no longer exists


class Ears(Protocol):
    async def hear(self, audio: bytes, kind: str, language: str = "en") -> str: ...


class Whisper:
    def __init__(self, cfg: Config, http: httpx.AsyncClient):
        self.cfg, self.http = cfg, http

    async def hear(self, audio: bytes, kind: str, language: str = "en") -> str:
        """Tries the models in order: OpenAI turns whisper-1 off on 26 February 2027, and the next one takes over by itself."""
        models = [m.strip() for m in self.cfg.transcribe_models.split(",") if m.strip()]
        for i, model in enumerate(models):
            try:
                return await self._ask(model, audio, kind, language)
            except httpx.HTTPStatusError as ex:
                if ex.response.status_code not in GONE or i == len(models) - 1:
                    raise
                log.warning("%s refused the audio (%d): trying %s", model, ex.response.status_code, models[i + 1])
        raise RuntimeError("TRANSCRIBE_MODELS is empty")

    async def _ask(self, model: str, audio: bytes, kind: str, language: str) -> str:
        base, headers = self.cfg.service("openai")
        whisper = model == "whisper-1"
        # English is the default of the site, so many Brazilians will speak Portuguese there: Whisper would translate them if told "en"
        data = {"model": model, "response_format": "verbose_json"} | ({"language": "pt"} if language == "pt" else {}) if whisper else {"model": model, "languages[]": ["pt", "en"]}
        r = await self.http.post(f"{base}/audio/transcriptions", headers=headers, data=data, files={"file": (f"voice.{FILE[kind]}", audio, kind)}, timeout=60)
        r.raise_for_status()
        d = r.json()
        if whisper and "segments" in d:  # on silence Whisper makes up sentences: this is its own rule to spot them
            return " ".join(s["text"].strip() for s in d["segments"] if not (s["no_speech_prob"] > 0.6 and s["avg_logprob"] < -1)).strip()
        return d["text"].strip()
