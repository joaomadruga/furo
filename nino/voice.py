"""Turns a written line into speech with Kokoro, an open model (Apache 2.0) that runs on this machine's CPU. No API, no key.

`nino get-voice` downloads the model once. A voice speaks one language, so each language has its own cast."""
from __future__ import annotations

import asyncio
import hashlib
import logging
from pathlib import Path
from typing import Any, Protocol

import httpx
import lameenc
import numpy as np

from . import language

log = logging.getLogger(__name__)
RATE = 24_000  # mono, 16-bit
BYTES_PER_SECOND = RATE * 2
KBPS = 64  # 15 minutes are about 7 MB; WhatsApp accepts 16 MB
THREADS = 4  # half of the Sprite: six are barely faster, and nino has to keep answering
SOURCE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
FILES = {"kokoro-v1.0.onnx": "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
         "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"}
# part → (voice, accent). "a+b" is an even blend: Kokoro has a single feminine voice in Portuguese, and a debate needs three.
CAST = {
    "en": {"lia": ("af_heart", "en-us"), "caio": ("am_michael", "en-us"), "feminine-0": ("bf_emma", "en-gb"), "feminine-1": ("af_bella", "en-us"),
           "masculine-0": ("am_michael", "en-us"), "masculine-1": ("am_fenrir", "en-us")},
    "pt": {"lia": ("pf_dora", "pt-br"), "caio": ("pm_alex", "pt-br"), "feminine-0": ("pf_dora+if_sara", "pt-br"), "feminine-1": ("pf_dora+af_bella", "pt-br"),
           "masculine-0": ("pm_alex", "pt-br"), "masculine-1": ("pm_santa", "pt-br")},
}


class Voice(Protocol):
    async def say(self, text: str, part: str) -> bytes: ...


def seconds(pcm: bytes) -> float:
    return len(pcm) / BYTES_PER_SECOND


def silence(s: float) -> bytes:
    return bytes(int(RATE * s) * 2)


def mp3(pcm: bytes) -> bytes:
    e = lameenc.Encoder()
    e.set_bit_rate(KBPS)
    e.set_in_sample_rate(RATE)
    e.set_channels(1)
    e.set_quality(5)
    e.silence()
    return bytes(e.encode(pcm)) + bytes(e.flush())


def installed(folder: Path) -> bool:
    return all((folder / f).is_file() for f in FILES)


def download(folder: Path) -> None:
    """Safe to repeat. A file only gets its final name after the checksum matches."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        if (folder / name).is_file():
            continue
        partial, digest = folder / f"{name}.part", hashlib.sha256()
        with httpx.stream("GET", f"{SOURCE}/{name}", follow_redirects=True, timeout=60) as r, partial.open("wb") as f:
            r.raise_for_status()
            for chunk in r.iter_bytes(1 << 20):
                digest.update(chunk)
                f.write(chunk)
        if digest.hexdigest() != expected:
            partial.unlink()
            raise RuntimeError(f"{name} does not match its checksum")
        partial.rename(folder / name)


class Kokoro:
    def __init__(self, folder: Path):
        self.folder = folder
        self._model: Any = None
        self._one_at_a_time = asyncio.Lock()  # it already uses several CPUs, and the phonemizer is not thread-safe

    async def say(self, text: str, part: str) -> bytes:
        voice, accent = CAST[language.current()][part]
        async with self._one_at_a_time:
            return await asyncio.to_thread(self._say, text, voice, accent)

    def _load(self) -> Any:
        if not self._model:
            if not installed(self.folder):
                raise RuntimeError("the voice model is missing: run `nino get-voice`")
            import onnxruntime as rt  # slow to import, and only podcasts need it
            from kokoro_onnx import Kokoro as Model
            options = rt.SessionOptions()
            options.intra_op_num_threads, options.inter_op_num_threads = THREADS, 1
            model, voices = (str(self.folder / f) for f in FILES)
            self._model = Model.from_session(rt.InferenceSession(model, options, providers=["CPUExecutionProvider"]), voices)
        return self._model

    def _say(self, text: str, voice: str, accent: str) -> bytes:
        m = self._load()
        style = np.mean([m.get_voice_style(v) for v in voice.split("+")], axis=0)
        audio, rate = m.create(text, voice=style, lang=accent)
        if rate != RATE or not len(audio):
            raise RuntimeError("the voice model returned no usable audio")
        return (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
