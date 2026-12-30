import httpx
import pytest

from nino import deepgram, language
from nino.app import assemble
from nino.transcribe import Whisper
from nino.voice import Kokoro

HEADER = b"RIFF\xff\xff\xff\xffWAVEfmt \x10\0\0\0" + bytes(16) + b"data\xff\xff\xff\xff"  # streamed: the length is not known


def http(seen, answer):
    return httpx.AsyncClient(transport=httpx.MockTransport(lambda r: seen.append(r) or answer))


async def test_deepgram_is_the_default_and_the_original_is_one_setting_away(cfg):
    async with assemble(cfg) as n:
        assert isinstance(n.ears, deepgram.DeepgramEars) and isinstance(n.voice, deepgram.DeepgramVoice)
    cfg.speech_provider = "original"
    async with assemble(cfg) as n:
        assert isinstance(n.ears, Whisper) and isinstance(n.voice, Kokoro)


async def test_hears_through_the_connector_without_a_key(cfg, monkeypatch):
    monkeypatch.setattr("nino.config._connector", lambda name: "http://sprite.internal/dg" if name == "deepgram" else None)
    seen = []
    ears = deepgram.DeepgramEars(cfg, http(seen, httpx.Response(200, json={"results": {"channels": [{"alternatives": [{"transcript": " Quero ler sobre o Pix. "}]}]}})))
    assert await ears.hear(b"audio", "audio/webm") == "Quero ler sobre o Pix."
    r = seen[0]
    assert str(r.url).startswith("http://sprite.internal/dg/v1/listen?") and "authorization" not in r.headers
    assert r.content == b"audio" and r.headers["content-type"] == "audio/webm"
    assert r.url.params["language"] == "multi" and r.url.params.get_list("language_hint") == ["en", "pt"]
    await ears.hear(b"audio", "audio/webm", "pt")
    assert seen[1].url.params["language"] == "pt-BR" and "language_hint" not in seen[1].url.params


async def test_speaks_and_drops_the_wav_header(cfg):
    cfg.deepgram_api_key = "k"
    seen = []
    voice = deepgram.DeepgramVoice(cfg, http(seen, httpx.Response(200, content=HEADER + b"\1\2\3\4\5")))
    assert await voice.say("Oi", "lia") == b"\1\2\3\4"
    r = seen[0]
    assert r.url.path == "/v2/speak" and r.url.params["model"] == "flux-bianca-pt" and r.url.params["sample_rate"] == "24000" and r.url.params["speed"] == "1.1"
    assert r.headers["authorization"] == "Token k"
    for bad in (HEADER, b"not a wav"):
        with pytest.raises(RuntimeError):
            await deepgram.DeepgramVoice(cfg, http([], httpx.Response(200, content=bad))).say("Oi", "lia")


def test_every_part_has_its_own_voice_in_both_languages():
    for code in language.NAMES:
        assert len(set(deepgram.CAST[code].values())) == 6
