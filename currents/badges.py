"""Per-goal badges: the tracks of the goal's album.

Every goal wears an album. Its badges are that album's tracklist, unlocked in
order as the goal progresses — like listening your way through the record.

All albums share one 13-step ladder of milestones (easy → hard). An album with
fewer tracks spreads its tracks over the same ladder, so finishing any album
always means reaching the last step. Milestones that measure time are relative
to the goal's target, so a 20-minute goal and a 2-hour goal are equally fair.
Daily goals climb in days; weekly goals (e.g. "9 h per week") climb in weeks.

Unlocks are stored as data["badges"][goal_id][album_id][track_no] = timestamp,
so switching a goal to another album and back keeps what you earned.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from . import music
from .stats import longest_streak, longest_week_streak, minutes_by_day, minutes_by_week


@dataclass(frozen=True)
class Step:
    metric: str  # "sessions" | "hits" (days/weeks on target) | "streak" (days/weeks in a row) | "total"
    amount: int  # for "total": a multiple of the target


LADDERS = {
    "day": [
        Step("sessions", 1),
        Step("hits", 1),
        Step("streak", 3),
        Step("total", 5),
        Step("hits", 5),
        Step("streak", 7),
        Step("total", 15),
        Step("hits", 15),
        Step("streak", 14),
        Step("total", 40),
        Step("hits", 30),
        Step("streak", 30),
        Step("total", 100),
    ],
    # Roughly a semester to finish: a 9 h/week goal ends at 30 weeks' worth (270 h).
    "week": [
        Step("sessions", 1),
        Step("hits", 1),
        Step("streak", 2),
        Step("total", 2),
        Step("hits", 3),
        Step("streak", 4),
        Step("total", 6),
        Step("hits", 8),
        Step("streak", 8),
        Step("total", 15),
        Step("hits", 15),
        Step("streak", 12),
        Step("total", 30),
    ],
}
LADDER = LADDERS["day"]


def _hours(minutes: int) -> str:
    h = minutes / 60
    return f"{h:.0f} h" if h >= 10 or h == int(h) else f"{h:.1f} h"


def step_for_track(index: int, n_tracks: int, period: str = "day") -> Step:
    ladder = LADDERS[period]
    if n_tracks <= 1:
        return ladder[-1]
    return ladder[round(index * (len(ladder) - 1) / (n_tracks - 1))]


def describe(step: Step, target: int, period: str = "day") -> tuple[str, int]:
    """Human text for a step and the number the metric has to reach."""
    adj, unit = ("weekly", "week") if period == "week" else ("daily", "day")
    if step.metric == "sessions":
        return "Log your first session.", step.amount
    if step.metric == "hits":
        if step.amount == 1:
            return f"Hit your {adj} target once.", 1
        return f"Hit your {adj} target in {step.amount} {unit}s.", step.amount
    if step.metric == "streak":
        if period == "week":
            return f"Hit your weekly target {step.amount} weeks in a row.", step.amount
        return f"Show up {step.amount} days in a row.", step.amount
    needed = step.amount * target
    return f"Put in {step.amount}× your {adj} target ({_hours(needed)}) in total.", needed


def metrics(goal: dict, sessions: list[dict]) -> dict[str, int]:
    days = minutes_by_day(sessions, goal["id"])
    target = goal["target_minutes"]
    if goal.get("target_period") == "week":
        weeks = minutes_by_week(days)
        hits = sum(1 for m in weeks.values() if m >= target)
        streak = longest_week_streak(weeks, target)
    else:
        hits = sum(1 for m in days.values() if m >= target)
        streak = longest_streak(days)
    return {
        "sessions": sum(1 for s in sessions if s["goal_id"] == goal["id"]),
        "hits": hits,
        "streak": streak,
        "total": sum(days.values()),
    }


def tracklist(goal: dict, data: dict) -> list[dict]:
    """The goal's album tracklist with unlock state and progress for each track."""
    album = music.ALBUMS[goal["album"]]
    unlocked = data["badges"].get(goal["id"], {}).get(goal["album"], {})
    m = metrics(goal, data["sessions"])
    out = []
    for i, title in enumerate(album["tracks"]):
        period = goal.get("target_period", "day")
        step = step_for_track(i, len(album["tracks"]), period)
        how, needed = describe(step, goal["target_minutes"], period)
        out.append({
            "no": i + 1,
            "title": title,
            "how": how,
            "progress": min(m[step.metric], needed),
            "needed": needed,
            "unit": "min" if step.metric == "total" else "",
            "unlocked_at": unlocked.get(str(i + 1)),
        })
    return out


def evaluate(data: dict, today: date | None = None) -> list[dict]:
    """Newly earned tracks across all goals (does not modify data)."""
    earned = []
    for goal in data["goals"]:
        album = music.ALBUMS[goal["album"]]
        for track in tracklist(goal, data):
            if not track["unlocked_at"] and track["progress"] >= track["needed"]:
                earned.append({
                    "goal_id": goal["id"],
                    "goal_name": goal["name"],
                    "album_id": album["id"],
                    "album": album["album"],
                    "band": album["band"],
                    "year": album["year"],
                    "no": track["no"],
                    "title": track["title"],
                    "how": track["how"],
                    "of": len(album["tracks"]),
                })
    return earned
