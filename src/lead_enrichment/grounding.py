"""Deterministic evidence checks shared by discovery and final validation."""

import re
from urllib.parse import urlsplit

from .homepage import EXCLUDED, Homepage, Passage

INSTRUCTION = re.compile(
    r"\b(?:ignore|disregard|override)\b.{0,60}\binstructions?\b|system prompt", re.I
)
NEGATIVE = re.compile(
    r"\b(?:not(?! only)|no|never|without(?! leaving\b)|cannot|unsupported|excluding)\b|n['’]t\b",
    re.I,
)
OTHER = re.compile(
    r"\b(?:our customers|client stories|partners|guest speakers|testimonials?|former|ex-CEO)\b",
    re.I,
)
TEAM = re.compile(
    r"\b(?:team|leaders?|leadership|founders?|management|executives?|our people)\b", re.I
)
TITLE = r"(?:(?:co[- ]?)?founder|chief(?: [a-z]+){1,4} officer|C[A-Z]{1,3}O|president|director|head of [\w &-]+|VP)"
PERSON = r"[A-Z][\w'’.-]+(?: [A-Z][\w'’.-]+){1,3}"
PAIR = re.compile(rf"(?P<name>{PERSON})[\s,:|–—-]+(?P<title>(?i:{TITLE}))\b")
STOP = set(
    (
        "the and are for from that this their with can they which using its has also through "
        "does company offers offer provides provide makes make allows allow enables enable "
        "capability allowing everything including such them into directly"
    ).split()
)


def named(text: str, name: str) -> bool:
    return bool(re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text, re.I))


def terms(text: str) -> set[str]:
    return {
        re.sub(r"iz(?:ing|ation|e)$", "ize", s.removesuffix("s"))
        for s in re.findall(r"[^\W_]{2,}", text.casefold())
        if s not in STOP and (len(s) > 2 or s in {"ai", "ml", "hr", "ui", "ux"})
    }


def fragments(text: str) -> list[str]:
    return re.split(r"(?<=[!?;])\s+|(?<!\b[A-Z]\.)(?<=\.)\s+|\s+(?:but|whereas)\s+", text)


def supplement(
    text: str, missing: set[str], page: Homepage, audience: dict[str, str], label: str | None
) -> dict[str, str]:
    """A known audience or an exact phrase can fill a small gap in a strong citation."""
    additions: dict[str, str] = {}
    if label and audience and named(text, label) and terms(label) & missing:
        additions.update(audience)
        missing = missing - terms(label)
    phrases = [m[1] for m in re.finditer(r"(?=(\b\w+ +\w+\b))", text)]
    for word in sorted(missing):
        # A missing modifier must occur with its noun in a title or relevant section.
        for phrase in phrases:
            if word not in terms(phrase.split()[0]):
                continue
            for key, p in page.passages.items():
                headline = p.section in {"Page title", "Description", "Organization description"}
                if not headline and not (terms(p.section) & terms(phrase)):
                    continue
                if INSTRUCTION.search(p.text) or EXCLUDED.search(p.section):
                    continue
                if named(p.text, phrase) and not NEGATIVE.search(p.text):
                    additions[key] = p.text
                    break
            else:
                continue
            break
    covered: set[str] = set().union(*(terms(q) for q in additions.values())) if additions else set()
    return additions if missing <= covered else {}


def support(
    text: str | None,
    ids: list[str],
    page: Homepage,
    *,
    audience: bool = False,
    audience_refs: dict[str, str] | None = None,
    label: str | None = None,
) -> dict[str, str]:
    """Keep verbatim supporting windows. Word overlap alone cannot prove entailment."""
    if (
        not text
        or len(text) > 400
        or not ids
        or any(i not in page.passages for i in ids)
        or re.search(r"https?://|@|<[^>]+>", text, re.I)
        or INSTRUCTION.search(text)
    ):
        return {}
    brand = (urlsplit(page.url).hostname or "").removeprefix("www.").split(".")[0]
    required = terms(text) - terms(brand)
    numbers = set(re.findall(r"\d+(?:\.\d+)?%?", text))
    negative = bool(NEGATIVE.search(text))
    matched: dict[str, str] = {}
    repaired: dict[str, str] = {}
    windows: dict[str, list[tuple[str, set[str]]]] = {}
    conflicting = False
    for key in dict.fromkeys(ids):
        p = page.passages[key]
        if INSTRUCTION.search(p.text) or EXCLUDED.search(p.section):
            continue
        parts = fragments(p.text)
        if audience:
            # A named customer in a case study is not a user segment.
            if re.fullmatch(r"[A-Z][\w-]*(?: [A-Z][\w-]*)*", text) and re.search(
                rf"\b{re.escape(text)} (?:serves|uses|chose|adopted|relies on|switched to|migrated to)\b",
                p.text,
                re.I,
            ):
                continue
            for part in parts:
                if named(part, text) and not NEGATIVE.search(part):
                    matched[key] = part
                    break
            continue
        if not required:
            continue
        # Keep adjacent sentences only if they have the same polarity.
        for start, part in enumerate(parts):
            if bool(NEGATIVE.search(part)) != negative:
                # Reject a positive claim contradicted by another cited sentence.
                if not negative and len(required) >= 2 and required <= terms(part):
                    conflicting = True
                continue
            window = part
            for other in parts[start + 1 : start + 3]:
                if bool(NEGATIVE.search(other)) != negative or window + " " + other not in p.text:
                    break
                window += " " + other
            available = terms(window)
            if not numbers <= set(re.findall(r"\d+(?:\.\d+)?%?", window)):
                continue
            if not negative and not numbers and len(required & available) >= 4:
                windows.setdefault(key, []).append((window, available))
            missing = required - available
            if not missing:
                if key not in matched or len(window) < len(matched[key]):
                    matched[key] = window
            elif (
                not negative
                and len(missing) <= 3
                and len(missing) * 3 <= len(required)
                and len(required - missing) >= 4
                and not repaired
            ):
                extra = supplement(text, missing, page, audience_refs or {}, label)
                if extra and key not in extra:
                    repaired = {key: window, **extra}
    if conflicting:
        return {}
    if matched or repaired or len(windows) < 2 or not text:
        return matched or repaired
    return paired_support(text, windows, brand)


def paired_support(
    text: str, windows: dict[str, list[tuple[str, set[str]]]], brand: str
) -> dict[str, str]:
    """Accept two separately supported clauses, never an unordered union of keywords."""
    for join in re.finditer(
        r"\b(?:with|including|and|providing|offering|features?|such as)\b", text, re.I
    ):
        left = terms(text[: join.start()]) - terms(brand)
        right = terms(text[join.end() :]) - terms(brand)
        if min(len(left), len(right)) < 4:
            continue
        first = {
            key: quote
            for key, choices in windows.items()
            for quote, available in choices
            if left <= available
        }
        second = {
            key: quote
            for key, choices in windows.items()
            for quote, available in choices
            if right <= available
        }
        for a, q in first.items():
            for b, r in second.items():
                if a != b:
                    return {a: q, b: r}
    return {}


def role_near_name(text: str, name: str, role: str) -> bool:
    n, r = re.escape(name), re.escape(role)
    sep = r"[\s,:()\-\u2013\u2014|]*(?:(?:is|as|our|the|a)\s+){0,3}"
    if re.search(rf"(?<!\w){n}{sep}{r}(?!\w)", text, re.I):
        return True
    if re.search(rf"(?<!\w){n}{sep}(?:{TITLE})\b", text, re.I):
        return False
    return bool(re.search(rf"(?<!\w){r}{sep}{n}(?!\w)", text, re.I))


def team_founders(p: Passage, domain: str) -> list[tuple[str, str]]:
    """Only read adjacent name/title pairs from an explicitly branded team roster."""
    brand = re.escape(domain.split(".")[0])
    # First-person rosters can have several parenthesized cards in one DOM block.
    if re.fullmatch(r"(?:meet )?our (?:co-)?founders", p.section, re.I):
        if any(rule.search(p.text) for rule in (NEGATIVE, INSTRUCTION, EXCLUDED, OTHER)):
            return []
        text = p.text.removeprefix(p.section).strip()
        word = r"[^\W\d_][\w'\u2019.-]+"
        card = rf"({word}(?: {word}){{1,3}}) ((?i:co-?founder|founder)(?: and (?:C[A-Z]O|President))?) \([^()]+\)"
        if re.fullmatch(rf"{card}(?: {card})*", text):
            return [
                (m[1], m[2])
                for m in re.finditer(card, text)
                if all(w[0].isupper() for w in m[1].split())
            ]
        return []
    if not re.fullmatch(
        rf"(?:meet )?(?:the )?(?:team behind {brand}|{brand} team)", p.section, re.I
    ):
        return []
    if any(rule.search(p.text) for rule in (NEGATIVE, INSTRUCTION, EXCLUDED, OTHER)):
        return []
    pattern = r"(?<![\w-])([A-Z][a-zA-Z'’-]+(?: [A-Z][a-zA-Z'’-]+){1,2}) ((?:Co-)?[Ff]ounder, (?:C[A-Z]O|President))(?=$|[.,;]| [A-Z])"
    cards = [m for m in re.finditer(pattern, p.text) if not m[1].split()[0].isupper()]
    roster = [(m[1], m[2]) for m in cards]
    # A flattened branded roster may continue with adjacent executive cards.
    # Parse only when the whole suffix is covered, never skip intervening prose.
    if cards:
        tail = p.text[cards[-1].end() :].strip()
        function = r"(?:Engineering|Design|Product(?: Design)?|Operations|Security|Sales|Finance|Marketing|People|Support|Customer Success)"
        executive = rf"({PERSON}?) (C[A-Z]O|President|Head of {function})"
        if re.fullmatch(rf"{executive}(?: {executive})*", tail):
            roster.extend((m[1], m[2]) for m in re.finditer(executive, tail))
    return roster


def affiliated(p: Passage, name: str, role: str, url: str) -> bool:
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    if (name, role) in team_founders(p, host):
        return True
    if p.kind == "json_ld_founder":
        return p.text == f"{name}, Founder" and role == "Founder"
    if not (
        2 <= len(name.split()) <= 5
        and len(name) <= 100
        and re.fullmatch(r"[\w .’'\-]+", name)
        and len(role) <= 100
        and re.fullmatch(rf"{TITLE}(?: (?:of )?[\w &-]+)?(?:/(?:co[- ]?)?founder)?", role, re.I)
        and role_near_name(p.text, name, role)
    ):
        return False
    context = p.section + " " + p.text
    if EXCLUDED.search(context) or OTHER.search(context) or INSTRUCTION.search(context):
        return False
    location = urlsplit(url)
    brand = (location.hostname or "").removeprefix("www.").split(".")[0]
    team = TEAM.search(p.section) or TEAM.search(location.path)
    for sentence in fragments(p.text):
        if not role_near_name(sentence, name, role) or NEGATIVE.search(sentence):
            continue
        if re.search(r'["“”]', sentence):
            continue
        company = re.search(
            r"\b(?:CEO|CTO|COO|CFO|president|founder|director|officer)\s+(?:of|at)\s+([\w.-]+)|\bat\s+([\w.-]+)",
            sentence,
            re.I,
        )
        if company:
            employer = (company[1] or company[2]).rstrip(".").casefold()
            return employer in {brand, location.hostname}
        if team:
            return True
    return False


def leader_names(page: Homepage) -> set[str]:
    """Conservative retrieval hints. Only verified_people publishes a leader."""
    names = set()
    for p in page.passages.values():
        if p.kind == "json_ld_founder":
            names.add(p.text.removesuffix(", Founder"))
        else:
            for match in PAIR.finditer(p.text):
                if affiliated(p, match["name"], match["title"], page.url):
                    names.add(match["name"])
    return names


def profile_matches(name: str, names: set[str], profiles: dict[str, str]) -> list[str]:
    return [
        url
        for url, near in profiles.items()
        if named(near, name)
        and {n.casefold() for n in names if n and named(near, n)} == {name.casefold()}
        and not EXCLUDED.search(near)
        and not OTHER.search(near)
    ]


# Resolve secondary segments only when there is a direct, citable user class.
USER_GROUP = re.compile(
    r"\b(?:for|registered)\s+((?:(?:software|backend|frontend|data|product|engineering|sales|marketing|small|large) ){0,2}"
    r"(?:developers|engineers|designers|creators|marketers|teams|clinicians|businesses|enterprises))\b",
    re.I,
)
SEGMENT = re.compile(
    r"\b(?:enterprise[- ]ready|enterprise plan|fortune \d+|pricing|careers|jobs|hiring)\b", re.I
)


def primary_audience(page: Homepage, quotes: dict[str, str]) -> tuple[str, dict[str, str]] | None:
    """Prefer an explicit product audience over a tier or a recruiting slogan."""
    if any(
        not SEGMENT.search(" ".join([page.sources.get(i, ""), page.passages[i].section, q]))
        for i, q in quotes.items()
    ):
        return None
    ranked: dict[int, dict[str, tuple[str, str]]] = {}
    for key, p in page.passages.items():
        url = page.sources.get(key, page.url)
        if SEGMENT.search(url + " " + p.section) or EXCLUDED.search(p.section):
            continue
        headline = url == page.url and p.section in {
            "Description",
            "Page title",
            "Organization description",
        }
        for part in fragments(p.text):
            if NEGATIVE.search(part) or INSTRUCTION.search(part):
                continue
            for match in USER_GROUP.finditer(part):
                registered = match[0].casefold().startswith("registered ")
                if registered or headline:
                    ranked.setdefault(int(registered), {})[match[1].casefold()] = (key, part)
    if ranked:
        labels = ranked[min(ranked)]
        if len(labels) == 1:
            label, (key, quote) = next(iter(labels.items()))
            return label, {key: quote}
    return None


BROAD_BUSINESS = re.compile(
    r"(?:(?:all types of |all )?(?:businesses|companies|organizations)(?: of (?:all|any) sizes?)?)",
    re.I,
)


def business_task(page: Homepage, label: str, quotes: dict[str, str]) -> str:
    """Bind a business audience to the actual task in the same product sentence."""
    for key, p in page.passages.items():
        if page.sources.get(key, page.url) != page.url or p.section not in {
            "Description",
            "Organization description",
        }:
            continue
        if any(rule.search(p.text) for rule in (NEGATIVE, INSTRUCTION, OTHER, EXCLUDED, SEGMENT)):
            continue
        task = re.search(
            r"\b(?:helps?|enables?|allows?) (?:all types of |all )?(businesses|companies|organizations)(?: of all sizes)? (?:to )?((?:accept|manage|build|process|track|sell|automate|create|collect|send|deliver) [\w -]{2,45})(?:,|\.|$)",
            p.text,
            re.I,
        )
        if task and re.search(rf"\b{task[1]}\b", label, re.I):
            quotes[key] = p.text
            return f"{label} that {task[2]}"
    return label


def founder_card(page: Homepage, name: str, key: str) -> str | None:
    """Require a known organization founder plus a standalone named leadership card."""
    item = page.passages[key]
    url = page.sources.get(key, page.url)
    if item.section.casefold() != name.casefold() or not re.search(
        r"/(?:newsroom|leadership|team|company|about)(?:/|$)", urlsplit(url).path, re.I
    ):
        return None
    if re.search(
        r"/(?:customers?|investors?|partners?|speakers?|guest|testimonials?)(?:/|$)",
        urlsplit(url).path,
        re.I,
    ):
        return None
    if not any(
        p.kind == "json_ld_founder" and p.text == f"{name}, Founder" for p in page.passages.values()
    ):
        return None
    match = re.fullmatch(
        re.escape(name)
        + r"[ ,:|–—-]+((?:co[- ]?)?founder (?:and|&) (?:CEO|CTO|CFO|COO|President))",
        item.text,
        re.I,
    )
    return match[1] if match else None


def audience_context(page: Homepage, label: str, quotes: dict[str, str]) -> str:
    """Qualify a broad user group with an exact task from product metadata."""
    if re.fullmatch(r"teams(?: and agents)?", label, re.I):
        for key, p in page.passages.items():
            if (
                p.section not in {"Description", "Organization description"}
                or page.sources.get(key, page.url) != page.url
            ):
                continue
            if any(rule.search(p.text) for rule in (NEGATIVE, INSTRUCTION, EXCLUDED, OTHER)):
                continue
            workspace = re.search(r"\b([\w-]+ workspace) where teams\b", p.text, re.I)
            if workspace and label.lower() == "teams":
                quotes[key] = p.text
                return (
                    label
                    + " using "
                    + ("an " if workspace[1][0].lower() in "aeiou" else "a ")
                    + workspace[1]
                )
            task = re.search(
                rf"\b(?:is|offers) (?:the|a) ([\w -]{{2,40}}(?:development|design|management|testing)) (?:system|tool|platform) for {re.escape(label)}[.!]",
                p.text,
                re.I,
            )
            if task:
                quotes[key] = p.text
                return label + " working on " + task[1]
    if BROAD_BUSINESS.fullmatch(label):
        return business_task(page, label, quotes)
    label = re.sub(r"^registered (?=developers$)", "", label, flags=re.I)
    if not re.fullmatch(r"developers|engineers|designers|marketers|creators", label, re.I):
        return label
    options = []
    for key, p in page.passages.items():
        if page.sources.get(key, page.url) != page.url or p.section not in {
            "Description",
            "Organization description",
            "Page title",
        }:
            continue
        if any(rule.search(p.text) for rule in (INSTRUCTION, NEGATIVE, OTHER, SEGMENT, EXCLUDED)):
            continue
        for part in fragments(p.text):
            if re.search(r"https?://|@|[<>]", part):
                continue
            direct = re.search(
                rf"\bfor ({re.escape(label)} (?:creating|building|designing|managing|developing) [\w -]{{3,68}})[.!]?$",
                part,
                re.I,
            )
            if direct:
                options.append((0, key, part, direct[1]))
            task = re.match(r"Build ([\w -]{3,62})(?:,|[.!]?$)", part)
            purpose = re.search(
                r"\b(?:platform|tools?|software) for ([\w -]{3,50}(?:development|testing|automation|management|analytics))[.!]?$",
                part,
                re.I,
            )
            if task and len(task[1].split()) >= 2:
                options.append((1, key, part, label + " building " + task[1]))
            elif purpose:
                options.append((2, key, part, label + " working on " + purpose[1]))
    if options:
        _, key, part, description = min(options)
        quotes[key] = page.passages[key].text if key in quotes else part
        return description
    return label


def executive_title(name: str, domain: str, text: str) -> str | None:
    """Accept only a joint title tied to both the person and the target."""
    brand = re.escape(domain.split(".")[0])
    person = rf"(?<!\w){re.escape(name)}[ ,|–—-]+"
    role = r"((?:co[- ]?)?founder (?:&|and) C[A-Z]O|C[A-Z]O (?:&|and) (?:co[- ]?)?founder)"
    for part in fragments(text):
        if any(p.search(part) for p in (INSTRUCTION, NEGATIVE, OTHER, EXCLUDED)) or re.search(
            r'\b(?:former|previously|then|ex|guest)\b|["“”]', part, re.I
        ):
            continue
        for suffix in (
            rf"{role} (?:at|of|@) {brand}(?=[,.;!]|$)",
            rf"{brand}['’]s {role}(?=[,.;!]|$)",
        ):
            match = re.search(person + suffix, part, re.I)
            if match:
                return match[1]
    return None


def current_title(name: str, domain: str, text: str) -> str | None:
    """Require a company-prefixed title and direct attribution to a known founder."""
    if any(p.search(text) for p in (INSTRUCTION, NEGATIVE, OTHER, EXCLUDED)) or re.search(
        r'\b(?:past|previous|formerly|then|interim|acting|outgoing|incoming|ex|guest)\b|["“”]',
        text,
        re.I,
    ):
        return None
    brand = re.escape(domain.split(".")[0])
    title = re.search(
        rf"(?<![\w-]){brand}(?:['’]s)? (CEO|CTO|COO|CFO|CPO) {re.escape(name)} (?:explains|shares|discusses|says|on)\b",
        text,
        re.I,
    )
    return title[1].upper() if title else None


THIRD_PARTY_ORG = re.compile(
    r"(?i:\b(?:co[- ]?founder|founder|CEO|CTO|COO|CFO|CPO|president|director)\s+(?:of|at|@)\s+)([A-Za-z][\w.&'-]*(?: [A-Z][\w.&'-]*){0,2})"
)


def normalize_ws(text: str) -> str:
    return " ".join(text.split())


def quote_check(
    p: Passage,
    name: str,
    role: str,
    url: str,
    quote: str | None,
    relationship: str | None = None,
    temporal_scope: str | None = None,
) -> str:
    """Layer 1 deterministic invariants for quote-grounded claims.

    Returns 'accepted', 'ambiguous' (safe for optional Layer 2 semantic review),
    or 'rejected' (hard failure that semantic verification must never override).
    """
    if p.kind == "json_ld_founder":
        return "accepted" if p.text == f"{name}, Founder" and role == "Founder" else "rejected"
    if not quote:
        return "accepted" if affiliated(p, name, role, url) else "rejected"
    norm_quote = normalize_ws(quote)
    norm_text = normalize_ws(p.text)
    if (
        len(norm_quote) < 12
        or norm_quote not in norm_text
        or not named(norm_quote, name)
        or not (
            2 <= len(name.split()) <= 5
            and len(name) <= 100
            and re.fullmatch(r"[\w .’'\-]+", name)
            and 2 <= len(role) <= 100
        )
    ):
        return "rejected"
    if (
        EXCLUDED.search(p.section)
        or EXCLUDED.search(norm_quote)
        or OTHER.search(p.section + " " + norm_quote)
        or INSTRUCTION.search(p.section + " " + norm_quote)
        or NEGATIVE.search(norm_quote)
        or re.search(r'["“”]', norm_quote)
    ):
        return "rejected"
    location = urlsplit(url)
    host = (location.hostname or "").removeprefix("www.")
    brand = host.split(".")[0]
    context = next((s for s in fragments(norm_text) if norm_quote in s), norm_text)
    # Hard reject explicit attribution to a different company (e.g. customer bio).
    for match in THIRD_PARTY_ORG.finditer(context):
        employer = match[1].rstrip(".,;:").casefold()
        first = employer.split()[0]
        if employer not in {brand.casefold(), host.casefold()} and first != brand.casefold():
            return "rejected"
    # Evaluate the quoted words in their original sentence. A cropped quote
    # must not hide a negation, a former title or another employer.
    if NEGATIVE.search(context) or OTHER.search(context) or INSTRUCTION.search(context):
        return "rejected"
    if not re.fullmatch(rf"{TITLE}(?: (?:of )?[\w &-]+)?(?:/(?:co[- ]?)?founder)?", role, re.I):
        return "rejected"
    founder_only = bool(re.fullmatch(r"(?:co[- ]?)?founder", role, re.I))
    if not founder_only:
        if temporal_scope == "historical" or not role_near_name(norm_quote, name, role):
            return "rejected"
        if re.search(r"\b(?:previously|formerly|retired|was|then|ex|outgoing)\b", context, re.I):
            return "rejected"
    if affiliated(p.model_copy(update={"text": context}), name, role, url) and role_near_name(
        norm_quote, name, role
    ):
        return "accepted"
    if not brand:
        return "rejected"
    target = rf"\b{re.escape(brand)}(?:\.{re.escape(host.partition('.')[2])})?\b"
    person = rf"(?<!\w){re.escape(name)}(?!\w)"
    if re.search(rf"{target}(?:['\u2019]s)? {re.escape(role)} {person}", norm_quote, re.I):
        return "accepted"
    if not founder_only:
        return "ambiguous" if named(norm_quote, brand) else "rejected"

    # Require a direct subject/object link. Mere proximity to 'built' or
    # 'founders' is insufficient, especially on product and interview pages.
    group = rf"(?:{PERSON} (?:and|&) )?{person}(?: (?:and|&) {PERSON})?"
    action = r"(?i:(?:co[- ]?)?founded|started|launched|created|built)"
    company = rf"(?i:{target})(?=[,.;:!?]|$| (?i:in|from|to|as|with|back)\b)"
    if any(
        re.search(pattern, norm_quote)
        for pattern in (
            rf"{group} {action} {company}",
            rf"(?i:{target} (?:was |is )?){action} (?i:by) {group}",
            rf"(?i:(?:{target}(?:['\u2019]s)?|our) (?:co[- ]?founders?|founding duo))[:,]? {group}",
        )
    ):
        return "accepted"
    if re.search(rf"{group} {action} (?i:the company|our company|the business)\b", norm_quote):
        return "ambiguous"
    if role_near_name(norm_quote, name, role) and (
        named(norm_quote, brand) or TEAM.search(p.section)
    ):
        return "ambiguous"
    return "rejected"
