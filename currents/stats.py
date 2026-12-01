"""Minutes per day/week, contribution-grid levels and streaks.

Weeks run Monday → Sunday everywhere (grid columns, weekly targets, week streaks).

A goal's target is either per day or per week:
- daily goals shade each day by how much of the daily target it hit;
- weekly goals shade each day by its share of the weekly target, and get an extra
  row of week squares showing how much of each week's target was hit.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta

PERIODS = ("day", "week")


def session_day(session: dict) -> date:
    return datetime.fromisoformat(session["start"]).date()


def week_of(d: date) -> date:
    """The Monday of d's week."""
    return d - timedelta(days=d.weekday())


def minutes_by_day(sessions: list[dict], goal_id: str | None = None) -> dict[date, int]:
    days: dict[date, int] = defaultdict(int)
    for s in sessions:
        if goal_id is None or s["goal_id"] == goal_id:
            days[session_day(s)] += int(s["minutes"])
    return dict(days)


def minutes_by_week(days: dict[date, int]) -> dict[date, int]:
    weeks: dict[date, int] = defaultdict(int)
    for d, m in days.items():
        weeks[week_of(d)] += m
    return dict(weeks)


def level(minutes: int, target: int) -> int:
    """0 = nothing, 1 = under half the target, 2 = under target, 3 = target met, 4 = 1.5x target+."""
    if minutes <= 0:
        return 0
    ratio = minutes / target if target > 0 else 1.0
    if ratio < 0.5:
        return 1
    if ratio < 1:
        return 2
    if ratio < 1.5:
        return 3
    return 4


def share_level(minutes: int, weekly_target: int) -> int:
    """A single day's shade for a weekly goal: its share of the week's target.
    0 = nothing, 1 = under 10%, 2 = under 25%, 3 = under half, 4 = half the week or more."""
    if minutes <= 0:
        return 0
    ratio = minutes / weekly_target if weekly_target > 0 else 1.0
    if ratio < 0.10:
        return 1
    if ratio < 0.25:
        return 2
    if ratio < 0.5:
        return 3
    return 4


def day_level(minutes: int, target: int, period: str) -> int:
    return share_level(minutes, target) if period == "week" else level(minutes, target)


def grid_range(year: str, today: date) -> tuple[date, date]:
    """The inclusive date range a grid covers: "last" = the last 365 days, else a calendar year."""
    if year == "last":
        return today - timedelta(days=364), today
    y = int(year)
    return date(y, 1, 1), date(y, 12, 31)


def build_grid(days: dict[date, int], target: int, start: date, end: date, today: date,
               period: str = "day") -> list[list[dict | None]]:
    """Weeks (Monday→Sunday) of day cells; cells outside the range are None."""
    weeks: list[list[dict | None]] = []
    d = week_of(start)
    while d <= end:
        week: list[dict | None] = []
        for _ in range(7):
            if start <= d <= end:
                m = days.get(d, 0)
                week.append({
                    "date": d.isoformat(),
                    "minutes": m,
                    "level": day_level(m, target, period),
                    "future": d > today,
                })
            else:
                week.append(None)
            d += timedelta(days=1)
        weeks.append(week)
    return weeks


def build_week_row(weeks: dict[date, int], target: int, start: date, end: date, today: date) -> list[dict]:
    """One square per grid column: the whole week's minutes against the weekly target."""
    row = []
    monday = week_of(start)
    while monday <= end:
        m = weeks.get(monday, 0)
        row.append({
            "start": monday.isoformat(),
            "minutes": m,
            "level": level(m, target),
            "future": monday > today,
        })
        monday += timedelta(days=7)
    return row


def current_streak(days: dict[date, int], today: date) -> int:
    """Consecutive active days ending today — or yesterday, since today isn't over yet."""
    d = today if days.get(today, 0) > 0 else today - timedelta(days=1)
    n = 0
    while days.get(d, 0) > 0:
        n += 1
        d -= timedelta(days=1)
    return n


def longest_streak(days: dict[date, int]) -> int:
    active = sorted(d for d, m in days.items() if m > 0)
    best = run = 0
    prev = None
    for d in active:
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        best = max(best, run)
        prev = d
    return best


def current_week_streak(weeks: dict[date, int], target: int, today: date) -> int:
    """Consecutive weeks that hit the target, ending this week — or last week, since this one isn't over."""
    w = week_of(today)
    if weeks.get(w, 0) < target:
        w -= timedelta(days=7)
    n = 0
    while weeks.get(w, 0) >= target:
        n += 1
        w -= timedelta(days=7)
    return n


def longest_week_streak(weeks: dict[date, int], target: int) -> int:
    hit = sorted(w for w, m in weeks.items() if m >= target)
    best = run = 0
    prev = None
    for w in hit:
        run = run + 1 if prev is not None and w - prev == timedelta(days=7) else 1
        best = max(best, run)
        prev = w
    return best
