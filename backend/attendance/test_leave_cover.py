"""leave_cover: which applications excuse a day with no punch, and how.

    venv\\Scripts\\python.exe manage.py test attendance --settings=hris.test_settings
"""
from datetime import date
from types import SimpleNamespace as Row
from unittest import mock

from django.test import SimpleTestCase

from . import leave_cover


def session_with(rows):
    session = mock.Mock()
    session.execute.return_value.fetchall.return_value = rows
    return session


def app(source, status, leave_type, start, end, erp=7):
    return Row(source=source, erp_id=erp, leave_type=leave_type, status=status,
               start_date=start, end_date=end)


D1, D2, D3 = date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)


class CoverMapTests(SimpleTestCase):
    def test_labels_and_kinds(self):
        covers = leave_cover.cover_map(session_with([
            app("leave", "approved", "Casual Leave", D1, D1),
            app("official", "approved", "Official Tour", D2, D2),
            app("leave", "pending", "Sick Leave", D3, D3),
        ]), D1, D3)
        self.assertEqual(covers[(7, D1)], ("Casual Leave", "leave"))
        self.assertEqual(covers[(7, D2)], ("Official Tour", "official"))
        self.assertEqual(covers[(7, D3)], ("Leave Pending (Sick Leave)", "pending"))

    def test_pending_official_work(self):
        covers = leave_cover.cover_map(session_with([app("official", "pending", "Training", D1, D2)]), D1, D2)
        self.assertEqual(covers[(7, D2)], ("Leave Pending (Training)", "pending"))

    def test_approved_beats_pending(self):
        covers = leave_cover.cover_map(session_with([
            app("leave", "pending", "Sick Leave", D1, D1),
            app("official", "approved", "Meetings", D1, D1),
        ]), D1, D1)
        self.assertEqual(covers[(7, D1)], ("Meetings", "official"))

    def test_range_is_clipped(self):
        covers = leave_cover.cover_map(session_with([app("leave", "approved", "Casual Leave", date(2026, 11, 1), D2)]), D1, D1)
        self.assertEqual(list(covers), [(7, D1)])

    def test_query_ignores_rejected_cancelled_and_pending_short_leave(self):
        session = session_with([])
        leave_cover.cover_map(session, D1, D1)
        sql = str(session.execute.call_args[0][0])
        self.assertIn("LOWER(status) IN", sql)
        self.assertIn("'short leave'", sql)
        self.assertEqual(session.execute.call_args[0][1]["statuses"], ["approved", "pending"])


class MarkPendingDaysTests(SimpleTestCase):
    def test_only_absent_days_change(self):
        records = [
            {"erp_id": 7, "date": "2026-12-01", "flag": "Absent", "flag_type": "absent"},
            {"erp_id": 7, "date": "2026-12-02", "flag": "Present", "flag_type": "present"},
            {"erp_id": 8, "date": "2026-12-01", "flag": "Absent", "flag_type": "absent"},
        ]
        leave_cover.mark_pending_days(session_with([
            app("leave", "pending", "Casual Leave", D1, D2),
        ]), records)
        self.assertEqual((records[0]["flag"], records[0]["flag_type"], records[0]["pending_leave"]),
                         ("Leave Pending (Casual Leave)", "pending", "Casual Leave"))
        self.assertEqual(records[1]["flag_type"], "present")
        self.assertEqual(records[2]["flag_type"], "absent")

    def test_no_absent_days_no_query(self):
        session = session_with([])
        leave_cover.mark_pending_days(session, [{"erp_id": 7, "date": "2026-12-01", "flag_type": "present"}])
        session.execute.assert_not_called()


class ShiftPendingTests(SimpleTestCase):
    def test_pending_duty_is_not_absent(self):
        from datetime import datetime
        from . import rcc_north_shifts
        schedule = rcc_north_shifts.SCHEDULE
        day = date(2026, 12, 5)  # shift A has a duty (Evening) on 5 Dec
        group = next(g for g, kind in schedule.duties_on(day).items() if kind and schedule.members[g])
        erp = schedule.members[group][0].erp_id
        leaves = {erp: [(day, day, leave_cover.pending_label("Casual Leave"))]}
        rows, summary, _ = schedule.build_report(day, day, {}, {}, leaves, {}, datetime(2026, 12, 20))
        duty = next(r for r in rows if r["erp_id"] == erp and r["date"] == day.isoformat())
        self.assertEqual((duty["status"], duty["status_type"]), ("Leave Pending (Casual Leave)", "pending"))
        mine = next(e for e in summary if e["erp_id"] == erp)
        self.assertEqual((mine["absent"], mine["pending"]), (0, 1))
