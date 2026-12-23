"""Tests for the RCC (North) Shift Attendance report (attendance/rcc_north_shifts.py).

    venv\\Scripts\\python.exe manage.py test attendance --settings=hris.test_settings
"""

import json
from datetime import date, datetime
from unittest import mock

import jwt
from django.conf import settings
from django.test import SimpleTestCase

from . import ncc_shifts
from .rcc_north_shifts import MEMBERS, ROSTERS, SCHEDULE, build_report, duties_on
from .shift_schedule import EVENING, GROUPS, MORNING, NIGHT
from .team_shifts import shift_staff

NOW = datetime(2027, 1, 20, 12, 0)

# The roster's rows exactly as printed (dates 1-31 December 2026).
PRINTED = {
    "M": "CCCCBBBBAAAADDDDCCCCBBBBAAAADDD",
    "E": "BBBBAAAADDDDCCCCBBBBAAAADDDDCCC",
    "N": "DDDDCCCCBBBBAAAADDDDCCCCBBBBAAA",
    "R": "AAAADDDDCCCCBBBBAAAADDDDCCCCBBB",
}

NOUMAN = 577    # shift A: rest 1-4, evening 5-8, morning 9-12, night 13-16 December
JATISH = 593    # shift B: evening 1-4, morning 5-8, night 9-12 December


def at(day, hhmm):
    hour, minute = map(int, hhmm.split(":"))
    return datetime(2026, 12, day, hour, minute)


def report(fromday, today, punches):
    return build_report(date(2026, 12, fromday), date(2026, 12, today), {}, punches, {}, {}, NOW)


def duty(rows, erp_id, day):
    return [r for r in rows if r["erp_id"] == erp_id and r["date"] == f"2026-12-{day:02d}"]


class RosterTests(SimpleTestCase):
    def test_december_matches_the_printed_roster(self):
        groups = ROSTERS[(2026, 12)]
        for code, row in PRINTED.items():
            for i, group in enumerate(row):
                self.assertEqual(groups[group][i], code, f"{i + 1} December, shift {group}")

    def test_members_are_unique_and_not_in_ncc(self):
        ids = [m.erp_id for g in MEMBERS.values() for m in g]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(ids) & ncc_shifts.SCHEDULE.erp_ids())
        self.assertEqual([len(MEMBERS[g]) for g in GROUPS], [5, 6, 6, 5])

    def test_duty_timings(self):
        self.assertEqual(SCHEDULE.shift_bounds(date(2026, 12, 9), MORNING),
                         (datetime(2026, 12, 9, 7, 30), datetime(2026, 12, 9, 14, 0)))
        self.assertEqual(SCHEDULE.shift_bounds(date(2026, 12, 13), NIGHT),
                         (datetime(2026, 12, 12, 21, 0), datetime(2026, 12, 13, 7, 30)))
        self.assertEqual(duties_on(date(2026, 12, 1)), {"A": None, "B": EVENING, "C": MORNING, "D": NIGHT})
        self.assertIsNone(duties_on(date(2027, 1, 1)))


class MatchingTests(SimpleTestCase):
    def test_morning_late_after_0800(self):
        rows, _, _ = report(9, 9, {NOUMAN: [at(9, "08:05"), at(9, "14:02")]})
        (row,) = duty(rows, NOUMAN, 9)
        self.assertEqual((row["duty"], row["status"], row["remarks"]), (MORNING, "Present", "Late In"))
        self.assertEqual(row["mobile"], "0331-7333223")

    def test_night_runs_from_the_evening_before(self):
        rows, _, _ = report(13, 13, {NOUMAN: [at(12, "20:55"), at(13, "07:35")]})
        (row,) = duty(rows, NOUMAN, 13)
        self.assertEqual((row["duty"], row["remarks"]), (NIGHT, "On Time"))

    def test_missed_duty_is_absent(self):
        rows, summary, _ = report(1, 1, {})
        (row,) = duty(rows, JATISH, 1)
        self.assertEqual((row["duty"], row["status"]), (EVENING, "Absent"))
        self.assertEqual(next(s for s in summary if s["erp_id"] == JATISH)["attendance_percentage"], 0.0)

    def test_shift_staff_in_team_report(self):
        self.assertEqual(shift_staff()[NOUMAN], "RCC(N) Shift A")


def bearer(**payload):
    token = jwt.encode({"user_id": 7, "erpid": 500, "is_superuser": False, **payload},
                       settings.SECRET_KEY, algorithm="HS256")
    return {"HTTP_AUTHORIZATION": "Bearer " + token}


class AccessTests(SimpleTestCase):
    def post(self, headers=None):
        return self.client.post("/api/attendance/rcc-north-attendance/",
                                data=json.dumps({"fromdate": "2026-12-01", "todate": "2026-12-02"}),
                                content_type="application/json", **(headers or {}))

    def test_needs_sign_in(self):
        self.assertEqual(self.post().status_code, 401)

    @mock.patch("attendance.rcc_north_shifts._has_menu_right", return_value=False)
    def test_needs_the_right_even_for_superusers(self, _right):
        self.assertEqual(self.post(bearer(is_superuser=True)).status_code, 403)

    @mock.patch("attendance.rcc_north_shifts._has_menu_right", return_value=True)
    @mock.patch("attendance.rcc_north_shifts.SessionLocal")
    @mock.patch("attendance.rcc_north_shifts._load", return_value=({}, {}, {}, {}))
    def test_granted_user_gets_the_report(self, _load, _session, _right):
        response = self.post(bearer())
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["shift_times"]["Morning"], {"start": "07:30", "end": "14:00"})
        self.assertEqual(len(body["shifts"]), 4)
