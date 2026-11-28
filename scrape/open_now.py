"""Is a place open right now? Reads the OSM opening_hours tag.

Handles the formats mappers use most:
    24/7
    Mo-Fr 08:00-18:00
    Mo-Fr 08:00-12:00,13:00-17:00; Sa 10:00-14:00
    Mo,We,Fr 09:00-12:00; Su off
    Mo-Su 18:00-08:00            (overnight, e.g. shelters)
    Mo-Fr 08:00-18:00; PH off    (public/school holiday rules are ignored)
Anything else (months, dates, sunrise, week numbers, ...) -> None = "don't know".
"""
import re
from datetime import datetime

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Europe/Berlin")  # OSM hours are local time, the server may run on UTC
except Exception:
    TZ = None

DAYS = ["mo", "tu", "we", "th", "fr", "sa", "su"]
HOLIDAYS = {"ph", "sh"}  # public / school holidays - we don't know when they are, so skip those rules

_DAY = r"(?:mo|tu|we|th|fr|sa|su|ph|sh)"
_DAY_SPEC = re.compile(rf"^({_DAY}(?:\s*-\s*{_DAY})?(?:\s*,\s*{_DAY}(?:\s*-\s*{_DAY})?)*)\b\s*(.*)$")
_TIME_RANGE = re.compile(r"^(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})$|^(\d{1,2}):(\d{2})\+$")


class _Unsupported(Exception):
    pass


def _days(spec):
    """'mo-fr,su' -> {0,1,2,3,4,6}; holiday-only specs -> empty set."""
    result = set()
    for part in spec.replace(" ", "").split(","):
        if part in HOLIDAYS:
            continue
        if "-" in part:
            a, b = part.split("-")
            if a in HOLIDAYS or b in HOLIDAYS:
                raise _Unsupported(part)
            i, j = DAYS.index(a), DAYS.index(b)
            result.update(range(i, j + 1) if i <= j else [*range(i, 7), *range(0, j + 1)])  # "Fr-Mo" wraps
        else:
            result.add(DAYS.index(part))
    return result


def _ranges(times):
    """'08:00-12:00,13:00-17:00' -> [(480, 720), (780, 1020)] in minutes. Empty / 'off' -> []."""
    times = re.sub(r'"[^"]*"', "", times).strip()   # drop comments like "nach Vereinbarung"
    times = re.sub(r"\bopen$", "", times).strip()
    if times in ("off", "closed"):
        return []
    if not times:
        return [(0, 24 * 60)]                         # "Mo-Fr" alone means all day
    ranges = []
    for part in times.split(","):
        m = _TIME_RANGE.match(part.strip())
        if not m:
            raise _Unsupported(part)
        if m.group(5):                                # "18:00+" = open end -> until midnight
            ranges.append((int(m.group(5)) * 60 + int(m.group(6)), 24 * 60))
        else:
            h1, m1, h2, m2 = map(int, m.group(1, 2, 3, 4))
            ranges.append((h1 * 60 + m1, h2 * 60 + m2))
    return ranges


def _week(value):
    """opening_hours string -> {weekday: [(start, end), ...]} for a normal week."""
    week = {d: [] for d in range(7)}
    rules = re.split(r";|\|\|", value.lower())
    for rule in rules:
        rule = rule.strip()
        if not rule:
            continue
        # "Mo-Fr 08:00-18:00, Sa 10:00-14:00": a comma after a time + a day starts a new rule
        # (but not in day lists like "Mo,We,Fr")
        for sub in re.split(rf"(?<=\d)\s*,\s*(?={_DAY}\b)", rule):
            m = _DAY_SPEC.match(sub.strip())
            if m:
                days, times = _days(m.group(1)), m.group(2)
                if not days:                          # only PH/SH -> ignore
                    continue
            else:
                days, times = set(range(7)), sub      # no day given = every day
            ranges = _ranges(times)
            for d in days:
                week[d] = ranges                      # later rules override earlier ones (OSM rule)
    return week


def is_open(value, now=None):
    """True / False, or None if there are no hours or the format isn't supported."""
    if not value:
        return None
    value = value.strip()
    if value.lower() in ("24/7", "mo-su 00:00-24:00"):
        return True
    if now is None:
        now = datetime.now(TZ) if TZ else datetime.now()
    try:
        week = _week(value)
    except (_Unsupported, ValueError):
        return None
    day, minute = now.weekday(), now.hour * 60 + now.minute
    for start, end in week[day]:
        if start < end and start <= minute < end:     # normal range today
            return True
        if end <= start and minute >= start:          # overnight range that started today
            return True
    for start, end in week[(day - 1) % 7]:
        if end <= start and minute < end:             # overnight range from yesterday
            return True
    return False
