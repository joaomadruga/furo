"""The photo of a cover comes from a link that a page chose, so it is not trusted."""
import httpx
import pytest
from test_flows import play

from nino import news as news_module
from nino import schemas as S
from nino.flows import edition
from nino.news import News, _share_picture
from nino.schemas import NewsItem, Source


def source(**k):
    return Source(**{"url": "https://a.com/1", "outlet": "a.com", "title": "t", "excerpts": [], "photo": "https://a.com/robo.jpg", **k})


@pytest.fixture
def web(cfg, monkeypatch):
    asked = []

    async def address(host):
        return {"a.com": "93.184.216.34", "cdn.com": "93.184.216.35"}.get(host)
    monkeypatch.setattr(news_module, "_public_address", address)

    def answer(req):
        asked.append((str(req.url), req.headers["host"], req.extensions.get("sni_hostname")))
        return {"/ok.jpg": httpx.Response(200, content=b"photo"), "/moved": httpx.Response(302, headers={"location": "https://cdn.com/ok.jpg"}),
                "/inside": httpx.Response(302, headers={"location": "https://metadata.internal/"}), "/plain": httpx.Response(302, headers={"location": "http://a.com/ok.jpg"}),
                "/loop": httpx.Response(302, headers={"location": "/loop"}), "/huge": httpx.Response(200, content=b"x" * 13_000_000)}.get(req.url.path, httpx.Response(404))
    w = News(cfg, httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    w.asked = asked
    return w


async def test_download_connects_to_the_checked_address(web):
    assert await web.photo("https://a.com/ok.jpg") == b"photo"
    assert web.asked == [("https://93.184.216.34/ok.jpg", "a.com", "a.com")]
    assert await web.photo("https://a.com/moved") == b"photo" and web.asked[-1][1] == "cdn.com"


@pytest.mark.parametrize("url", ["http://a.com/ok.jpg", "https://a.com:8080/ok.jpg", "https://metadata.internal/", "https://a.com/inside", "https://a.com/plain",
                                 "https://a.com/loop", "https://a.com/huge", "https://a.com/404", "data:image/png;base64,AA==", "file:///etc/passwd", "https://", ""])
async def test_unsafe_downloads_are_refused(web, url):
    assert await web.photo(url) is None


@pytest.mark.parametrize("host", ["127.0.0.1", "10.0.0.1", "169.254.169.254", "192.168.0.1", "localhost", "::1", "0.0.0.0"])
async def test_our_own_network_is_never_public(host):
    assert await news_module._public_address(host) is None


def test_share_picture():
    assert _share_picture({"ogImage": "/a.jpg"}, "https://a.com/x/1") == "https://a.com/a.jpg"
    assert _share_picture({"og:image": ["https://b.com/1.jpg", "2"]}, "https://a.com") == "https://b.com/1.jpg" and _share_picture({}, "https://a.com") == ""


async def test_cover_uses_the_photo_of_the_page_and_names_only_the_outlet(n, monkeypatch):
    drawn = []
    ready = n.writer.ready

    async def spy(artwork, texts, photo=None, drawing=None, values=None):
        drawn.append((artwork, photo, drawing))
        return await ready(artwork, texts, photo, drawing, values)
    n.writer.ready = spy
    item = {"source": 0, "summary": "s", "label": "l", "topic": "mundo", "tags": [], "article": ["a"], "quiz": None}
    news = [(NewsItem(headline="Lumen abre o robô", **item), source()), (NewsItem(headline="Polvos dão socos", **item), source(photo="")),
            (NewsItem(headline="Enchente no Sul", heavy=True, **item), source()), (NewsItem(headline="Enchente no Norte", heavy=True, **item), source(photo=""))]
    assert len(await edition._covers(n, news)) == 4
    by = {a.alt.split(" (")[0]: rest for a, *rest in ((a, a, p, d) for a, p, d in drawn)}
    a, p, d = by["Lumen abre o robô"]
    assert d is None
    assert p.focus == (.6, .4) and "a.com" in a.html and "Foto" not in a.html and "--from-photo" in a.css
    a, p, d = by["Polvos dão socos"]
    assert p is None and d and "data-peek" not in a.html
    a, p, d = by["Enchente no Sul"]
    assert p and "--overcast" in a.css and "data-peek" not in a.html
    a, p, d = by["Enchente no Norte"]
    assert p is None and d is None and "data-peek" not in a.html  # nobody draws a tragedy


async def test_a_bad_photo_never_stops_the_cover(n):
    f = source()
    assert await edition._photo(n, f, "s")
    n.llm.overrides[S.PhotoCheck] = lambda u: S.PhotoCheck(shows="um logo", reason="", usable=False, x=0, y=0)
    assert await edition._photo(n, f, "s") is None

    async def down(*a):
        raise RuntimeError("down")
    del n.llm.overrides[S.PhotoCheck]
    n.writer.look = down
    assert await edition._photo(n, f, "s") is None
    n.reporter.web.photo = down
    assert await edition._photo(n, f, "s") is None
    n.cfg.story_photos = False
    assert await edition._photo(n, f, "s") is None


async def test_the_reader_gets_a_jpg_with_the_photo(n, drain):
    await play(n, drain)
    assert any(kind == "PhotoCheck" for _, kind, _ in n.llm.requests)
    assert list(n.cfg.media.glob("*.jpg")) and not list(n.cfg.media.glob("*.png"))
