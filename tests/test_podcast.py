import json

import httpx
import pytest
from test_flows import onboard, reader, says

from nino import interest, stories, streak
from nino import schemas as S
from nino.flows import edition, podcast
from nino import language, voice
from nino.whatsapp import WhatsApp


async def tap(n, drain, format_, i=0):
    s = n.db.all("SELECT * FROM stories ORDER BY position")[i]
    n.whatsapp.sent.clear()
    says(n, "x", "button", button=f"listen:{format_}:{s['id']}")
    await drain(n)
    return s


async def test_nothing_is_made_before_the_tap_and_news_is_a_host_and_a_commentator(n, drain):
    await onboard(n, drain)
    assert not n.voice.said and not any(q[1] in ("NewsPlan", "DebatePlan") for q in n.llm.requests)
    s = await tap(n, drain, "news")
    assert n.whatsapp.kinds() == ["text", "audio", "link"]
    assert {v for v, _ in n.voice.said} == {"lia", "caio"}
    parts, texts = zip(*n.voice.said)
    assert parts == ("lia", "caio", *["lia", "caio"] * 3, "caio", "lia")  # hello, three topics brought by the host, goodbye
    assert "jornalista credenciada pelo nino" in texts[0] and "jornalista credenciada pelo nino" in texts[-1]
    assert not any("inteligência artificial" in t for t in texts) and "inteligência artificial" in n.whatsapp.sent[2][1][0]
    file = n.cfg.media / n.whatsapp.sent[1][1][0].rsplit("/", 1)[1]
    assert file.suffix == ".mp3" and file.stat().st_size > 1000
    heard = next(x for x in stories.activity(n.db, reader(n)["id"]) if x["id"] == s["id"])
    assert "pediu para ouvir" in interest.did(heard) and interest.signal(heard) > 0


async def test_listen_on_the_card_asks_how(n, drain):
    await onboard(n, drain)
    s = n.db.one("SELECT * FROM stories")
    n.whatsapp.sent.clear()
    says(n, "x", "button", button=f"listen:{s['id']}")
    await drain(n)
    assert n.whatsapp.kinds() == ["buttons"]
    assert n.whatsapp.sent[0][1][1] == [(f"listen:news:{s['id']}", "Ouvir o resumo"), (f"listen:debate:{s['id']}", "Ouvir o debate")]
    assert all(x in n.whatsapp.sent[0][1][0] for x in ("Como você quer ouvir?", "*Resumo:*", "*Debate:*"))


async def test_audio_offer_reaches_every_story(n, drain):
    await onboard(n, drain)
    r, items = reader(n), json.loads(n.db.one("SELECT data FROM editions")["data"])["items"]
    n.whatsapp.sent.clear()
    says(n, "x", "button", button="listen:today")
    await drain(n)
    assert [b for b, _ in n.whatsapp.sent[0][1][1]] == [f"listen:{x['story']}" for x in items]
    await edition.offer_audio(n, r, [{**x, "label": "IA"} for x in items])  # same label twice: both stay reachable
    assert [t for _, t in n.whatsapp.sent[1][1][1]] == ["Notícia 1", "Notícia 2"]
    await edition.offer_audio(n, r, items[:1])
    assert [b for b, _ in n.whatsapp.sent[2][1][1]] == [f"listen:{k}:{items[0]['story']}" for k in podcast.FORMATS]


async def test_debate_has_four_voices_in_turns_and_is_reused(n, drain):
    await onboard(n, drain)
    await tap(n, drain, "debate")
    lines = json.loads(n.db.one("SELECT data FROM podcasts")["data"])["lines"]
    assert [x["name"] for x in lines[:12]] == ["Lia", "Rosa", "Davi", "Nina", "Lia", "Rosa", "Davi", "Nina", "Lia", "Davi", "Nina", "Rosa"]
    assert [x["name"] for x in lines[-5:]] == ["Lia", "Rosa", "Davi", "Nina", "Lia"]
    assert len({x["part"] for x in lines}) == 4 and "fictícios" in n.whatsapp.sent[2][1][0]
    assert lines[1]["text"] == "Olá a todos, eu sou a Rosa. Trabalho com robôs, e minha especialidade é robôs de cozinha."
    assert "eu sou o Davi" in lines[2]["text"]
    recorded = len(n.voice.said)
    await tap(n, drain, "debate")
    assert n.whatsapp.kinds() == ["audio", "link", "link"] and len(n.voice.said) == recorded


async def test_second_tap_while_recording_does_not_pay_twice(n, drain):
    await onboard(n, drain)
    s = n.db.one("SELECT * FROM stories")
    r = reader(n)
    await podcast.button(n, r, "news", s["id"])
    await podcast.button(n, r, "news", s["id"])
    assert n.db.one("SELECT COUNT(*) c FROM tasks WHERE kind='podcast'")["c"] == 1


async def test_rejected_lines_never_reach_the_voice(n, drain):
    await onboard(n, drain)
    n.llm.overrides[S.SpeechCheck] = lambda u: S.SpeechCheck(reason="", unsupported=["90% dos robôs"])
    await tap(n, drain, "debate")
    assert not n.voice.said and "não saiu" in n.whatsapp.sent[-1][1][0] and not n.db.one("SELECT * FROM podcasts")


async def test_never_longer_than_fifteen_minutes(n, drain):
    await onboard(n, drain)
    n.voice.length = 120
    await tap(n, drain, "debate")
    assert 0 < n.db.one("SELECT seconds FROM podcasts")["seconds"] <= 900


async def test_failed_recording_keeps_the_script(n, drain):
    await onboard(n, drain)
    say, calls = n.voice.say, []

    async def flaky(*a):
        calls.append(a)
        if len(calls) == 1:
            raise RuntimeError("down")
        return await say(*a)
    n.voice.say = flaky
    await tap(n, drain, "news")
    assert n.whatsapp.kinds() == ["text", "audio", "link"]
    assert sum(q[1] == "NewsPlan" for q in n.llm.requests) == 1


async def test_refused_carousel_still_offers_audio(n, drain):
    await onboard(n, drain)
    n.whatsapp.sent.clear()

    async def refuse(*a):
        raise httpx.HTTPStatusError("no", request=httpx.Request("POST", "https://x"), response=httpx.Response(400))
    n.whatsapp.carousel = refuse
    n.db.run("DELETE FROM seen")
    n.db.enqueue("edition", reader(n)["id"], {"day": "d2"})
    await drain(n)
    assert n.whatsapp.kinds()[:2] == ["link", "link"] and n.whatsapp.sent[2][1][1][0][0].startswith("listen:")


async def test_audio_and_two_buttons_format(cfg):
    seen = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: seen.append(json.loads(r.content)) or httpx.Response(200, json={}))) as h:
        z = WhatsApp(cfg, h)
        await z.audio("55", "https://x/a.mp3")
        await z.carousel("55", "hi", [{"image": "https://x/i", "buttons": [("a", "A"), ("b", "B")]}] * 2)
        with pytest.raises(ValueError):  # Meta refuses it
            await z.carousel("55", "hi", [{"image": "https://x/i", "buttons": [("a", "A"), ("b", "B"), ("c", "C")]}] * 2)
    assert seen[0]["type"] == "audio" and seen[0]["audio"] == {"link": "https://x/a.mp3"}
    assert [b["quick_reply"]["id"] for b in seen[1]["interactive"]["action"]["cards"][0]["action"]["buttons"]] == ["a", "b"]


def test_every_part_has_its_own_voice_in_both_languages():
    guests = [f"{g}-{i}" for g in ("feminine", "masculine") for i in (0, 1)]
    for code in language.NAMES:
        cast = voice.CAST[code]
        assert len({cast[p][0] for p in ("lia", *guests)}) == 5 and cast["lia"][0] != cast["caio"][0]


async def test_missing_model_says_what_to_do(tmp_path):
    with pytest.raises(RuntimeError, match="get-voice"):
        await voice.Kokoro(tmp_path).say("oi", "lia")


def test_guests_never_need_a_third_voice_of_a_kind():
    with pytest.raises(ValueError):
        S.DebatePlan(tension="", questions=["a", "b", "c"], guests=[S.Guest(name=x, role="r", work="w", specialty="s", voice="feminine", stance="s") for x in ("A", "B", "C")])


async def test_unanswered_question_leaves_with_its_block(n, drain):
    await onboard(n, drain)
    n.llm.overrides[S.Line] = lambda u: S.Line(move="", text="Resposta da Rosa." if "You are Rosa" in u else f"Fala {len(n.llm.requests)}.")
    n.llm.overrides[S.SpeechCheck] = lambda u: S.SpeechCheck(reason="", unsupported=["x"] if "Rosa.</claim>" in u else [])
    await tap(n, drain, "debate")
    names = [x["name"] for x in json.loads(n.db.one("SELECT data FROM podcasts")["data"])["lines"]]
    assert names == ["Lia", "Rosa", "Davi", "Nina", "Lia", "Davi", "Nina", "Lia", "Nina", "Davi", "Lia", "Rosa", "Davi", "Nina", "Lia"]


async def end_of_audio(n, drain):
    n.whatsapp.sent.clear()
    n.db.run("UPDATE tasks SET run_after='2000' WHERE kind='audio_game'")
    await drain(n)


@pytest.mark.parametrize("format_", podcast.FORMATS)
async def test_who_only_listens_gets_the_game_in_the_chat(n, drain, format_):
    await onboard(n, drain)
    s = await tap(n, drain, format_)
    assert not n.db.one("SELECT 1 FROM games WHERE kind='gap'")  # not while the audio plays
    n.llm.requests.clear()
    await end_of_audio(n, drain)
    assert n.whatsapp.kinds() == ["buttons"] and "acabou de ouvir" in n.whatsapp.sent[0][1][0]
    asked = next(u for _, kind, u in n.llm.requests if kind == "GapStory")
    assert "Fala número" in asked  # about what was said
    assert [k for _, k, _ in n.llm.requests].count("Check") == 2 and "Drawing" not in str([k for _, k, _ in n.llm.requests])
    button = n.whatsapp.sent[0][1][1][0][0]
    says(n, "x", "button", button=button)
    await drain(n)
    assert "🔥 Sua streak começou!" in n.whatsapp.sent[-1][1][0] and streak.of(n.db, reader(n)["id"])["days"] == 1
    await tap(n, drain, format_)  # hearing it again does not bring it back
    await end_of_audio(n, drain)
    assert not n.whatsapp.sent


async def test_no_game_in_the_chat_for_who_opened_the_page_or_for_heavy_news(n, drain):
    await onboard(n, drain)
    s = await tap(n, drain, "news")
    stories.record_visit(n.db, s["id"], "v", dict(active=3, scroll=10, finished=False, source=False, back=False))
    await end_of_audio(n, drain)
    assert not n.whatsapp.sent
    heavy = n.db.all("SELECT * FROM stories ORDER BY position")[1]
    n.db.run("UPDATE stories SET data=? WHERE id=?", json.dumps({**json.loads(heavy["data"]), "heavy": True}), heavy["id"])
    await tap(n, drain, "news", 1)
    await end_of_audio(n, drain)
    assert not n.whatsapp.sent
