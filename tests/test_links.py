
import httpx
import httpx
import pytest
from test_flows import says

from furo import links


@pytest.mark.parametrize("text,clean,urls", [
    ("O G1 conta tudo.\nhttps://g1.globo.com/a.html", "O G1 conta tudo.", ["https://g1.globo.com/a.html"]),
    ("Saiu no [G1](https://g1.globo.com/a), hoje.", "Saiu no G1, hoje.", ["https://g1.globo.com/a"]),
    ("Saiu hoje (https://g1.globo.com/a).", "Saiu hoje.", ["https://g1.globo.com/a"]),
    ("Fonte: https://a.com/x_(y)\n\nE mais.", "Fonte\n\nE mais.", ["https://a.com/x_(y)"]),
    ("https://a.com/1", "", ["https://a.com/1"]),
    ("Sem link: só texto (mesmo).", "Sem link: só texto (mesmo).", []),
])
def test_links_leave_the_text(text, clean, urls):
    assert links.extract(text) == (clean, urls)


def test_button_always_fits():
    for u in ("https://www.bbc.com/a", "https://brasil.elpais.com/a", "https://a-very-long-name.example.com.br/a", "https://x/"):
        assert 1 <= len(links.button(u)) <= 20
    assert links.button("https://www.bbc.com/a") == "Ler em bbc.com"
    assert links.button("https://site.test/n/1", "https://site.test/") == "Ver mais"


def test_every_link_says_what_it_opens():
    assert links.lead("FTC opens *inquiry* into AI companions | FTC") == "*FTC opens inquiry into AI companions*"
    assert links.lead("") == links.lead("https://a.com/1") == "Mais sobre isso:"
    long = links.lead("palavra " * 60)
    assert len(long) <= 163 and long.endswith("palavra…*")


async def test_one_button_per_source(n):
    r, _ = n.db.reader("5511999990000")
    await n.show(r, "*Falso.* Não vai.", [("https://a.com/1", ""), ("https://b.com/2", "Outra fonte:"), ("https://a.com/1", "de novo")], "https://furo.test/i.png")
    assert [s[1] for s in n.whatsapp.sent] == [("*Falso.* Não vai.", "Ler em a.com", "https://a.com/1", "https://furo.test/i.png"),
                                               ("Outra fonte:", "Ler em b.com", "https://b.com/2")]
    assert "https://b.com/2" in n.db.conversation(r["id"])[-1]["text"]


async def test_refused_button_keeps_urls_out_of_text(n):
    r, _ = n.db.reader("5511999990000")

    async def refuse(*a):
        raise httpx.HTTPStatusError("no", request=httpx.Request("POST", "https://x"), response=httpx.Response(400))
    n.whatsapp.link = refuse
    await n.show(r, "Oi\nhttps://b.com/rumor", [("https://a.com/1", "")], "https://furo.test/i.png")
    assert n.whatsapp.sent[0][0] == "image" and n.whatsapp.sent[0][1][1] == "Oi"
    assert "https://b.com/rumor" not in n.db.conversation(r["id"])[-1]["text"]


async def test_no_message_has_a_link_in_its_text(n, drain):
    says(n, "WhatsApp vai cobrar!!", forwarded=True)
    await drain(n)
    assert n.whatsapp.kinds()[:2] == ["text", "link"]
    for kind, args, _ in n.whatsapp.sent:
        if kind == "sticker":
            continue  # media URL only, no caption
        assert "http" not in (args[1] if kind == "image" else args[0])
