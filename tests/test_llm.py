"""The request that goes out to OpenAI, checked on a fake server."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from langchain_core.messages import HumanMessage

from nino import schemas as S
from nino.config import Config
from nino.llm import REASONING_HEADROOM, OpenAI


def answer(text):
    return {"id": "r", "object": "response", "created_at": 1, "model": "gpt-6-luna", "status": "completed", "parallel_tool_calls": True,
            "tool_choice": "auto", "tools": [], "output": [{"type": "reasoning", "id": "rs", "summary": []}, {
                "type": "message", "id": "m", "role": "assistant", "status": "completed",
                "content": [{"type": "output_text", "text": text, "annotations": []}]}]}


@pytest.fixture
def api():
    """A real local server: it works with whatever HTTP client the library uses, and nothing leaves the machine."""
    seen, texts = [], []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            d = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen.append((self.path, self.headers["authorization"], d))
            b = json.dumps(answer(texts.pop(0))).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def log_message(self, *a): ...
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    Thread(target=srv.serve_forever, daemon=True).start()
    yield OpenAI(Config(_env_file=None, openai_api_key="key", openai_base_url=f"http://127.0.0.1:{srv.server_port}/v1")), seen, texts
    srv.shutdown()
    srv.server_close()


def test_default_address():
    assert Config(_env_file=None, openai_api_key="k", openai_base_url="").service("openai") == ("https://api.openai.com/v1", {"Authorization": "Bearer k"})


async def test_structured_request(api):
    llm, seen, texts = api
    texts += ['{"reason": 1}', '{"reason":"igual","result":"supports"}']  # the first one breaks the contract
    r = await llm.structured("checker", "system", "user", S.Check, 500)
    assert r.result == "supports" and len(seen) == 2 and "broke the schema" in json.dumps(seen[1][2])
    url, auth, d = seen[0]
    assert (url, auth) == ("/v1/responses", "Bearer key")
    assert d["model"] == "gpt-6-luna" and d["reasoning"] == {"effort": "medium"} and d["store"] is False
    assert d["max_output_tokens"] == 500 + REASONING_HEADROOM and "temperature" not in d
    assert d["text"]["format"]["type"] == "json_schema" and d["text"]["format"]["strict"] is True


@pytest.mark.parametrize("kind", [S.SearchPlan, S.Selection, S.NewsSelection, S.Reading, S.Check, S.Ruling, S.Triage, S.News, S.ReadingQuestion, S.HostTurn, S.GapStory, S.FakeStory, S.DrawingIdeas, S.Drawing, S.DrawingCheck, S.MemoryUpdate])
async def test_schemas_fit_strict_mode(api, kind):
    llm, seen, texts = api
    texts += ["{}"] * 3
    try:
        await llm.structured("agent", "s", "h", kind)
    except RuntimeError:
        pass

    def walk(n):
        if isinstance(n, list):
            [walk(x) for x in n]
        elif isinstance(n, dict):
            if n.get("type") == "object":
                assert n["additionalProperties"] is False and set(n["required"]) == set(n["properties"])
            assert "default" not in n
            [walk(x) for x in n.values()]
    walk(seen[0][2]["text"]["format"]["schema"])


async def test_image_and_block_text(api):
    llm, seen, texts = api
    texts.append("texto do print")
    r = await llm.chat("agent").ainvoke([HumanMessage([{"type": "text", "text": "leia"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}}])])
    assert not isinstance(r.content, str) and str(r.text) == "texto do print"
    assert seen[0][2]["input"][0]["content"][1]["type"] == "input_image"
