"""Structured chat requests and opt-in readiness probes. Never log secrets, prompts or raw responses."""

import json
import math
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Literal

import httpx
from dotenv import dotenv_values
from pydantic import BaseModel

from .contract import PASSAGES, SYSTEM, ProbeRecord

Provider = Literal["groq", "cloudflare"]
MODELS = {"groq": "openai/gpt-oss-20b", "cloudflare": "@cf/meta/llama-3.3-70b-instruct-fp8-fast"}


@dataclass(frozen=True)
class Settings:
    groq_key: str = field(default="", repr=False)
    cf_id: str = field(default="", repr=False)
    cf_token: str = field(default="", repr=False)
    groq_enabled: bool = False
    cf_enabled: bool = False
    tavily_key: str = field(default="", repr=False)
    tavily_enabled: bool = False

    @classmethod
    def read(cls, path: Path = Path(".env")) -> "Settings":
        # Read only the local file; never inherit potentially billable shell credentials.
        v = dotenv_values(path, interpolate=False, encoding="utf-8-sig")
        return cls(
            v.get("GROQ_API_KEY") or "",
            v.get("CLOUDFLARE_ACCOUNT_ID") or "",
            v.get("CLOUDFLARE_API_TOKEN") or "",
            (v.get("GROQ_FREE_CONFIRMED") or "").lower() == "true",
            (v.get("CLOUDFLARE_FREE_CONFIRMED") or "").lower() == "true",
            (v.get("TAVILY_API_KEY") or "").strip(),
            (v.get("TAVILY_FREE_CONFIRMED") or "").strip().lower() == "true",
        )

    def readiness(self, name: Provider) -> str:
        if name == "groq":
            present, enabled = self.groq_key, self.groq_enabled
        else:
            present, enabled = self.cf_id and self.cf_token, self.cf_enabled
        if not present:
            return "missing_credentials"
        if not enabled:
            return "free_plan_unconfirmed"
        if name == "cloudflare" and not re.fullmatch(r"[a-fA-F0-9]{32}", self.cf_id):
            return "invalid_account_id"
        return "ready"


def payload(name: Provider) -> dict[str, Any]:
    return chat_payload(name, ProbeRecord, SYSTEM, json.dumps(PASSAGES))


def chat_payload(
    name: Provider, contract: type[BaseModel], system: str, context: str
) -> dict[str, Any]:
    schema = contract.model_json_schema()
    body: dict[str, Any] = {
        "model": MODELS[name],
        "stream": False,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": context},
        ],
    }
    if name == "groq":
        body.update(reasoning_effort="low", max_completion_tokens=2000, temperature=0)
        fmt = {"name": contract.__name__, "strict": True, "schema": schema}
    else:
        body.update(max_tokens=2000, temperature=0)
        fmt = schema
    body["response_format"] = {"type": "json_schema", "json_schema": fmt}
    return body


def parse_probe(response: httpx.Response) -> dict[str, object]:
    info, _ = decode(response, ProbeRecord)
    return info


def retry_after(value: str | None) -> int | None:
    """Read delta seconds or an HTTP date. Never persist untrusted header text."""
    if not value or len(value) > 128:
        return None
    value = value.strip()
    if value.isascii() and value.isdigit():
        return int(value)
    try:
        return max(0, math.ceil((parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds()))
    except (TypeError, ValueError, OverflowError):
        return None


def decode[T: BaseModel](
    response: httpx.Response, contract: type[T]
) -> tuple[dict[str, object], T | None]:
    status = response.status_code
    result: dict[str, object] = {"http": status}
    if status in (429, 503):
        delay = retry_after(response.headers.get("Retry-After"))
        if delay is not None:
            result["retry_after_seconds"] = delay
    if status == 400:
        try:
            if response.json().get("error", {}).get("code") == "json_validate_failed":
                return {**result, "status": "invalid_contract"}, None
        except (ValueError, AttributeError):
            pass
    if not response.is_success:
        return {
            **result,
            "status": {
                429: "rate_limited",
                401: "unauthorized",
                402: "quota",
                403: "denied",
                400: "invalid_request",
                404: "not_found",
            }.get(status, "http_error"),
        }, None
    try:
        data = response.json()
        usage = data.get("usage") or {}
        for key in ("prompt_tokens", "completion_tokens"):
            count = usage.get(key)
            result[key] = count if type(count) is int and count >= 0 else None
        choice = data["choices"][0]
        if choice.get("finish_reason") == "length":
            return {**result, "status": "truncated"}, None
        if choice["message"].get("refusal") or choice.get("finish_reason") == "content_filter":
            return {**result, "status": "refused"}, None
        raw = choice["message"]["content"]
        if isinstance(raw, dict):
            parsed = contract.model_validate(raw)
        else:
            parsed = contract.model_validate_json(raw)
    except (KeyError, ValueError, TypeError, IndexError, AttributeError):
        return {**result, "status": "invalid_contract"}, None
    return {**result, "status": "ok"}, parsed


async def probe(client: httpx.AsyncClient, name: Provider, cfg: Settings) -> dict[str, object]:
    info, _ = await complete(client, name, cfg, ProbeRecord, SYSTEM, json.dumps(PASSAGES))
    return info


async def complete[T: BaseModel](
    client: httpx.AsyncClient,
    name: Provider,
    cfg: Settings,
    contract: type[T],
    system: str,
    context: str,
) -> tuple[dict[str, object], T | None]:
    info = {"provider": name, "model": MODELS[name]}
    ready = cfg.readiness(name)
    if ready != "ready":
        return {**info, "status": ready}, None
    if name == "groq":
        url = "https://api.groq.com/openai/v1/chat/completions"
        key = cfg.groq_key
    else:
        url = f"https://api.cloudflare.com/client/v4/accounts/{cfg.cf_id}/ai/v1/chat/completions"
        key = cfg.cf_token
    try:
        response = await client.post(
            url,
            headers={"Authorization": f"Bearer {key}"},
            json=chat_payload(name, contract, system, context),
            follow_redirects=False,
        )
        details, record = decode(response, contract)
        return {**info, **details}, record
    except (httpx.HTTPError, ValueError) as exc:
        return {**info, "status": "network_error", "type": type(exc).__name__}, None
