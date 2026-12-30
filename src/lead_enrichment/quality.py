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
            match = re.search(
                r"\b(?:trusted|used) by (?:over |more than )?[\d,.]+\+? (?:million |thousand )?(developers|engineers|designers|clinicians|marketers|teams)\b",
                part,
                re.I,
            )
            if match:
                groups[match[1].casefold()] = {key: part}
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
