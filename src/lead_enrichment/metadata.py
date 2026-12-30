"""Read first-party Schema.org metadata locally. Never dereference JSON-LD URLs."""

import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit


@dataclass
class Metadata:
    descriptions: list[str] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)
    founders: dict[str, set[str]] = field(default_factory=dict)
    malformed: int = 0
    authors: set[str] = field(default_factory=set)


def items(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def strings(value: Any) -> list[str]:
    return [s.strip() for s in items(value) if isinstance(s, str) and s.strip()]


def types(node: dict[str, Any]) -> set[str]:
    return {s.rstrip("/").split("/")[-1].split(":")[-1].lower() for s in strings(node.get("@type"))}


def belongs(node: dict[str, Any], domain: str) -> bool:
    urls = strings(node.get("url")) + [s for s in strings(node.get("@id")) if "://" in s]
    if urls:
        try:
            return all((urlsplit(s).hostname or "").removeprefix("www.") == domain for s in urls)
        except ValueError:
            return False
    # Anonymous third-party organizations on investor or customer pages are common.
    brand = domain.split(".")[0].lower()
    return any(re.sub("[^a-z0-9]", "", n.lower()) == brand for n in strings(node.get("name")))


def parse_metadata(blocks: list[str], domain: str) -> Metadata:
    out = Metadata()
    nodes: list[dict[str, Any]] = []
    for block in blocks[:16]:
        if not isinstance(block, str) or len(block) > 65536:
            continue
        try:
            data = json.loads(block)
        except (ValueError, RecursionError):
            out.malformed += 1
            continue
        for root in items(data)[:200]:
            if isinstance(root, dict):
                nodes.append(root)
                nodes.extend(n for n in items(root.get("@graph"))[:200] if isinstance(n, dict))
    by_id = {n["@id"]: n for n in nodes if isinstance(n.get("@id"), str) and "@type" in n}
    for org in nodes:
        publisher = org.get("publisher")
        if (
            "blogposting" in types(org)
            and isinstance(publisher, dict)
            and belongs(publisher, domain)
        ):
            for author in items(org.get("author")):
                if isinstance(author, dict) and "person" in types(author):
                    out.authors.update(strings(author.get("name")))
        if not types(org) & {
            "organization",
            "corporation",
            "localbusiness",
            "onlinebusiness",
        } or not belongs(org, domain):
            continue
        out.descriptions.extend(strings(org.get("description")))
        out.emails.extend(strings(org.get("email")))
        for contact in items(org.get("contactPoint")):
            if isinstance(contact, dict):
                out.emails.extend(strings(contact.get("email")))
        for person in items(org.get("founder")) + items(org.get("founders")):
            if not isinstance(person, dict):
                continue
            ref = person.get("@id")
            if isinstance(ref, str):
                person = by_id.get(ref, person)
            if "person" not in types(person):
                continue
            name = person.get("name")
            if (
                not isinstance(name, str)
                or not re.fullmatch(r"[\w .'\-\u2019]{3,90}", name)
                or len(name.split()) < 2
            ):
                continue
            out.founders.setdefault(" ".join(name.split()), set()).update(
                strings(person.get("sameAs"))
            )
    return out
