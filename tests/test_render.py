import re
from io import BytesIO

import pytest
from PIL import Image, ImageChops

from nino.agents.writer import Writer
from nino.render import ArtworkRejected, Renderer, ready_made
from nino.render.onboarding import PHOTOS
from nino.render.photo import Photo, usable
from nino.schemas import Drawing, DrawingCheck, DrawingIdeas

GOOD = '<div data-logo="color" style="position:absolute;left:60px;top:50px;width:170px"></div>'


@pytest.fixture
async def r():
    x = Renderer()
    yield x
    await x.close()


async def problems(r, html, css="", required=("Olá",), allowed=()):
    try:
        await r.render(html, css, "card", allowed=list(allowed), required=list(required))
        return ""
    except ArtworkRejected as e:
        return " ".join(e.problems)


def p(css, t="Olá"):
    return f'{GOOD}<p style="position:absolute;left:100px;top:300px;font-size:90px;{css}">{t}</p>'


async def test_approves_and_measures(r):
    assert await problems(r, p("")) == ""
    pic = await r.render(p(""), "", "card", allowed=[], required=["Olá"])
    from io import BytesIO
    from PIL import Image
    assert Image.open(BytesIO(pic.jpg)).size == (1200, 628)


@pytest.mark.parametrize("html,expected", [
    (p("left:1100px;white-space:nowrap", "Olá Olá"), "leaves the image"),
    (p("font-size:18px"), "minimum is 30"),
    (p("color:#A9D2FF"), "contrast"),
    (p("opacity:.2"), "invisible"),
    (p("left:70px;top:70px"), "on top of"),
    (p("", "Olá") + '<p style="position:absolute;left:100px;top:310px;font-size:90px">Olá</p>', "overlap"),
    (p("", "Olá, a bolsa caiu 40%"), "Unapproved"),
    (p("", "Tchau"), "Missing exact text"),
    ('<p style="font-size:90px;margin:200px">Olá</p>', "logo is missing"),
    (GOOD + '<div data-peek="rindo"></div>', "does not exist"),
    (f'{GOOD}<div style="position:absolute;left:100px;top:300px;width:60px;height:80px;overflow:hidden"><p style="font-size:90px">Olá</p></div>', "is cut"),
    (p("") + '<div style="position:absolute;left:90px;top:300px;width:60px;height:120px;background:#FF9277;pointer-events:none"></div>', "is covered"),
    (p("") + '<svg viewBox="0 0 10 10" style="position:absolute;left:90px;top:290px;width:120px"><circle cx="5" cy="5" r="5" fill="#FF9277"/></svg>', "is covered"),
])
async def test_rejects(r, html, expected):
    assert expected in await problems(r, html)


@pytest.mark.parametrize("css", ["p{background:url(https://x.com/a.png)}", "@import 'x';", "p{background:u\\72l(x)}",
                                 "p::after{content:'mentira'}", "p::before{content:'“'}", "p::before{content:open-quote}", "p{}</style><script>1</script>"])
async def test_dangerous_css(r, css):
    assert re.search(r"cannot use|No text or quotes|Invalid CSS", await problems(r, p(""), css))


async def test_empty_content_and_background_decoration_pass(r):
    assert await problems(r, '<div style="position:absolute;left:90px;top:280px;width:200px;height:150px;background:#FFCB45"></div>' + p(""),
                           '.x::before{content:""} .y{justify-content:center;align-content:start}') == ""


async def test_checked_claim_requires_quotes(r):
    assert "quotation marks" in await problems(r, p("", "O céu caiu"), required=["“O céu caiu”"])
    assert await problems(r, p("", "“O céu caiu”"), required=["“O céu caiu”"]) == ""


async def test_dangerous_html_is_removed(r):
    from nino.render.engine import clean_html
    s = clean_html('<img src=x onerror=a()><script>a()</script><iframe src=x></iframe><a href="javascript:a()">t</a><p onclick="a()" class="q">oi</p><svg viewBox="0 0 1 1"><image href="http://x"/><path d="M0 0"/></svg>')
    assert not any(x in s for x in ("img", "script", "iframe", "href", "onclick", "<image")) and 'class="q"' in s and "viewBox" in s


CUP = ('<path d="M120 60H480V200C480 330 400 400 300 400S120 330 120 200Z" fill="var(--butter)"/><rect x="270" y="400" width="60" height="100"/>'
       '<rect x="180" y="500" width="240" height="60" fill="var(--coral)"/>')


class Artist:
    """An LLM that proposes and draws. `verdicts` are what the second look says, in order."""
    def __init__(self, verdicts, svg=CUP):
        self.verdicts, self.svg, self.asked = list(verdicts), svg, []

    async def structured(self, role, system, user, kind, m):
        self.asked.append((kind.__name__, user))
        if kind is DrawingIdeas:
            return DrawingIdeas(objects=["a cup", "a boot", "a boat"])
        if kind is Drawing:
            return Drawing(svg=self.svg)
        usable, score = self.verdicts.pop(0)
        return DrawingCheck(sees="a cup", usable=usable, score=score)


async def test_the_best_drawing_is_used(r):
    from io import BytesIO
    from PIL import Image
    a = Artist([(True, 3), (True, 5), (False, 1)])
    png = await Writer(a, r).illustrate("Uma final")
    im = Image.open(BytesIO(png))
    assert im.mode == "RGBA" and 1.3 < im.height / im.width < 1.4  # cut to the cup, with nothing around it
    assert [k for k, _ in a.asked].count("DrawingIdeas") == 1


async def test_bad_drawings_get_one_more_round_and_then_none(r):
    a = Artist([(False, 2)] * 6)
    assert await Writer(a, r).illustrate("Uma final") is None
    ideas = [u for k, u in a.asked if k == "DrawingIdeas"]
    assert len(ideas) == 2 and "A stranger saw: a cup" in ideas[1]


@pytest.mark.parametrize("svg,expected", [
    ("<g></g>", "no shape"),
    (f"{CUP}<text>mentira</text>", "no words"),
    (f'{CUP}</svg><p style="position:absolute;top:0">mentira</p>', "no words"),
    ('<circle cx="300" cy="300" r="250" fill="#ff0000"/>', "outside the kit"),
    ('<circle cx="300" cy="300" r="250" style="fill:url(http://x.com/a)"/>', "cannot use"),
    ('<circle cx="300" cy="300" r="20"/>', "almost empty"),
    ('<circle cx="600" cy="300" r="280"/>', "leaves the canvas"),
    ('<rect x="20" y="280" width="560" height="60"/>', "closer to a square"),
])
async def test_drawings_that_cannot_be_the_hero(r, svg, expected):
    with pytest.raises(ArtworkRejected) as e:
        await r.draw(svg)
    assert expected in str(e.value)


async def test_a_drawing_is_accepted_with_its_svg_tag_and_without_its_scripts(r):
    png = await r.draw(f'<svg viewBox="0 0 9 9" onload="a()"><script>1</script>{CUP}</svg>')
    a = ready_made.news("Um teste", "a.com", "clear", "drawing")
    await r.render(a.html, a.css, a.size, allowed=[], required=["Um teste", "a.com"], drawing=png)


async def test_news_cover_survives_the_whatsapp_crop(r):
    """A card with text shows the picture at about 17:10, and the ratio changes with the phone."""
    logo = '<div data-logo="color" style="position:absolute;left:{}px;top:{}px;width:170px"></div>'
    text = '<p style="position:absolute;left:100px;top:{}px;font-size:90px">Olá</p>'
    svg = '<svg viewBox="0 0 100 100" style="position:absolute;left:{}px;top:100px;width:500px"><circle cx="50" cy="50" r="50" fill="#FF9277"/></svg>'

    async def wide(html):
        try:
            return await r.render(html, "", "wide", allowed=[], required=["Olá"])
        except ArtworkRejected as e:
            return " ".join(e.problems)
    good = await wide(logo.format(80, 70) + text.format(300) + svg.format(600))
    assert (good.width, good.height) == (1190, 700) and good.width / good.height == 1.7
    assert "margin that WhatsApp crops" in await wide(logo.format(80, 10) + text.format(300))
    assert "touches the edge" in await wide(logo.format(80, 70) + text.format(600))
    assert "drawing is cut" in await wide(logo.format(80, 70) + text.format(300) + svg.format(900))
    long = "Patients pushed AI chatbots to drop their urgent-care advice today"
    a = ready_made.news(long, "medicaleconomics.com", "clear")
    await r.render(a.html, a.css, a.size, allowed=[], required=[long, "medicaleconomics.com"])


HEADLINES = ["Polvos dão socos", "Quatro pessoas vão dar a volta na Lua", "O que muda para você com a alta dos juros nos EUA", "Desenvolvedores brasileiros abrem inteligência artificial toda agora"]


@pytest.mark.parametrize("headline", HEADLINES)
@pytest.mark.parametrize("light", ["clear", "overcast"])
async def test_every_cover_passes_its_own_rules(r, headline, light):
    photo, outlet = Photo((PHOTOS / "culture.jpg").read_bytes(), ""), "agenciabrasil.ebc.com.br"
    drawing = await r.draw(CUP)
    for hero in ("photo", "drawing", "peek"):
        a = ready_made.news(headline, outlet, light, hero)
        assert ("data-peek" in a.html) == (light != "overcast" and hero == "peek") and "data-logo" in a.html  # Peek stays out of heavy news
        await r.render(a.html, a.css, a.size, allowed=[], required=[headline, outlet], photo=photo if hero == "photo" else None, drawing=drawing if hero == "drawing" else None)
    first, answer, *rest = headline.split()
    for hero, credit in (("photo", ""), ("photo", "V. Platonow/Ag. Brasil, CC BY 3.0 BR"), ("drawing", ""), ("peek", "")):
        a = ready_made.gap_reveal(first, answer, " ".join(rest), outlet, hero, credit)
        assert "data-logo" in a.html and "Manchete furada" in a.html  # the game always says its name
        beside = "--photo" in a.css
        await r.render(a.html, a.css, a.size, allowed=["Foto", credit], required=[headline, outlet, "Manchete furada"], photo=photo if beside else None, drawing=drawing if hero == "drawing" else None)


@pytest.mark.parametrize("before,answer,after", [("Polvos dão", "socos", "em peixes que não ajudam na busca por comida no mar"),
                                                 ("Pesquisadores brasileiros descobrem", "uma nova espécie", "de sapo minúsculo na Mata Atlântica")])
async def test_the_longest_headlines_of_the_game_have_room(r, before, answer, after):
    for a, texts, clear in ((ready_made.gap(before, after), [before, after], (584, 628)),  # the margin at the bottom
                            (ready_made.gap_reveal(before, answer, after, "Live Science"), [f"{before} {answer} {after}", "Live Science"], (530, 546))):  # right above the source
        pic = await r.render(a.html, a.css, a.size, allowed=[], required=[*texts, "Manchete furada"])
        assert Image.open(BytesIO(pic.jpg)).convert("L").crop((60, clear[0], 860, clear[1])).getextrema()[0] > 110


async def test_the_seal_has_room_between_the_longest_source_and_peek(r):
    a = ready_made.gap_reveal("Polvos dão", "socos", "em peixes", "agenciabrasil.ebc.com.br")
    plain = (await r.render(a.html, a.css, a.size, allowed=[], required=["Polvos dão socos em peixes", "agenciabrasil.ebc.com.br", "Manchete furada"])).jpg
    before, after = (Image.open(BytesIO(x)).convert("L") for x in (plain, await r.seal(plain, "365 dias", "de streak")))
    x0, y0, x1, y1 = ImageChops.difference(before, after).point(lambda v: 255 * (v > 60)).getbbox()
    assert before.size == after.size and x0 > 590 and x1 <= 890 and y0 > 510 and y1 < 614


def test_a_comma_stays_next_to_the_hole():
    assert '</span>, menor taxa' in ready_made.gap("Desemprego cai para", ", menor taxa").html
    assert '</b></span>, menor taxa' in ready_made.gap_reveal("Desemprego cai para", "5%", ", menor taxa", "a.com").html
    assert '</span> em peixes' in ready_made.gap("Polvos dão", "em peixes").html


async def test_the_photo_reaches_the_edge_untouched(r):
    """It goes to the top and the right edges, corner included, and its colors are the ones of the file."""
    from io import BytesIO
    from PIL import Image
    out = BytesIO()
    Image.new("RGB", (900, 900), (10, 120, 60)).save(out, "PNG")
    a = ready_made.news("Um teste", "a.com", "clear", "photo")
    pic = await r.render(a.html, a.css, a.size, allowed=[], required=["Um teste", "a.com"], photo=Photo(out.getvalue(), ""))
    im = Image.open(BytesIO(pic.jpg)).convert("RGB")
    for at in ((905, 5), (1187, 3), (1187, 250), (900, 350)):
        assert all(abs(x - y) <= 3 for x, y in zip(im.getpixel(at), (10, 120, 60))), (at, im.getpixel(at))
    assert all(min(im.getpixel((x, 690))) > 150 for x in (650, 900, 1180))  # and there is room under it


def test_a_large_photo_is_opened_smaller_and_keeps_its_shape():
    from io import BytesIO
    from PIL import Image
    out = BytesIO()
    Image.new("RGB", (6000, 4000), (10, 120, 60)).save(out, "JPEG")
    im = Photo(out.getvalue(), "").crop(1.5)
    assert 2000 <= im.height <= 2100 and abs(im.width / im.height - 1.5) < .01


async def test_the_source_is_small_and_long_texts_stay_clear_of_it(r):
    """From real stories: the address touched the hole, and six lines of headline ran into the address."""
    headline, outlet = "Inmet prevê janeiro mais quente no Brasil", "agenciabrasil.ebc.com.br"
    a = ready_made.news(headline, outlet, "clear", "photo")
    assert re.search(r'class="source" style="font-size:(\d+)px', a.html)[1] == "32"
    assert int(re.search(r"\.h\{position.*?font-size:(\d+)px", a.css)[1]) >= 72
    await r.render(a.html, a.css, a.size, allowed=[], required=[headline, outlet], photo=Photo((PHOTOS / "culture.jpg").read_bytes(), ""))


def test_which_photos_are_usable():
    from io import BytesIO
    from PIL import Image

    def made(w, h):
        out = BytesIO()
        Image.new("RGB", (w, h)).save(out, "JPEG")
        return out.getvalue()
    assert usable(made(1200, 630)) and usable(made(615, 300)) and usable(made(8640, 5760)) and not usable(made(300, 200)) and not usable(made(2000, 400)) and not usable(b"<svg/>") and not usable(b"")


@pytest.mark.parametrize("key,label", [("true", "Verdade"), ("false", "Falso"), ("missing_context", "Fora de contexto"), ("unconfirmed", "Sem confirmação")])
async def test_verdict_shows_the_reason_and_the_time(r, key, label):
    claim, short, line = "O WhatsApp vai cobrar de quem não encaminhar esta mensagem para dez contatos", "É boato antigo, e a empresa já negou mais de uma vez.", "agenciabrasil.ebc.com.br, 29 dez, 9:14"
    for heavy in (False, True):
        a = ready_made.verdict(key, label, claim, line, short, heavy)
        assert ("data-peek" in a.html) != heavy
        await r.render(a.html, a.css, a.size, allowed=ready_made.labels(), required=[f"“{claim}”", label, short, line])
