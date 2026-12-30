"""The bridge to WhatsApp groups (bridge/bridge.js). Unofficial and on its own number: the official API has no groups for us.
The private chats never go through here."""
from __future__ import annotations

import httpx

from .config import Config


class Groups:
    def __init__(self, cfg: Config, http: httpx.AsyncClient):
        self.cfg, self.http = cfg, http

    async def _post(self, path: str, body: dict) -> dict:
        r = await self.http.post(f"{self.cfg.groups_url}{path}", json=body, headers={"Authorization": f"Bearer {self.cfg.groups_secret}"}, timeout=30)
        r.raise_for_status()
        return r.json()

    async def create(self, subject: str, description: str) -> dict:
        """{id, invite}"""
        return await self._post("/groups", {"subject": subject, "description": description})

    async def say(self, group: str, text: str) -> None:
        await self._post("/send", {"group": group, "text": text})
