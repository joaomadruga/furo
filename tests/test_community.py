from nino import community, interest
from nino.db import iso, now
from nino.flows import group


class FakeCommunity:
    on = True

    def __init__(self, same):
        self.saved, self.gone, self.same = {}, [], same

    async def save(self, language, items):
        self.saved |= {(language, i): x for i, x in items.items()}

    async def forget(self, language, ids):
        self.gone += ids
        for i in ids:
            self.saved.pop((language, i))

    async def near(self, language, id_, among):
        words = next((s for s in self.same if id_.split("#")[1] in s), {id_.split("#")[1]})
        return {r: .8 for (c, i), (r, _) in self.saved.items() if c == language and r in among and i.split("#")[1] in words}


def reader(n, phone, *likes, language="pt", window=True):
    r, _ = n.db.reader(phone, phone)
    n.db.run("UPDATE readers SET onboarding_status='done', language=?, last_incoming=? WHERE id=?", language, iso(now()) if window else "2000", r["id"])
    for x in likes:
        interest.prefer(n.db, r["id"], x, "more")
    return r["id"]


async def test_brings_the_largest_group_together(n):
    n.community = FakeCommunity([{"foguetes", "missao-artemis"}])
    a, b, c = reader(n, "1", "foguetes"), reader(n, "2", "missão artemis", "futebol"), reader(n, "3", "foguetes")
    reader(n, "4", "futebol")
    reader(n, "5", "foguetes", language="en")
    reader(n, "6", "foguetes", window=False)
    assert await community.sync(n) and not await community.sync(n)
    topic, people = await community.find(n)
    assert set(people) == {a, b, c}


async def test_a_reader_invited_this_week_is_left_alone(n):
    n.community = FakeCommunity([])
    ids = [reader(n, str(k), "foguetes") for k in range(2)]
    await community.sync(n)
    n.db.run("INSERT INTO group_invites(grp,reader,at) VALUES('g',?,?)", ids[0], iso(now()))
    assert await community.find(n) is None


async def test_an_interest_that_ends_leaves_pinecone(n):
    n.community = FakeCommunity([])
    r = reader(n, "1", "foguetes")
    await community.sync(n)
    interest.prefer(n.db, r, "foguetes", "less")
    await community.sync(n)
    assert n.community.gone == [f"{r}#foguetes"] and not n.community.saved


async def test_pinecone_never_gets_a_phone(n):
    n.community = FakeCommunity([])
    reader(n, "5581999990000", "foguetes")
    await community.sync(n)
    assert "5581999990000" not in str(n.community.saved)


async def test_only_looks_on_its_own_when_turned_on(n):
    n.community = FakeCommunity([])
    n.cfg.group_hour = -1
    n.tick()
    assert not n.db.one("SELECT 1 FROM tasks WHERE kind='group_match'")
    n.cfg.group_hour = 0
    n.tick()
    n.tick()
    assert len(n.db.all("SELECT 1 FROM tasks WHERE kind='group_match'")) == 1


async def test_saves_first_and_matches_after(n):
    n.community = FakeCommunity([])
    for k in range(3):
        reader(n, str(k), "foguetes")
    await group.match(n)
    assert not n.db.one("SELECT 1 FROM tasks WHERE kind='group_start'")
    await group.match(n)
    assert n.db.one("SELECT 1 FROM tasks WHERE kind='group_start'")


async def test_goes_through_the_connector_without_a_key(cfg, monkeypatch):
    import httpx
    seen = []

    def answer(req):
        seen.append(req)
        if req.url.path.endswith("/embeddings"):
            return httpx.Response(200, json={"data": [{"embedding": [1.0]}]})
        return httpx.Response(200, json={"indexes": [{"name": community.INDEX, "host": "x.pinecone.io", "status": {"ready": True}}]})
    monkeypatch.setattr("nino.config._connector", lambda name: "http://sprite.internal/pc" if name == "pinecone" else None)
    cfg.openai_api_key = "o"
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as h:
        c = community.Community(cfg, h)
        assert c.on
        await c.save("pt", {"r#a": ("r", "a")})
        ours = [r for r in seen if "openai" not in str(r.url)]
        assert str(ours[-1].url) == "http://sprite.internal/pc/indexes/furo-interests/vectors/upsert" and all("api-key" not in r.headers for r in ours)
        cfg.pinecone_api_key = "k"
        c = community.Community(cfg, h)
        await c.save("pt", {"r#a": ("r", "a")})
        assert str(seen[-1].url) == "https://x.pinecone.io/vectors/upsert" and seen[-1].headers["api-key"] == "k"
