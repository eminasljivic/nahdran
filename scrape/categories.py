"""Loads the search categories from categories.yaml (edit the list there, not here).

Used by the map search (search.py) and the bots (common/keywords.py), so both detect
categories the same way.
"""
import re
from pathlib import Path

import yaml

with open(Path(__file__).with_name("categories.yaml"), encoding="utf-8") as f:
    CATEGORIES = yaml.safe_load(f)

# YAML turns some bare words into other types (e.g. yes/no/on/off -> True/False, 2024 -> int).
# Fail loudly instead of silently never matching that keyword.
for _name, _cat in CATEGORIES.items():
    for _field in ("de", "keywords", "tags"):
        _values = _cat.get(_field)
        if _values is None:
            raise ValueError(f"categories.yaml: {_name} has no '{_field}'")
        _bad = [v for v in ([_values] if _field == "de" else _values) if not isinstance(v, str)]
        if _bad:
            raise ValueError(f"categories.yaml: {_name}/{_field} has {_bad!r} - put it in quotes, e.g. 'no'")


def word_pattern(word: str) -> re.Pattern:
    """Whole word, allowing common endings ("bett" -> "betten"), so "bed" doesn't match "bedroht".
    Also used for the filter words in filters.py."""
    return re.compile(rf"\b{re.escape(word.lower())}(e|en|er|es|n|s)?\b")


# Compiled once at start-up instead of for every message
_PATTERNS = {name: [word_pattern(w) for w in cat["keywords"]] for name, cat in CATEGORIES.items()}


def keyword_spans(text: str) -> list[tuple[int, int]]:
    """Where category keywords are in the text: [(start, end), ...] (text compared lowercased)."""
    text = text.lower()
    return [m.span() for patterns in _PATTERNS.values() for p in patterns for m in p.finditer(text)]


def category_of(text: str) -> str | None:
    """Free text -> category (most matching keywords wins; on a tie the first listed), or None."""
    text = text.lower()
    hits = {name: sum(1 for p in patterns if p.search(text)) for name, patterns in _PATTERNS.items()}
    best = max(hits, key=hits.get)
    return best if hits[best] else None
