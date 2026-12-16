"""All Leaves Report: every employee's leaves, with edit and delete.

Open only to the leave administrator(s) named in LEAVE_ADMIN_ERP_IDS - not to
other superusers, and not to anyone given the page in Assign Rights by
mistake (the sidebar withholds it too; see assignrights/sidebar.py).

Edits and deletes are kept on record twice: the TRG_LEAVES trigger copies the
row into log_attend.LOG_leaves, and edits are also written to the leave's own
tracking log (leave_action_log) so the Track view shows them.
"""
import json
from datetime import date, datetime

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from sqlalchemy import text

from db import SessionLocal

from .models import LeaveModel
from .views import as_time, current_financial_year, short_leave_hours
from .workflow import log_step, viewer

LEAVE_ADMIN_URI = "/leaves/all-leaves-report"
# Baseer Khan (ERP 546, baxeerkhan@gmail.com).
LEAVE_ADMIN_ERP_IDS = {546}
STATUSES = ("pending", "approved", "rejected")
MAX_RANGE_DAYS = 3 * 366
SHORT_LEAVE = "short leave"


def is_leave_admin(erp_id) -> bool:
    try:
        return int(erp_id or 0) in LEAVE_ADMIN_ERP_IDS
    except (TypeError, ValueError):
        return False


def _admin(request):
    """(erp_id, error_response)."""
    erp_id, _, refusal = viewer(request)
    if refusal:
        return None, JsonResponse({"error": refusal}, status=401)
    if not is_leave_admin(erp_id):
        return None, JsonResponse({"error": "Only the leave administrator can use this report."}, status=403)
    return erp_id, None


def _body(request):
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _date(value):
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _fmt_time(value):
    value = as_time(value)
    return value.strftime("%H:%M") if value else None


@csrf_exempt
@require_POST
def all_leaves(request):
    """Every leave overlapping the range, newest first, with optional filters."""
    _, error = _admin(request)
    if error:
        return error
    data = _body(request) or {}

    fy_start, fy_end = current_financial_year()
    start = _date(data.get("fromdate")) or fy_start
    end = _date(data.get("todate")) or fy_end
    if end < start:
        return JsonResponse({"error": "The To date is before the From date."}, status=400)
    if (end - start).days > MAX_RANGE_DAYS:
        return JsonResponse({"error": "Choose a range of at most three years."}, status=400)

    # Retired / departed employees (flag = 0) are kept only in the employees
    # list for audit; their leave is not reported.
    where = ["l.start_date <= :end", "l.end_date >= :start", "e.flag = 1"]
    params = {"start": start, "end": end}
    if str(data.get("section") or "all") != "all":
        try:
            params["section"] = int(data["section"])
        except (TypeError, ValueError):
            return JsonResponse({"error": "Unknown section."}, status=400)
        where.append("e.section_id = :section")
    if data.get("status") in STATUSES:
        where.append("LOWER(l.status) = :status")
        params["status"] = data["status"]
    if data.get("leave_type") and data["leave_type"] != "all":
        where.append("l.leave_type = :leave_type")
        params["leave_type"] = data["leave_type"]

    session = SessionLocal()
    try:
        rows = session.execute(text(f"""
            SELECT
                l.id, l.erp_id, e.name, s.name AS section, d.title AS designation, g.name AS grade,
                l.leave_type, l.start_date, l.end_date, l.start_time, l.end_time, l.total_days,
                l.reason, l.status, l.head_erpid,
                (SELECT TOP 1 name FROM employees WHERE erp_id = l.head_erpid ORDER BY flag DESC) AS head_name,
                l.created_at, l.remarks,
                (SELECT TOP 1 name FROM employees WHERE erp_id = l.decided_by ORDER BY flag DESC) AS decided_by_name,
                l.decided_at, l.entry_made_by, e.flag
            FROM leaves l
            OUTER APPLY (
                SELECT TOP 1 * FROM employees x WHERE x.erp_id = l.erp_id ORDER BY x.flag DESC
            ) e
            LEFT JOIN sections s ON s.id = e.section_id
            LEFT JOIN designations d ON d.id = e.designation_id
            LEFT JOIN grades g ON g.id = e.grade_id
            WHERE {' AND '.join(where)}
            ORDER BY l.created_at DESC, l.id DESC
        """), params).fetchall()
    finally:
        session.close()

    def day(value):
        return value.strftime("%Y-%m-%d") if value else None

    return JsonResponse({
        "fromdate": start.isoformat(),
        "todate": end.isoformat(),
        "rows": [{
            "id": r.id, "erp_id": r.erp_id, "name": r.name or f"ERP {r.erp_id}",
            "section": r.section or "", "designation": r.designation or "", "grade": r.grade or "",
            "active": r.flag == 1,
            "leave_type": r.leave_type or "", "start_date": day(r.start_date), "end_date": day(r.end_date),
            "start_time": _fmt_time(r.start_time), "end_time": _fmt_time(r.end_time),
            "short_leave_hours": short_leave_hours(r.start_time, r.end_time),
            "total_days": r.total_days or ((r.end_date - r.start_date).days + 1 if r.start_date and r.end_date else 0),
            "reason": r.reason or "", "status": (r.status or "").lower(),
            "head_erpid": r.head_erpid or None, "head_name": r.head_name or "",
            "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else None,
            "remarks": r.remarks or "", "decided_by_name": r.decided_by_name or "",
            "decided_at": r.decided_at.strftime("%Y-%m-%d %H:%M:%S") if r.decided_at else None,
            "entry_made_by": r.entry_made_by or None,
        } for r in rows],
    })


def _active_employee(erp_id):
    session = SessionLocal()
    try:
        return session.execute(
            text("SELECT TOP 1 name FROM employees WHERE erp_id = :erp AND flag = 1"), {"erp": erp_id}
        ).first()
    finally:
        session.close()


@csrf_exempt
@require_POST
def edit_leave(request):
    """Change a leave's type, dates, times, reason, approver, status or remarks."""
    admin, error = _admin(request)
    if error:
        return error
    data = _body(request)
    if data is None:
        return JsonResponse({"error": "The request was not readable."}, status=400)
    leave = LeaveModel.objects.filter(pk=data.get("id")).first()
    if leave is None:
        return JsonResponse({"error": "Leave not found."}, status=404)

    errors = {}
    leave_type = (data.get("leave_type") or "").strip()
    if not leave_type:
        errors["leave_type"] = "Choose a leave type."
    start, end = _date(data.get("start_date")), _date(data.get("end_date"))
    if not start:
        errors["start_date"] = "Enter the start date."
    if not end:
        errors["end_date"] = "Enter the end date."
    if start and end and end < start:
        errors["end_date"] = "The end date is before the start date."

    start_time = end_time = None
    if leave_type.lower() == SHORT_LEAVE:
        start_time, end_time = as_time(data.get("start_time")), as_time(data.get("end_time"))
        if not start_time or not end_time or end_time <= start_time:
            errors["start_time"] = "A short leave needs a start time before its end time."
        if start and end and start != end:
            errors["end_date"] = "A short leave is a single day."

    status = (data.get("status") or "").lower()
    if status not in STATUSES:
        errors["status"] = "Choose pending, approved or rejected."
    elif status == "rejected" and len((data.get("remarks") or "").strip()) < 3:
        errors["remarks"] = "Remarks are required when a leave is rejected."

    try:
        head = int(data.get("head_erpid") or 0)
    except (TypeError, ValueError):
        head = -1
    if head < 0 or (head and not _active_employee(head)):
        errors["head_erpid"] = "The approver must be an active employee's ERP ID."

    if errors:
        return JsonResponse({"errors": errors}, status=400)

    before = {
        "leave_type": leave.leave_type, "start_date": leave.start_date, "end_date": leave.end_date,
        "start_time": _fmt_time(leave.start_time), "end_time": _fmt_time(leave.end_time),
        "reason": leave.reason or "", "status": (leave.status or "").lower(),
        "head_erpid": leave.head_erpid or 0, "remarks": leave.remarks or "",
    }
    after = {
        "leave_type": leave_type, "start_date": start, "end_date": end,
        "start_time": start_time.strftime("%H:%M") if start_time else None,
        "end_time": end_time.strftime("%H:%M") if end_time else None,
        "reason": (data.get("reason") or "").strip(), "status": status,
        "head_erpid": head, "remarks": (data.get("remarks") or "").strip(),
    }
    changed = [k for k in after if after[k] != before[k]]
    if not changed:
        return JsonResponse({"message": "Nothing changed.", "changed": []})

    with transaction.atomic():
        leave.leave_type = leave_type
        leave.start_date, leave.end_date = start, end
        leave.start_time, leave.end_time = start_time, end_time
        leave.total_days = (end - start).days + 1
        leave.reason = after["reason"]
        leave.head_erpid = head
        leave.remarks = after["remarks"] or None
        if status != before["status"]:
            leave.status = status
            if status == "pending":
                leave.decided_by = leave.decided_at = None
            else:
                leave.decided_by, leave.decided_at = admin, datetime.now()
        leave.save()
        summary = "; ".join(
            f"{k.replace('_', ' ')}: {before[k] or '-'} -> {after[k] or '-'}" for k in changed
        )
        log_step(leave, "edited", actor=admin, remarks=f"Edited by administrator. {summary}")

    return JsonResponse({"message": "Leave updated.", "changed": changed})


@csrf_exempt
@require_POST
def delete_leave(request):
    """Delete a leave. TRG_LEAVES keeps a copy in log_attend.LOG_leaves."""
    _, error = _admin(request)
    if error:
        return error
    data = _body(request) or {}
    leave = LeaveModel.objects.filter(pk=data.get("id")).first()
    if leave is None:
        return JsonResponse({"error": "Leave not found."}, status=404)
    summary = {
        "id": leave.pk, "erp_id": leave.erp_id, "leave_type": leave.leave_type,
        "start_date": leave.start_date.isoformat() if leave.start_date else None,
        "end_date": leave.end_date.isoformat() if leave.end_date else None,
    }
    with transaction.atomic():
        # Its tracking log goes with it (cascade); the attachment file is kept
        # on disk in case the deletion has to be undone.
        leave.delete()
    return JsonResponse({"message": "Leave deleted.", "deleted": summary})
