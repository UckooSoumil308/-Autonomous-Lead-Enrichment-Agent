import asyncio

import httpx
import pytest
from playwright.async_api import async_playwright

from lead_enrichment.browser import configure_browser, render, should_skip
from lead_enrichment.search import classify_search, search_probe


@pytest.mark.parametrize(
    "code,data,status",
    [
        (200, {"results": []}, "empty"),
        (200, {"results": [{"url": "https://example.com", "content": "quota"}]}, "ok"),
        (200, {"error": "You have hit the rate limit"}, "quota"),
        (200, {"results": [{}]}, "invalid_response"),
        (403, {}, "denied"),
        (429, {}, "quota"),
        (502, {}, "http_error"),
    ],
)
def test_search_status(code, data, status):
    assert classify_search(httpx.Response(code, json=data))["status"] == status


def test_limit_message():
    response = httpx.Response(
        200, text="Keyless request limit reached. Sign up for a free API key."
    )
    assert classify_search(response)["status"] == "quota"


def test_keyless_only(monkeypatch):
    async def send(client, url, **kw):
        req = client.build_request("POST", url, **kw)
        assert "authorization" not in req.headers
        assert req.headers["X-Tavily-Access-Mode"] == "keyless"
        return httpx.Response(200, json={"results": []})

    monkeypatch.setattr(httpx.AsyncClient, "post", send)
    assert asyncio.run(search_probe())["status"] == "empty"


def test_filter():
    assert should_skip("image", "example.com")
    assert should_skip("script", "js.google-analytics.com")
    assert not should_skip("script", "cdn.example.com")
    assert not should_skip("stylesheet", "example.com")


def test_render_delayed_javascript_offline(monkeypatch):
    configure_browser()

    async def run():
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            try:
                real = browser.new_context

                async def local(**kwargs):
                    ctx = await real(**kwargs)

                    async def serve(route):
                        await route.fulfill(
                            content_type="text/html",
                            body="""
                        <body><script>setTimeout(()=>{document.body.innerHTML =
                        'Example content '.repeat(20)+'<a href="/">Link</a>'.repeat(3)},75);</script></body>""",
                        )

                    await ctx.route("**/*", serve)
                    return ctx

                monkeypatch.setattr(browser, "new_context", local)
                result = await render(browser, "demo.invalid", False)
                assert result["status"] == "ok" and result["links"] == 3
            finally:
                await browser.close()

    asyncio.run(run())
