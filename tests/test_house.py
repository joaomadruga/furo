"""the news (Portuguese) and Morning Brew (English) come first; the other outlets complete the edition."""
import json
from datetime import date

import httpx
from conftest import PAGE, FakeLLM, FakeWeb

from furo import language
from furo import schemas as S
from furo.agents.reporter import Reporter
from furo.news import Hit, News, known, outlet, split_issue

TODAY = date(2026, 12, 29)
BODY = "Um parágrafo com [link](https://x.com/a?b=1) e fatos. " * 20
ISSUE = f"""# 28/12/2026

28 de dezembro de 2026 • Tempo de leitura: 8 minutos

##### **retrovisor**

{BODY}

###### MUNDO

# Os EUA vão atacar Cuba?

![](https://img/x.png)

{BODY}

![](https://img/second.png)

### Um subtítulo

O fim da primeira.

###### APRESENTADO POR MARCA

# Compre este produto agora

{BODY}

###### SAÚDE

# O câncer que dá para ver

{BODY}
"""
U = "https://thenewscc.beehiiv.com/p/28-12-2026"


def web(cfg, asked, pages, found=()):
    cfg.firecrawl_api_key = "test"

    def answer(r):
        b = json.loads(r.content)
        asked.append(b)
        return httpx.Response(200, json={"data": {"web": list(found)} if "query" in b else pages.get(b["url"], {})})
    return News(cfg, httpx.AsyncClient(transport=httpx.MockTransport(answer)))


def test_issue_becomes_stories_without_the_ads():
    stories = split_issue(U, ISSUE)
    assert [h.url for h, _ in stories] == [f"{U}#os-eua-vao-atacar-cuba", f"{U}#o-cancer-que-da-para-ver"]
    assert stories[0][0].date == "2026-12-28" and "O fim da primeira." in stories[0][1] and "http" not in stories[0][1]


def test_names():
    assert outlet(U) == "the news" and outlet("https://www.morningbrew.com/stories/x") == "Morning Brew" and known(U)


async def test_portuguese_reads_the_news_once_for_everybody(cfg):
    asked = []
    old = U.replace("28-12", "01-12")
    n = web(cfg, asked, {"https://thenewscc.beehiiv.com/": {"links": [U, f"{U}?a=1", old, "https://thenewscc.beehiiv.com/subscribe"]},
                         U: {"markdown": ISSUE}, old: {"markdown": ISSUE.replace("28 de dezembro", "1 de dezembro")}})
    with language.using("pt"):
        hits = await n.front_page(["x"], TODAY)
        await n.front_page(["x"], TODAY)
        assert len(hits) == 2 and "O fim da primeira." in await n.read(hits[0].url)
    assert len(asked) == 3 and not any("query" in b for b in asked)


async def test_each_story_of_an_issue_has_its_own_picture(cfg):
    """The share picture is the one of the whole issue."""
    n = web(cfg, [], {U: {"markdown": ISSUE, "metadata": {"ogImage": "https://img/issue.png"}}})
    pages = [await n.page(f"{U}{x}") for x in ("#os-eua-vao-atacar-cuba", "#o-cancer-que-da-para-ver", "")]
    assert [p.photo for p in pages] == ["https://img/x.png", "", ""]


async def test_english_searches_morning_brew(cfg):
    asked = []
    m = "https://www.morningbrew.com/stories"
    n = web(cfg, asked, {m: {"links": [f"{m}/b-story", f"{m}/a-story", "https://www.morningbrew.com/games"]}},
            [{"url": "https://morningbrew.com/stories/a-story?utm=1", "title": "A"}, {"url": "https://morningbrew.com/topic/ai", "title": "AI"}])
    with language.using("en"):
        hits = await n.front_page(["ai"], TODAY)
    assert [(h.url, h.title) for h in hits] == [(f"{m}/a-story", "A"), (f"{m}/b-story", "b story")]
    assert next(b for b in asked if "query" in b)["includeDomains"] == ["morningbrew.com"]


class HouseWeb(FakeWeb):
    def __init__(self, count):
        super().__init__()
        self.hits, self.searched = [Hit(f"{U}#{i}", f"t{i}", "", "2026-12-28") for i in range(count)], 0
        self.pages |= {h.url: PAGE for h in self.hits}

    async def front_page(self, queries, today):
        return self.hits

    async def search(self, query, **k):
        self.searched += 1
        return [Hit("https://g1.globo.com/1", "outra", "")]


async def test_other_outlets_only_complete_the_edition():
    llm = FakeLLM()
    llm.overrides[S.Selection] = lambda u: S.Selection(indexes=[0, 1, 2])
    for count, total, searches in ((3, 3, False), (1, 2, True), (0, 1, True)):
        w = HouseWeb(count)
        w.pages["https://g1.globo.com/1"] = PAGE
        with language.using("pt"):
            got = await Reporter(llm, w).of_the_day("", set(), today=TODAY)
        assert len(got) == total and bool(w.searched) == searches and [f.outlet for f in got][:count] == ["the news"] * count
