from django.urls import path
from . import admin_report, workflow
from .views import get_leave_requests, get_leaves_count, create_leave_request, individual_report, section_leave_report, individual_detail_report, leavetype_detail_report, get_leave_balance, get_leave_types, download_leave_attachment

urlpatterns = [
    path("get/<int:erpid>/", get_leave_requests, name="get_leave_requests"),
    path("types/", get_leave_types, name="get_leave_types"),
    path("attachment/<int:leave_id>/", download_leave_attachment,
         name="download_leave_attachment"),
    path("apply/", create_leave_request, name="create_leave_request"),
    path("balance/", get_leave_balance, name="get_leave_balance"),
    path("history/", get_leaves_count, name="get_leaves_count"),
    path("individual-report/", individual_report, name="individual_report"),
    path("individual-detail-report/", individual_detail_report, name="individual_detail_report"),
    path("leavetype-detail-report/", leavetype_detail_report,
         name="leavetype_detail_report"),
    path("section-leave-report/", section_leave_report, name="section_leave_report"),
    # Approve / reject (remarks required), forward, and the tracking timeline;
    # all act as the signed-in user. See workflow.py.
    path("approve/", workflow.decide, name="handle_leave_request"),
    path("forward/", workflow.forward, name="forward_leave"),
    path("forward-options/<int:leave_id>/", workflow.forward_options, name="forward_leave_options"),
    path("timeline/<int:leave_id>/", workflow.timeline, name="leave_timeline"),
    # Withdraw a pending leave (the employee, whoever entered it, or ERP 546).
    path("cancel/", workflow.cancel, name="cancel_leave"),
    # All Leaves Report: ERP 546 only (admin_report.LEAVE_ADMIN_ERP_IDS).
    path("all-leaves/", admin_report.all_leaves, name="all_leaves_report"),
    path("admin-edit/", admin_report.edit_leave, name="admin_edit_leave"),
    path("admin-delete/", admin_report.delete_leave, name="admin_delete_leave"),
]