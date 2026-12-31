"""Rank public pages using the remaining information gaps."""

import asyncio
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

import httpx

from .homepage import on_site, public_host

MAX_XML = 512_000
IGNORE = re.compile(
    r"(?:^|/)(?:login|logout|sign-?up|register|auth|customers?|case-studies|integrations|pricing-calculator|partners?|events|docs/api|blog|terms|privacy|legal|investors?|jobs|download|unsubscribe|delete|checkout)(?:/|$)",
    re.I,
)
HARD = re.compile(
    r"(?:^|/)(?:login|logout|sign-?up|register|auth|checkout|unsubscribe|delete|download|jobs|customers?|case-studies|integrations|pricing-calculator|partners?|docs/api)(?:/|$)",
    re.I,
)
CATEGORIES = {
    "team": r"^(?:meet (?:the |our )?|our |the |company |executive |management )?(?:leadership|founders?|management team|executives?|people|team)(?: team)?$",
    "press": r"^(?:press|press and media|press media|newsroom|media kit)$",
    "about": r"^(?:about(?: us| [a-z0-9.]+)?|who we are|our story|company|mission)$",
    "contact": r"^(?:contact|contact us|reach us|get in touch|contacts)$",
    "sales": r"^(?:contact sales|talk to sales|sales|contact our sales team)$",
    "support": r"^(?:help|support|help center|customer support|support center)$",
    "pricing": r"\b(?:pricing|plans)\b",
    "product": r"\b(?:product|platform|features|solutions|overview)\b",
    "careers": r"^(?:careers|culture|careers and culture|join us)$",
}
ROLE = re.compile(
    r"\b(?:co[- ]?)?founder(?:s)?\b|\b(?:CEO|CTO|COO|chief executive|chief technology)\b", re.I
)
AUDIENCE = re.compile(
    r"\b(?:built for|designed for|trusted by|developers?|engineers?|teams?|businesses|enterprises|creators?|clinicians?|designers?|marketers?)\b",
    re.I,
)


@dataclass(frozen=True)
class Candidate:
    url: str
    category: str
    depth: int
    origin: str


def canonical(base: str, href: str, domain: str, *, targeted: bool = False) -> str | None:
    if not href or len(href) > 1000 or any(ch in href for ch in ("\\", "\r", "\n", "\t")):
        return None
    try:
        url = urlsplit(urljoin(base, href.strip()))
        host = url.hostname or ""
        if (
            url.scheme != "https"
            or not on_site(host, domain)
            or url.username is not None
            or url.port not in (None, 443)
            or not re.fullmatch("[a-z0-9.-]+", host)
        ):
            return None
    except ValueError:
        return None
    path = url.path or "/"
    if (
        (HARD if targeted else IGNORE).search(path)
        or re.search(r"\.[a-z0-9]{2,5}$", path, re.I)
        and not path.lower().endswith((".html", ".htm"))
    ):
        return None
    # Only retain bounded pagination. Discard fragments and tracking/session values.
    pagination = re.search(r"(?:^|&)page=([2-9])(?:&|$)", url.query)
    query = f"?page={pagination[1]}" if pagination else ""
    return f"https://{host}{path}{query}"


def identity(url: str) -> str:
    # Collapse regional variants only for corporate pages, preserving the real fetch URL.
    normalized = url.replace("https://www.", "https://", 1).rstrip("/")
    return re.sub(
        r"^(https://[^/]+)/(?:[a-z]{2}(?:-[a-z]{2})?)/(?=(?:newsroom|press|about|company|leadership|team|founders|help|support)(?:/|$))",
        r"\1/",
        normalized,
        flags=re.I,
    )


def candidate(
    base: str, href: str, label: str, domain: str, depth: int, origin: str
) -> Candidate | None:
    url = canonical(base, href, domain)
    # A branded funding announcement can carry a first-party founder byline.
    # Allow only an exact same-site path, with no broad blog access.
    if not url and origin == "sitemap" and depth == 1:
        brand = domain.split(".")[0]
        pattern = rf"https://(?:www\.)?{re.escape(domain)}/blog/{re.escape(brand)}-series-[a-z]/?"
        if re.fullmatch(pattern, href):
            return Candidate(href, "announcement", depth, origin)
    if url is None or depth > 2:
        return None
    parsed = urlsplit(url)
    path = parsed.path.strip("/")
    tokens = re.sub(r"[_-]+", " ", path.split("/")[-1]).lower()
    if re.fullmatch(
        r"(?:en|de|fr|es|ja|pt|ko|zh)(?:-[a-z]{2})?/.*", path, re.I
    ) and not path.startswith("en/"):
        return None
    if len(path.split("/")) > 4:
        return None
    brand = re.escape(domain.split(".")[0])
    if re.fullmatch(
        rf"(?:about/)?{brand}[-_](?:labs|inc|group|company)", path, re.I
    ) or re.fullmatch(rf"about {brand} (?:labs|inc|group|company)", label.strip(), re.I):
        return Candidate(url, "about", depth, origin)
    for value in (tokens, label.strip().lower()[:70]):
        for category, pattern in CATEGORIES.items():
            if re.search(pattern, value):
                return Candidate(url, category, depth, origin)
    return None


def score(link: Candidate, missing: set[str], seen_kinds: set[str]) -> int:
    weights = {
        "team": 100,
        "announcement": 78,
        "press": 80,
        "sales": 58,
        "about": 90,
        "contact": 98,
        "support": 66,
        "pricing": 54,
        "product": 55,
        "careers": 50,
    }
    targets = {
        "team": {"people", "profiles"},
        "announcement": {"people"},
        "press": {"people", "profiles"},
        "sales": {"email"},
        "about": {"people", "product", "profiles"},
        "contact": {"email"},
        "support": {"email"},
        "pricing": {"audience"},
        "product": {"product", "audience"},
        "careers": {"people"},
    }
    if link.category == "announcement" and link.category in seen_kinds:
        return 0
    if not targets[link.category] & missing:
        return 0
    return (
        weights[link.category]
        - 12 * (link.category in seen_kinds)
        - 3 * link.depth
        - 6 * (link.origin == "sitemap")
        - 2 * urlsplit(link.url).path.strip("/").count("/")
    )


def sitemap_urls(data: bytes, *, index: bool = False) -> list[str]:
    if len(data) > MAX_XML:
        return []
    try:
        text = data.decode("utf-8-sig")
        if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper() or "\x00" in text:
            return []
        root = ElementTree.fromstring(text)
    except (ValueError, ElementTree.ParseError, UnicodeError, LookupError):
        return []
    if root.tag.rsplit("}", 1)[-1] != ("sitemapindex" if index else "urlset"):
        return []
    path = "{*}sitemap/{*}loc" if index else "{*}url/{*}loc"
    return [e.text.strip() for e in root.findall(path) if e.text][:2000]


async def read_xml(client: httpx.AsyncClient, url: str) -> tuple[str, bytes]:
    original = urlsplit(url)
    for hop in range(3):
        status, body, location = await xml_response(client, url)
        if not location:
            return status, body
        target = urlsplit(urljoin(url, location))
        if (
            hop == 2
            or target.scheme != "https"
            or target.netloc != original.netloc
            or target.query
            or target.fragment
            or not target.path.endswith(".xml")
            or not await public_host(target.hostname or "")
        ):
            return status, b""
        url = target.geturl()
    return "redirect_limit", b""


async def xml_response(client: httpx.AsyncClient, url: str) -> tuple[str, bytes, str | None]:
    async with client.stream("GET", url, headers={"Accept-Encoding": "identity"}) as res:
        if res.status_code != 200:
            return (
                f"http_{res.status_code}",
                b"",
                res.headers.get("location")
                if res.status_code in {301, 302, 303, 307, 308}
                else None,
            )
        body = bytearray()
        async for chunk in res.aiter_bytes(16384):
            body.extend(chunk)
            if len(body) > MAX_XML:
                return "too_large", b"", None
        return "ok", bytes(body), None


def child_maps(parent: str, data: bytes) -> list[str]:
    """One index level, exact HTTPS origin, at most two non-recursive maps."""
    origin = urlsplit(parent)
    choices = []
    for href in sitemap_urls(data, index=True):
        try:
            target = urlsplit(href)
        except ValueError:
            continue
        if (
            len(href) <= 1000
            and target.scheme == "https"
            and target.netloc == origin.netloc
            and not target.query
            and not target.fragment
            and href != parent
            and target.path.endswith(".xml")
            and href not in choices
        ):
            choices.append(href)
    return sorted(
        choices, key=lambda u: not re.search(r"page|company|main", urlsplit(u).path, re.I)
    )[:2]


async def sitemap(base: str) -> tuple[str, list[str]]:
    url = urljoin(base, "/sitemap.xml")
    if not await public_host(urlsplit(url).hostname or ""):
        return "unresolved", []
    try:
        async with (
            asyncio.timeout(6),
            httpx.AsyncClient(timeout=4, follow_redirects=False, trust_env=False) as client,
        ):
            status, data = await read_xml(client, url)
            if status != "ok":
                return status, []
            urls = sitemap_urls(data)
            if urls:
                return "ok", urls
            for child in child_maps(url, data):
                status, body = await read_xml(client, child)
                if status == "ok":
                    urls.extend(sitemap_urls(body))
            return ("ok" if urls else "empty_or_invalid"), urls[:4000]
    except (httpx.HTTPError, TimeoutError):
        return "unavailable", []


def targeted_candidate(
    base: str, href: str, label: str, domain: str, missing: set[str], names: list[str] | None = None
) -> Candidate | None:
    url = canonical(base, href, domain, targeted=True)
    if not url:
        return None
    path = urlsplit(url).path.strip("/")
    if len(path.split("/")) > 5 or urlsplit(url).query:
        return None
    known = any(name in path.lower() for name in names or [])
    if re.match(r"^[a-z]{2}(?:-[a-z]{2})?/", path, re.I) and not path.startswith("en/"):
        if "people" not in missing or not known:
            return None
    text = re.sub(r"[-_/]+", " ", path + " " + label[:120])
    if "people" in missing and (
        known
        or re.search(
            r"\b(?:co[- ]?founders?|founders?|founding|our story|our journey|how it started|who we are|inside the company|behind us|meet the team|leadership|executives?)\b",
            text,
            re.I,
        )
    ):
        return Candidate(url, "team", 2, "targeted")
    if "profiles" in missing and re.search(
        r"\b(?:authors?|leadership|team|co[- ]?founders?|founders?)\b", text, re.I
    ):
        return Candidate(url, "team", 2, "targeted")
    if missing & {"email", "contact_privacy"} and re.search(
        r"\b(?:privacy|legal|security|trust center|contact|press)\b", text, re.I
    ):
        return Candidate(url, "contact", 2, "targeted")
    if missing & {"product", "audience"} and re.search(
        r"\b(?:product|solutions|use cases|industries|features)\b", text, re.I
    ):
        return Candidate(url, "product", 2, "targeted")
    return None
