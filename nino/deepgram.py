"""Deepgram listens (Nova-3) and speaks (Flux TTS). On the Sprite the key stays in the Fly.io connector.

It is the default. SPEECH_PROVIDER=original goes back to Whisper (transcribe.py) and Kokoro (voice.py)."""
from __future__ import annotations

import asyncio

import httpx
import numpy as np

from . import language
from .config import Config
from .voice import RATE, seconds

SPEED = {"en": 1.2, "pt": 1.15}  # 1.15 is the most Deepgram accepts in Portuguese
EXPRESSIVITY = 1  # -2 to 2, in beta. 2 made most voices slower when measured
# Letters per second. Some voices take a third longer than others for the same text, even at the top SPEED: those are brought up to this pace
PACE = {"en": 20, "pt": 20.5}
MOST = 1.3  # above it the voice sounds rushed
# part → voice. Every guest in a debate needs a voice of their own
CAST = {
    "en": {"lia": "flux-jess-en", "caio": "flux-jordan-en", "feminine-0": "flux-florence-en", "feminine-1": "flux-sienna-en",
           "masculine-0": "flux-cole-en", "masculine-1": "flux-warren-en"},
    "pt": {"lia": "flux-mariana-pt", "caio": "flux-bruno-pt", "feminine-0": "flux-marcia-pt", "feminine-1": "flux-marta-pt",
           "masculine-0": "flux-miguel-pt", "masculine-1": "flux-mateus-pt"},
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
        code = language.current()
        r = await self.http.post(f"{base}/v2/speak", params={"model": CAST[code][part], "encoding": "linear16", "sample_rate": RATE, "container": "wav",
                                                             "speed": SPEED[code], "expressivity": EXPRESSIVITY},
                                 headers=headers, json={"text": text}, timeout=120)
        r.raise_for_status()
        if not (pcm := _samples(r.content)):
            raise RuntimeError("Deepgram returned no usable audio")
        return await asyncio.to_thread(faster, pcm, min(MOST, PACE[code] * seconds(pcm) / len(text)))


def faster(pcm: bytes, by: float) -> bytes:
    """Shortens the speech without changing the pitch (WSOLA): overlaps short pieces, each one taken where it best continues the last."""
    x = np.frombuffer(pcm, "<i2").astype(np.float32)
    size, hop, reach = RATE // 25, RATE // 50, RATE // 100  # 40 ms pieces, half overlapped, moved by up to 10 ms
    if by <= 1.02 or len(x) < 4 * size:
        return pcm
    window = np.hanning(size + 1)[:size].astype(np.float32)
    pieces = int((len(x) - 2 * size - 2 * reach) / (hop * by))
    out = np.zeros(pieces * hop + size, np.float32)
    at = 0
    for i in range(pieces):
        if i:
            follows, near = x[at + hop:at + hop + size], max(0, int(i * hop * by) - reach)
            area = x[near:near + size + 2 * reach]
            energy = np.sqrt(np.convolve(area ** 2, np.ones(size, np.float32), "valid")) + 1
            at = near + int(np.argmax(np.correlate(area, follows, "valid") / energy))
        out[i * hop:i * hop + size] += x[at:at + size] * window
    return np.clip(out, -32768, 32767).astype("<i2").tobytes()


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
