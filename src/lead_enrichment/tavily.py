"""One-credit basic searches with a persistent monthly guard and local replay."""

import asyncio
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from time import time
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, TypeAdapter

from .providers import Settings
from .search import SEARCH_URL, classify_search

MONTHLY_ALLOWANCE = 1000
type SearchBudget = int | Literal["auto"]
TTL = 7 * 86400
STORE = Path(".tavily-cache") / "search.sqlite3"


class Hit(BaseModel):
    url: str
    title: str
    text: str


class Lookup(BaseModel):
    query: str
    status: str = "pending"
    http: int | None = None
    failure_category: str | None = None
    cached: bool = False
    reserved: int = 0
    credits: int | None = 0
    results: int = 0
    retrieved_at: float | None = None


class Trace(BaseModel):
    status: str = "not_requested"
    calls: list[Lookup] = Field(default_factory=list)
    evidence: dict[str, Hit] = Field(default_factory=dict)
    matches: dict[str, list[str]] = Field(default_factory=dict)


def clean_hit(item: dict[str, object]) -> Hit | None:
    url = item.get("url")
    if not isinstance(url, str) or len(url) > 1500 or "\\" in url:
        return None
    try:
        parts = urlsplit(url)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username is not None
            or parts.port not in (None, 443)
            or not parts.hostname.isascii()
        ):
            return None
    except ValueError:
        return None
    title = item.get("title")
    body = item.get("content")
    return Hit(
        url=parts._replace(query="", fragment="").geturl(),
        title=" ".join(title.split())[:200] if isinstance(title, str) else "",
        text=" ".join(body.split())[:1000] if isinstance(body, str) else "",
    )


def cache(
    path: Path,
    key: str,
    *,
    save: list[Hit] | None = None,
    reserve: bool = False,
    allowance: int = MONTHLY_ALLOWANCE,
) -> tuple[float, list[Hit]] | None:
    """A reservation commits before network I/O, including on timeout or cancellation."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=0.2)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS hits (id TEXT PRIMARY KEY, ts REAL, payload TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS usage (month TEXT PRIMARY KEY, spent INTEGER)")
        if reserve:
            month = datetime.now(UTC).strftime("%Y-%m")
            cur = db.execute(
                """INSERT INTO usage VALUES (?,1) ON CONFLICT(month)
                DO UPDATE SET spent=spent+1 WHERE spent<?""",
                (month, allowance),
            )
            if not cur.rowcount:
                raise BudgetExhausted
        elif save is not None:
            db.execute("DELETE FROM hits WHERE ts<?", (time() - TTL,))
            db.execute(
                "INSERT OR REPLACE INTO hits VALUES (?,?,?)",
                (key, time(), json.dumps([h.model_dump() for h in save])),
            )
        else:
            row = db.execute(
                "SELECT ts,payload FROM hits WHERE id=? AND ts>?", (key, time() - TTL)
            ).fetchone()
            if row:
                return row[0], TypeAdapter(list[Hit]).validate_json(row[1])
    return None


class BudgetExhausted(Exception):
    pass


class Tavily:
    """Batch-scoped search budget. Only this class can issue a keyed search."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        cfg: Settings,
        limit: SearchBudget = "auto",
        path: Path = STORE,
    ):
        if limit != "auto" and limit < 0:
            raise ValueError("Search budget must be nonnegative")
        self.client = client
        self.cfg = cfg
        self.left = MONTHLY_ALLOWANCE if limit == "auto" else limit
        self.path = path
        self.lock = asyncio.Lock()
        self.allowance = MONTHLY_ALLOWANCE
        self.checked = False
        self.stop = ""

    async def check_balance(self) -> None:
        r = await self.client.get(
            "https://api.tavily.com/usage",
            headers=self.headers(),
            follow_redirects=False,
            timeout=4,
        )
        if not r.is_success:
            self.stop = "usage_unavailable"
            return
        account = r.json()["account"]
        used, limit = account["plan_usage"], account["plan_limit"]
        if type(used) is not int or type(limit) is not int or used < 0 or limit < 1:
            self.stop = "usage_unavailable"
        elif account.get("paygo_usage") or limit > MONTHLY_ALLOWANCE or used >= limit:
            self.stop = "monthly_guard"
        else:
            self.allowance = limit
            self.left = min(self.left, limit - used)
            self.checked = True

    def headers(self) -> dict[str, str]:
        return {"Authorization": "Bearer " + self.cfg.tavily_key}

    async def find(self, trace: Trace, query: str, *, profiles: bool = False) -> list[Hit]:
        call = Lookup(query=query[:395])
        trace.calls.append(call)
        payload: dict[str, object] = dict(
            query=call.query,
            search_depth="basic",
            max_results=10,
            include_usage=True,
            include_answer=False,
            include_raw_content=False,
            auto_parameters=False,
        )
        if profiles:
            payload["include_domains"] = ["linkedin.com/in"]
        key = json.dumps(payload, sort_keys=True)
        async with self.lock:
            try:
                saved = await asyncio.to_thread(cache, self.path, key)
                if saved:
                    call.retrieved_at, hits = saved
                    call.cached = True
                    call.status = "ok" if hits else "empty"
                    call.results = len(hits)
                    return hits
                if not self.cfg.tavily_key or not self.cfg.tavily_enabled:
                    call.status = "not_configured"
                    return []
                if self.left and not self.checked and not self.stop:
                    await self.check_balance()
                if self.stop or not self.left:
                    call.status = self.stop or "budget_exhausted"
                    return []
                await asyncio.to_thread(
                    cache, self.path, key, reserve=True, allowance=self.allowance
                )
                self.left -= 1
                call.reserved = 1
                call.credits = None
                call.retrieved_at = time()
                response = await self.client.post(
                    SEARCH_URL,
                    headers=self.headers(),
                    json=payload,
                    timeout=6,
                    follow_redirects=False,
                )
                call.http = response.status_code
                call.status = str(classify_search(response)["status"])
                if call.status not in {"ok", "empty"}:
                    self.stop = call.status
                    return []
                data = response.json()
                credits = (data.get("usage") or {}).get("credits")
                if type(credits) is int and credits >= 0:
                    call.credits = credits
                    if credits > 1:
                        self.stop = "unexpected_charge"
                else:
                    self.stop = "unknown_charge"
                hits = [h for item in data["results"][:10] if (h := clean_hit(item))]
                call.results = len(hits)
                await asyncio.to_thread(cache, self.path, key, save=hits)
                return hits
            except BudgetExhausted:
                self.stop = "monthly_guard"
            except (
                OSError,
                sqlite3.Error,
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
                httpx.HTTPError,
            ):
                self.stop = "search_unavailable"
            call.status = self.stop
            return []
