"""All operations on the data, plus the read-only view sent to the browser.

Every function takes the data dict and mutates it in place; validation problems
raise ValueError (the server turns those into HTTP 400 with the message).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from . import badges, ics, music
from .stats import (PERIODS, build_grid, build_week_row, current_streak, current_week_streak, grid_range,
                    longest_streak, longest_week_streak, minutes_by_day, minutes_by_week, week_of)
from .store import iso, new_id, now_local

MAX_SESSION_MINUTES = 24 * 60
ICS_WINDOW_PAST = timedelta(days=7)
ICS_WINDOW_FUTURE = timedelta(days=365)


# --------------------------------------------------------------------------- helpers

def _find(items: list[dict], item_id: str, what: str) -> dict:
    for item in items:
        if item["id"] == item_id:
            return item
    raise ValueError(f"No {what} with id {item_id!r}.")


def _text(value, field: str, max_len: int = 200, required: bool = True) -> str | None:
    s = str(value or "").strip()
    if not s:
        if required:
            raise ValueError(f"{field} can't be empty.")
        return None
    if len(s) > max_len:
        raise ValueError(f"{field} is too long (max {max_len} characters).")
    return s


def _int(value, field: str, lo: int, hi: int, required: bool = True) -> int | None:
    if value in (None, ""):
        if required:
            raise ValueError(f"{field} is required.")
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a whole number.") from None
    if not lo <= n <= hi:
        raise ValueError(f"{field} must be between {lo} and {hi}.")
    return n


def _date(value, field: str, required: bool = True) -> str | None:
    if value in (None, ""):
        if required:
            raise ValueError(f"{field} is required.")
        return None
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise ValueError(f"{field} must be a date like 2026-12-01.") from None


def _time(value) -> str | None:
    if value in (None, ""):
        return None
    try:
        return datetime.strptime(str(value), "%H:%M").strftime("%H:%M")
    except ValueError:
        raise ValueError("Time must look like 14:30.") from None


# --------------------------------------------------------------------------- goals

def _album(value) -> str:
    if value not in music.ALBUMS:
        raise ValueError("Pick one of the albums.")
    return value


def _period(value) -> str:
    if value not in PERIODS:
        raise ValueError("Target must be per day or per week.")
    return value


def _target(value, period: str) -> int:
    if period == "week":
        return _int(value, "Weekly target", 1, 7 * 1440)
    return _int(value, "Daily target", 1, 1440)


def add_goal(data: dict, body: dict) -> dict:
    period = _period(body.get("target_period") or "day")
    goal = {
        "id": new_id(),
        "name": _text(body.get("name"), "Goal name", 60),
        "target_minutes": _target(body.get("target_minutes"), period),
        "target_period": period,
        "album": _album(body["album"]) if body.get("album") else music.default_album(len(data["goals"])),
        "created_at": iso(now_local()),
    }
    data["goals"].append(goal)
    return goal


def update_goal(data: dict, goal_id: str, body: dict) -> dict:
    goal = _find(data["goals"], goal_id, "goal")
    if "name" in body:
        goal["name"] = _text(body["name"], "Goal name", 60)
    if "target_period" in body:
        goal["target_period"] = _period(body["target_period"])
    if "target_minutes" in body or "target_period" in body:
        goal["target_minutes"] = _target(body.get("target_minutes", goal["target_minutes"]), goal["target_period"])
    if "album" in body:
        goal["album"] = _album(body["album"])
    return goal


def delete_goal(data: dict, goal_id: str) -> None:
    _find(data["goals"], goal_id, "goal")
    data["goals"] = [g for g in data["goals"] if g["id"] != goal_id]
    data["tasks"] = [t for t in data["tasks"] if t["goal_id"] != goal_id]
    data["sessions"] = [s for s in data["sessions"] if s["goal_id"] != goal_id]
    data["badges"].pop(goal_id, None)
    if data["timer"] and data["timer"]["goal_id"] == goal_id:
        data["timer"] = None


def move_goal(data: dict, goal_id: str, direction: int) -> None:
    goals = data["goals"]
    i = goals.index(_find(goals, goal_id, "goal"))
    j = i + (1 if direction > 0 else -1)
    if 0 <= j < len(goals):
        goals[i], goals[j] = goals[j], goals[i]


# --------------------------------------------------------------------------- tasks

def add_task(data: dict, body: dict) -> dict:
    goal_id = _find(data["goals"], str(body.get("goal_id")), "goal")["id"]
    task = {
        "id": new_id(),
        "goal_id": goal_id,
        "title": _text(body.get("title"), "Task title"),
        "date": _date(body.get("date"), "Date", required=False),
        "time": _time(body.get("time")),
        "planned_minutes": _int(body.get("planned_minutes"), "Planned minutes", 1, 1440, required=False),
        "location": None,
        "done": False,
        "done_at": None,
        "source": "manual",
        "ics_key": None,
        "created_at": iso(now_local()),
    }
    data["tasks"].append(task)
    return task


def update_task(data: dict, task_id: str, body: dict) -> dict:
    task = _find(data["tasks"], task_id, "task")
    if "title" in body:
        task["title"] = _text(body["title"], "Task title")
    if "date" in body:
        task["date"] = _date(body["date"], "Date", required=False)
    if "time" in body:
        task["time"] = _time(body["time"])
    if "planned_minutes" in body:
        task["planned_minutes"] = _int(body["planned_minutes"], "Planned minutes", 1, 1440, required=False)
    if "done" in body:
        task["done"] = bool(body["done"])
        task["done_at"] = iso(now_local()) if task["done"] else None
    return task


def delete_task(data: dict, task_id: str) -> None:
    _find(data["tasks"], task_id, "task")
    data["tasks"] = [t for t in data["tasks"] if t["id"] != task_id]
    for s in data["sessions"]:
        if s.get("task_id") == task_id:
            s["task_id"] = None
    if data["timer"] and data["timer"].get("task_id") == task_id:
        data["timer"]["task_id"] = None


def import_ics(data: dict, body: dict, now: datetime | None = None) -> dict:
    goal = _find(data["goals"], str(body.get("goal_id")), "goal")
    text = body.get("ics") or ""
    if len(text) > 20_000_000:
        raise ValueError("That calendar file is too large (20 MB max).")
    now = now or now_local()
    today = datetime.combine(now.date(), datetime.min.time())
    window = (today - ICS_WINDOW_PAST, today + ICS_WINDOW_FUTURE)
    try:
        events = ics.parse_events(text, window)
    except ics.ICSError as exc:
        raise ValueError(str(exc)) from None

    known = {t["ics_key"] for t in data["tasks"] if t.get("ics_key") and t["goal_id"] == goal["id"]}
    added = skipped = 0
    for ev in events:
        if ev.key in known:
            skipped += 1
            continue
        known.add(ev.key)
        data["tasks"].append({
            "id": new_id(),
            "goal_id": goal["id"],
            "title": ev.title[:200],
            "date": ev.start.date().isoformat(),
            "time": None if ev.all_day else ev.start.strftime("%H:%M"),
            "planned_minutes": ev.minutes if ev.minutes and ev.minutes <= 1440 else None,
            "location": (ev.location or "")[:200] or None,
            "done": False,
            "done_at": None,
            "source": "ics",
            "ics_key": ev.key,
            "created_at": iso(now),
        })
        added += 1
    return {
        "added": added,
        "already_imported": skipped,
        "window": [window[0].date().isoformat(), window[1].date().isoformat()],
    }


# --------------------------------------------------------------------------- sessions & timer

def add_session(data: dict, body: dict) -> dict:
    goal_id = _find(data["goals"], str(body.get("goal_id")), "goal")["id"]
    task_id = body.get("task_id") or None
    if task_id:
        _find(data["tasks"], task_id, "task")
    minutes = _int(body.get("minutes"), "Minutes", 1, MAX_SESSION_MINUTES)
    day = date.fromisoformat(_date(body.get("date"), "Date"))
    now = now_local()
    if day > now.date():
        raise ValueError("You can't log time for a day that hasn't happened yet.")
    clock = _time(body.get("time"))
    if clock:
        start = datetime.combine(day, datetime.strptime(clock, "%H:%M").time())
    elif day == now.date():
        start = max(datetime.combine(day, datetime.min.time()), now - timedelta(minutes=minutes))
    else:
        start = datetime.combine(day, datetime.strptime("12:00", "%H:%M").time())
    session = {
        "id": new_id(),
        "goal_id": goal_id,
        "task_id": task_id,
        "start": iso(start),
        "minutes": minutes,
        "note": _text(body.get("note"), "Note", 300, required=False),
        "source": "manual",
        "created_at": iso(now),
    }
    data["sessions"].append(session)
    return session


def delete_session(data: dict, session_id: str) -> None:
    _find(data["sessions"], session_id, "session")
    data["sessions"] = [s for s in data["sessions"] if s["id"] != session_id]


def start_timer(data: dict, body: dict) -> dict:
    if data["timer"]:
        raise ValueError("A timer is already running — stop it first.")
    goal_id = _find(data["goals"], str(body.get("goal_id")), "goal")["id"]
    task_id = body.get("task_id") or None
    if task_id:
        task = _find(data["tasks"], task_id, "task")
        if task["goal_id"] != goal_id:
            raise ValueError("That task belongs to a different goal.")
    data["timer"] = {"goal_id": goal_id, "task_id": task_id, "started_at": iso(now_local())}
    return data["timer"]


def stop_timer(data: dict, body: dict | None = None) -> dict | None:
    """Stop the timer; returns the new session, or None if it ran under a minute."""
    timer = data["timer"]
    if not timer:
        raise ValueError("No timer is running.")
    now = now_local()
    started = datetime.fromisoformat(timer["started_at"])
    minutes = min(MAX_SESSION_MINUTES, round((now - started).total_seconds() / 60))
    data["timer"] = None
    if body and body.get("discard"):
        return None
    if minutes < 1:
        return None
    session = {
        "id": new_id(),
        "goal_id": timer["goal_id"],
        "task_id": timer.get("task_id"),
        "start": iso(started),
        "minutes": minutes,
        "note": _text((body or {}).get("note"), "Note", 300, required=False),
        "source": "timer",
        "created_at": iso(now),
    }
    data["sessions"].append(session)
    return session


# --------------------------------------------------------------------------- settings

def update_settings(data: dict, body: dict) -> dict:
    settings = data["settings"]
    if "lines" in body:
        lines = body["lines"]
        if not isinstance(lines, list) or len(lines) > 500:
            raise ValueError("Lines must be a list (500 max).")
        settings["lines"] = [_text(l, "Line", 300) for l in lines if str(l or "").strip()]
    return settings


# --------------------------------------------------------------------------- badges

def award_badges(data: dict) -> list[dict]:
    """Unlock every album track the goals have earned; return the new ones."""
    stamp = iso(now_local())
    earned = badges.evaluate(data)
    for t in earned:
        album_unlocks = data["badges"].setdefault(t["goal_id"], {}).setdefault(t["album_id"], {})
        album_unlocks[str(t["no"])] = stamp
    return earned


# --------------------------------------------------------------------------- view

def _task_sort_key(t: dict):
    return (t["done"], t["date"] is None, t["date"] or "", t["time"] or "", t["created_at"])


def build_view(data: dict, year: str = "last", today: date | None = None) -> dict:
    today = today or now_local().date()
    if year != "last" and not (year.isdigit() and 1970 <= int(year) <= 9999):
        year = "last"
    start, end = grid_range(year, today)

    years = {today.year}
    for s in data["sessions"]:
        years.add(int(s["start"][:4]))
    for g in data["goals"]:
        years.add(int(g["created_at"][:4]))

    goals_view = []
    for g in data["goals"]:
        period = g["target_period"]
        target = g["target_minutes"]
        days = minutes_by_day(data["sessions"], g["id"])
        in_range = {d: m for d, m in days.items() if start <= d <= end}
        if period == "week":
            weeks = minutes_by_week(days)
            # weeks that overlap the range
            hits = sum(1 for w, m in weeks.items() if m >= target and w <= end and w + timedelta(days=6) >= start)
            period_minutes = weeks.get(week_of(today), 0)
            streak_now, streak_best = current_week_streak(weeks, target, today), longest_week_streak(weeks, target)
            week_row = build_week_row(weeks, target, start, end, today)
        else:
            hits = sum(1 for m in in_range.values() if m >= target)
            period_minutes = days.get(today, 0)
            streak_now, streak_best = current_streak(days, today), longest_streak(days)
            week_row = None
        tasks = sorted((t for t in data["tasks"] if t["goal_id"] == g["id"]), key=_task_sort_key)
        sessions = sorted(
            (s for s in data["sessions"] if s["goal_id"] == g["id"]),
            key=lambda s: s["start"], reverse=True,
        )
        album = music.ALBUMS[g["album"]]
        goals_view.append({
            **g,
            "album_info": {k: album[k] for k in ("id", "album", "band", "year")},
            "tracklist": badges.tracklist(g, data),
            "today_minutes": days.get(today, 0),
            "period_minutes": period_minutes,
            "range_minutes": sum(in_range.values()),
            "range_active_days": sum(1 for m in in_range.values() if m > 0),
            "range_target_hits": hits,
            "current_streak": streak_now,
            "longest_streak": streak_best,
            "grid": build_grid(days, target, start, end, today, period),
            "week_row": week_row,
            "tasks": tasks,
            "recent_sessions": sessions[:20],
        })

    return {
        "today": today.isoformat(),
        "year": year,
        "years": sorted(years, reverse=True),
        "range": [start.isoformat(), end.isoformat()],
        "goals": goals_view,
        "timer": data["timer"],
        "settings": data["settings"],
        "albums": [{k: a[k] for k in ("id", "album", "band", "year", "blurb")} | {"tracks": len(a["tracks"])}
                   for a in music.THEMES],
        "now_playing": music.now_playing(today, data["settings"]["lines"]),
    }
