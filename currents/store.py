"""Local JSON storage.

Everything lives in one JSON file. Writes are atomic (temp file + rename) and the
previous version is kept next to it as ``<file>.bak``.

All timestamps are naive local ISO strings ("2026-12-01T21:15:00"): this is a
single-machine app, and naive local time keeps day-bucketing trivial. When sync
arrives, add an offset field rather than rewriting history.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import uuid
from copy import deepcopy
from datetime import datetime

from .music import ALBUMS, default_album

SCHEMA_VERSION = 2

EMPTY_STATE = {
    "version": SCHEMA_VERSION,
    "settings": {"lines": []},
    "goals": [],
    "tasks": [],
    "sessions": [],
    "timer": None,
    "badges": {},
}


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def now_local() -> datetime:
    return datetime.now().replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


class StoreError(RuntimeError):
    pass


class Store:
    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        self.lock = threading.RLock()
        self.data = self._load()

    def _load(self) -> dict:
        state = deepcopy(EMPTY_STATE)
        if not os.path.exists(self.path):
            return state
        try:
            with open(self.path, encoding="utf-8") as f:
                loaded = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            # Never silently overwrite a file we couldn't read.
            raise StoreError(
                f"Could not read {self.path}: {exc}. "
                f"Fix the file or restore {self.path}.bak before starting Currents."
            ) from exc
        state.update(loaded)
        state["settings"] = {**EMPTY_STATE["settings"], **loaded.get("settings", {})}
        return migrate(state)

    def save(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        if os.path.exists(self.path):
            shutil.copy2(self.path, self.path + ".bak")
        os.replace(tmp, self.path)


def migrate(state: dict) -> dict:
    """Bring older data files up to the current shape."""
    state["settings"].pop("theme", None)  # v1 had one app-wide theme; v2 themes each goal
    for i, goal in enumerate(state["goals"]):
        if goal.get("album") not in ALBUMS:
            goal["album"] = default_album(i)
        goal.setdefault("target_period", "day")  # weekly targets arrived after v2 began
    # v1 badges were app-wide {badge_id: timestamp}; v2 is {goal_id: {album: {track_no: timestamp}}}.
    if any(not isinstance(v, dict) for v in state["badges"].values()):
        state["badges"] = {}
    state["version"] = SCHEMA_VERSION
    return state
