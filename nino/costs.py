"""What each call to OpenAI used and cost, and which model really answered.

It is measured on the HTTP client that every agent shares, so nothing escapes: answers that break the schema and are asked
again, and the retries made by the library, are paid for too. Each call becomes a log line and a row in `llm_calls`.
Only numbers and names are kept, never what was said.
"""
from __future__ import annotations

import json
import logging
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterator
from zoneinfo import ZoneInfo

import httpx

from .db import Database, iso, now

log = logging.getLogger(__name__)

# US$ per 1M tokens: input, cached input, cache write (30 min), output. https://developers.openai.com/docs/pricing, 2026-12-29
PRICES = {
    "gpt-6-luna": (0.10, 0.01, 0.125, 0.50),
    "gpt-6.1-terra": (1.00, 0.05, 1.25, 5.00),
    "gpt-6.2-sol": (2.00, 0.10, 2.50, 10.00),
    "gpt-6.3-astra": (8.00, 0.40, 10.00, 40.00),
}
LONG = 272_000  # above it the whole request costs 2x the input and 1.5x the output

_task: ContextVar[dict] = ContextVar("task", default={})
_step: ContextVar[tuple[str, str]] = ContextVar("step", default=("", ""))


def task(kind: str, id_: int, reader: str | None) -> None:
    """Called by Core.execute: every call below belongs to this task."""
    _task.set({"task": kind, "task_id": id_, "reader": reader})


@contextmanager
def step(role: str, name: str) -> Iterator[None]:
    token = _step.set((role, name))
    try:
        yield
    finally:
        _step.reset(token)


def same_model(asked: str, answered: str) -> bool:
    """OpenAI may answer with the dated name of the same model: gpt-6-luna-2026-09-22."""
    return re.fullmatch(re.escape(asked) + r"(-\d{4}-\d{2}-\d{2})?", answered) is not None


def price(model: str, input_: int, cached: int, written: int, output: int) -> float | None:
    """None when the model is not in the table: an unknown cost is never shown as zero."""
    p = PRICES.get(re.sub(r"-\d{4}-\d{2}-\d{2}$", "", model))
    if not p:
        return None
    many, more = (2, 1.5) if input_ > LONG else (1, 1)
    return (((input_ - cached - written) * p[0] + cached * p[1] + written * p[2]) * many + output * p[3] * more) / 1e6


class Meter(httpx.AsyncClient):
    """The HTTP client given to the OpenAI library."""

    def __init__(self, save: Callable[[dict], None] | None = None, **k):
        super().__init__(**k)
        self._save = save

    async def send(self, request: httpx.Request, **k) -> httpx.Response:
        start = time.monotonic()
        try:
            r = await super().send(request, **k)
            await r.aread()
        except BaseException as ex:
            self._record(request, None, type(ex).__name__, start)
            raise
        self._record(request, r, str(r.status_code), start)
        return r

    def _record(self, request: httpx.Request, r: httpx.Response | None, status: str, start: float) -> None:
        try:
            self._measure(request, r, status, time.monotonic() - start)
        except Exception as ex:  # losing a number must never lose an answer
            log.warning("llm call not measured: %s", type(ex).__name__)

    def _measure(self, request: httpx.Request, r: httpx.Response | None, status: str, seconds: float) -> None:
        asked = json.loads(request.content)
        got = r.json() if r is not None and r.is_success else {}
        u = got.get("usage") or {}
        i, o = u.get("input_tokens_details") or {}, u.get("output_tokens_details") or {}
        role, name = _step.get()
        c = {"at": iso(now()), "reader": None, "task": None, "task_id": None, **_task.get(), "role": role, "step": name,
             "asked": asked.get("model", ""), "model": got.get("model"), "status": status, "seconds": round(seconds, 1),
             "input": u.get("input_tokens", 0), "cached": i.get("cached_tokens", 0), "written": i.get("cache_write_tokens", 0),
             "output": u.get("output_tokens", 0), "reasoning": o.get("reasoning_tokens", 0)}
        c["cost"] = price(c["model"], c["input"], c["cached"], c["written"], c["output"]) if c["model"] and u else None
        ok = bool(c["model"])
        log.log(logging.INFO if ok else logging.WARNING,
                "llm call model=%s asked=%s effort=%s role=%s step=%s task=%s in=%d cached=%d out=%d reasoning=%d cost=%s %.1fs status=%s",
                c["model"] or "none", c["asked"], (asked.get("reasoning") or {}).get("effort"), role or "?", name or "?", c["task"] or "none",
                c["input"], c["cached"], c["output"], c["reasoning"], "unknown" if c["cost"] is None else f"US${c['cost']:.6f}", seconds, status)
        if ok and not same_model(c["asked"], c["model"]):
            log.error("WRONG MODEL: asked for %s and %s answered (step %s)", c["asked"], c["model"], name)
        if ok and u and c["cost"] is None:
            log.warning("no price for %s: add it to PRICES in nino/costs.py", c["model"])
        if self._save:
            self._save(c)


def save_to(db: Database) -> Callable[[dict], None]:
    def save(c: dict) -> None:
        db.run(f"INSERT INTO llm_calls({','.join(c)}) VALUES({','.join('?' * len(c))})", *c.values())
    return save


def report(db: Database, days: int, tz: str) -> str:
    rows = db.all("SELECT * FROM llm_calls WHERE at>=? ORDER BY id", iso(now() - timedelta(days=days)))
    if not rows:
        return f"No calls to OpenAI recorded in the last {days} days."

    def usd(rs: list[dict]) -> str:
        return f"US$ {sum(r['cost'] or 0 for r in rs):.4f}"

    def table(title: str, key: Callable[[dict], str], by_cost: bool = True) -> list[str]:
        groups: dict[str, list[dict]] = {}
        for r in rows:
            groups.setdefault(key(r), []).append(r)
        order = sorted(groups.items(), key=lambda g: -sum(r["cost"] or 0 for r in g[1])) if by_cost else groups.items()
        return ["", title, *(f"  {k:<34}{len(g):>5} calls  {sum(r['input'] for r in g):>10,} in  {sum(r['output'] for r in g):>9,} out  {usd(g)}" for k, g in order)]

    def day(r: dict) -> str:
        return datetime.fromisoformat(r["at"]).replace(tzinfo=timezone.utc).astimezone(ZoneInfo(tz)).date().isoformat()

    def model(r: dict) -> str:
        if not r["model"]:
            return f"{r['asked']} (no answer: {r['status']})"
        return r["model"] if same_model(r["asked"], r["model"]) else f"{r['model']} (WRONG: asked {r['asked']})"

    out = [f"Last {days} days: {usd(rows)} in {len(rows)} calls (estimate from OpenAI's list prices)"]
    out += table("By day", day, by_cost=False) + table("By model", model) + table("By step", lambda r: f"{r['role'] or '?'} / {r['step'] or '?'}")
    out += table("By task", lambda r: r["task"] or "none")
    out += ["", "Average of one task"]
    for kind in dict.fromkeys(r["task"] for r in rows if r["task"]):
        mine = [r for r in rows if r["task"] == kind]
        n = len({r["task_id"] for r in mine})
        out.append(f"  {kind:<34}US$ {sum(r['cost'] or 0 for r in mine) / n:.4f}  ({n} done)")
    if blind := [r for r in rows if r["cost"] is None]:
        out += ["", f"{len(blind)} calls have no known cost (failed, or a model without a price) and count as zero here."]
    return "\n".join(out)
