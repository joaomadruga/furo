"""The streak, the place of the game and the photos."""
import io
from datetime import timedelta

from PIL import Image

from nino import language, photos, streak, tones
from nino import schemas as S
from nino.agents.photo_editor import PhotoEditor
from nino.db import iso, now
from nino.flows import edition
from nino.flows.edition import quiz_place


def answer(db, days_ago, correct=1, kind="quiz"):
    at = iso(now() - timedelta(days=days_ago))
    db.run("INSERT INTO games(id,reader,kind,data,answer,correct,created,answered) VALUES(?,'r',?,'{}','0',?,?,?)", f"{kind}{days_ago}{correct}", kind, correct, at, at)


def received(db, days_ago, quiz='{"at":1}'):
    at = iso(now() - timedelta(days=days_ago))
    db.run("INSERT INTO stories(id,token,reader,edition,position,day,topic,tags,data,sent,created) VALUES(?,?,'r','e',0,'d','t','[]',?,?,?)",
           f"s{days_ago}", f"s{days_ago}", f'{{"quiz":{quiz}}}', at, at)


async def test_streak(n):
    db = n.db
    assert streak.of(db, "r")["days"] == 0
    for d in range(6):
        received(db, d, "null" if d == 2 else '{"at":1}')
    answer(db, 5)
    answer(db, 3, correct=0)  # a wrong answer counts
    answer(db, 1, kind="gap")  # so does the one in the chat
    answer(db, 1)  # but a day counts once
    s = streak.of(db, "r")
    assert (s["days"], s["best"], s["today"]) == (2, 2, False)  # broken 4 days ago; the day with no game is neutral; today is still open
    assert s["week"] == ["free", "done", "missed", "done", "free", "done", "open"]
    answer(db, 0, kind="fake")
    assert not streak.of(db, "r")["today"]  # only the Manchete furada
    answer(db, 0)
    assert streak.of(db, "r")["days"] == 3 and "3 dia(s)" in streak.note(streak.of(db, "r"))


def test_the_streak_counts_the_answer_of_now():
    assert [streak.after({"days": d, "today": t}) for d, t in ((0, False), (3, False), (4, True))] == [1, 4, 4]
    with language.using("pt"):
        assert streak.seal(1) == ("1 dia", "de streak") and streak.seal(4) == ("4 dias", "de streak")
        said = [streak.line({"days": d, "past": p, "today": t}) for d, p, t in ((0, 0, False), (3, 0, False), (3, 3, False), (4, 3, False), (4, 0, True))]
        assert said == ["🔥 Sua streak começou!", "🔥 4 dias seguidos!", "🔥 4 dias, seu recorde!", "🔥 5 dias seguidos!", "🔥 Streak de hoje já garantida!"]
    with language.using("en"):
        assert streak.seal(1) == ("1 day", "streak") and streak.line({"days": 3, "past": 0, "today": False}) == "🔥 4 days in a row!"


def test_game_comes_right_after_what_it_asks():
    a = ["abre", "segue", "o polvo tem:", "- um", "- são **oito** braços", "- três", "fim", "oito países viram"]
    assert quiz_place(a, "O polvo usa oito braços", "Oito") == 6  # after the list, never inside it
    assert quiz_place(a, "O estudo saiu em oito países", "oito") == 8  # the block that shares the sentence, not the first with the word
    assert quiz_place(["só"], "é só", "só") == 1
    assert quiz_place(["a", "Pesquisadores filmaram polvos caçando", "c"], "Pesquisadores filmaram polvos na caçada", "na caçada") == 2  # told in other words
    assert quiz_place(["a", "b"], "Uma coisa nunca contada", "nunca") is None


def picture(w, h, kind="PNG"):
    b = io.BytesIO()
    Image.new("RGB", (w, h), "red").save(b, kind)
    return b.getvalue()


def test_photos_are_found_with_their_credit():
    md = "![](https://a.com/logo.png)\n\n![Uma praia](https://a.com/praia.png?x=1)\n\n(Imagem: Eric Lee \\| Reuters)\n\nTexto.\n\n![](https://a.com/x.gif)"
    found = photos.find(md, "https://a.com/capa.jpg")
    assert [f.url for f in found] == ["https://a.com/praia.png?x=1"] and photos.credit(found[0]) == "Eric Lee / Reuters"
    assert [f.url for f in photos.find("sem fotos", "https://a.com/capa.jpg")] == ["https://a.com/capa.jpg"] and photos.credit(photos.Found("u", around="Um texto longo")) == ""
    globo = "https://s2.glbimg.com/x=/0x0:9x9/filters:strip_icc()/i.s3/praia.jpg"
    assert photos.find(f"![a]({globo})")[0].url == globo
    assert photos._prepare(found[0], picture(300, 300)) is None and photos._prepare(found[0], picture(3000, 500)) is None
    p = photos._prepare(found[0], picture(2800, 1400))
    assert (p.width, p.height) == (1400, 700) and p.webp[8:12] == b"WEBP"


async def test_photos_never_reach_our_own_network():
    assert not await photos._public("localhost") and not await photos._public("169.254.169.254")


async def test_only_relevant_photos(n):
    choice = lambda k, ok, at: S.PhotoChoice(photo=k, shows="", relevant=ok, paragraph=at, alt="a")
    n.llm.overrides[S.Photos] = lambda u: S.Photos(photos=[choice(1, True, 99), choice(0, False, 0), choice(7, True, 0)])
    ps = [photos._prepare(photos.Found(f"https://a/{i}"), picture(600, 400)) for i in range(2)]
    assert [(c.photo, c.paragraph) for c in await PhotoEditor(n.llm).choose("h", ["a", "b"], ps)] == [(1, 1)]


def test_the_page_takes_the_tones_of_its_picture(tmp_path):
    def rgb(c):
        return [int(c[i: i + 2], 16) for i in (1, 3, 5)]

    for color, strongest in (((20, 60, 160), 2), ((120, 40, 20), 0), ((10, 90, 30), 1)):
        found = [rgb(c) for c in tones.of(Image.new("RGB", (600, 400), color))]
        assert len(found) == 5 and all(max(c) == c[strongest] and min(c) > 120 for c in found)  # the hue stays, light enough for ink text
    r, g, b = rgb(tones.of(Image.new("RGB", (60, 40), (90, 90, 90)))[0])
    assert max(r, g, b) - min(r, g, b) < 6  # a black and white photo does not gain a color
    late = tmp_path / "late.png"
    assert tones.of_file(late) is None
    late.write_bytes(picture(60, 40))
    assert len(tones.of_file(late)) == 5  # a failure is not remembered


async def test_headings_follow_the_blocks_that_were_split(n):
    item = (await n.writer.news([], "")).items[0].model_dump()
    i = S.NewsItem.model_validate({**item, "article": ["abre", "segue\n- um\n- dois", "fim"], "section_headings": [None, "O que muda?", "E agora?"]})
    assert i.article == ["abre", "segue", "- um", "- dois", "fim"]
    assert i.section_headings == [None, "O que muda?", None, None, "E agora?"]
    long = S.NewsItem.model_validate({**item, "article": ["a\n- b"] * 16})
    assert len(long.article) == 32  # the limit counts what the Writer sent


async def test_every_story_has_a_game_unless_it_is_heavy(n):
    octopus = (await n.writer.news([], "")).items[1]  # the Writer sent none
    source = S.Source(url="https://a.com/1", outlet="A", title="t", excerpts=[])
    q = await edition._quiz(n, octopus, source)
    assert q and q["options"][q["correct_index"]] == "o código"
    assert await edition._quiz(n, octopus.model_copy(update={"heavy": True}), source) is None
    n.llm.overrides[S.Check] = lambda u: S.Check(reason="", result="silent")
    assert await edition._quiz(n, octopus, source) is None  # nothing that the Checker refused
