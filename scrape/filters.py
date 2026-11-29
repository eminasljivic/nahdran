"""Loads the result filters from filters.yaml (edit them there, not here) and applies them."""
import logging
from pathlib import Path

import yaml

from categories import word_pattern

log = logging.getLogger("nahdran.filters")

with open(Path(__file__).with_name("filters.yaml"), encoding="utf-8") as f:
    FILTERS = yaml.safe_load(f)

# YAML turns yes/no/on/off into True/False - fail loudly instead of filtering wrongly
for _name, _flt in FILTERS.items():
    _values = [_flt.get("tag")] + list(_flt.get("allowed", [])) + list(_flt.get("words", []))
    _bad = [v for v in _values if not isinstance(v, str)]
    if _bad or not _flt.get("allowed"):
        raise ValueError(f"filters.yaml: {_name} has {_bad!r} or no 'allowed' - put values in quotes, e.g. 'yes'")
    if not _flt.get("always") and not _flt.get("words"):
        raise ValueError(f"filters.yaml: {_name} needs 'words' or 'always: true'")

_PATTERNS = {name: [word_pattern(w) for w in flt.get("words", [])] for name, flt in FILTERS.items()}


def filter_spans(text: str) -> list[tuple[int, int]]:
    """Where filter words are in the text: [(start, end), ...] (text compared lowercased)."""
    text = text.lower()
    return [m.span() for patterns in _PATTERNS.values() for p in patterns for m in p.finditer(text)]


def requested_filters(text: str) -> list[str]:
    """Filters that apply to this message: the 'always' ones + the ones the user asked for.

    Longer matches win, so "step-free" counts for wheelchair only and not also for "free".
    """
    text = text.lower()
    matches = [(m.end() - m.start(), m.start(), m.end(), name)
               for name, patterns in _PATTERNS.items() for p in patterns for m in p.finditer(text)]
    taken, asked = [], set()
    for _, start, end, name in sorted(matches, reverse=True):  # longest first
        if all(end <= s or start >= e for s, e in taken):          # not inside a longer match
            taken.append((start, end))
            asked.add(name)
    return [name for name, flt in FILTERS.items() if flt.get("always") or name in asked]


def passes_filters(tags: dict, active: list[str]) -> bool:
    """True if the place doesn't contradict any of the active filters."""
    for name in active:
        flt = FILTERS[name]
        value = tags.get(flt["tag"])
        if value is None:
            if flt.get("strict"):
                return False
            continue
        if value.strip().lower() not in flt["allowed"]:
            return False
    return True


def apply_filters(elements: list, text: str) -> list:
    """Map elements (from Overpass) -> only those passing the filters this message asks for."""
    active = requested_filters(text)
    kept = [e for e in elements if passes_filters(e.get("tags", {}), active)]
    log.info("Filters %s: %d of %d places kept", active, len(kept), len(elements))
    return kept
