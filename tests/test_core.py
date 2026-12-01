import os
import tempfile
import unittest
from datetime import date, datetime, timedelta

from currents import badges, core, music, stats
from currents.store import EMPTY_STATE, Store
from copy import deepcopy


def session(goal_id, start, minutes, source="manual", created=None):
    return {"id": f"s{start}{minutes}", "goal_id": goal_id, "task_id": None, "start": start,
            "minutes": minutes, "note": None, "source": source, "created_at": created or start}


class StatsTest(unittest.TestCase):
    def test_levels(self):
        self.assertEqual([stats.level(m, 60) for m in (0, 10, 30, 59, 60, 89, 90, 500)], [0, 1, 2, 2, 3, 3, 4, 4])

    def test_streaks(self):
        today = date(2026, 12, 1)
        days = {today - timedelta(days=i): 10 for i in (1, 2, 3, 7, 8)}
        self.assertEqual(stats.current_streak(days, today), 3)  # today not logged yet → counts from yesterday
        days[today] = 5
        self.assertEqual(stats.current_streak(days, today), 4)
        self.assertEqual(stats.longest_streak(days), 4)

    def test_grid_shape(self):
        today = date(2026, 12, 1)
        start, end = stats.grid_range("last", today)
        grid = stats.build_grid({today: 60}, 60, start, end, today)
        self.assertTrue(all(len(w) == 7 for w in grid))
        cells = [c for w in grid for c in w if c]
        self.assertEqual(len(cells), 365)
        self.assertEqual(cells[-1], {"date": "2026-12-01", "minutes": 60, "level": 3, "future": False})
        year = stats.build_grid({}, 30, date(2026, 1, 1), date(2026, 12, 31), today)
        self.assertTrue(any(c and c["future"] for w in year for c in w))


class CoreTest(unittest.TestCase):
    def setUp(self):
        self.data = deepcopy(EMPTY_STATE)
        self.goal = core.add_goal(self.data, {"name": "Study", "target_minutes": "60"})

    def test_validation(self):
        with self.assertRaises(ValueError):
            core.add_goal(self.data, {"name": " ", "target_minutes": 10})
        with self.assertRaises(ValueError):
            core.add_goal(self.data, {"name": "X", "target_minutes": 0})
        with self.assertRaises(ValueError):
            core.add_session(self.data, {"goal_id": self.goal["id"], "date": "2999-01-01", "minutes": 5})

    def test_timer_roundtrip(self):
        core.start_timer(self.data, {"goal_id": self.goal["id"]})
        with self.assertRaises(ValueError):
            core.start_timer(self.data, {"goal_id": self.goal["id"]})
        self.data["timer"]["started_at"] = (datetime.now() - timedelta(minutes=42)).replace(microsecond=0).isoformat()
        s = core.stop_timer(self.data)
        self.assertEqual(s["minutes"], 42)
        self.assertIsNone(self.data["timer"])

    def test_ics_import_dedupes(self):
        ics_text = ("BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:1\nSUMMARY:Lecture\n"
                    "DTSTART:20261202T100000\nDTEND:20261202T120000\nEND:VEVENT\nEND:VCALENDAR")
        now = datetime(2026, 12, 1, 9, 0)
        r1 = core.import_ics(self.data, {"goal_id": self.goal["id"], "ics": ics_text}, now=now)
        r2 = core.import_ics(self.data, {"goal_id": self.goal["id"], "ics": ics_text}, now=now)
        self.assertEqual((r1["added"], r2["added"], r2["already_imported"]), (1, 0, 1))
        task = self.data["tasks"][0]
        self.assertEqual((task["date"], task["time"], task["planned_minutes"]), ("2026-12-02", "10:00", 120))

    def test_delete_goal_cascades(self):
        core.add_task(self.data, {"goal_id": self.goal["id"], "title": "Read ch. 4"})
        core.add_session(self.data, {"goal_id": self.goal["id"], "date": date.today().isoformat(), "minutes": 20})
        core.delete_goal(self.data, self.goal["id"])
        self.assertEqual((self.data["goals"], self.data["tasks"], self.data["sessions"]), ([], [], []))

    def test_view_builds(self):
        core.add_session(self.data, {"goal_id": self.goal["id"], "date": date.today().isoformat(), "minutes": 75})
        view = core.build_view(self.data)
        g = view["goals"][0]
        self.assertEqual((g["today_minutes"], g["range_target_hits"], g["current_streak"]), (75, 1, 1))
        self.assertIn("title", view["now_playing"])


class WeeklyGoalTest(unittest.TestCase):
    """A 9 h/week project goal: one long day, or a few shorter ones, both complete the week."""

    def setUp(self):
        self.data = deepcopy(EMPTY_STATE)
        self.goal = core.add_goal(self.data, {"name": "Project group", "target_minutes": 540,
                                              "target_period": "week", "album": "room-on-fire"})

    def log(self, day, minutes):
        self.data["sessions"].append(session(self.goal["id"], f"{day.isoformat()}T10:00:00", minutes))

    def test_validation(self):
        with self.assertRaises(ValueError):
            core.add_goal(self.data, {"name": "X", "target_minutes": 60, "target_period": "month"})
        with self.assertRaises(ValueError):  # 30 h is fine per week but not per day
            core.update_goal(self.data, self.goal["id"], {"target_minutes": 1800, "target_period": "day"})
        core.update_goal(self.data, self.goal["id"], {"target_minutes": 600})
        self.assertEqual(self.goal["target_minutes"], 600)

    def test_week_progress_streak_and_grid(self):
        today = date(2026, 12, 3)                 # Thursday
        mon = today - timedelta(days=3)
        self.log(mon - timedelta(days=14), 540)   # two weeks ago: one whole day
        self.log(mon - timedelta(days=7), 270)    # last week: two days of 4.5 h
        self.log(mon - timedelta(days=5), 270)
        self.log(mon, 180)                        # this week so far: 3 h
        view = core.build_view(self.data, today=today)
        g = view["goals"][0]
        self.assertEqual(g["period_minutes"], 180)
        self.assertEqual(g["current_streak"], 2)  # this week isn't over yet, so it doesn't break the streak
        self.assertEqual(g["range_target_hits"], 2)
        # grid columns start on Monday and the week row lines up with them
        first_col = [c for c in g["grid"][0] if c]
        self.assertEqual(len(g["grid"]), len(g["week_row"]))
        self.assertEqual(stats.week_of(date.fromisoformat(first_col[0]["date"])).isoformat(), g["week_row"][0]["start"])
        last_week = next(w for w in g["week_row"] if w["start"] == (mon - timedelta(days=7)).isoformat())
        self.assertEqual((last_week["minutes"], last_week["level"]), (540, 3))
        # a 4.5 h day is half the week → darkest day shade; a 3 h day → under half
        cells = {c["date"]: c for w in g["grid"] for c in w if c}
        self.assertEqual(cells[(mon - timedelta(days=7)).isoformat()]["level"], 4)
        self.assertEqual(cells[mon.isoformat()]["level"], 3)

    def test_weekly_tracks(self):
        mon = date(2026, 3, 2)
        for i in range(4):
            self.log(mon + timedelta(days=7 * i), 540)
        titles = [t["title"] for t in core.award_badges(self.data)]
        # first session, 1 week on target, 2 in a row, 2× target, 3 weeks, 4 in a row
        self.assertEqual(titles[:4], ["What Ever Happened?", "Reptilia", "Automatic Stop", "12:51"])
        track = badges.tracklist(self.goal, self.data)[0]
        self.assertTrue(track["unlocked_at"] or titles)
        how = [t["how"] for t in badges.tracklist(self.goal, self.data)]
        self.assertIn("Hit your weekly target 4 weeks in a row.", how)


class BadgeTest(unittest.TestCase):
    def setUp(self):
        self.data = deepcopy(EMPTY_STATE)
        self.goal = core.add_goal(self.data, {"name": "Study", "target_minutes": 60, "album": "currents"})

    def log(self, day, minutes):
        self.data["sessions"].append(session(self.goal["id"], f"{day.isoformat()}T10:00:00", minutes))

    def test_every_album_spans_the_whole_ladder(self):
        for album in music.THEMES:
            n = len(album["tracks"])
            steps = [badges.step_for_track(i, n) for i in range(n)]
            self.assertEqual(steps[0], badges.LADDER[0], album["id"])
            self.assertEqual(steps[-1], badges.LADDER[-1], album["id"])
            idx = [badges.LADDER.index(s) for s in steps]
            self.assertEqual(idx, sorted(set(idx)), album["id"])  # strictly increasing

    def test_tracks_unlock_in_order_and_persist(self):
        self.assertEqual(core.award_badges(self.data), [])
        start = date(2026, 3, 1)
        for i in range(7):
            self.log(start + timedelta(days=i), 60)  # 7 days, target met daily = 7 h
        earned = core.award_badges(self.data)
        titles = [t["title"] for t in earned]
        # first session, target once, 3-day streak, 5x target, target 5 days, 7-day streak
        self.assertEqual(titles, ["Let It Happen", "Nangs", "The Moment", "Yes I'm Changing", "Eventually", "Gossip"])
        self.assertEqual(core.award_badges(self.data), [])  # nothing twice
        track = badges.tracklist(self.goal, self.data)[6]
        self.assertEqual((track["title"], track["progress"], track["needed"], track["unit"]),
                         ("The Less I Know the Better", 420, 900, "min"))

    def test_switching_album_keeps_earlier_unlocks(self):
        self.log(date(2026, 3, 1), 30)
        core.award_badges(self.data)
        core.update_goal(self.data, self.goal["id"], {"album": "is-this-it"})
        earned = core.award_badges(self.data)
        self.assertEqual([t["title"] for t in earned], ["Is This It"])
        core.update_goal(self.data, self.goal["id"], {"album": "currents"})
        self.assertEqual(core.award_badges(self.data), [])
        self.assertIn("currents", self.data["badges"][self.goal["id"]])
        with self.assertRaises(ValueError):
            core.update_goal(self.data, self.goal["id"], {"album": "nope"})

    def test_deleting_goal_drops_its_badges(self):
        self.log(date(2026, 3, 1), 30)
        core.award_badges(self.data)
        core.delete_goal(self.data, self.goal["id"])
        self.assertEqual(self.data["badges"], {})

    def test_new_goals_cycle_albums(self):
        g2 = core.add_goal(self.data, {"name": "Run", "target_minutes": 20})
        self.assertEqual(g2["album"], music.THEMES[1]["id"])


class StoreTest(unittest.TestCase):
    def test_save_load_and_corrupt_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "sub", "c.json")
            s = Store(path)
            core.add_goal(s.data, {"name": "Run", "target_minutes": 20})
            s.save()
            s.save()
            self.assertTrue(os.path.exists(path + ".bak"))
            self.assertEqual(Store(path).data["goals"][0]["name"], "Run")
            with open(path, "w") as f:
                f.write("{broken")
            from currents.store import StoreError
            with self.assertRaises(StoreError):
                Store(path)

    def test_migrates_v1_file(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "c.json")
            with open(path, "w") as f:
                json.dump({"version": 1, "settings": {"theme": "lonerism", "lines": ["hi"]},
                           "goals": [{"id": "g", "name": "A", "target_minutes": 10, "created_at": "2026-01-01T00:00:00"}],
                           "tasks": [], "sessions": [], "timer": None, "badges": {"last-nite": "2026-01-01T00:00:00"}}, f)
            data = Store(path).data
            self.assertEqual(data["settings"], {"lines": ["hi"]})
            self.assertEqual(data["goals"][0]["album"], "currents")
            self.assertEqual(data["badges"], {})
            self.assertEqual(data["goals"][0]["target_period"], "day")


if __name__ == "__main__":
    unittest.main()
