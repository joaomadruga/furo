"""More news when the reader asks, never the same event twice in a chat, and wide enough a search."""
import json

import pytest
from conftest import PAGE, PAGE2
from test_agent import AIMessage, ScriptedModel, call
from test_flows import reader, says

from nino import interest
from nino import schemas as S
from nino.news import Hit
from nino.flows import edition

PHONE = "5583999990000"


@pytest.fixture
async def r(n, drain):
    r, _ = n.db.reader(PHONE)
    n.db.run("UPDATE readers SET onboarding_status='done', created='2999', last_incoming='2999'")
    n.request_edition(r["id"])
    await drain(n)
    n.whatsapp.sent.clear()
    n.llm.requests.clear()
    return r


def more_pages(n, pages):
    n.web.pages |= pages

    async def search(q, **k):
        return [Hit(u, u, "", "1 day ago") for u in pages]
    n.web.search = search


async def test_asking_for_more_sends_another_set_now(n, drain, r):
    more_pages(n, {"https://c.com/9": PAGE, "https://d.com/9": PAGE2})
    n.llm.overrides[S.NewsSelection] = lambda u: S.NewsSelection(picks=[S.NewsPick(index=0, asked=0), S.NewsPick(index=1, asked=-1)])
    m = ScriptedModel(seen=[], messages=iter([call("send_more_news", subjects=["IA"]), AIMessage("já estou buscando.")]))
    n.llm.chat = lambda role, max_tokens=0: m
    says(n, "não gostei das de hoje, quero mais IA")
    await drain(n)
    assert "The search started" in str(m.seen[1][-1].content)
    said = str(n.whatsapp.sent)
    assert "já estou buscando." in said and "Lumen abre" in said and "Bora jogar" not in said
    rows = n.db.all("SELECT day,status FROM editions ORDER BY created")
    assert len(rows) == 2 and rows[1]["day"].endswith("#1") and {x["status"] for x in rows} == {"sent"}
    assert edition._count(n, r["id"]) == 1  # the invitations and the new subjects follow the edition of the day
    select = next(u for _, k, u in n.llm.requests if k == "NewsSelection")
    assert "0. IA" in select and "<sent>\n- " in select and "Lumen abre o código" in select.split("<sent>")[1]
    assert {s["day"] for s in n.db.all("SELECT day FROM stories")} == {n.today()}
    assert not n.request_edition(r["id"])  # the one of the day is not touched


async def test_nothing_new_is_said_and_there_is_a_limit(n, drain, r):
    n.llm.overrides[S.NewsSelection] = lambda u: S.NewsSelection(picks=[S.NewsPick(index=0, asked=0, repeats=True), S.NewsPick(index=1, asked=-1)])
    more_pages(n, {"https://c.com/9": PAGE, "https://d.com/9": PAGE2})
    for _ in range(3):
        assert n.request_more(r["id"], ["IA"]) == "making" and n.request_more(r["id"], ["IA"]) == "busy"
        await drain(n)
    assert n.request_more(r["id"], ["IA"]) == "limit"
    assert [s[1][0] for s in n.whatsapp.sent] == [edition.NO_MORE[1].format(" sobre IA")] * 3  # neither a repeated event nor something they did not ask for


async def test_asking_before_the_edition_of_the_day_brings_it(n):
    r, _ = n.db.reader(PHONE)
    assert n.request_more(r["id"], []) == "edition" and n.request_more(r["id"], []) == "busy"


async def test_the_spare_stories_take_the_place_of_the_refused_ones(n):
    from nino.schemas import Source
    r, _ = n.db.reader(PHONE)
    pages = [Source(url=f"https://x.com/{i}", outlet="x.com", title=f"t{i}", excerpts=[S.Excerpt(fact="f", quote="q")]) for i in range(6)]
    rounds = []

    async def sources(*a, **k):
        return pages

    async def same(f):
        return f

    async def write(n_, part, *a):
        rounds.append([f.title for f in part])
        item = n.llm.structured("writer", "", "", S.News)
        news = (await item).items[0]
        return [(news, part[0])]  # the Checker refused all the others
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(edition, "_sources", sources)
        mp.setattr(edition, "_write_news", write)
        mp.setattr(n.reporter, "deepen", same)
        data = await edition.create_news(n, r["id"])
    assert rounds == [["t0", "t1", "t2"], ["t3", "t4", "t5"]] and [x["url"] for x in data["items"]] == ["https://x.com/0", "https://x.com/3"]


async def test_every_subject_they_choose_is_saved_and_the_answer_knows_it(n, drain, r):
    for x in ("IA", "ciência"):
        interest.prefer(n.db, r["id"], x, "more")
    chosen = ["modelos de IA", "chips de IA", "robôs", "segurança de IA"]
    m = ScriptedModel(seen=[], messages=iter([call("refine_interest", broad=["IA"], specific=["todos", *chosen]), AIMessage("fechado.")]))
    n.llm.chat = lambda role, max_tokens=0: m
    says(n, "todos esses")
    await drain(n)
    asked = interest.asked(interest.of(n.db, r["id"]))
    assert {*chosen, "ciência"} <= set(asked) and not {"IA", "todos"} & set(asked)
    assert all(x in str(m.seen[1][-1].content) for x in (*chosen, "not for now"))


def test_more_subjects_than_searches_take_turns():
    found = [interest.Interest(f"s{i}", "more", True) for i in range(6)] + [interest.Interest("seen", "more")]
    first, second = interest.asked(found), interest.asked(found, 1)
    assert first[:4] == ["s0", "s1", "s2", "s3"] and second[:4] == ["s4", "s5", "s0", "s1"] and first[-1] == second[-1] == "seen"
    assert interest.asked(found[:4], 1) == ["s0", "s1", "s2", "s3"]


def test_a_date_with_only_the_month_still_says_it_is_old():
    from datetime import date
    from nino.agents.reporter import MAX_AGE, _age
    assert _age("2026-07", date(2027, 1, 1)) > MAX_AGE and _age("2026-12", date(2027, 1, 1)).days == 1 and _age("2027-01", date(2027, 1, 20)).days == 0
    assert _age("", date(2027, 1, 1)) is None
