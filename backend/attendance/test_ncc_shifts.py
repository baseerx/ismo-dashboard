"""Tests for the NCC Attendance report (attendance/ncc_shifts.py).

    venv\\Scripts\\python.exe manage.py test attendance --settings=hris.test_settings
"""

import calendar
import json
from datetime import date, datetime
from unittest import mock

import jwt
from django.conf import settings
from django.test import SimpleTestCase

from .ncc_shifts import (
    EVENING, GROUPS, MEMBERS, MORNING, NIGHT, ROSTERS, build_report, duties_on, shift_overview,
)

NOW = datetime(2027, 1, 20, 12, 0)  # every duty in the schedule is over

IRFAN = 481    # shift A: rest 1-4, evening 5-8, morning 9-12, night 13-16 December
JUNAID = 483   # shift B: evening 1-4, morning 5-8, night 9-12 December


def at(day, hhmm, month=12, year=2026):
    hour, minute = map(int, hhmm.split(":"))
    return datetime(year, month, day, hour, minute)


def report(fromday, today, punches, leaves=None, now=NOW):
    return build_report(date(2026, 12, fromday), date(2026, 12, today), {}, punches,
                        leaves or {}, {}, now)


def duty(rows, erp_id, day):
    return [r for r in rows if r["erp_id"] == erp_id and r["date"] == f"2026-12-{day:02d}"]


class RosterTests(SimpleTestCase):
    def test_every_date_has_one_morning_evening_night_and_rest(self):
        for (year, month), groups in ROSTERS.items():
            length = len(groups["A"])
            self.assertLessEqual(length, calendar.monthrange(year, month)[1])
            for g in GROUPS:
                self.assertEqual(len(groups[g]), length, f"{year}-{month} shift {g}")
            for i in range(length):
                self.assertEqual(sorted(groups[g][i] for g in GROUPS), ["E", "M", "N", "R"],
                                 f"{year}-{month}-{i + 1}")

    def test_no_employee_is_in_two_shifts(self):
        erp_ids = [m.erp_id for g in MEMBERS.values() for m in g]
        self.assertEqual(len(erp_ids), len(set(erp_ids)))

    def test_dates_match_the_schedule(self):
        self.assertEqual(duties_on(date(2026, 12, 1)), {"A": None, "B": EVENING, "C": MORNING, "D": NIGHT})
        self.assertEqual(duties_on(date(2026, 12, 13)), {"A": NIGHT, "B": None, "C": EVENING, "D": MORNING})
        self.assertEqual(duties_on(date(2026, 12, 31)), {"A": NIGHT, "B": None, "C": EVENING, "D": MORNING})
        self.assertEqual(duties_on(date(2027, 1, 1)), {"A": NIGHT, "B": None, "C": EVENING, "D": MORNING})
        self.assertEqual(duties_on(date(2027, 1, 18)), {"A": None, "B": EVENING, "C": MORNING, "D": NIGHT})
        self.assertIsNone(duties_on(date(2027, 1, 19)))


class MatchingTests(SimpleTestCase):
    def test_night_runs_from_the_evening_before_to_the_dates_morning(self):
        rows, _, _ = report(13, 13, {IRFAN: [at(12, "20:55"), at(13, "07:04")]})
        (row,) = duty(rows, IRFAN, 13)
        self.assertEqual(row["duty"], NIGHT)
        self.assertEqual((row["checkin_time"], row["checkout_time"]),
                         ("2026-12-12 20:55:00", "2026-12-13 07:04:00"))
        self.assertEqual((row["status"], row["remarks"]), ("Present", "On Time"))

    def test_late_in_and_early_out(self):
        rows, summary, _ = report(5, 5, {IRFAN: [at(5, "14:45"), at(5, "20:30")]})
        (row,) = duty(rows, IRFAN, 5)
        self.assertEqual(row["duty"], EVENING)
        self.assertEqual(row["remarks"], "Late In, Early Out")
        self.assertEqual(summary[0]["evening_duties"], 1)

    def test_no_punch_is_absent_unless_on_leave(self):
        leaves = {JUNAID: [(date(2026, 12, 2), date(2026, 12, 2), "Casual Leave")]}
        rows, summary, _ = report(1, 2, {}, leaves)
        self.assertEqual([r["status"] for r in rows if r["erp_id"] == JUNAID], ["Absent", "Casual Leave"])
        junaid = next(s for s in summary if s["erp_id"] == JUNAID)
        self.assertEqual((junaid["absent"], junaid["leave"], junaid["attendance_percentage"]), (1, 1, 0.0))

    def test_rest_day_shift_is_extra_duty(self):
        rows, _, _ = report(2, 2, {IRFAN: [at(2, "07:00"), at(2, "14:02")]})
        (row,) = duty(rows, IRFAN, 2)
        self.assertEqual((row["status"], row["duty"], row["rostered"]), ("Extra Duty (Rest Day)", MORNING, False))

    def test_next_nights_start_is_not_extra_duty_on_the_last_morning(self):
        # Shift B: morning 8 December, nights 9-12 (the first from 8 Dec 21:00).
        rows, _, _ = report(8, 8, {JUNAID: [at(8, "07:40"), at(8, "14:05"), at(8, "22:04"), at(9, "07:33")]})
        (row,) = duty(rows, JUNAID, 8)
        self.assertEqual((row["duty"], row["status"], row["checkout_time"]),
                         (MORNING, "Present", "2026-12-08 14:05:00"))

    def test_unrostered_dates_are_listed(self):
        rows, _, unrostered = build_report(date(2027, 1, 18), date(2027, 1, 20), {}, {}, {}, {}, NOW)
        self.assertEqual(unrostered, ["2027-01-19", "2027-01-20"])
        self.assertTrue(all(r["date"] == "2027-01-18" for r in rows))

    def test_shift_overview_counts(self):
        rows, _, _ = report(1, 1, {JUNAID: [at(1, "14:00"), at(1, "21:00")]})
        b = next(s for s in shift_overview(rows) if s["group"] == "B")
        self.assertEqual((b["duties"], b["present"], b["absent"]), (len(MEMBERS["B"]), 1, len(MEMBERS["B"]) - 1))
        self.assertIn("Sajjad", b["driver"])


def bearer(**payload):
    token = jwt.encode({"user_id": 7, "erpid": 500, "is_superuser": False, **payload},
                       settings.SECRET_KEY, algorithm="HS256")
    return {"HTTP_AUTHORIZATION": "Bearer " + token}


class AccessTests(SimpleTestCase):
    def post(self, headers=None):
        return self.client.post("/api/attendance/ncc-attendance/",
                                data=json.dumps({"fromdate": "2026-12-01", "todate": "2026-12-02"}),
                                content_type="application/json", **(headers or {}))

    def test_needs_sign_in(self):
        self.assertEqual(self.post().status_code, 401)

    @mock.patch("attendance.ncc_shifts._has_menu_right", return_value=False)
    def test_needs_the_right(self, _right):
        self.assertEqual(self.post(bearer()).status_code, 403)

    @mock.patch("attendance.ncc_shifts._has_menu_right", return_value=True)
    @mock.patch("attendance.ncc_shifts.SessionLocal")
    @mock.patch("attendance.ncc_shifts._load", return_value=({}, {}, {}, {}))
    def test_granted_user_gets_the_report(self, _load, _session, _right):
        response = self.post(bearer())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["shifts"]), 4)
