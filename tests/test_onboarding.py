import json
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from PIL import Image, ImageChops, ImageSequence, ImageStat
from test_flows import reader, says

from nino import interest, language
from nino import schemas as S
from nino import stories, streak
from nino.db import iso, now
from nino.render import onboarding as art
from nino.render.photo import usable
from nino.render.stickers import STICKERS


def turn(**k):
    return S.HostTurn(**{"reason": "", "interests": [], "avoid": [], **k})


def test_every_picture_ships_with_the_code():
    for code in language.NAMES:
        with language.using(code):
            assert {f.stem for f in (art.FOLDER / code).glob("*.jpg")} == set(art.pictures())
            assert all(len(t.button) <= 20 for t in art.TOPICS.values())
    assert {f.stem for f in art.FOLDER.glob("*.webp")} == {f"sticker-{k}" for k in STICKERS}


def test_stickers_fit_whatsapp_and_loop():
    """WhatsApp takes 512×512, up to 500 KB and 10 seconds. The end meets the beginning."""
    for name, sticker in STICKERS.items():
        f = art.FOLDER / f"sticker-{name}.webp"
        with Image.open(f) as im:
            frames = [x.convert("RGBA").copy() for x in ImageSequence.Iterator(im)]
        assert frames[0].size == (512, 512) and f.stat().st_size <= 500_000 and sticker.seconds <= 10
        change = ImageStat.Stat(ImageChops.difference(frames[0], frames[-1])).mean
        assert max(change) < 1
        assert all(x.getchannel("A").getbbox()[k] >= 8 for x in frames for k in (0, 1)) and all(x.getchannel("A").getbbox()[k] <= 504 for x in frames for k in (2, 3))


def test_every_photo_has_its_credit_and_source():
    readme = (art.PHOTOS / "README.md").read_text()
    for f in art.PHOTOS.glob("*.jpg"):
        assert f"`{f.name}`" in readme and usable(f.read_bytes())
    assert all(t.credit for t in art.TOPICS.values())


async def first_game(n, drain):
    says(n, "oi")
    await drain(n)
    n.llm.overrides[S.HostTurn] = lambda u: turn(next="finish", interests=["IA na educação"], avoid=["futebol"])
    says(n, "sou professora, quero ia na educação, sem futebol", "audio")
    await drain(n)
    assert "ia na educação" in n.whatsapp.sent[3][1][0]
    assert n.db.one("SELECT level FROM preferences WHERE name='futebol'")["level"] == "avoid"
    assert not n.db.one("SELECT 1 FROM stories WHERE sent IS NOT NULL")
    return n.db.one("SELECT * FROM games WHERE kind='fake'")


async def test_typed_answer_and_double_tap(n, drain):
    game = await first_game(n, drain)
    choice = json.loads(game["data"])["correct_index"]
    says(n, "ABC"[choice])
    says(n, "de novo", "button", button=f"game:{game['id']}:{choice}")
    await drain(n)
    assert n.db.score(reader(n)["id"]) == (1, 1)
    assert "amanhã cedo" in str(n.whatsapp.sent) and "streak" not in str(n.whatsapp.sent)
    assert streak.of(n.db, reader(n)["id"])["days"] == 0  # only the Manchete furada moves the streak
    assert "aosfatos.org" in str(n.whatsapp.sent)
    assert n.whatsapp.kinds().count("carousel") == 2
    assert n.db.one("SELECT status FROM editions")["status"] == "sent"


async def test_game_expires_and_late_tap_cannot_resend(n, drain):
    game = await first_game(n, drain)
    n.db.run("UPDATE tasks SET run_after='2000' WHERE kind='release_news'")
    await drain(n)
    says(n, "a", "button", button=f"game:{game['id']}:0")
    await drain(n)
    assert n.db.score(reader(n)["id"]) == (0, 0)
    assert n.whatsapp.kinds().count("carousel") == 2
    assert n.db.one("SELECT status FROM editions")["status"] == "sent"


async def test_playing_brings_another_game_the_next_morning(n, drain, monkeypatch):
    await first_game(n, drain)
    says(n, "a")
    await drain(n)
    tomorrow = (date.fromisoformat(n.today()) + timedelta(days=1)).isoformat()
    monkeypatch.setattr(n, "today", lambda: tomorrow)
    n.db.run("DELETE FROM seen")
    n.tick()
    await drain(n)
    says(n, "b")
    await drain(n)
    assert str(n.whatsapp.sent).count("amanhã cedo") == 2
    assert len(n.db.all("SELECT 1 FROM editions WHERE status='sent'")) == 2


@pytest.mark.parametrize("finished,verb", [(True, "leu"), (False, "abriu"), (None, None)])
async def test_follow_up_uses_first_edition_visit(n, drain, finished, verb):
    await first_game(n, drain)
    says(n, "pular")
    await drain(n)
    story = stories.activity(n.db, reader(n)["id"])[1]
    if verb:
        stories.record_visit(n.db, story["id"], "v", dict(active=8, scroll=100, finished=finished, source=False, back=False))
    n.whatsapp.sent.clear()
    n.db.run("UPDATE tasks SET run_after='2000' WHERE kind='welcome_read'")
    await drain(n)
    if verb:
        assert "caçadas em grupo?" in n.whatsapp.sent[0][1][0]
        assert f"vi que você {verb}" in n.whatsapp.sent[0][1][0] and story["data"]["headline"] in n.whatsapp.sent[0][1][0]
    else:
        assert not n.whatsapp.sent


async def test_offer_moves_to_latest_incoming_and_only_runs_once(n, drain):
    await first_game(n, drain)
    n.db.run("UPDATE readers SET last_incoming=?", iso(now() - timedelta(hours=23)))
    n.db.run("UPDATE tasks SET run_after='2000' WHERE kind='welcome_checks'")
    await drain(n)
    assert str(n.whatsapp.sent).count("um print ou um áudio") == 1


async def test_side_question_stays_pending(n, drain):
    asked = []

    async def converse(r):
        asked.append(r["id"])
    n.converse = converse
    n.llm.overrides[S.HostTurn] = lambda u: turn(next="handoff")
    says(n, "oi")
    await drain(n)
    says(n, "quem ganhou a corrida?")
    await drain(n)
    assert asked == [reader(n)["id"]] and reader(n)["onboarding_status"] == "pending"
    assert not n.db.one("SELECT 1 FROM preferences")


async def test_host_failure_does_not_block_the_reader(n, drain):
    def down(u):
        raise RuntimeError("down")
    n.llm.overrides[S.HostTurn] = down
    says(n, "oi")
    await drain(n)
    says(n, "ciência")
    await drain(n)
    assert reader(n)["onboarding_status"] == "done"


async def test_refused_list_becomes_buttons(n, drain):
    async def refuse(*a):
        raise httpx.HTTPStatusError("400", request=httpx.Request("POST", "https://x"), response=httpx.Response(400))
    n.whatsapp.topic_list = refuse
    says(n, "oi")
    await drain(n)
    assert n.whatsapp.kinds()[-1] == "buttons" and len(n.whatsapp.sent[-1][1][1]) == 3


async def test_forwarding_first_is_checked_then_welcomed(n, drain):
    says(n, "O WhatsApp vai cobrar", forwarded=True)
    await drain(n)
    assert n.whatsapp.kinds() == ["text", "link", "sticker", "buttons", "topic_list"]
    assert not n.db.one("SELECT * FROM preferences")
    assert n.db.one("SELECT step FROM onboarding")["step"] == "topics"


async def test_abandoned_onboarding_stays_pending_without_editions(n, drain):
    says(n, "oi")
    await drain(n)
    n.db.run("UPDATE readers SET created='2020-01-01T00:00:00'")
    n.db.run("UPDATE onboarding SET started='2020-01-01T00:00:00'")
    n.tick()
    await drain(n)
    assert reader(n)["onboarding_status"] == "pending" and not n.db.one("SELECT * FROM editions")
    says(n, "ciência")  # days later, still the Host
    await drain(n)
    assert reader(n)["onboarding_status"] == "done"


def test_old_database_gets_the_column(tmp_path):
    import sqlite3

    from nino.db import Database
    c = sqlite3.connect(tmp_path / "old.db")
    c.execute("CREATE TABLE readers(phone TEXT PRIMARY KEY, id TEXT UNIQUE NOT NULL, name TEXT, active INTEGER NOT NULL DEFAULT 1, last_incoming TEXT, created TEXT NOT NULL)")
    c.execute("INSERT INTO readers(phone,id,created) VALUES('1','a','2026')")
    c.commit()
    c.close()
    assert Database(tmp_path / "old.db").by_id("a")["onboarding_status"] == "pending"


async def test_first_edition_before_the_hour_does_not_replace_the_one_of_the_morning(n, drain, monkeypatch):
    clock = datetime(2026, 12, 30, 4, 33, tzinfo=timezone.utc)  # 1:33 in São Paulo
    monkeypatch.setattr("nino.flows.core.now", lambda: clock)
    monkeypatch.setattr(n, "today", lambda: "2026-12-30")
    n.cfg.edition_hour = 8
    r, _ = n.db.reader("5511999990000", "Ana")
    n.db.run("UPDATE readers SET onboarding_status='done' WHERE id=?", r["id"])
    assert n.request_edition(r["id"], first=True)
    await drain(n)
    assert n.db.one("SELECT day FROM editions")["day"] == "2026-12-29" and n.db.one("SELECT day FROM stories")["day"] == "2026-12-30"
    assert n.tick()["editions"] == 0
    clock = datetime(2026, 12, 30, 11, 7, tzinfo=timezone.utc)  # 8:07
    assert n.tick()["editions"] == 1 and n.tick()["editions"] == 0


ASK = "tecnologia é um mundo. o que te pega mais: chips, robôs ou apps?"


async def picks_a_broad_subject(n, drain):
    n.llm.overrides[S.HostTurn] = lambda u: turn(next="deepen", interests=["Tecnologia"], question=ASK)
    says(n, "oi")
    await drain(n)
    says(n, "Tecnologia", "button", button="hi:topic:tech")
    await drain(n)
    r = reader(n)
    assert n.whatsapp.sent[-1][1][0] == ASK and r["onboarding_status"] == "pending" and not n.db.one("SELECT 1 FROM editions")
    return r


async def test_a_broad_subject_is_narrowed_before_the_first_edition(n, drain):
    r = await picks_a_broad_subject(n, drain)
    heard = []
    n.llm.overrides[S.HostTurn] = lambda u: heard.append(u) or turn(next="finish", interests=["chips e semicondutores"], replaces=["tecnologia"])
    says(n, "chips")
    await drain(n)
    assert ASK in heard[0] and "<broad>Tecnologia</broad>" in heard[0]
    assert interest.asked(interest.of(n.db, r["id"])) == ["chips e semicondutores"]
    profile = await n.memory.read(r["id"], "/profile.md")
    assert "chips e semicondutores" in profile and "Tecnologia" not in profile
    assert reader(n)["onboarding_status"] == "done" and n.db.one("SELECT 1 FROM editions")
    n.db.run("UPDATE tasks SET run_after='2000' WHERE kind='welcome_go'")
    n.whatsapp.sent.clear()
    await drain(n)
    assert not n.whatsapp.sent  # already answered


@pytest.mark.parametrize("answers", [True, False])
async def test_the_broad_subject_stays_when_they_want_all_of_it_or_do_not_answer(n, drain, answers):
    r = await picks_a_broad_subject(n, drain)
    n.llm.overrides[S.HostTurn] = lambda u: turn(next="finish")
    if answers:
        says(n, "tudo")
    else:
        n.db.run("UPDATE tasks SET run_after='2000' WHERE kind='welcome_go'")
    await drain(n)
    assert interest.asked(interest.of(n.db, r["id"])) == ["Tecnologia"]
    assert reader(n)["onboarding_status"] == "done" and "notícias sobre tecnologia" in str(n.whatsapp.sent) and str(n.whatsapp.sent).count(ASK) == 1


async def test_the_conversation_asks_once_and_replaces_the_subject(n, drain):
    from test_agent import AIMessage, ScriptedModel, call
    r, _ = n.db.reader("5583999990000")
    n.db.run("UPDATE readers SET onboarding_status='done', created='2999'")
    interest.prefer(n.db, r["id"], "Tecnologia", "more")
    m = ScriptedModel(seen=[], messages=iter([AIMessage("tudo bem?"), AIMessage("bom dia!\n\n" + ASK), call("refine_interest", broad=["Tecnologia"], specific=["robôs"]), AIMessage("fechado, robôs.")]))
    n.llm.chat = lambda role, max_tokens=0: m
    says(n, "oi")
    says(n, "bom dia")  # an ordinary question does not count as having asked
    await drain(n)
    assert [s[1][0] for s in n.whatsapp.sent] == ["tudo bem?", "bom dia!", ASK] and all("# Temas amplos demais" in str(m.seen[k][0].content) for k in (0, 1))
    says(n, "robôs")
    await drain(n)
    assert "# Temas amplos demais" not in str(m.seen[2][0].content)
    assert interest.asked(interest.of(n.db, r["id"])) == ["robôs"]
