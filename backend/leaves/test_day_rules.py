"""Weekends / public holidays in leave and official-work applications.

    venv\\Scripts\\python.exe manage.py test leaves --settings=hris.test_settings

- Sandwiched weekends and holidays are fine for everyone.
- Weekend / holiday-only applications: refused for office staff, allowed for
  shift employees.
"""
import json
from datetime import date
from unittest import mock

from django.test import RequestFactory, SimpleTestCase, TestCase

from holidays.models import Holiday
from officialwork import views as ow_views
from officialwork.models import OfficialWorkModel

from . import day_rules, views as leave_views, workflow
from .models import LeaveModel, LeaveTypeCountModel

OFFICE, SHIFT = 543, 593
XMAS, BOXING = date(2026, 12, 25), date(2026, 12, 26)  # Fri, Sat
HOLIDAYS = {XMAS, BOXING}


def shift_ids(ids=frozenset({SHIFT})):
    return mock.patch.object(day_rules, "shift_employee_ids", return_value=set(ids))


class OffDayRuleTests(SimpleTestCase):
    def refusal(self, erp, start, end):
        with shift_ids():
            return day_rules.off_day_refusal(erp, start, end, HOLIDAYS, "Official Work")

    def test_holiday_sandwiched_in_long_period(self):
        # The reported case: training 7 Dec 2026 - 15 Jan 2027 across 25 Dec.
        self.assertIsNone(self.refusal(OFFICE, date(2026, 12, 7), date(2027, 1, 15)))

    def test_holiday_at_the_end_of_a_period(self):
        self.assertIsNone(self.refusal(OFFICE, date(2026, 12, 21), XMAS))

    def test_weekend_sandwiched(self):
        self.assertIsNone(self.refusal(OFFICE, date(2026, 12, 18), date(2026, 12, 21)))  # Fri - Mon

    def test_office_staff_weekend_only_refused(self):
        self.assertIn("only for weekend", self.refusal(OFFICE, date(2026, 12, 19), date(2026, 12, 20)))

    def test_office_staff_holiday_only_refused(self):
        self.assertIsNotNone(self.refusal(OFFICE, XMAS, date(2026, 12, 27)))  # holiday + weekend

    def test_shift_employee_weekend_only_allowed(self):
        self.assertIsNone(self.refusal(SHIFT, date(2026, 12, 19), date(2026, 12, 20)))

    def test_shift_employee_holiday_allowed(self):
        self.assertIsNone(self.refusal(SHIFT, XMAS, XMAS))

    def test_working_day_needs_no_shift_lookup(self):
        with mock.patch.object(day_rules, "shift_employee_ids") as lookup:
            day_rules.off_day_refusal(OFFICE, date(2026, 12, 21), date(2026, 12, 21), set())
        lookup.assert_not_called()

    def test_shift_list_includes_rosters(self):
        # NCC / RCC(N) / Jamshoro roster members count even without shift_user_map.
        with mock.patch.object(day_rules, "SessionLocal", side_effect=Exception("no db")):
            self.assertIn(1013, day_rules.shift_employee_ids())  # rosters still apply
        session = mock.Mock()
        session.execute.return_value.fetchall.return_value = [(SHIFT,)]
        with mock.patch.object(day_rules, "SessionLocal", return_value=session):
            ids = day_rules.shift_employee_ids()
        self.assertIn(SHIFT, ids)
        self.assertIn(1013, ids)  # NCC roster (Muhammad Ali)


def post(view, body, maker=546):
    request = RequestFactory().post("/", data=json.dumps(body), content_type="application/json")
    with mock.patch.object(workflow, "identity_from_request", return_value=({"erpid": maker}, None)):
        response = view(request)
    return response.status_code, json.loads(response.content)


class EndpointTests(TestCase):
    """Both apply endpoints, end to end, with the holidays in the database."""

    def setUp(self):
        for day, name in ((XMAS, "Quaid-e-Azam Day"), (BOXING, "Day after Christmas")):
            Holiday.objects.create(date=day, name=name)
        LeaveTypeCountModel.objects.create(leave_type="Casual Leave", total_leaves=20)
        patches = [
            shift_ids(),
            mock.patch.object(leave_views, "applicant_refusal", return_value=None),
            mock.patch.object(leave_views, "approver_refusal", return_value=None),
            mock.patch.object(leave_views, "notify_leave_submitted"),
            mock.patch.object(ow_views, "applicant_refusal", return_value=None),
            mock.patch.object(ow_views, "approver_refusal", return_value=None),
            mock.patch.object(ow_views, "notify_official_work_submitted"),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def official(self, erp, start, end):
        return post(ow_views.create_official_work_request, {
            "erp_id": erp, "employee_id": 1, "leave_type": "Training", "start_date": start,
            "end_date": end, "reason": "Training", "status": "pending", "head_erpid": 472,
            "approved_by": "SECTION HEAD"})

    def leave(self, erp, start, end):
        return post(leave_views.create_leave_request, {
            "erp_id": erp, "employee_id": 1, "leave_type": "Casual Leave", "start_date": start,
            "end_date": end, "reason": "Personal", "head": 472, "approved_by": "SECTION HEAD"})

    def test_reported_case_official_work_across_holiday(self):
        code, body = self.official(OFFICE, "2026-12-07", "2027-01-15")
        self.assertEqual(code, 201, body)
        self.assertTrue(OfficialWorkModel.objects.filter(erp_id=OFFICE, end_date=date(2027, 1, 15)).exists())

    def test_official_work_ending_on_holiday(self):
        self.assertEqual(self.official(OFFICE, "2026-12-07", "2026-12-25")[0], 201)

    def test_official_work_holiday_only_office_staff_refused(self):
        code, body = self.official(OFFICE, "2026-12-25", "2026-12-27")
        self.assertEqual(code, 400)
        self.assertIn("only for weekend", body["error"])

    def test_official_work_weekend_shift_employee(self):
        self.assertEqual(self.official(SHIFT, "2026-12-19", "2026-12-20")[0], 201)

    def test_leave_across_holiday(self):
        code, body = self.leave(OFFICE, "2026-12-24", "2026-12-28")
        self.assertEqual(code, 201, body)

    def test_leave_weekend_only_office_staff_refused(self):
        self.assertEqual(self.leave(OFFICE, "2026-12-19", "2026-12-20")[0], 400)
        self.assertFalse(LeaveModel.objects.exists())

    def test_leave_weekend_shift_employee(self):
        code, body = self.leave(SHIFT, "2026-12-19", "2026-12-20")
        self.assertEqual(code, 201, body)

    def test_leave_holiday_only_shift_employee(self):
        self.assertEqual(self.leave(SHIFT, "2026-12-25", "2026-12-25")[0], 201)
