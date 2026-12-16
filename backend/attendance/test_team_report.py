"""Tests for the Team Level report (attendance/team_report.py).

    venv\\Scripts\\python.exe manage.py test attendance --settings=hris.test_settings
"""

import json
from unittest import mock

import jwt
from django.conf import settings
from django.test import SimpleTestCase

from .team_report import build_team, mark_pending, summarise_employee


def day(date, checkin="-", checkout="-", flag_type="present", late="-", early="-", **extra):
    stamp = lambda hhmm: f"{date} {hhmm}:00" if hhmm != "-" else "-"
    return {
        "erp_id": extra.pop("erp_id", 1), "name": extra.pop("name", "Ali"), "designation": "AD",
        "grade": extra.pop("grade", "G-07"), "section": "IT", "date": date,
        "checkin_time": stamp(checkin), "checkout_time": stamp(checkout), "worked_hours": "-",
        "late_status": late, "early_status": early,
        "flag": {"present": "Present", "absent": "Absent", "leave": "Casual Leave",
                 "weekend": "Weekend"}.get(flag_type, flag_type),
        "flag_type": flag_type, "on_leave": flag_type == "leave",
        "short_leave": None, "short_leave_start": None, "short_leave_end": None, **extra,
    }


class SummaryTests(SimpleTestCase):
    def test_counts_averages_and_hours(self):
        days = [
            day("2026-12-01", "08:00", "16:00"),
            day("2026-12-02", "09:00", "17:30", late="Late"),
            day("2026-12-03", "08:30", "-"),                 # no check-out: not in hours
            day("2026-12-04", flag_type="absent"),
            day("2026-12-05", flag_type="weekend"),
            day("2026-12-07", flag_type="leave"),
        ]
        s = summarise_employee(days)
        self.assertEqual((s["present"], s["absent"], s["leave"], s["weekend"]), (3, 1, 1, 1))
        self.assertEqual((s["checkin_count"], s["checkout_count"]), (3, 2))
        self.assertEqual((s["avg_checkin"], s["avg_checkout"]), ("08:30:00", "16:45:00"))
        self.assertEqual(s["total_hours"], "16:30")
        self.assertEqual(s["avg_hours"], "8:15")
        self.assertEqual((s["late_in"], s["missing_checkout"]), (1, 1))
        self.assertEqual(s["leave_breakdown"], {"Casual Leave": 1})
        self.assertEqual(s["attendance_percentage"], 75.0)

    def test_no_punches_has_no_averages(self):
        s = summarise_employee([day("2026-12-01", flag_type="absent")])
        self.assertEqual((s["avg_checkin"], s["total_hours"], s["avg_hours"]), ("-", "-", "-"))
        self.assertEqual(s["attendance_percentage"], 0.0)

    def test_team_is_most_senior_first_and_counts_today(self):
        days = [day("2026-12-01", "08:00", "16:00", erp_id=1, name="Junior", grade="G-05"),
                day("2026-12-01", "08:40", "16:00", erp_id=2, name="Senior", grade="G-09", late="Late")]
        employees, team = build_team(days, days, {})
        self.assertEqual([e["name"] for e in employees], ["Senior", "Junior"])
        self.assertEqual((team["members"], team["today"]["present"], team["today"]["late"]), (2, 2, 1))
        self.assertEqual(team["avg_hours"], "7:40")


class PendingLeaveTests(SimpleTestCase):
    def test_absent_day_with_pending_application_is_leave_pending(self):
        days = [
            day("2026-12-01", "08:00", "16:00"),
            day("2026-12-02", flag_type="absent"),
            day("2026-12-03", flag_type="absent"),
            day("2026-12-04", "08:00", "16:00"),          # pending but present: stays present
        ]
        pending = {(1, "2026-12-02"): "Casual Leave", (1, "2026-12-04"): "Casual Leave"}
        mark_pending(days, pending)
        self.assertEqual([d["flag_type"] for d in days], ["present", "pending", "absent", "present"])
        self.assertEqual(days[1]["flag"], "Leave Pending (Casual Leave)")

        s = summarise_employee(days)
        self.assertEqual((s["present"], s["absent"], s["pending"]), (2, 1, 1))
        self.assertEqual(s["pending_breakdown"], {"Casual Leave": 1})
        # Pending is left out like leave: 2 present / (2 present + 1 absent).
        self.assertEqual(s["attendance_percentage"], 66.7)

    def test_team_counts_pending_today(self):
        days = mark_pending([day("2026-12-01", flag_type="absent")], {(1, "2026-12-01"): "Official Tour"})
        employees, team = build_team(days, days, {})
        self.assertEqual((team["today"]["pending"], team["today"]["absent"], team["pending_days"]), (1, 0, 1))
        self.assertEqual(employees[0]["days"][0]["pending_leave"], "Official Tour")


def bearer(**payload):
    token = jwt.encode({"user_id": 7, "erpid": 500, "is_superuser": False, **payload},
                       settings.SECRET_KEY, algorithm="HS256")
    return {"HTTP_AUTHORIZATION": "Bearer " + token}


class AccessTests(SimpleTestCase):
    def post(self, headers=None, **body):
        body = {"fromdate": "2026-12-01", "todate": "2026-12-02", **body}
        return self.client.post("/api/attendance/team-level/", data=json.dumps(body),
                                content_type="application/json", **(headers or {}))

    def test_needs_sign_in(self):
        self.assertEqual(self.post().status_code, 401)

    @mock.patch("attendance.team_report._has_menu_right", return_value=False)
    def test_needs_the_right(self, _right):
        self.assertEqual(self.post(bearer()).status_code, 403)

    @mock.patch("attendance.team_report._has_menu_right", return_value=True)
    @mock.patch("attendance.team_report.SessionLocal")
    @mock.patch("attendance.team_report.section_day_records", return_value=[])
    @mock.patch("attendance.team_report._profiles", return_value={})
    @mock.patch("attendance.team_report.pending_applications", return_value={})
    @mock.patch("attendance.team_report._viewer")
    def test_team_comes_from_the_token_not_the_body(self, viewer, _pending, _profiles, records, _session, _right):
        boss = mock.Mock(erp_id=500, section_id=3, grade_id=9, section="IT", grade="G-09")
        boss.name = "Boss"  # `name` is a Mock() argument of its own
        viewer.return_value = boss
        response = self.post(bearer(), erp_id=999, section_id=1)  # both ignored for non-admins
        self.assertEqual(response.status_code, 200)
        viewer.assert_called_once_with(mock.ANY, 500)
        params = records.call_args_list[0].args[1]
        self.assertEqual((params["section_id"], params["grade_id"]), (3, 9))
