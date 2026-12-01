"""A small, dependency-free iCalendar (.ics) reader.

Handles what university / Google / Outlook calendar exports actually contain:
line folding, escaped text, all-day and timed events, UTC / TZID / floating
times, DURATION, EXDATE, RECURRENCE-ID overrides, cancelled events, and RRULE
with FREQ=DAILY|WEEKLY|MONTHLY|YEARLY plus INTERVAL, COUNT, UNTIL, BYDAY and
BYMONTHDAY.

All returned datetimes are naive local time.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

WEEKDAYS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}

# Outlook / Exchange exports often use Windows zone names.
WINDOWS_ZONES = {
    "W. Europe Standard Time": "Europe/Berlin",
    "Central Europe Standard Time": "Europe/Budapest",
    "Central European Standard Time": "Europe/Warsaw",
    "Romance Standard Time": "Europe/Paris",
    "GMT Standard Time": "Europe/London",
    "E. Europe Standard Time": "Europe/Chisinau",
    "FLE Standard Time": "Europe/Kiev",
    "India Standard Time": "Asia/Kolkata",
    "Eastern Standard Time": "America/New_York",
    "Central Standard Time": "America/Chicago",
    "Mountain Standard Time": "America/Denver",
    "Pacific Standard Time": "America/Los_Angeles",
    "UTC": "UTC",
    "Coordinated Universal Time": "UTC",
}

MAX_ITERATIONS = 20000


class ICSError(ValueError):
    pass


@dataclass
class Event:
    uid: str
    title: str
    start: datetime  # naive local; midnight for all-day events
    all_day: bool
    minutes: int | None
    location: str | None = None

    @property
    def key(self) -> str:
        return f"{self.uid}|{self.start.isoformat()}"


# --------------------------------------------------------------------------- lexing

def _unfold(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        elif raw:
            lines.append(raw)
    return lines


def _split_line(line: str) -> tuple[str, dict[str, str], str] | None:
    in_quotes = False
    for i, ch in enumerate(line):
        if ch == '"':
            in_quotes = not in_quotes
        elif ch == ":" and not in_quotes:
            head, value = line[:i], line[i + 1:]
            break
    else:
        return None
    parts = head.split(";")
    params = {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            params[k.upper()] = v.strip('"')
    return parts[0].upper(), params, value


def _unescape(s: str) -> str:
    return re.sub(r"\\([nN,;\\])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), s).strip()


# --------------------------------------------------------------------------- time

def _zone(tzid: str):
    name = WINDOWS_ZONES.get(tzid, tzid)
    candidates = [name]
    if "/" in name:  # e.g. "/mozilla.org/20050126_1/Europe/Berlin"
        bits = [b for b in name.split("/") if b]
        candidates += ["/".join(bits[-2:]), bits[-1]]
    for c in candidates:
        try:
            return ZoneInfo(c)
        except (ZoneInfoNotFoundError, ValueError):
            continue
    return None  # unknown zone: treat as floating local time


def _parse_value(value: str, params: dict[str, str]) -> tuple[datetime, bool]:
    """Return (naive local datetime, is_all_day)."""
    v = value.strip()
    try:
        if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", v):
            return datetime(int(v[:4]), int(v[4:6]), int(v[6:8])), True
        dt = datetime.strptime(v[:15], "%Y%m%dT%H%M%S")
    except ValueError as exc:
        raise ICSError(f"Unreadable date/time: {value!r}") from exc
    if v.endswith("Z"):
        dt = dt.replace(tzinfo=timezone.utc)
    elif "TZID" in params:
        tz = _zone(params["TZID"])
        if tz is not None:
            dt = dt.replace(tzinfo=tz)
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)  # system local zone, DST-aware
    return dt, False


_DURATION = re.compile(
    r"^(?P<sign>[+-])?P(?:(?P<w>\d+)W)?(?:(?P<d>\d+)D)?(?:T(?:(?P<h>\d+)H)?(?:(?P<m>\d+)M)?(?:(?P<s>\d+)S)?)?$"
)


def _parse_duration(value: str) -> timedelta | None:
    m = _DURATION.match(value.strip())
    if not m:
        return None
    g = {k: int(v) if v and k != "sign" else 0 for k, v in m.groupdict().items()}
    td = timedelta(weeks=g["w"], days=g["d"], hours=g["h"], minutes=g["m"], seconds=g["s"])
    return -td if m.group("sign") == "-" else td


def _same_slot(a: datetime, b: datetime, all_day: bool) -> bool:
    return a.date() == b.date() if all_day else a.replace(second=0) == b.replace(second=0)


# --------------------------------------------------------------------------- RRULE

def _add_months(year: int, month: int, n: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + n
    return total // 12, total % 12 + 1


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date | None:
    if n > 0:
        first = date(year, month, 1)
        d = first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    else:
        ny, nm = _add_months(year, month, 1)
        last = date(ny, nm, 1) - timedelta(days=1)
        d = last - timedelta(days=(last.weekday() - weekday) % 7 + 7 * (-n - 1))
    return d if d.month == month else None


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _candidates(start: datetime, rule: dict[str, str]):
    """Yield occurrence datetimes in order, starting from DTSTART (unbounded)."""
    freq = rule.get("FREQ", "").upper()
    interval = max(1, int(rule.get("INTERVAL", "1") or 1))
    clock = start.time()
    byday_raw = [x for x in rule.get("BYDAY", "").upper().split(",") if x]
    bymonthday = [int(x) for x in rule.get("BYMONTHDAY", "").split(",") if x.strip().lstrip("-").isdigit()]

    if freq == "DAILY":
        k = 0
        while True:
            yield start + timedelta(days=k * interval)
            k += 1

    elif freq == "WEEKLY":
        days = sorted({WEEKDAYS[d[-2:]] for d in byday_raw if d[-2:] in WEEKDAYS}) or [start.weekday()]
        week0 = start.date() - timedelta(days=start.weekday())
        k = 0
        while True:
            monday = week0 + timedelta(weeks=k * interval)
            for wd in days:
                yield datetime.combine(monday + timedelta(days=wd), clock)
            k += 1

    elif freq == "MONTHLY":
        k = 0
        while True:
            y, m = _add_months(start.year, start.month, k * interval)
            found: list[date] = []
            if bymonthday:
                for md in bymonthday:
                    if md < 0:
                        ny, nm = _add_months(y, m, 1)
                        d = date(ny, nm, 1) + timedelta(days=md)
                        found.append(d)
                    elif (d := _safe_date(y, m, md)):
                        found.append(d)
            elif byday_raw:
                for spec in byday_raw:
                    wd = WEEKDAYS.get(spec[-2:])
                    n = int(spec[:-2]) if spec[:-2].lstrip("+-").isdigit() else 0
                    if wd is None:
                        continue
                    if n:
                        if (d := _nth_weekday(y, m, wd, n)):
                            found.append(d)
                    else:  # every such weekday in the month
                        d = _nth_weekday(y, m, wd, 1)
                        while d and d.month == m:
                            found.append(d)
                            d += timedelta(days=7)
            elif (d := _safe_date(y, m, start.day)):
                found.append(d)
            for d in sorted(set(found)):
                yield datetime.combine(d, clock)
            k += 1

    elif freq == "YEARLY":
        k = 0
        while True:
            if (d := _safe_date(start.year + k * interval, start.month, start.day)):
                yield datetime.combine(d, clock)
            k += 1

    else:
        yield start  # unsupported frequency: keep just the first occurrence


def _expand(start: datetime, all_day: bool, rrule: str | None, exdates: list[datetime],
            window: tuple[datetime, datetime]) -> list[datetime]:
    lo, hi = window
    if not rrule:
        return [start] if lo <= start <= hi else []
    rule = {}
    for part in rrule.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            rule[k.upper()] = v
    count = int(rule["COUNT"]) if rule.get("COUNT", "").isdigit() else None
    until = None
    if "UNTIL" in rule:
        until, until_all_day = _parse_value(rule["UNTIL"], {})
        if until_all_day:
            until = until + timedelta(days=1) - timedelta(seconds=1)

    out, emitted = [], 0
    for i, occ in enumerate(_candidates(start, rule)):
        if i > MAX_ITERATIONS or occ > hi:
            break
        if occ < start:
            continue  # BYDAY can produce days earlier in DTSTART's own week/month
        if until is not None and occ > until:
            break
        emitted += 1
        if count is not None and emitted > count:
            break
        if occ >= lo and not any(_same_slot(occ, ex, all_day) for ex in exdates):
            out.append(occ)
    return out


# --------------------------------------------------------------------------- public

def parse_events(text: str, window: tuple[datetime, datetime]) -> list[Event]:
    """Parse an .ics document into concrete event occurrences inside ``window``."""
    if "BEGIN:VCALENDAR" not in text.upper():
        raise ICSError("This doesn't look like an .ics calendar file.")

    raw_events: list[dict] = []
    current: dict | None = None
    for line in _unfold(text):
        parsed = _split_line(line)
        if not parsed:
            continue
        name, params, value = parsed
        if name == "BEGIN" and value.upper() == "VEVENT":
            current = {"exdates": []}
        elif name == "END" and value.upper() == "VEVENT":
            if current is not None:
                raw_events.append(current)
            current = None
        elif current is not None:
            if name == "EXDATE":
                for v in value.split(","):
                    current["exdates"].append(_parse_value(v, params)[0])
            elif name in ("DTSTART", "DTEND", "RECURRENCE-ID"):
                current[name] = _parse_value(value, params)
            else:
                current[name] = value

    # RECURRENCE-ID instances replace (or cancel) one occurrence of their series.
    overridden: dict[str, list[datetime]] = {}
    for ev in raw_events:
        if "RECURRENCE-ID" in ev:
            overridden.setdefault(ev.get("UID", ""), []).append(ev["RECURRENCE-ID"][0])

    events: list[Event] = []
    for ev in raw_events:
        if "DTSTART" not in ev or ev.get("STATUS", "").upper() == "CANCELLED":
            continue
        start, all_day = ev["DTSTART"]
        if "DTEND" in ev:
            length = ev["DTEND"][0] - start
        elif "DURATION" in ev:
            length = _parse_duration(ev["DURATION"]) or timedelta(0)
        else:
            length = timedelta(0)
        minutes = None if all_day else (int(length.total_seconds() // 60) or None)

        uid = ev.get("UID") or f"nouid-{start.isoformat()}-{ev.get('SUMMARY', '')}"
        is_override = "RECURRENCE-ID" in ev
        exdates = ev["exdates"] + ([] if is_override else overridden.get(uid, []))
        rrule = None if is_override else ev.get("RRULE")

        for occ in _expand(start, all_day, rrule, exdates, window):
            events.append(Event(
                uid=uid,
                title=_unescape(ev.get("SUMMARY", "")) or "(untitled event)",
                start=occ,
                all_day=all_day,
                minutes=minutes,
                location=_unescape(ev["LOCATION"]) if ev.get("LOCATION") else None,
            ))

    events.sort(key=lambda e: e.start)
    return events
