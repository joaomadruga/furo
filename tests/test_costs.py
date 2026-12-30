"""What each call cost and which model answered, measured on a fake server."""
import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from nino import costs
from nino import schemas as S
from nino.config import Config
from nino.db import Database
from nino.llm import OpenAI


@pytest.fixture
def api():
    state = {"model": "gpt-6-luna-2026-09-22", "texts": [], "status": 200}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["content-length"]))
            b = json.dumps({"id": "r", "object": "response", "created_at": 1, "model": state["model"], "status": "completed", "parallel_tool_calls": True,
                            "tool_choice": "auto", "tools": [], "output": [{"type": "message", "id": "m", "role": "assistant", "status": "completed",
                                                                          "content": [{"type": "output_text", "text": state["texts"].pop(0), "annotations": []}]}],
                            "usage": {"input_tokens": 1000, "input_tokens_details": {"cached_tokens": 400}, "output_tokens": 200,
                                      "output_tokens_details": {"reasoning_tokens": 50}, "total_tokens": 1200}} if state["status"] == 200 else {"error": {"message": "no"}}).encode()
            self.send_response(state["status"])
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def log_message(self, *a): ...
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    Thread(target=srv.serve_forever, daemon=True).start()
    db = Database(":memory:")
    yield OpenAI(Config(_env_file=None, openai_api_key="key", openai_base_url=f"http://127.0.0.1:{srv.server_port}/v1"), costs.save_to(db)), db, state
    srv.shutdown()
    srv.server_close()


GOOD = '{"reason":"igual","result":"supports"}'


async def test_every_call_is_logged_with_its_model(api, caplog):
    llm, db, state = api
    state["texts"] = ['{"reason": 1}', GOOD]  # the first one breaks the contract, and is paid for too
    costs.task("edition", 7, "ana")
    with caplog.at_level(logging.INFO):
        await llm.structured("checker", "system", "SEGREDO", S.Check, 500)
    rows = db.all("SELECT * FROM llm_calls")
    assert len(rows) == 2 and {(r["task"], r["task_id"], r["reader"], r["role"], r["step"]) for r in rows} == {("edition", 7, "ana", "checker", "Check")}
    assert rows[0]["cost"] == pytest.approx((600 * .10 + 400 * .01 + 200 * .50) / 1e6)
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("llm call")]
    assert len(lines) == 2 and all("model=gpt-6-luna-2026-09-22 asked=gpt-6-luna effort=medium" in x for x in lines)
    assert "WRONG MODEL" not in caplog.text and "SEGREDO" not in caplog.text and "SEGREDO" not in str(rows)
    text = costs.report(db, 7, "America/Sao_Paulo")
    assert "2 calls" in text and "checker / Check" in text and "(1 done)" in text


async def test_wrong_model_and_unknown_price_are_loud(api, caplog):
    llm, db, state = api
    state |= {"model": "gpt-6-luna-pro", "texts": [GOOD]}
    await llm.structured("checker", "s", "u", S.Check, 500)
    assert "WRONG MODEL: asked for gpt-6-luna and gpt-6-luna-pro answered" in caplog.text and "no price for gpt-6-luna-pro" in caplog.text
    assert db.one("SELECT cost FROM llm_calls")["cost"] is None and "WRONG: asked gpt-6-luna" in costs.report(db, 7, "UTC")


async def test_failed_call_is_recorded(api):
    llm, db, state = api
    state["status"] = 400
    with pytest.raises(Exception):
        await llm.structured("checker", "s", "u", S.Check, 500)
    r = db.one("SELECT * FROM llm_calls")
    assert (r["asked"], r["model"], r["status"], r["cost"]) == ("gpt-6-luna", None, "400", None)


def test_long_requests_cost_more():
    assert costs.price("gpt-6-luna", 300_000, 0, 0, 1000) == pytest.approx((300_000 * .20 + 1000 * .75) / 1e6)
