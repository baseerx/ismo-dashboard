"""Tests for shift employees in the Team Level report (attendance/team_shifts.py).

    venv\\Scripts\\python.exe manage.py test attendance --settings=hris.test_settings
"""

from datetime import date, datetime
from unittest import mock

from django.test import SimpleTestCase

from .team_report import build_team, summarise_employee
from .team_shifts import apply_shift_roster, shift_staff
from .test_team_report import day

NCC_MEMBER = 481   # NCC Shift A
NOW = datetime(2027, 1, 20, 12, 0)


def duty(erp_id, on, status_type="present", checkin="2026-12-05 14:10:00", checkout="2026-12-05 21:02:00",
         late=False, rostered=True):
    return {"erp_id": erp_id, "date": on, "duty": "Evening", "status": status_type.title(),
            "status_type": status_type, "checkin_time": checkin, "checkout_time": checkout,
            "worked_hours": 6.87 if checkin and checkout else None, "late_in": late, "early_out": False,
            "rostered": rostered}


def roster(rostered=(), extra=(), covered=True):
    return mock.patch("attendance.team_shifts._duty_rows", return_value=(
        {(r["erp_id"], r["date"]): r for r in rostered},
        {(r["erp_id"], r["date"]): r for r in extra},
        {e: (lambda _d: covered) for e in shift_staff()},
    ))


class ShiftRosterTests(SimpleTestCase):
    def test_shift_staff_lists_ncc_and_jamshoro(self):
        staff = shift_staff()
        self.assertEqual(staff[NCC_MEMBER], "NCC Shift A")
        self.assertEqual(staff[553], "Jamshoro Shift A")

    def test_rest_day_is_not_absent_and_duty_uses_shift_times(self):
        records = [
            day("2026-12-02", flag_type="absent", erp_id=NCC_MEMBER),        # rest day
            day("2026-12-05", "08:00", "16:00", erp_id=NCC_MEMBER),          # evening duty
            day("2026-12-06", flag_type="absent", erp_id=NCC_MEMBER),        # evening duty missed
            day("2026-12-05", flag_type="absent", erp_id=1),                 # not a shift employee
        ]
        missed = duty(NCC_MEMBER, "2026-12-06", "absent", None, None)
        with roster([duty(NCC_MEMBER, "2026-12-05", late=True), missed]):
            apply_shift_roster(None, records, date(2026, 12, 1), date(2026, 12, 6), NOW)
        rest, worked, absent, other = records
        self.assertEqual((rest["flag"], rest["flag_type"]), ("Rest Day", "rest"))
        self.assertEqual((worked["flag"], worked["checkin_time"], worked["late_status"]),
                         ("Present (Evening shift)", "2026-12-05 14:10:00", "Late"))
        self.assertEqual((absent["flag"], absent["flag_type"]), ("Absent (Evening shift)", "absent"))
        self.assertEqual(other["flag_type"], "absent")      # untouched
        self.assertNotIn("shift_day", other)

        s = summarise_employee([rest, worked, absent])
        self.assertEqual((s["present"], s["absent"], s["rest"]), (1, 1, 1))
        self.assertEqual(s["attendance_percentage"], 50.0)   # the rest day is left out
        self.assertEqual(s["avg_checkin"], "-")              # shift times are not averaged
        self.assertEqual(s["total_hours"], "6:52")

    def test_no_schedule_turns_absent_neutral(self):
        records = [day("2027-02-01", flag_type="absent", erp_id=NCC_MEMBER)]
        with roster(covered=False):
            apply_shift_roster(None, records, date(2027, 2, 1), date(2027, 2, 1), NOW)
        self.assertEqual((records[0]["flag"], records[0]["flag_type"]), ("No Shift Schedule", "rest"))

    def test_team_averages_leave_shift_employees_out(self):
        office = day("2026-12-05", "08:00", "16:00", erp_id=1, name="Office")
        records = [office, day("2026-12-05", "08:00", "16:00", erp_id=NCC_MEMBER, name="Shift")]
        with roster([duty(NCC_MEMBER, "2026-12-05", checkin="2026-12-05 14:00:00",
                          checkout="2026-12-05 21:00:00")]):
            apply_shift_roster(None, records, date(2026, 12, 5), date(2026, 12, 5), NOW)
        employees, team = build_team(records, records, {})
        self.assertEqual((team["avg_checkin"], team["avg_checkout"], team["avg_hours"]), ("08:00:00", "16:00:00", "8:00"))
        self.assertEqual((team["shift_members"], team["attendance_percentage"]), (1, 100.0))
        self.assertEqual(next(e for e in employees if e["erp_id"] == NCC_MEMBER)["shift"], "NCC Shift A")
