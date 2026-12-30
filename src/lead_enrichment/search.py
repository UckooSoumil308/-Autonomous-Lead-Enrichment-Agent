"""Tavily response classification and a separate keyless readiness check."""

import httpx

SEARCH_URL = "https://api.tavily.com/search"


def classify_search(response: httpx.Response) -> dict[str, object]:
    code = response.status_code
    base = {"http": code}
    if code in (402, 429, 432, 433):
        return {**base, "status": "quota"}
    try:
        data = response.json()
    except ValueError:
        data = None
    # Search results can contain the word 'quota'. Inspect the envelope only.
    if isinstance(data, dict):
        message = " ".join(
            str(data.get(k, ""))
            for k in ("message", "error", "detail", "notice", "instructions", "warning", "reason")
        )
        results = data.get("results")
    else:
        message = response.text[:1000]
        results = None
    message = message.lower()
    if any(
        term in message
        for term in (
            "quota",
            "limit",
            "too many requests",
            "out of credits",
            "credits exhausted",
            "sign up for a free api key",
        )
    ):
        return {**base, "status": "quota"}
    if code in (401, 403):
        return {**base, "status": "denied"}
    if not response.is_success:
        return {**base, "status": "http_error"}
    if (
        not isinstance(results, list)
        or data.get("error")
        or any(
            not isinstance(item, dict)
            or not isinstance(item.get("url"), str)
            or not item["url"].startswith(("https://", "http://"))
            for item in results
        )
    ):
        return {**base, "status": "invalid_response"}
    return {**base, "status": "ok" if results else "empty", "results": len(results)}


async def search_probe() -> dict[str, object]:
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=15) as client:
            res = await client.post(
                SEARCH_URL,
                headers={"X-Tavily-Access-Mode": "keyless"},
                json={
                    "query": "Postman API platform company",
                    "include_domains": ["postman.com"],
                    "max_results": 2,
                    "search_depth": "basic",
                    "include_answer": False,
                },
            )
            return classify_search(res)
    except httpx.HTTPError as exc:
        return {"status": "network_error", "type": type(exc).__name__}
