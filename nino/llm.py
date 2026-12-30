from __future__ import annotations

import logging
from typing import Any, Callable, Protocol, TypeVar

from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, ValidationError

from . import costs, language
from .config import Config

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class LLM(Protocol):
    async def structured(self, role: str, system: str, user: Any, kind: type[T], max_tokens: int = 2000) -> T: ...
    def chat(self, role: str) -> Any: ...


# Reasoning counts towards the output limit; without this headroom answers come back cut or empty.
REASONING_HEADROOM = 8000


class OpenAI:
    """One model per role. `role` is writer, checker or agent.

    Uses the Responses API, the path OpenAI documents for tools on GPT-6. `store=False`: readers' messages are not
    kept as stored responses at OpenAI, which is why reasoning travels back encrypted between calls.
    """

    def __init__(self, cfg: Config, save: Callable[[dict], None] | None = None):
        self.cfg = cfg
        self.http = costs.Meter(save)  # logs the model, the tokens and the cost of every call
        log.info("models: %s", ", ".join(f"{r}={getattr(cfg, f'{r}_model')} ({getattr(cfg, f'{r}_effort')})" for r in ("writer", "agent", "checker")))

    def chat(self, role: str, max_tokens: int = 2000) -> ChatOpenAI:
        base, headers = self.cfg.service("openai")
        return ChatOpenAI(model=getattr(self.cfg, f"{role}_model"), base_url=base, max_tokens=max_tokens + REASONING_HEADROOM, timeout=180,
                          max_retries=2, http_async_client=self.http, use_responses_api=True, store=False, include=["reasoning.encrypted_content"],
                          reasoning={"effort": getattr(self.cfg, f"{role}_effort")}, api_key=headers.get("Authorization", "Bearer connector").removeprefix("Bearer "))

    async def structured(self, role: str, system: str, user: Any, kind: type[T], max_tokens: int = 2000) -> T:
        model = self.chat(role, max_tokens).with_structured_output(kind, method="json_schema", strict=True)
        msgs: list[Any] = [("system", language.prompt(system)), HumanMessage(user)]
        for attempt in range(3):
            try:
                with costs.step(role, kind.__name__):
                    r = await model.ainvoke(msgs)
                if r is not None:
                    return r  # type: ignore[return-value]
                error = "No structured answer."
            except ValidationError as ex:
                error = str(ex)
            except Exception as ex:  # LangChain's parser wraps the ValidationError
                if type(ex).__name__ != "OutputParserException":
                    raise
                error = str(ex)
            log.warning("invalid output from %s (%d): %s", role, attempt + 1, error[:200])
            msgs = msgs[:2] + [HumanMessage(f"Your previous answer broke the schema. Fix it and answer again.\n{error[:1500]}")]
        raise RuntimeError(f"{role} did not produce a valid {kind.__name__}")
