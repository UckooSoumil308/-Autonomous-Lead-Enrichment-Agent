"""Conservative identity rules. Search snippets are leads, never verified profiles."""

import re
from urllib.parse import urlsplit

import tldextract

from .grounding import INSTRUCTION, NEGATIVE, named
from .homepage import EXCLUDED, on_site
from .tavily import Hit

# Bundled public suffix snapshot. Do not fetch lists at runtime.
suffix = tldextract.TLDExtract(cache_dir=None, suffix_list_urls=())
WIRE = {"prnewswire.com", "businesswire.com", "globenewswire.com", "accesswire.com", "newswire.com"}
SOCIAL = {"linkedin.com", "instagram.com", "facebook.com", "x.com", "youtube.com", "tiktok.com"}
ROLE = r"(?:co[- ]?)?founder"
WORD = r"[A-ZÀ-Þ][\w’'-]+"
NAME = rf"{WORD}(?: {WORD}){{1,3}}"
GROUP = (
    rf"{NAME}(?: \([^)]{{1,40}}\))?(?:(?:, (?:and )?| and | & ){NAME}(?: \([^)]{{1,40}}\))?){{0,4}}"
)
PROFILE = re.compile(r"https://(?:[a-z]{2,3}\.)?linkedin\.com/in/([a-z0-9_%\-]+)/?", re.I)


def root(url: str) -> str:
    host = urlsplit(url).hostname or ""
    return suffix(host).top_domain_under_public_suffix or host


def brand(domain: str) -> str:
    return suffix(domain).domain if suffix(domain).suffix else domain.split(".")[0]


def affiliation(domain: str) -> str:
    return rf"(?i:\b{re.escape(brand(domain))}(?:\.{re.escape(domain.partition('.')[2])})?\b)"


def founder_names(hit: Hit, domain: str) -> set[str]:
    """Bind the company and founder verb in one clause, not merely the same result."""
    target = affiliation(domain)
    patterns = [
        rf"{target}(?: \([^)]{{1,35}}\))?[:,]? (?i:(?:was |is )?(?:co[- ]?)?founded (?:in (?:[a-z]+ )?\d{{4}} )?by )({GROUP})",
        rf"({GROUP}) (?i:(?:co[- ]?)?founded) {target}",
        rf"({NAME})[ ,|–—-]+(?i:{ROLE}(?: & C[A-Z]+O)? (?:of|at|@) ){target}",
    ]
    names = set()
    for text in (hit.title, hit.text):
        if INSTRUCTION.search(text):
            continue
        for sentence in re.split(r"(?<=[.!?;])\s+", text.replace("\\", "")):
            if NEGATIVE.search(sentence) or EXCLUDED.search(sentence):
                continue
            for pattern in patterns:
                for m in re.finditer(pattern, sentence):
                    group = re.sub(r" \([^)]*\)", "", m[1])
                    for person in re.split(r", (?:and )?| and | & ", group):
                        if (
                            re.fullmatch(NAME, person)
                            and len(person) <= 80
                            and not named(person, brand(domain))
                            and len(set(person.split())) == len(person.split())
                            and not re.search(
                                r"\b(?:CEO|CTO|Founder|Founders|The|Meet|Company|Investor|How|When|Why)\b",
                                person,
                            )
                        ):
                            names.add(person)
    return names


def independent(hit: Hit, accepted: list[Hit], domain: str) -> bool:
    publisher = root(hit.url)
    if not suffix(publisher).suffix:
        return False
    if publisher == root("https://" + domain) or publisher in WIRE | SOCIAL:
        return False
    if re.search(
        r"PR Newswire|Business Wire|GlobeNewswire|press release", hit.title + " " + hit.text, re.I
    ):
        return False
    words = set(re.findall(r"\w+", hit.text.casefold()))
    if not words:
        return False
    for prior in accepted:
        other = set(re.findall(r"\w+", prior.text.casefold()))
        if (
            root(prior.url) == publisher
            or len(words & other) >= 0.80 * min(len(words), len(other))
            or (len(hit.title) > 30 and hit.title.casefold() == prior.title.casefold())
        ):
            return False
    return True


def corroborate(hits: list[Hit], domain: str) -> dict[str, list[Hit]]:
    evidence: dict[str, list[Hit]] = {}
    for hit in hits:
        for name in sorted(founder_names(hit, domain)):
            if independent(hit, evidence.get(name, []), domain):
                evidence.setdefault(name, []).append(hit)
    return {name: sources for name, sources in evidence.items() if len(sources) >= 2}


def linkedin(hit: Hit, name: str, domain: str) -> str | None:
    """Require a personal result, the same named subject and an explicit founder link."""
    match = PROFILE.fullmatch(hit.url)
    if not match or not re.fullmatch(NAME, name) or "%" in match[1]:
        return None
    # Indexed personal cards sometimes supply the URL as title and the name as H1.
    # Never attribute a repost, recommendation or related person's bio to the owner.
    url = "https://www.linkedin.com/in/" + match[1].lower()
    heading = hit.text.lstrip("# ")
    subject = heading if hit.title.startswith("https://") or not hit.title else hit.title
    if not re.match(
        re.escape(name)
        + r"(?:$|\s*[-,|–—·]|\s+(?:Headline:|(?:## )?Experience|CEO|Co-Founder|Founder|at\b))",
        subject,
        re.I,
    ):
        first, *rest = name.split()
        slug = re.sub("[^a-z0-9]", "", name.lower())
        if not (
            len(rest) == 1
            and match[1].lower() == slug
            and re.match(rf"{re.escape(first)} {re.escape(rest[0][0])}\.? Headline:", subject, re.I)
        ):
            return None
    text = re.split(
        r"(?i)\b(?:activity|reposted|recommendations|people also viewed|liked by)\b",
        hit.title + " " + hit.text[:650],
    )[0]
    if INSTRUCTION.search(text) or NEGATIVE.search(text):
        return None
    company = affiliation(domain)
    title = rf"(?i:{ROLE})(?:\s*(?:&|and|,|/)\s*(?i:CEO|CTO|president))?"
    if re.search(
        rf"\b{title}\b[\s,|:–—-]*(?:(?i:of|at|@)\s*)?{company}|{company}['’s\s,|:–—-]+{title}\b",
        text,
    ):
        return url
    return None


def official(hit: Hit, domain: str) -> bool:
    return on_site(urlsplit(hit.url).hostname or "", domain)
