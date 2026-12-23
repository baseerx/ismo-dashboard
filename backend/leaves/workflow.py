"""Approving, rejecting and forwarding a leave, and its tracking timeline.

Every action here is taken as the signed-in user (from the JWT), never as an
ERP id the browser posts, and only by the leave's current approver:

- approve / reject: remarks are required to reject and optional to approve;
  they are stored on the leave and shown to the applicant.
- forward: hands a pending leave to another officer in the applicant's (or the
  approver's own) section, e.g. when it was sent to the wrong person. The new
  officer can approve, reject or forward it again.

Each step is written to leave_action_log so the Track view can show where a
leave is and who has had it.
"""
import json

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from sqlalchemy import bindparam, text

from db import SessionLocal
from jobs.permissions import identity_from_request
from notifications.service import (
    ROUTE_MY_LEAVES,
    _describe,
    employee_label,
    notify,
    notify_leave_cancelled,
    notify_leave_decision,
)

from .models import LeaveActionLog, LeaveModel
from .permissions import is_leave_admin

MIN_REMARKS = 3


def viewer(request):
    """(erp_id, is_superuser, refusal) for the signed-in user."""
    identity, refusal = identity_from_request(request)
    if refusal:
        return None, False, refusal
    try:
        erp_id = int(identity.get("erpid") or 0)
    except (TypeError, ValueError):
        erp_id = 0
    if erp_id <= 0:
        return None, False, "Your account is not linked to an employee record."
    return erp_id, bool(identity.get("is_superuser")), None


def log_step(leave, action, actor=None, from_erp=None, to_erp=None, remarks=None):
    """Record a step. Never raises: the log must not undo the action itself."""
    try:
        LeaveActionLog.objects.create(
            leave=leave, action=action, actor_erp_id=actor or None,
            from_erp_id=from_erp or None, to_erp_id=to_erp or None,
            remarks=(remarks or "").strip() or None,
        )
    except Exception:
        pass


def _body(request):
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _pending_leave_for(actor, leave_id):
    """(leave, error_response) for a pending leave the actor is to decide."""
    try:
        leave_id = int(leave_id or 0)
    except (TypeError, ValueError):
        leave_id = 0
    leave = LeaveModel.objects.filter(pk=leave_id).first()
    if leave is None:
        return None, JsonResponse({"error": "Leave request not found."}, status=404)
    if (leave.status or "").lower() != "pending":
        return None, JsonResponse(
            {"error": f"This leave is already {leave.status}.", "status": leave.status},
            status=409,
        )
    if int(leave.head_erpid or 0) != actor:
        return None, JsonResponse(
            {"error": "This leave is not waiting for your approval."}, status=403
        )
    return leave, None


@csrf_exempt
@require_POST
def decide(request):
    """Approve or reject a pending leave, with the approver's remarks."""
    actor, _, refusal = viewer(request)
    if refusal:
        return JsonResponse({"error": refusal}, status=401)
    data = _body(request)
    if data is None:
        return JsonResponse({"error": "The request was not readable."}, status=400)

    action = data.get("action")
    if action not in ("approve", "reject"):
        return JsonResponse({"error": "Choose approve or reject."}, status=400)
    remarks = (data.get("remarks") or "").strip()
    # Only a rejection must say why; remarks on an approval are optional.
    if action == "reject" and len(remarks) < MIN_REMARKS:
        return JsonResponse(
            {"error": "Remarks are required to reject a leave."}, status=400
        )

    leave, error = _pending_leave_for(actor, data.get("recordid"))
    if error:
        return error

    status = "approved" if action == "approve" else "rejected"
    now = timezone.now()
    with transaction.atomic():
        # Guarded on status so two clicks (or two approvers) cannot both decide it.
        updated = LeaveModel.objects.filter(pk=leave.pk, status__iexact="pending").update(
            status=status, remarks=remarks[:2000] or None, decided_by=actor, decided_at=now,
        )
        if not updated:
            return JsonResponse({"error": "This leave was decided a moment ago."}, status=409)
        leave.refresh_from_db()
        log_step(leave, status, actor=actor, remarks=remarks)

    notify_leave_decision(leave, action, actor_erp_id=actor)
    return JsonResponse({"message": f"Leave {status}", "leave": {
        "id": leave.pk, "status": leave.status, "remarks": leave.remarks,
        "decided_by": actor, "decided_by_name": employee_label(actor, with_erp=False),
        "decided_at": now.strftime("%Y-%m-%d %H:%M:%S"),
    }})


def _forward_candidates(session, leave, actor):
    """Active officers in the applicant's or the approver's section."""
    rows = session.execute(text("""
        SELECT e.erp_id, e.name, d.title AS designation, g.name AS grade, s.name AS section
        FROM employees e
        LEFT JOIN designations d ON d.id = e.designation_id
        LEFT JOIN grades g ON g.id = e.grade_id
        LEFT JOIN sections s ON s.id = e.section_id
        WHERE e.flag = 1
          AND e.erp_id NOT IN (:applicant, :actor)
          AND e.section_id IN (
                SELECT section_id FROM employees
                WHERE erp_id IN (:applicant, :actor) AND flag = 1
          )
        ORDER BY CASE WHEN g.name LIKE 'G-%' THEN 0 ELSE 1 END, g.name DESC, e.name
    """), {"applicant": leave.erp_id, "actor": actor}).fetchall()
    seen, options = set(), []
    for row in rows:
        if row.erp_id in seen:  # an ERP id can carry two active rows
            continue
        seen.add(row.erp_id)
        options.append({
            "erp_id": row.erp_id, "name": row.name, "designation": row.designation or "",
            "grade": row.grade or "", "section": row.section or "",
        })
    return options


@require_GET
def forward_options(request, leave_id):
    """Who the current approver may forward this leave to."""
    actor, _, refusal = viewer(request)
    if refusal:
        return JsonResponse({"error": refusal}, status=401)
    leave, error = _pending_leave_for(actor, leave_id)
    if error:
        return error
    session = SessionLocal()
    try:
        return JsonResponse({"options": _forward_candidates(session, leave, actor)})
    finally:
        session.close()


@csrf_exempt
@require_POST
def forward(request):
    """Send a pending leave on to another officer in the section."""
    actor, _, refusal = viewer(request)
    if refusal:
        return JsonResponse({"error": refusal}, status=401)
    data = _body(request)
    if data is None:
        return JsonResponse({"error": "The request was not readable."}, status=400)

    leave, error = _pending_leave_for(actor, data.get("recordid"))
    if error:
        return error
    try:
        target = int(data.get("to_erp_id") or 0)
    except (TypeError, ValueError):
        target = 0
    remarks = (data.get("remarks") or "").strip()

    session = SessionLocal()
    try:
        allowed = {o["erp_id"]: o for o in _forward_candidates(session, leave, actor)}
    finally:
        session.close()
    if target not in allowed:
        return JsonResponse(
            {"error": "Choose an officer from the applicant's or your own section."}, status=400
        )

    with transaction.atomic():
        updated = LeaveModel.objects.filter(
            pk=leave.pk, status__iexact="pending", head_erpid=actor
        ).update(head_erpid=target)
        if not updated:
            return JsonResponse({"error": "This leave changed a moment ago."}, status=409)
        leave.refresh_from_db()
        log_step(leave, LeaveActionLog.FORWARDED, actor=actor, from_erp=actor,
                 to_erp=target, remarks=remarks)

    detail = _describe(leave.leave_type, leave.start_date, leave.end_date)
    notify(
        recipient_erp_id=target, category="leave", event="awaiting_approval",
        title="A leave request was forwarded to you",
        message=(f"{employee_label(actor)} forwarded {employee_label(leave.erp_id)}'s "
                 f"{detail} for your approval." + (f" Remarks: {remarks}" if remarks else "")),
        link=ROUTE_MY_LEAVES, related_id=leave.pk, actor_erp_id=actor,
    )
    notify(
        recipient_erp_id=leave.erp_id, category="leave", event="forwarded",
        title="Your leave request was forwarded",
        message=f"{detail} is now with {employee_label(target)} for approval.",
        link=ROUTE_MY_LEAVES, related_id=leave.pk, actor_erp_id=actor,
    )
    return JsonResponse({"message": "Leave forwarded", "leave": {
        "id": leave.pk, "head_erpid": target, "head_name": allowed[target]["name"],
    }})


def _profiles(session, erp_ids):
    erp_ids = sorted({int(e) for e in erp_ids if e})
    if not erp_ids:
        return {}
    rows = session.execute(text("""
        SELECT e.erp_id, e.name, d.title AS designation, g.name AS grade, s.name AS section, e.flag
        FROM employees e
        LEFT JOIN designations d ON d.id = e.designation_id
        LEFT JOIN grades g ON g.id = e.grade_id
        LEFT JOIN sections s ON s.id = e.section_id
        WHERE e.erp_id IN :ids
        ORDER BY e.flag DESC
    """).bindparams(bindparam("ids", expanding=True)), {"ids": erp_ids}).fetchall()
    found = {}
    for row in rows:
        found.setdefault(row.erp_id, {
            "erp_id": row.erp_id, "name": row.name, "designation": row.designation or "",
            "grade": row.grade or "", "section": row.section or "",
        })
    return found


def _same_section(viewer_erp, applicant_erp) -> bool:
    """True when the viewer's section is the applicant's (current employee rows),
    the same rule the Leave Records table uses to list section leaves."""
    session = SessionLocal()
    try:
        return session.execute(
            text("""
                SELECT TOP 1 1 FROM employees v
                INNER JOIN employees a ON a.section_id = v.section_id AND a.flag = 1
                WHERE v.erp_id = :viewer AND a.erp_id = :applicant
            """),
            {"viewer": viewer_erp, "applicant": applicant_erp},
        ).first() is not None
    finally:
        session.close()


def _stamp(value):
    if not value:
        return None
    if timezone.is_aware(value):
        value = timezone.localtime(value)
    return value.strftime("%Y-%m-%d %H:%M:%S")


@require_GET
def timeline(request, leave_id):
    """Where a leave has been and where it is now, step by step."""
    me, is_admin, refusal = viewer(request)
    if refusal:
        return JsonResponse({"error": refusal}, status=401)
    leave = LeaveModel.objects.filter(pk=leave_id).first()
    if leave is None:
        return JsonResponse({"error": "Leave request not found."}, status=404)

    log = list(leave.log.all())
    involved = {leave.erp_id, leave.head_erpid, leave.entry_made_by, leave.decided_by}
    for entry in log:
        involved |= {entry.actor_erp_id, entry.from_erp_id, entry.to_erp_id}
    # Anyone who sees the leave in their Leave Records table may track it: the
    # table lists every leave of the viewer's own section (see
    # get_leave_requests), plus those involving them.
    if not is_admin and me not in involved and not _same_section(me, leave.erp_id):
        return JsonResponse({"error": "You cannot view this leave."}, status=403)

    steps = []
    forwards = [e for e in log if e.action == LeaveActionLog.FORWARDED]
    applied = next((e for e in log if e.action == LeaveActionLog.APPLIED), None)
    first_approver = (
        applied.to_erp_id if applied
        else forwards[0].from_erp_id if forwards
        else leave.head_erpid
    )
    steps.append({
        "action": "applied",
        "actor": (applied.actor_erp_id if applied else None) or leave.entry_made_by or leave.erp_id,
        "to": first_approver,
        "at": _stamp(applied.created_at if applied else leave.created_at),
        "remarks": leave.reason or "",
    })
    # Forwards and administrator edits, in the order they happened.
    for entry in log:
        if entry.action == LeaveActionLog.FORWARDED:
            steps.append({
                "action": "forwarded", "actor": entry.actor_erp_id, "from": entry.from_erp_id,
                "to": entry.to_erp_id, "at": _stamp(entry.created_at), "remarks": entry.remarks or "",
            })
        elif entry.action == "edited":
            steps.append({
                "action": "edited", "actor": entry.actor_erp_id,
                "at": _stamp(entry.created_at), "remarks": entry.remarks or "",
            })

    status = (leave.status or "pending").lower()
    if status == LeaveActionLog.CANCELLED:
        entry = next((e for e in log if e.action == status), None)
        steps.append({
            "action": status,
            "actor": (entry.actor_erp_id if entry else None) or leave.erp_id,
            "at": _stamp(entry.created_at if entry else None),
            "remarks": (entry.remarks if entry else None) or "",
        })
    elif status in ("approved", "rejected"):
        decision = next((e for e in log if e.action == status), None)
        steps.append({
            "action": status,
            "actor": (decision.actor_erp_id if decision else None) or leave.decided_by or leave.head_erpid,
            "at": _stamp(decision.created_at if decision else leave.decided_at),
            "remarks": (decision.remarks if decision else None) or leave.remarks or "",
        })
    else:
        since = forwards[-1].created_at if forwards else (
            applied.created_at if applied else leave.created_at)
        steps.append({"action": "pending", "actor": leave.head_erpid, "since": _stamp(since)})

    session = SessionLocal()
    try:
        people = _profiles(session, [
            erp for step in steps for erp in (step.get("actor"), step.get("from"), step.get("to"))
        ])
    finally:
        session.close()

    def person(erp):
        if not erp:
            return None
        return people.get(int(erp)) or {"erp_id": int(erp), "name": f"ERP {erp}",
                                         "designation": "", "grade": "", "section": ""}

    for step in steps:
        for key in ("actor", "from", "to"):
            if key in step:
                step[key] = person(step[key])

    return JsonResponse({
        "leave": {
            "id": leave.pk, "leave_type": leave.leave_type, "status": status,
            "start_date": leave.start_date.isoformat() if leave.start_date else None,
            "end_date": leave.end_date.isoformat() if leave.end_date else None,
            "applicant": person(leave.erp_id),
        },
        "steps": steps,
        # Leaves applied before tracking began have no forwarding history.
        "complete_history": applied is not None,
    })


@csrf_exempt
@require_POST
def cancel(request):
    """Withdraw a pending leave before the approving officer decides it.

    Open to the employee, to whoever entered it for them, and to the leave
    administrator (ERP 546). A decided leave cannot be cancelled here.
    """
    me, _, refusal = viewer(request)
    if refusal:
        return JsonResponse({"error": refusal}, status=401)
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "The request was not readable."}, status=400)
    leave = LeaveModel.objects.filter(pk=data.get("id")).first()
    if leave is None:
        return JsonResponse({"error": "Leave request not found."}, status=404)
    owners = {int(leave.erp_id or 0), int(leave.entry_made_by or 0)}
    if me not in owners and not is_leave_admin(me):
        return JsonResponse({"error": "Only the employee, or whoever applied for them, can cancel this leave."}, status=403)
    reason = (data.get("reason") or "").strip()
    with transaction.atomic():
        # Conditional update so an approval landing at the same moment wins.
        updated = LeaveModel.objects.filter(pk=leave.pk, status__iexact="pending").update(status=LeaveActionLog.CANCELLED)
        if not updated:
            return JsonResponse({"error": "Only a pending leave can be cancelled; this one has already been decided."}, status=409)
        log_step(leave, LeaveActionLog.CANCELLED, actor=me, remarks=reason or "Cancelled before approval.")
    notify_leave_cancelled(leave, actor_erp_id=me)
    return JsonResponse({"message": "Leave request cancelled.", "id": leave.pk, "status": LeaveActionLog.CANCELLED})
