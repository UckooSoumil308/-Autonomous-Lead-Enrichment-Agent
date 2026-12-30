"""Conservative, source-bound checks for gaps in the model's draft."""

import re

from .grounding import INSTRUCTION, NEGATIVE, OTHER, SEGMENT, fragments, primary_audience, terms
from .homepage import EXCLUDED, Homepage


def repeated(first: str, second: str) -> bool:
    """Flag repetitions that add only filler, tense changes or a time promise."""

    def content(sentence: str) -> set[str]:
        words = terms(sentence) - {
            "minute",
            "second",
            "quickly",
            "easily",
            "fast",
            "platform",
            "where",
            "advanced",
        }
        return {
            re.sub(r"(build|deploy|test|monitor|create|manage|provide)ing$", r"\1", w)
            for w in words
        }

    a, b = content(first), content(second)
    return first.casefold() == second.casefold() or (len(b) >= 3 and b <= a)


def recover_group(page: Homepage) -> tuple[str, dict[str, str]] | None:
    # Use an independent site signal, never the rejected phrase or its citation.
    explicit = primary_audience(page, {})
    if explicit:
        return explicit
    groups = {}
    descriptive = {}
    for key, p in page.passages.items():
        if page.sources.get(key, page.url) != page.url:
            continue
        if any(
            rule.search(p.section + " " + p.text)
            for rule in (INSTRUCTION, EXCLUDED, OTHER, SEGMENT)
        ):
            continue
        for part in fragments(p.text):
            if NEGATIVE.search(part):
                continue
            if p.section in {"Description", "Organization description"}:
                group = re.search(
                    r"\b(?:workspace|platform|software|service|tool) (?:where|for) (teams|developers|engineers|designers|businesses)\b",
                    part,
                    re.I,
                )
                if not group and re.search(r"\b(?:trusted|used) by\b", part, re.I):
                    group = re.search(
                        r"\b(?:thousands|millions) of (developers|engineers|designers|teams)\b",
                        part,
                        re.I,
                    )
                if group:
                    descriptive[group[1].casefold()] = {key: part}
            match = re.search(
                r"\b(?:trusted|used) by (?:over |more than )?[\d,.]+\+? (?:million |thousand )?(developers|engineers|designers|clinicians|marketers|teams)\b",
                part,
                re.I,
            )
            if match:
                groups[match[1].casefold()] = {key: part}
    groups = descriptive or groups
    return next(iter(groups.items())) if len(groups) == 1 else None


def feature_sentence(domain: str, page: Homepage, first: str) -> tuple[str, str] | None:
    """Use a directly stated capability from a homepage product section."""
    brand = domain.split(".")[0]
    for key, p in page.passages.items():
        if page.sources.get(key, page.url) != page.url or p.kind != "page":
            continue
        if any(
            rule.search(p.section + " " + p.text)
            for rule in (INSTRUCTION, EXCLUDED, OTHER, SEGMENT)
        ):
            continue
        for part in fragments(p.text):
            if NEGATIVE.search(part):
                continue
            # A short feature list under an explicit platform description.
            features = re.fullmatch(r"([\w -]{3,35}), ([\w -]{3,40}), and [\w -]{3,60}\.", part)
            if features and re.search(r"\b(?:platform|product|suite)\b", p.section, re.I):
                pair = features[1] + " and " + features[2]
                if len(terms(pair) - terms(first)) >= 2 and not re.search(r"\d", pair):
                    return f"{brand.capitalize()} offers {pair[0].lower() + pair[1:]}.", key
            action = re.fullmatch(
                r"([A-Z][\w -]{1,25}) Build ([\w -]{2,40}) with ([\w -]{2,60})\.", part
            )
            if action and action[1].casefold() == p.section.casefold():
                sentence = f"{brand.capitalize()} enables {action[2]} with {action[3]}."
                if len(terms(sentence) - terms(first)) >= 2:
                    return sentence, key
    return None


def product_clauses(domain: str, page: Homepage) -> list[tuple[str, str, str]]:
    """Split explicit product descriptions into independently citable claims."""
    name = domain.split(".")[0]
    if not name.isalpha():
        return []
    brand = name.capitalize()
    candidates: list[tuple[str, str, str]] = []
    for key, item in page.passages.items():
        if page.sources.get(key, page.url) != page.url or item.section not in {
            "Description",
            "Organization description",
        }:
            continue
        if any(rule.search(item.text) for rule in (INSTRUCTION, NEGATIVE, OTHER, EXCLUDED)):
            continue
        for part in fragments(item.text):
            if re.search(
                r"https?://|[@<>%]|\b(?:best|leading|world.class|only|free|try|buy|sign up|start now)\b",
                part,
                re.I,
            ):
                continue
            first = re.fullmatch(
                rf"{name}(?: (?:Labs|Inc|Group))?['’]s? ([\w -]{{2,55}} (?:platform|suite|workspace|service)): ([\w ,'-]{{8,100}})\.",
                part,
                re.I,
            )
            if first and re.match(
                r"(?:monitor|manage|build|create|deploy|track|connect|analyze) ", first[2], re.I
            ):
                candidates.extend(
                    [
                        ("first", f"{brand} offers its {first[1]}.", key),
                        ("second", f"{brand} can {first[2]}.", key),
                    ]
                )
            product = re.fullmatch(
                r"The ([\w -]{2,50} (?:workspace|platform|tool|service)) where (?:teams|developers|businesses) .{1,80}\.",
                part,
                re.I,
            )
            if product:
                article = "an" if product[1][0].lower() in "aeiou" else "a"
                candidates.append(("first", f"{brand} offers {article} {product[1]}.", key))
            if (
                re.search(r"\b(?:workspace|platform|software|service|tool)\b", item.text, re.I)
                and re.fullmatch(
                    r"(?:Build|Create|Manage|Track|Deploy|Monitor) [\w ,-]{5,95}\.", part
                )
                and "your" not in part.casefold().replace("all your ", "")
            ):
                task = part[0].lower() + part[1:].replace("all your ", "")
                candidates.append(("second", f"{brand} can {task}", key))
            if re.fullmatch(
                rf"{name} is (?:the|an?) [\w -]{{3,55}} (?:company|platform|service)\.", part, re.I
            ):
                candidates.append(
                    (
                        "first",
                        re.sub(
                            r" is the ",
                            " is an " if part.split()[3][0].lower() in "aeiou" else " is a ",
                            part,
                        ),
                        key,
                    )
                )
            clause = re.search(
                rf"(?:^|, )({name} is (?:the|a) platform where [\w ,'-]{{8,100}}\.)$", part, re.I
            )
            if clause:
                candidates.append(("second", clause[1], key))
    return sorted(candidates, key=lambda entry: entry[0])


GROUP = re.compile(
    r"\b(?:developers|engineers|designers|teams|marketers|businesses|companies|clinicians|researchers|operators|analysts|creators|educators|students|organizations|founders)\b",
    re.I,
)


def audience_options(page: Homepage) -> dict[str, str]:
    choices = {}
    for key, p in page.passages.items():
        if page.sources.get(key, page.url) != page.url or len(p.text) > 500:
            continue
        if any(
            rule.search(p.section + " " + p.text)
            for rule in (NEGATIVE, INSTRUCTION, OTHER, EXCLUDED, SEGMENT)
        ):
            continue
        if GROUP.search(p.text):
            choices[key] = p.text
        if len(choices) == 4:
            break
    return choices


def valid_group(label: str, quote: str) -> bool:
    if not re.fullmatch(r"[\w-]+(?: [\w-]+){0,4}", label) or not GROUP.fullmatch(label.split()[-1]):
        return False
    return bool(
        re.search(
            rf"\b(?:for|by|helps?|enables?|lets?|allows?|where|empowers?) {re.escape(label)}\b|\b{re.escape(label)} (?:use|build|rely|manage|create|can)\b",
            quote,
            re.I,
        )
    )
