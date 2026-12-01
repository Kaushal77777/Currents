import os
import time
import unittest
from datetime import datetime

from currents import ics

WINDOW = (datetime(2026, 1, 1), datetime(2026, 12, 31, 23, 59))


def cal(*events: str) -> str:
    body = "\r\n".join(f"BEGIN:VEVENT\r\n{e.strip()}\r\nEND:VEVENT" for e in events)
    return f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n{body}\r\nEND:VCALENDAR\r\n"


class IcsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tz = os.environ.get("TZ")
        os.environ["TZ"] = "Europe/Berlin"
        time.tzset()

    @classmethod
    def tearDownClass(cls):
        if cls._tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = cls._tz
        time.tzset()

    def test_simple_floating_event(self):
        evs = ics.parse_events(cal("UID:a\nSUMMARY:Linear Algebra\nDTSTART:20260310T100000\nDTEND:20260310T113000"), WINDOW)
        self.assertEqual(len(evs), 1)
        self.assertEqual(evs[0].title, "Linear Algebra")
        self.assertEqual(evs[0].start, datetime(2026, 3, 10, 10, 0))
        self.assertEqual(evs[0].minutes, 90)
        self.assertFalse(evs[0].all_day)

    def test_utc_and_tzid_convert_to_local(self):
        evs = ics.parse_events(cal(
            "UID:u\nSUMMARY:UTC\nDTSTART:20260115T090000Z\nDURATION:PT45M",
            "UID:t\nSUMMARY:NY\nDTSTART;TZID=America/New_York:20260115T090000\nDTEND;TZID=America/New_York:20260115T100000",
            "UID:w\nSUMMARY:Outlook\nDTSTART;TZID=W. Europe Standard Time:20260115T090000\nDTEND;TZID=W. Europe Standard Time:20260115T100000",
        ), WINDOW)
        by = {e.uid: e for e in evs}
        self.assertEqual(by["u"].start, datetime(2026, 1, 15, 10, 0))  # CET = UTC+1
        self.assertEqual(by["u"].minutes, 45)
        self.assertEqual(by["t"].start, datetime(2026, 1, 15, 15, 0))  # NY = UTC-5
        self.assertEqual(by["w"].start, datetime(2026, 1, 15, 9, 0))

    def test_all_day_and_folding_and_escapes(self):
        text = cal("UID:d\nSUMMARY:Exam week\\, bring\n  calculator\nLOCATION:Room O\\; 2\nDTSTART;VALUE=DATE:20260601\nDTEND;VALUE=DATE:20260602")
        ev = ics.parse_events(text, WINDOW)[0]
        self.assertTrue(ev.all_day)
        self.assertIsNone(ev.minutes)
        self.assertEqual(ev.title, "Exam week, bring calculator")
        self.assertEqual(ev.location, "Room O; 2")

    def test_weekly_rrule_with_byday_count_and_exdate(self):
        evs = ics.parse_events(cal(
            "UID:lec\nSUMMARY:Lecture\nDTSTART:20260105T080000\nDTEND:20260105T093000\n"
            "RRULE:FREQ=WEEKLY;BYDAY=MO,TH;COUNT=6\nEXDATE:20260112T080000"
        ), WINDOW)
        days = [e.start.date().isoformat() for e in evs]
        self.assertEqual(days, ["2026-01-05", "2026-01-08", "2026-01-15", "2026-01-19", "2026-01-22"])

    def test_until_and_interval(self):
        evs = ics.parse_events(cal(
            "UID:x\nSUMMARY:Tutorial\nDTSTART:20260107T140000\nRRULE:FREQ=WEEKLY;INTERVAL=2;UNTIL=20260220T235959Z"
        ), WINDOW)
        self.assertEqual([e.start.day for e in evs], [7, 21, 4, 18])

    def test_monthly_nth_weekday(self):
        evs = ics.parse_events(cal(
            "UID:m\nSUMMARY:Review\nDTSTART:20260109T180000\nRRULE:FREQ=MONTHLY;BYDAY=2FR;COUNT=3"
        ), WINDOW)
        self.assertEqual([e.start.date().isoformat() for e in evs], ["2026-01-09", "2026-02-13", "2026-03-13"])

    def test_recurrence_override_and_cancelled(self):
        evs = ics.parse_events(cal(
            "UID:s\nSUMMARY:Seminar\nDTSTART:20260202T100000\nRRULE:FREQ=DAILY;COUNT=3",
            "UID:s\nRECURRENCE-ID:20260203T100000\nSUMMARY:Seminar (moved)\nDTSTART:20260203T150000",
            "UID:c\nSUMMARY:Cancelled\nSTATUS:CANCELLED\nDTSTART:20260204T100000",
        ), WINDOW)
        self.assertEqual([(e.title, e.start.hour) for e in evs],
                         [("Seminar", 10), ("Seminar (moved)", 15), ("Seminar", 10)])

    def test_window_filters_and_unbounded_rule_terminates(self):
        evs = ics.parse_events(cal(
            "UID:old\nSUMMARY:Old\nDTSTART:20200101T100000",
            "UID:forever\nSUMMARY:Daily\nDTSTART:20251230T070000\nRRULE:FREQ=DAILY",
        ), (datetime(2026, 1, 1), datetime(2026, 1, 3, 23, 0)))
        self.assertEqual([e.start.day for e in evs], [1, 2, 3])

    def test_rejects_non_calendar(self):
        with self.assertRaises(ics.ICSError):
            ics.parse_events("hello world", WINDOW)


if __name__ == "__main__":
    unittest.main()
