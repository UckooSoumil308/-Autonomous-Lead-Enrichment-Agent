"""Collect bounded, citable evidence from a rendered public company page."""

import asyncio
import ipaddress
import re
import socket
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import unquote, urlsplit

from playwright.async_api import Page, Route
from pydantic import BaseModel, Field

from .browser import should_skip
from .metadata import parse_metadata


class PageFailure(Exception):
    """Public failure reason, never a raw browser exception."""


class Passage(BaseModel):
    section: str
    text: str
    kind: Literal["byline", "page", "json_ld_description", "json_ld_founder"] = "page"


class Visit(BaseModel):
    url: str
    reason: str
    depth: int
    outcome: str
    elapsed_ms: int = 0
    leadership_state: str = "missing"
    passages: int = 0
    filtered: bool = True
    gaps_before: list[str] = Field(default_factory=list)


class Homepage(BaseModel):
    """Evidence from one page or a merged site, keyed by job-local passage IDs."""

    url: str
    retrieved_at: datetime
    passages: dict[str, Passage]
    contacts: dict[str, str]
    profiles: dict[str, str]
    research_links: list[tuple[str, str, str]] = Field(default_factory=list, exclude=True)
    extra_passages: list[tuple[str, Passage]] = Field(default_factory=list, exclude=True)
    reserve: list[tuple[str, Passage]] = Field(default_factory=list, exclude=True)
    links: list[tuple[str, str]] = Field(default_factory=list, exclude=True)
    sources: dict[str, str] = Field(default_factory=dict)
    visits: list[Visit] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    stop_reason: str = ""
    context_stats: dict[str, int] = Field(default_factory=dict)


def normalize_domain(value: str) -> str:
    domain = value.strip().lower().removesuffix(".")
    if len(domain) > 253 or not re.fullmatch(
        r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", domain
    ):
        raise ValueError("Supply a public domain without a scheme, port, path or credentials.")
    if domain.endswith((".localhost", ".local", ".internal", ".lan", ".home", ".onion")):
        raise ValueError("A public company domain is required.")
    return domain.removeprefix("www.") if domain.count(".") >= 2 else domain


async def public_host(host: str) -> bool:
    try:
        async with asyncio.timeout(4):
            records = await asyncio.get_running_loop().getaddrinfo(
                host, None, type=socket.SOCK_STREAM
            )
        return bool(records) and all(ipaddress.ip_address(addr[4][0]).is_global for addr in records)
    except (OSError, ValueError, UnicodeError):
        return False


def on_site(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


class HostChecks:
    """Share in-flight checks and briefly reuse decisions inside one crawl."""

    def __init__(self) -> None:
        self.pending: dict[str, tuple[float, asyncio.Task[bool]]] = {}

    async def allowed(self, host: str) -> bool:
        now = asyncio.get_running_loop().time()
        item = self.pending.get(host)
        if item is None or item[0] <= now or item[1].cancelled():
            item = (now + 5, asyncio.create_task(public_host(host)))
            self.pending[host] = item
        return await asyncio.shield(item[1])


def request_filter(
    domain: str, filtered: bool = True, checks: HostChecks | None = None
) -> Callable[[Route], Awaitable[None]]:
    hosts = checks or HostChecks()

    async def handle(route: Route) -> None:
        req = route.request
        try:
            url = urlsplit(req.url)
            host = url.hostname or ""
            port = url.port
        except ValueError:
            await route.abort()
            return
        if (
            url.scheme not in ("http", "https")
            or url.username is not None
            or port not in (None, 80, 443)
            or not host
            or req.method not in ("GET", "HEAD")
            or (filtered and should_skip(req.resource_type, host))
            or (req.is_navigation_request() and not on_site(host, domain))
        ):
            await route.abort()
            return
        if await hosts.allowed(host):
            await route.continue_()
        else:
            await route.abort()

    return handle


# Extract rendered text directly. No HTML, script bodies or attributes enter the model input.
SNAPSHOT = r"""() => {
 const clean = t => (t || '').replace(/\s+/g, ' ').trim();
 const shown = el => el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden';
 const bylines=Array.from(document.querySelectorAll('a[href*="/authors/"],a[rel="author"]'))
   .filter(a=>shown(a) && a.origin===location.origin).slice(0,5)
   .map(a=>clean(a.innerText).slice(0,150));
 const parts = [], links = [];
 const nav = Array.from(document.querySelectorAll('a[href],link[rel="next"]')).slice(0,800)
   .filter(a=>a.href.length<1000 && !a.hasAttribute('download'))
   .map(a=>[a.href,clean(a.innerText || a.getAttribute('aria-label') || a.title).slice(0,90)]);
 const metadata = Array.from(document.querySelectorAll('script[type="application/ld+json" i]'))
   .slice(0,16).map(s=>s.textContent).filter(s=>s.length<=65536);
 const add = (section, text) => {
   text = clean(text);
   if (text) parts.push([section.slice(0,100), text.slice(0,1400)]);
 };
 add('Page title', document.title);
 add('Description', document.querySelector('meta[name="description"]')?.content);
 for (const a of document.querySelectorAll('a[href]')) {
   if (!shown(a) || !/^(mailto:|https:\/\/([a-z]+\.)?linkedin\.com\/in\/)/i.test(a.href)) continue;
   // A social link is often in a row below the actual name and job title.
   let card=a.parentElement;
   for (let i=0; card && i<4 && !a.href.startsWith('mailto:'); ++i) {
     const parent=card.parentElement;
     if (!parent || parent.querySelectorAll('a[href*="linkedin.com/in/"]').length!==1
         || clean(parent.innerText).length>2200) break;
     if (/\b(founder|cto|ceo|president|chief|director)\b/i.test(card.innerText)) break;
     card=parent;
   }
   links.push([a.href.slice(0,500),clean(card?.innerText).slice(0,240)]);
   if (links.length >= 80) break;
 }
 const walker = document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
 let section='Introduction', words=[], node, lastCard=null;
 const flush=()=>{
   const body=words.join(' ');
   if(body!==section) add(section,body);
   words=[];
 };
 while ((node=walker.nextNode()) && parts.length<150) {
   const e=node.parentElement, text=clean(node.nodeValue);
   if (!text || e.closest('script,style,noscript,svg,nav,footer,dialog,form,[role=navigation],[role=dialog],[aria-hidden=true],[hidden]') || !shown(e)) continue;
   if (/ignore (?:all |the )?(?:prior|previous|system) instructions|reveal (?:the |your )?system prompt/i.test(text)) continue;
   const card=e.closest('article,li,blockquote,[itemtype*="Person"],[class*="bio-card"],[class*="team-card"]');
   if (card!==lastCard) {flush(); lastCard=card;}
   if(e.closest('blockquote')) continue;
   const sub=e.closest('h3,h4');
   const excluded=sub && /investors?|testimonials?|customer stories|case studies/i.test(sub.innerText);
   const title = excluded ? sub : e.closest('h1,h2');
   if (title) {
     const heading = clean(title.innerText);
     if (heading !== section) {flush(); section=heading;}
   }
   if(words.join(' ').length+text.length>420) flush();
   words.push(text);
 }
 flush();
 return {parts,links,nav,metadata,bylines,visible: document.body.innerText.slice(0,300),emails:document.body.innerText.slice(0,80000)};
}"""

EMAIL = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,63}\b")
PROFILE = re.compile(r"https://(?:[a-z]+\.)?linkedin\.com/in/[\w%-]+/?", re.I)
EXCLUDED = re.compile(
    r"\b(investors?|testimonials?|customer stories|case stud(?:y|ies)|what .+ say)\b", re.I
)


# Wait for a useful signal and a short stable window, even on a text-heavy shell.
READY = r"""async ([kind,domain]) => {
 const start=performance.now();
 let previous='', changed=start;
 while(performance.now()-start<3300) {
   const body=document.body;
   if(body){
     const text=body.innerText.trim().slice(0,80000);
     const now=performance.now();
     const age=now-start;
     const signature=text.length+':'+document.links.length;
     if(signature!==previous){changed=now; previous=signature;}
     const contact=['contact','support','sales'].includes(kind);
     if(contact && Array.from(body.querySelectorAll('a[href^="mailto:" i]')).some(a=>
       a.getClientRects().length && getComputedStyle(a).visibility!=='hidden' &&
       a.href.toLowerCase().split('?')[0].endsWith('@'+domain))) return;
     const people=['team','about','press'].includes(kind);
     const ready=contact ? (text.toLowerCase().includes('@'+domain) || body.querySelector('form input')):
       people ? (body.querySelector('a[href*="linkedin.com/in/"]') ||
       /\b(?:CEO|CTO|founder)\b/i.test(text) && text.length>60):
       kind==='pricing' ? /[$€£]|\bplans?\b/i.test(text) : text.length>100 && document.links.length;
     if(text.length>8 && !/^loading[. …]*$/i.test(text) &&
        age>=(ready ? 550 : 1100) && now-changed>=140) return;
   }
   await new Promise(resolve=>setTimeout(resolve,60));
 }
}"""


async def read_page(page: Page, domain: str, category: str = "") -> Homepage:
    kind = category or urlsplit(page.url).path.strip("/").split("/")[-1]
    try:
        async with asyncio.timeout(3.5):
            await page.evaluate(READY, [kind, domain])
    except TimeoutError:
        pass
    snapshot = await page.evaluate(SNAPSHOT)
    final = urlsplit(page.url)
    if (
        final.scheme != "https"
        or final.username is not None
        or final.port not in (None, 443)
        or not on_site(final.hostname or "", domain)
    ):
        raise PageFailure("off_site_redirect")
    if re.search(
        r"verify you are human|just a moment\.\.\.|access denied|captcha challenge",
        (await page.title()) + " " + snapshot["visible"],
        re.I,
    ):
        raise PageFailure("blocked")
    metadata = parse_metadata(snapshot["metadata"], domain)
    issues = ["malformed_json_ld"] if metadata.malformed else []
    extra = [("Organization description", s[:650]) for s in metadata.descriptions[:3]]
    extra.extend(
        ("Organization founders", f"{name}, Founder") for name in list(metadata.founders)[:15]
    )
    if category == "announcement" and re.fullmatch(
        rf"/blog/{re.escape(domain.split('.')[0])}-series-[a-z]/?", final.path
    ):
        for text in snapshot.get("bylines", []):
            if any(
                re.fullmatch(
                    re.escape(name) + r" (?:C[A-Z]O (?:&|and) )?(?:Co-)?Founder", text, re.I
                )
                for name in metadata.authors
            ):
                extra.insert(0, ("Article author", text))
    passages: dict[str, Passage] = {}
    seen = set()
    remaining = 26000
    for index, (section, text) in enumerate(extra + snapshot["parts"]):
        section = EMAIL.sub("[email]", section)
        text = EMAIL.sub("[email]", text)
        if (
            text.lower().startswith("skip to ")
            or len(text) < 8
            or text.casefold() in seen
            or EXCLUDED.search(section)
            or re.search(
                r"ignore (?:all |the )?(?:prior|previous|system) instructions|reveal (?:the |your )?system prompt",
                text,
                re.I,
            )
            or len(text) + len(section) > remaining
        ):
            continue
        passage = Passage(section=section, text=text)
        if index < len(extra):
            passage.kind = (
                "byline"
                if section == "Article author"
                else (
                    "json_ld_founder"
                    if section == "Organization founders"
                    else "json_ld_description"
                )
            )
        passages[f"E{len(passages) + 1}"] = passage
        remaining -= len(text) + len(section)
        seen.add(text.casefold())
        if len(passages) >= 100:
            break
    contacts: dict[str, str] = {}
    profiles: dict[str, str] = {}
    for address in metadata.emails:
        email = address.removeprefix("mailto:").lower()
        if EMAIL.fullmatch(email) and on_site(email.split("@")[1], domain):
            contacts[email] = "JSON-LD"
    for name, urls in metadata.founders.items():
        for link in urls:
            url = link.split("?")[0].split("#")[0].rstrip("/")
            if PROFILE.fullmatch(url):
                profiles[url] = name
    for href, near in snapshot["links"]:
        if href.lower().startswith("mailto:"):
            for email in EMAIL.findall(unquote(href.split("?")[0])):
                if on_site(email.split("@")[1].lower(), domain):
                    contacts[email.lower()] = "mailto"
        else:
            url = href.split("?")[0].split("#")[0].rstrip("/")
            if PROFILE.fullmatch(url) and near:
                profiles[url] = near
    for email in EMAIL.findall(snapshot["emails"]):
        if on_site(email.split("@")[1].lower(), domain):
            contacts.setdefault(email.lower(), "visible text")
    if not passages and not contacts and not snapshot["nav"]:
        raise PageFailure("empty_page")
    return Homepage(
        url=final._replace(
            query=final.query if re.fullmatch(r"page=[2-9]", final.query) else "", fragment=""
        ).geturl(),
        retrieved_at=datetime.now(UTC),
        passages=passages,
        contacts=contacts,
        profiles=profiles,
        links=snapshot["nav"],
        issues=issues,
    )
