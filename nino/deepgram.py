"""Deepgram listens (Nova-3) and speaks (Flux TTS). On the Sprite the key stays in the Fly.io connector.

It is the default. SPEECH_PROVIDER=original goes back to Whisper (transcribe.py) and Kokoro (voice.py)."""
from __future__ import annotations

import httpx

from . import language
from .config import Config
from .voice import RATE

SPEED = 1.1  # a little faster than normal. In Portuguese Deepgram accepts 0.85 to 1.15
# part → voice. Every guest in a debate needs a voice of their own
CAST = {
    "en": {"lia": "flux-sienna-en", "caio": "flux-jordan-en", "feminine-0": "flux-florence-en", "feminine-1": "flux-jess-en",
           "masculine-0": "flux-cole-en", "masculine-1": "flux-warren-en"},
    "pt": {"lia": "flux-bianca-pt", "caio": "flux-bruno-pt", "feminine-0": "flux-mariana-pt", "feminine-1": "flux-claudia-pt",
           "masculine-0": "flux-mateus-pt", "masculine-1": "flux-rodrigo-pt"},
}


class DeepgramEars:
    def __init__(self, cfg: Config, http: httpx.AsyncClient):
        self.cfg, self.http = cfg, http

    async def hear(self, audio: bytes, kind: str, language: str = "en") -> str:
        base, headers = self.cfg.service("deepgram")
        # English is the default of the site, so many Brazilians will speak Portuguese there: "multi" understands both
        spoken = {"language": "pt-BR"} if language == "pt" else {"language": "multi", "language_hint": ["en", "pt"]}
        # mip_opt_out: a reader's voice is not training data
        r = await self.http.post(f"{base}/v1/listen", params={"model": "nova-3", "smart_format": "true", "mip_opt_out": "true", **spoken},
                                 headers={**headers, "Content-Type": kind}, content=audio, timeout=60)
        r.raise_for_status()
        return r.json()["results"]["channels"][0]["alternatives"][0]["transcript"].strip()


class DeepgramVoice:
    def __init__(self, cfg: Config, http: httpx.AsyncClient):
        self.cfg, self.http = cfg, http

    async def say(self, text: str, part: str) -> bytes:
        base, headers = self.cfg.service("deepgram")
        r = await self.http.post(f"{base}/v2/speak", params={"model": CAST[language.current()][part], "encoding": "linear16", "sample_rate": RATE, "container": "wav", "speed": SPEED},
                                 headers=headers, json={"text": text}, timeout=120)
        r.raise_for_status()
        if not (pcm := _samples(r.content)):
            raise RuntimeError("Deepgram returned no usable audio")
        return pcm


def _samples(wav: bytes) -> bytes:
    """The sound without the WAV header. The file is streamed, so the length written in the header cannot be trusted."""
    if wav[:4] != b"RIFF":
        raise RuntimeError("Deepgram did not return a WAV file")
    at = 12
    while at + 8 <= len(wav):
        if wav[at:at + 4] == b"data":
            pcm = wav[at + 8:]
            return pcm[: len(pcm) // 2 * 2]
        size = int.from_bytes(wav[at + 4:at + 8], "little")
        at += 8 + size + size % 2
    return b""
