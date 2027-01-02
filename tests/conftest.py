"""Fakes for the LLM, news and WhatsApp. Database, memory, queue and renderer are the real ones."""
from __future__ import annotations

import asyncio
import traceback

import pytest

from nino import schemas as S
from nino.config import Config
from nino.news import Hit, Page
from nino.render.onboarding import PHOTOS

PAGE = "A empresa Lumen anunciou nesta segunda que vai abrir o código do seu novo robô de cozinha para universidades brasileiras."
PAGE2 = "Pesquisadores filmaram polvos dando socos em peixes durante caçadas em grupo no Mar Vermelho, segundo o estudo publicado."
RUMOR = "É falso que o WhatsApp vai cobrar de quem não encaminhar a mensagem para dez contatos, informou a empresa ao site."


class FakeWeb:
    def __init__(self):
        self.pages = {"https://a.com/1": PAGE, "https://b.com/2": PAGE2, "https://aosfatos.org/3": RUMOR}
        self.no_evidence = False
        self.photos = {"https://a.com/1": "https://a.com/robo.jpg"}  # the other page has none

    async def search(self, query, **k):
        return [] if self.no_evidence else [Hit("https://a.com/1", "Lumen abre código", "", "2 hours ago"), Hit("https://b.com/2", "Polvos dão socos", "", "2 hours ago")]

    async def checks(self, query, limit=5):
        return [] if self.no_evidence else [Hit("https://aosfatos.org/3", "WhatsApp vai cobrar de quem não encaminhar", "false")]

    async def page(self, url):
        return Page(self.pages[url], self.photos.get(url, "")) if url in self.pages else None

    async def front_page(self, queries, today):
        return []

    async def cited(self, url):
        return []

    async def photos(self, url):
        return []

    async def read(self, url):
        return self.pages.get(url)

    async def photo(self, url):
        return (PHOTOS / "tech.jpg").read_bytes()


class FakeLLM:
    def __init__(self):
        self.requests, self.overrides = [], {}

    def chat(self, role, max_tokens=0):
        raise AssertionError("tests never call a real LLM")

    async def structured(self, role, system, user, kind, max_tokens=0):
        self.requests.append((role, kind.__name__, user))
        if kind in self.overrides:
            return self.overrides[kind](user)
        if kind is S.SearchPlan:
            return S.SearchPlan(queries=["robôs"])
        if kind is S.NewsSelection:
            k = 0 if "<asked>" in user else -1
            return S.NewsSelection(picks=[S.NewsPick(index=0, asked=k), S.NewsPick(index=1, asked=k)])
        if kind is S.FitReview:
            return S.FitReview(stories=[S.Fit(index=i, reason="", fits=True) for i in range(10)])
        if kind is S.Taste:
            return S.Taste(description="Acompanha robôs e espaço.", tags=["robôs", "espaço"])
        if kind is S.Selection:
            return S.Selection(indexes=[0, 1])
        if kind is S.Reading:
            for p in (PAGE, PAGE2, RUMOR):
                if p in user:
                    return S.Reading(useful=True, title=p[:60], excerpts=[S.Excerpt(fact=p, quote=p[:70].rsplit(" ", 1)[0]),
                                                                       S.Excerpt(fact="Inventado", quote="esta frase não existe em lugar nenhum da página")])
        if kind is S.Check:
            is_fake = "whatsapp vai cobrar" in user.split("</claim>")[0].casefold()
            return S.Check(reason="ok", result="contradicts" if is_fake else "supports")
        if kind is S.News:
            return S.News(items=[S.NewsItem(source=0, headline="Lumen abre o código de robô de cozinha", summary="Universidades vão poder usar.", label="Robô aberto",
                                            topic="tecnologia", tags=["robôs"], article=["A Lumen vai abrir o código.", "Vale para universidades."],
                                            quiz=S.Quiz(before="A Lumen vai abrir", answer="o código", after="do robô", wrong=["o bico", "uma padaria"])),
                                 S.NewsItem(source=1, headline="Polvos dão socos em peixes durante a caça", summary="Foram filmados no Mar Vermelho.", label="Polvos",
                                            topic="ciência", tags=["animais"], article=["O estudo filmou caçadas em grupo."], quiz=None)])
        if kind is S.GapStory:
            return S.GapStory(source=0, before="Lumen vai abrir", answer="o código", after="do robô de cozinha", wrong=["o bico", "uma padaria"], context="A Lumen vai abrir o código.")
        if kind is S.FakeStory:
            return S.FakeStory(real=[S.RealCard(source=0, headline="Lumen abre o código de robô de cozinha", context="Para universidades."),
                                       S.RealCard(source=1, headline="Polvos dão socos em peixes durante a caça", context="Foram filmados.")],
                                fake_headline="WhatsApp vai cobrar de quem não encaminhar corrente", fake_context="É falso, segundo o Aos Fatos.")
        if kind is S.Triage:
            return S.Triage(reason="", worth_checking="bom dia" not in user, claim="O WhatsApp vai cobrar de quem não encaminhar a mensagem")
        if kind is S.Ruling:
            return S.Ruling(reasoning="", verdict="false", explanation="É boato antigo, segundo o Aos Fatos.", evidence=[0])
        if kind is S.ReadingQuestion:
            return S.ReadingQuestion(question="o que você achou das caçadas em grupo?")
        if kind is S.PhotoCheck:
            return S.PhotoCheck(shows="Um robô", reason="", usable=True, x=.6, y=.4)
        if kind is S.DrawingIdeas:
            return S.DrawingIdeas(objects=["um robô", "uma panela", "um fogão"])
        if kind is S.Drawing:
            return S.Drawing(svg='<rect x="60" y="100" width="480" height="400" fill="var(--coral)"/>')
        if kind is S.DrawingCheck:
            return S.DrawingCheck(sees="Uma panela", usable=True, score=4)
        if kind is S.HostTurn:
            return S.HostTurn(reason="", interests=["espaço"], avoid=[], next="finish")
        if kind is S.NewsPlan:
            return S.NewsPlan(beats=["o anúncio", "como funciona", "o que vem"])
        if kind is S.DebatePlan:
            return S.DebatePlan(tension="", questions=["a?", "b?", "c?"], guests=[S.Guest(name=x, role="especialista", work="robôs", specialty="robôs de cozinha.", voice=v, stance="s")
                                for x, v in (("Rosa", "feminine"), ("Davi", "masculine"), ("Nina", "feminine"))])
        if kind is S.Line:
            return S.Line(move="", text=f"Fala número {len(self.requests)}.")
        if kind is S.SpeechCheck:
            return S.SpeechCheck(reason="", unsupported=[])
        if kind is S.MemoryUpdate:
            return S.MemoryUpdate(changed=False)
        raise AssertionError(kind)


class FakeWhatsApp:
    def __init__(self):
        self.sent, self.break_next = [], 0

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        async def send(*a, **k):
            if name != "mark_read":
                if self.break_next:
                    self.break_next -= 1
                    raise RuntimeError("down")
                self.sent.append((name, a[1:], k))
            return {}
        return send

    def kinds(self):
        return [s[0] for s in self.sent]


class FakeVoice:
    def __init__(self):
        self.said, self.length = [], 1

    async def say(self, text, part):
        self.said.append((part, text))
        return b"\0\0" * 24_000 * self.length


class FakeEars:
    text = "quero saber de energia solar"

    def __init__(self):
        self.languages = []

    async def hear(self, audio, kind, language="en"):
        self.languages.append(language)
        return self.text


@pytest.fixture(autouse=True)
def _no_pause(monkeypatch):
    monkeypatch.setattr("nino.flows.onboarding.PAUSE", 0)
    monkeypatch.setattr("nino.flows.core.PAUSE", 0)
    monkeypatch.setattr("nino.news.SEARCH_GAP", 0)
    monkeypatch.setattr("nino.news.RETRY_AFTER", 0)


@pytest.fixture(autouse=True)
def _portuguese(monkeypatch):
    """These tests read the texts in Portuguese. tests/test_language.py covers the default, English, and the switch."""
    monkeypatch.setattr("nino.language.DEFAULT", "pt")


@pytest.fixture
def cfg(tmp_path):
    return Config(_env_file=None, data_dir=tmp_path, public_url="https://nino.test", kapso_webhook_secret="s", tick_secret="t", edition_hour=0, template_teaser="")


@pytest.fixture
async def n(cfg):
    from nino.app import assemble
    async with assemble(cfg, llm=FakeLLM(), web=FakeWeb(), whatsapp=FakeWhatsApp(), voice=FakeVoice(), ears=FakeEars()) as core:
        core.web = core.reporter.web
        yield core


@pytest.fixture
def drain():
    async def f(n, limit=30):
        """Runs the queue until it is empty, without the server's endless loop."""
        async with asyncio.timeout(limit):
            while t := n.db.take():
                try:
                    await n.execute(t)
                    n.db.finish(t["id"])
                except Exception as e:
                    traceback.print_exc()
                    n.db.run("UPDATE tasks SET run_after='2000' WHERE id=?", t["id"])
                    if n.db.fail(t, str(e)):
                        await n.report_failure(t)
                    n.db.run("UPDATE tasks SET run_after='2000' WHERE id=?", t["id"])
    return f
