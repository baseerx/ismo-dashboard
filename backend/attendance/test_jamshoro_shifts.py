"""Tests for the Jamshoro Shift Report (attendance/jamshoro_shifts.py).

    venv\\Scripts\\python.exe manage.py test attendance --settings=hris.test_settings
"""

import calendar
from datetime import date, datetime

from django.test import SimpleTestCase

from .jamshoro_shifts import DAY, GROUPS, NIGHT, ROSTERS, build_report, duties_on

DEC = date(2026, 12, 1)
NOW = datetime(2027, 1, 15, 12, 0)  # every December duty is over

WAQAS = 553      # group A: nights 1-3, days 11-14 December
ADEEL = 564      # group B: days 1-2, nights 4-7 December


def at(day, hhmm):
    hour, minute = map(int, hhmm.split(":"))
    return datetime(2026, 12, day, hour, minute)


def report(fromday, today, punches, leaves=None, now=NOW):
    return build_report(date(2026, 12, fromday), date(2026, 12, today), {}, punches,
                        leaves or {}, {}, now)


def duty(rows, erp_id, day):
    return [r for r in rows if r["erp_id"] == erp_id and r["date"] == f"2026-12-{day:02d}"]


class RosterTests(SimpleTestCase):
    def test_every_roster_has_one_day_and_one_night_group_per_date(self):
        for (year, month), roster in ROSTERS.items():
            length = calendar.monthrange(year, month)[1]
            self.assertEqual(len(roster.day), length)
            self.assertEqual(len(roster.night), length)
            for d, n in zip(roster.day, roster.night):
                self.assertIn(d, GROUPS)
                self.assertIn(n, GROUPS)
                self.assertNotEqual(d, n)
            erp_ids = [m.erp_id for g in roster.groups.values() for m in g]
            self.assertEqual(len(erp_ids), len(set(erp_ids)), "an employee is in two groups")

    def test_december_matches_the_pdf(self):
        self.assertEqual(duties_on(date(2026, 12, 1)), {"A": NIGHT, "B": DAY, "C": None, "D": None})
        self.assertEqual(duties_on(date(2026, 12, 15)), {"A": None, "B": DAY, "C": NIGHT, "D": None})
        self.assertEqual(duties_on(date(2026, 12, 31)), {"A": None, "B": DAY, "C": NIGHT, "D": None})
        self.assertIsNone(duties_on(date(2027, 1, 1)))


class MatchingTests(SimpleTestCase):
    def test_night_duty_pairs_evening_in_with_next_morning_out(self):
        rows, _, _ = report(2, 2, {WAQAS: [at(2, "08:09"), at(2, "20:05"), at(3, "08:07")]})
        (row,) = duty(rows, WAQAS, 2)
        self.assertEqual(row["duty"], NIGHT)
        self.assertEqual(row["checkin_time"], "2026-12-02 20:05:00")
        self.assertEqual(row["checkout_time"], "2026-12-03 08:07:00")
        self.assertEqual(row["status"], "Present")
        self.assertFalse(row["late_in"])
        self.assertFalse(row["early_out"])
        self.assertEqual(row["worked_hours"], 12.03)

    def test_late_in_after_thirty_minutes_and_early_out(self):
        rows, _, _ = report(1, 1, {ADEEL: [at(1, "08:30"), at(1, "19:40")],
                                   WAQAS: [at(1, "20:31"), at(2, "08:00")]})
        (adeel,) = duty(rows, ADEEL, 1)
        self.assertFalse(adeel["late_in"])
        self.assertTrue(adeel["early_out"])
        (waqas,) = duty(rows, WAQAS, 1)
        self.assertTrue(waqas["late_in"])
        self.assertEqual(waqas["remarks"], "Late In")

    def test_no_punch_is_absent_unless_on_leave(self):
        leaves = {ADEEL: [(date(2026, 12, 2), date(2026, 12, 2), "Casual Leave")]}
        rows, summary, _ = report(1, 2, {}, leaves)
        self.assertEqual(duty(rows, ADEEL, 1)[0]["status"], "Absent")
        self.assertEqual(duty(rows, ADEEL, 2)[0]["status"], "Casual Leave")
        adeel = next(s for s in summary if s["erp_id"] == ADEEL)
        self.assertEqual((adeel["absent"], adeel["leave"]), (1, 1))
        self.assertEqual(adeel["attendance_percentage"], 0.0)

    def test_shift_not_started_is_not_absent(self):
        rows, _, _ = report(1, 1, {}, now=datetime(2026, 12, 1, 15, 0))
        self.assertEqual(duty(rows, WAQAS, 1)[0]["status"], "Not yet reached")
        self.assertEqual(duty(rows, ADEEL, 1)[0]["status"], "Absent")

    def test_morning_end_of_a_night_is_not_extra_duty_on_the_rest_day(self):
        # A's last night is 3 Dec; the 08:22 punch on 4 Dec (a rest day) ends it.
        rows, _, _ = report(4, 4, {WAQAS: [at(3, "20:02"), at(4, "08:22")]})
        self.assertEqual(duty(rows, WAQAS, 4), [])

    def test_office_hours_on_a_night_duty_day_are_off_roster_not_a_night_check_in(self):
        # B is on nights from 4 Dec; office hours 08:20-16:55 that day.
        rows, _, _ = report(4, 4, {ADEEL: [at(4, "08:20"), at(4, "16:55")]})
        night, day = sorted(duty(rows, ADEEL, 4), key=lambda r: r["duty"] == DAY)
        self.assertEqual((night["duty"], night["status"]), (NIGHT, "Absent"))
        self.assertEqual((day["duty"], day["status"]), (DAY, "Off-Roster Duty"))
        self.assertEqual(day["checkout_time"], "2026-12-04 16:55:00")

    def test_rest_day_punches_are_extra_duty(self):
        rows, summary, _ = report(5, 5, {WAQAS: [at(5, "07:58"), at(5, "20:03")]})
        (row,) = duty(rows, WAQAS, 5)
        self.assertEqual((row["duty"], row["status_type"], row["rostered"]), (DAY, "extra", False))
        self.assertEqual(next(s for s in summary if s["erp_id"] == WAQAS)["extra_duties"], 1)

    def test_a_lone_morning_punch_on_a_rest_day_is_not_extra_duty(self):
        # C rests on 1 Dec; 08:10 alone is the end of a November night.
        rows, _, _ = report(1, 1, {542: [at(1, "08:10")]})
        self.assertEqual(duty(rows, 542, 1), [])

    def test_missing_checkout_once_the_shift_is_over(self):
        rows, _, _ = report(1, 1, {ADEEL: [at(1, "08:05")]})
        self.assertTrue(duty(rows, ADEEL, 1)[0]["missing_checkout"])
        rows, _, _ = report(1, 1, {ADEEL: [at(1, "08:05")]}, now=datetime(2026, 12, 1, 18, 0))
        self.assertFalse(duty(rows, ADEEL, 1)[0]["missing_checkout"])

    def test_dates_without_a_roster_are_listed(self):
        _, _, unrostered = build_report(date(2026, 12, 31), date(2027, 1, 2), {}, {}, {}, {}, NOW)
        self.assertEqual(unrostered, ["2027-01-01", "2027-01-02"])
