"""Finds readers with interests in common. OpenAI makes the embeddings, Pinecone keeps them and searches.

One vector per interest, not per reader: the average of soccer, chips and cooking is none of the three.
Pinecone gets a random reader id and the name of the interest. Never a phone, a name or a message.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import TYPE_CHECKING

import httpx

from . import interest, taste
from .config import Config
from .db import Database, iso, now
from .memory import slug

if TYPE_CHECKING:
    from .flows.core import Core

log = logging.getLogger(__name__)
INDEX = "furo-interests"  # the old name: Pinecone cannot rename an index, and a new one would start empty
MODEL, DIMENSION = "text-embedding-3-large", 3072
# Measured on 22 interests in both languages. Bare words do not separate subjects ("culinária" lands near "economia"), and Pinecone's own
# models did worse. With this sentence, every pair on different subjects stayed under 0.67.
SENTENCE = "Notícias sobre {}"
CLOSE = 0.70
REST = timedelta(days=7)  # between two invitations to the same person


class Community:
    def __init__(self, cfg: Config, http: httpx.AsyncClient):
        self.cfg, self.http, self._data = cfg, http, ""

    @property
    def on(self) -> bool:
        try:
            return bool(self.cfg.service("pinecone"))
        except RuntimeError:
            return False

    async def _call(self, method: str, url: str, body: dict | None = None) -> dict:
        key = self.cfg.pinecone_api_key  # empty on the Sprite: the connector adds it
        r = await self.http.request(method, url, json=body, timeout=30, headers={"X-Pinecone-Api-Version": "2025-10", **({"Api-Key": key} if key else {})})
        r.raise_for_status()
        return r.json() if r.content else {}

    async def _index(self) -> str:
        """Where the vectors are. Pinecone gives each index its own host; the connector serves them all under one address."""
        base, _ = self.cfg.service("pinecone")
        while not self._data:
            found = {i["name"]: i for i in (await self._call("GET", f"{base}/indexes")).get("indexes", [])}
            if INDEX not in found:
                await self._call("POST", f"{base}/indexes", {"name": INDEX, "dimension": DIMENSION, "metric": "cosine",
                                                                             "spec": {"serverless": {"cloud": "aws", "region": "us-east-1"}}})
            elif found[INDEX]["status"]["ready"]:
                self._data = f"https://{found[INDEX]['host']}" if self.cfg.pinecone_api_key else f"{base}/indexes/{INDEX}"
                break
            await asyncio.sleep(2)
        return self._data

    async def _embed(self, names: list[str]) -> list[list[float]]:
        base, headers = self.cfg.service("openai")
        r = await self.http.post(f"{base}/embeddings", headers=headers, json={"model": MODEL, "input": [SENTENCE.format(x) for x in names]}, timeout=30)
        r.raise_for_status()
        return [d["embedding"] for d in r.json()["data"]]

    async def save(self, language: str, items: dict[str, tuple[str, str]]) -> None:
        """items: id → (reader, name)"""
        vectors = await self._embed([name for _, name in items.values()])
        await self._call("POST", f"{await self._index()}/vectors/upsert", {"namespace": language, "vectors": [
            {"id": i, "values": v, "metadata": {"reader": r, "name": name}} for (i, (r, name)), v in zip(items.items(), vectors)]})

    async def forget(self, language: str, ids: list[str]) -> None:
        await self._call("POST", f"{await self._index()}/vectors/delete", {"namespace": language, "ids": ids})

    async def near(self, language: str, id_: str, among: list[str]) -> dict[str, float]:
        """Reader → how close their closest interest is. Only the ones that are close enough."""
        r = await self._call("POST", f"{await self._index()}/query", {"namespace": language, "id": id_, "topK": 100, "includeMetadata": True,
                                                                     "filter": {"reader": {"$in": among}}})
        out: dict[str, float] = {}
        for m in r["matches"]:  # best first
            if m["score"] >= CLOSE:
                out.setdefault(m["metadata"]["reader"], m["score"])
        return out


def _likes(db: Database, reader: str) -> dict[str, str]:
    """What they follow, and the tags of their taste. Never what they want less of."""
    found = interest.of(db, reader)
    refused = {slug(i.name) for i in found if i.level in ("less", "avoid")}
    tags = (taste.of(db, reader) or {"tags": []})["tags"]
    return {slug(x): x for x in [*tags, *(i.name for i in found if i.level == "more")] if slug(x) not in refused}


async def sync(n: "Core") -> bool:
    """Pinecone gets only what changed. True when something did."""
    want = {(r["language"], f"{r['id']}#{s}"): (r["id"], name) for r in n.db.all("SELECT id,language FROM readers WHERE active=1")
            for s, name in _likes(n.db, r["id"]).items()}
    have = {(v["language"], v["id"]) for v in n.db.all("SELECT language,id FROM interest_vectors")}
    for code in {c for c, _ in want.keys() ^ have}:
        new = {i: x for (c, i), x in want.items() if c == code and (c, i) not in have}
        gone = [i for c, i in have if c == code and (c, i) not in want]
        for k in range(0, len(new), 50):
            part = dict(list(new.items())[k:k + 50])
            await n.community.save(code, part)
            for i in part:
                n.db.run("INSERT OR IGNORE INTO interest_vectors(language,id) VALUES(?,?)", code, i)
        for k in range(0, len(gone), 500):
            await n.community.forget(code, gone[k:k + 500])
            for i in gone[k:k + 500]:
                n.db.run("DELETE FROM interest_vectors WHERE language=? AND id=?", code, i)
    return want.keys() != have


async def find(n: "Core") -> tuple[str, list[str]] | None:
    """The subject that brings the most people together today, among those nino can write to and has not invited lately."""
    rested = iso(now() - REST)
    free = [r for r in n.db.all("SELECT * FROM readers WHERE active=1 AND onboarding_status='done'")
            if n.db.window_open(r["id"]) and not n.db.one("SELECT 1 FROM group_invites WHERE reader=? AND at>?", r["id"], rested)]
    best: tuple[int, float, str, list[str]] | None = None
    for code in {r["language"] for r in free}:
        ids = [r["id"] for r in free if r["language"] == code]
        if len(ids) < n.cfg.group_min_people:
            continue
        for reader in ids:
            for s, name in _likes(n.db, reader).items():
                close = await n.community.near(code, f"{reader}#{s}", ids)
                people = list(close)[:10]
                if len(people) >= n.cfg.group_min_people and (best is None or (len(people), sum(close[p] for p in people)) > best[:2]):
                    best = (len(people), sum(close[p] for p in people), name, people)
    return (best[2], best[3]) if best else None
