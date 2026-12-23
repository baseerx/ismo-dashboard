"""Cancelling pending leave / official work, who may apply for whom, and the
All Leaves Report's official work rows.

    venv\\Scripts\\python.exe manage.py test leaves --settings=hris.test_settings
"""
import json
from datetime import date
from types import SimpleNamespace
from unittest import mock

from django.test import RequestFactory, TestCase

from officialwork import views as ow_views
from officialwork.models import OfficialWorkModel

from . import admin_report, permissions, workflow
from .models import LeaveActionLog, LeaveModel

ADMIN = 546


def post(view, body, erp_id):
    request = RequestFactory().post("/", data=json.dumps(body), content_type="application/json")
    identity = {"user_id": 1, "erpid": erp_id, "is_superuser": False}
    with mock.patch.object(workflow, "identity_from_request", return_value=(identity, None)):
        response = view(request)
    return response.status_code, json.loads(response.content)


class FakeSession:
    """Answers applicant_refusal's one query from a {erp_id: section} map."""

    def __init__(self, sections):
        self.sections = sections

    def execute(self, _query, params):
        row = SimpleNamespace(maker_section=self.sections.get(params["maker"]),
                              applicant_section=self.sections.get(params["applicant"]))
        return mock.Mock(first=mock.Mock(return_value=row))

    def close(self):
        pass


class ApplicantScopeTests(TestCase):
    def refusal(self, maker, applicant, sections=None):
        with mock.patch.object(permissions, "SessionLocal", return_value=FakeSession(sections or {})):
            return permissions.applicant_refusal(maker, applicant)

    def test_leave_admin_may_apply_for_anyone(self):
        self.assertIsNone(self.refusal(ADMIN, 999, {ADMIN: 1, 999: 7}))

    def test_anyone_may_apply_for_themselves(self):
        self.assertIsNone(self.refusal(468, 468))

    def test_same_section_allowed_other_section_refused(self):
        sections = {468: 7, 755: 7, 900: 6}
        self.assertIsNone(self.refusal(468, 755, sections))
        self.assertIn("own section", self.refusal(468, 900, sections))

    def test_inactive_or_unknown_colleague_refused(self):
        self.assertIsNotNone(self.refusal(468, 755, {468: 7}))

    def test_missing_applicant_refused(self):
        self.assertIsNotNone(self.refusal(468, None))


class CancelLeaveTests(TestCase):
    def setUp(self):
        self.leave = LeaveModel.objects.create(
            erp_id=755, employee_id=1, head_erpid=485, entry_made_by=ADMIN, leave_type="Casual Leave",
            start_date=date(2026, 12, 24), end_date=date(2026, 12, 24), status="pending")
        patcher = mock.patch.object(workflow, "notify_leave_cancelled")
        self.notify = patcher.start()
        self.addCleanup(patcher.stop)

    def test_employee_cancels_pending_leave(self):
        code, body = post(workflow.cancel, {"id": self.leave.pk, "reason": "Plans changed"}, 755)
        self.assertEqual(code, 200, body)
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, "cancelled")
        entry = self.leave.log.get(action=LeaveActionLog.CANCELLED)
        self.assertEqual((entry.actor_erp_id, entry.remarks), (755, "Plans changed"))
        self.notify.assert_called_once()

    def test_whoever_entered_it_may_cancel(self):
        self.leave.entry_made_by = 468
        self.leave.save()
        code, _ = post(workflow.cancel, {"id": self.leave.pk}, 468)
        self.assertEqual(code, 200)

    def test_leave_admin_may_cancel(self):
        self.leave.entry_made_by = 755
        self.leave.save()
        self.assertEqual(post(workflow.cancel, {"id": self.leave.pk}, ADMIN)[0], 200)

    def test_others_cannot_cancel(self):
        self.assertEqual(post(workflow.cancel, {"id": self.leave.pk}, 485)[0], 403)
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, "pending")

    def test_decided_leave_cannot_be_cancelled(self):
        for status in ("approved", "rejected"):
            LeaveModel.objects.filter(pk=self.leave.pk).update(status=status)
            self.assertEqual(post(workflow.cancel, {"id": self.leave.pk}, 755)[0], 409)
        self.notify.assert_not_called()

    def test_unknown_leave(self):
        self.assertEqual(post(workflow.cancel, {"id": 99999}, 755)[0], 404)


class CancelOfficialWorkTests(TestCase):
    def setUp(self):
        self.record = OfficialWorkModel.objects.create(
            erp_id=574, employee_id=1, head_erpid=463, leave_type="Official Tour",
            start_date=date(2026, 12, 28), end_date=date(2026, 12, 29), status="pending")
        for name in ("notify_official_work_cancelled", "notify_official_work_decision"):
            patcher = mock.patch.object(ow_views, name)
            patcher.start()
            self.addCleanup(patcher.stop)

    def status(self):
        self.record.refresh_from_db()
        return self.record.status

    def test_employee_cancels_pending_request(self):
        self.assertEqual(post(ow_views.cancel_official_work, {"id": self.record.pk}, 574)[0], 200)
        self.assertEqual(self.status(), "cancelled")

    def test_leave_admin_may_cancel(self):
        self.assertEqual(post(ow_views.cancel_official_work, {"id": self.record.pk}, ADMIN)[0], 200)

    def test_others_cannot_cancel(self):
        self.assertEqual(post(ow_views.cancel_official_work, {"id": self.record.pk}, 463)[0], 403)
        self.assertEqual(self.status(), "pending")

    def test_approved_request_cannot_be_cancelled(self):
        OfficialWorkModel.objects.filter(pk=self.record.pk).update(status="approved")
        self.assertEqual(post(ow_views.cancel_official_work, {"id": self.record.pk}, 574)[0], 409)

    def test_cancelled_request_cannot_then_be_approved(self):
        post(ow_views.cancel_official_work, {"id": self.record.pk}, 574)
        request = RequestFactory().post("/", data=json.dumps({"recordid": self.record.pk, "action": "approve"}),
                                        content_type="application/json")
        self.assertEqual(ow_views.handle_leave_request(request).status_code, 409)
        self.assertEqual(self.status(), "cancelled")


class AdminOfficialWorkTests(TestCase):
    def setUp(self):
        self.record = OfficialWorkModel.objects.create(
            erp_id=574, employee_id=1, head_erpid=463, leave_type="Official Tour", reason="Site visit",
            start_date=date(2026, 12, 28), end_date=date(2026, 12, 29), status="pending")
        patcher = mock.patch.object(admin_report, "_active_employee", return_value=("Head",))
        patcher.start()
        self.addCleanup(patcher.stop)

    def edit(self, erp_id=ADMIN, **changes):
        body = {"kind": "official", "id": self.record.pk, "leave_type": "Meetings", "start_date": "2026-12-28",
                "end_date": "2026-12-28", "reason": "Site visit", "status": "approved", "head_erpid": 463}
        body.update(changes)
        return post(admin_report.edit_leave, body, erp_id)

    def test_admin_edits_official_work(self):
        code, body = self.edit()
        self.assertEqual(code, 200, body)
        self.record.refresh_from_db()
        self.assertEqual((self.record.leave_type, self.record.end_date, self.record.status),
                         ("Meetings", date(2026, 12, 28), "approved"))
        self.assertEqual(set(body["changed"]), {"leave_type", "end_date", "status"})

    def test_bad_edit_is_refused(self):
        code, body = self.edit(end_date="2026-12-01", status="whatever")
        self.assertEqual(code, 400)
        self.assertEqual(set(body["errors"]), {"end_date", "status"})

    def test_only_leave_admin(self):
        self.assertEqual(self.edit(erp_id=468)[0], 403)
        self.assertEqual(post(admin_report.delete_leave, {"kind": "official", "id": self.record.pk}, 468)[0], 403)

    def test_admin_deletes_official_work_not_a_leave_with_the_same_id(self):
        leave = LeaveModel.objects.create(pk=self.record.pk, erp_id=574, employee_id=1, leave_type="Casual Leave",
                                          start_date=date(2026, 12, 28), end_date=date(2026, 12, 28))
        code, _ = post(admin_report.delete_leave, {"kind": "official", "id": self.record.pk}, ADMIN)
        self.assertEqual(code, 200)
        self.assertFalse(OfficialWorkModel.objects.filter(pk=self.record.pk).exists())
        self.assertTrue(LeaveModel.objects.filter(pk=leave.pk).exists())
