"""Individual Detailed Report: whose attendance the caller may see.

    venv\\Scripts\\python.exe manage.py test attendance --settings=hris.test_settings
"""
import json
from unittest import mock

from django.test import RequestFactory, SimpleTestCase

from . import my_report


def ask(caller_erp, body):
    request = RequestFactory().post("/", data=json.dumps(body), content_type="application/json")
    identity = {"user_id": 1, "erpid": caller_erp}
    seen = {}

    def records(_session, params, _clause):
        seen["erpid"] = params["erpid"]
        return []  # nothing found -> 404, enough to see who was asked for

    with mock.patch.object(my_report, "identity_from_request", return_value=(identity, None)), \
            mock.patch.object(my_report, "SessionLocal"), \
            mock.patch.object(my_report, "section_day_records", side_effect=records):
        response = my_report.my_detailed_report(request)
    return response.status_code, seen.get("erpid")


class WhoseReportTests(SimpleTestCase):
    RANGE = {"fromdate": "2026-12-01", "todate": "2026-12-22"}

    def test_employee_sees_only_themselves(self):
        self.assertEqual(ask(468, {**self.RANGE, "erp_id": 755})[1], 468)

    def test_leave_admin_may_pick_anyone(self):
        self.assertEqual(ask(546, {**self.RANGE, "erp_id": 755})[1], 755)

    def test_leave_admin_defaults_to_themselves(self):
        self.assertEqual(ask(546, self.RANGE)[1], 546)

    def test_bad_erp_id_refused(self):
        self.assertEqual(ask(546, {**self.RANGE, "erp_id": "abc"})[0], 400)
