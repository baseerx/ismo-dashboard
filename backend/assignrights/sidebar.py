"""The menu the sidebar shows a signed-in user: what Assign Rights has granted
them, page for page, with two pages decided by rule instead of by right.

Internal Recruitment Portal > Job Application follows the vacancies:
  - while at least one vacancy is open and its closing date has not passed,
    every active employee except internees sees it;
  - once every closing date has passed (or nothing is open), only admins
    (superusers) see it.
Whether it was assigned in Assign Rights makes no difference either way. The
job application endpoints apply the same closing dates and refuse internees
(see jobs/views.py and jobs/applicant.py).

The All Leaves Report is for the leave administrator alone.
"""
from datetime import date

from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from sqlalchemy import text

from db import SessionLocal
from jobs.applicant import APPLICATION_URI, internee_auth_user
from jobs.models import JobRequisition
from jobs.permissions import identity_from_request
from leaves.admin_report import LEAVE_ADMIN_URI, is_leave_admin


def vacancies_open() -> bool:
    """True while any vacancy can still be applied for (closing date today or later)."""
    return (
        JobRequisition.objects.filter(is_open=True)
        .filter(Q(closing_date__isnull=True) | Q(closing_date__gte=date.today()))
        .exists()
    )


def _shows_job_application(session, user_id) -> bool:
    """Whether this user gets the Job Application page right now."""
    user = session.execute(
        text("SELECT is_active, is_superuser FROM auth_user WHERE id = :id"), {"id": user_id}
    ).first()
    if not user or not user.is_active:
        return False
    if user.is_superuser:
        return True
    if internee_auth_user(session, user_id) or not vacancies_open():
        return False
    # An employee: an account linked to an active employee record.
    return session.execute(
        text("""
            SELECT TOP 1 1 FROM profiles p
            INNER JOIN employees e ON e.erp_id = p.erpid AND e.flag = 1
            WHERE p.authid = :id
        """),
        {"id": user_id},
    ).first() is not None


def _withheld(session, user_id) -> set:
    """Page addresses this user is not shown, whatever is assigned."""
    withheld = set()
    if not _shows_job_application(session, user_id):
        withheld.add(APPLICATION_URI)
    # The All Leaves Report (edit / delete any leave) is for the leave
    # administrator alone, even if the page is assigned to someone else.
    erp_ids = session.execute(
        text("SELECT erpid FROM profiles WHERE authid = :id"), {"id": user_id}
    ).scalars().all()
    if not any(is_leave_admin(erp) for erp in erp_ids):
        withheld.add(LEAVE_ADMIN_URI)
    return withheld


def _job_application_entry(session):
    """The sidebar row for Job Application, for users given it by rule."""
    row = session.execute(
        text("""
            SELECT TOP 1 s.id, m.name AS mainmenu, s.sub_menu AS submenu, s.uri
            FROM sub_menu s INNER JOIN main_menu m ON m.id = s.main_menu
            WHERE s.uri = :uri
        """),
        {"uri": APPLICATION_URI},
    ).first()
    if not row:
        return None
    # Negative id: not an assign_rights row.
    return {"id": -row.id, "mainmenu": row.mainmenu, "submenu": row.submenu, "uri": row.uri}


@require_GET
def my_pages(request):
    """The page addresses the signed-in user may open, for the frontend's
    route guard. The user comes from the sign-in token rather than an id in
    the URL, so one user cannot ask for another's pages."""
    identity, refusal = identity_from_request(request)
    if refusal:
        return JsonResponse({"error": refusal}, status=401)
    user_id = identity.get("user_id")
    if not user_id:
        return JsonResponse({"error": "Sign in again to continue."}, status=401)

    session = SessionLocal()
    try:
        rows = session.execute(
            text("""
                SELECT DISTINCT s.uri
                FROM assign_rights a
                INNER JOIN sub_menu s ON a.sub_menu = s.id
                INNER JOIN auth_user u ON u.id = a.user_id AND u.is_active = 1
                WHERE a.user_id = :id
            """),
            {"id": user_id},
        ).fetchall()
        withheld = _withheld(session, user_id)
        uris = [row.uri for row in rows if row.uri and row.uri not in withheld]
        if APPLICATION_URI not in withheld and APPLICATION_URI not in uris:
            uris.append(APPLICATION_URI)
        return JsonResponse({"uris": uris}, status=200)
    except Exception as error:
        return JsonResponse({"error": str(error)}, status=500)
    finally:
        session.close()


@require_GET
def sidebar_menu(request, id):
    session = SessionLocal()
    try:
        granted = session.execute(
            text("""
                SELECT a.id, m.name AS mainmenu, s.sub_menu AS submenu, s.uri
                FROM assign_rights a
                INNER JOIN main_menu m ON a.main_menu = m.id
                INNER JOIN sub_menu s ON a.sub_menu = s.id
                WHERE a.user_id = :id
            """),
            {"id": id},
        ).fetchall()
        withheld = _withheld(session, id)

        menu = [
            {"id": row.id, "mainmenu": row.mainmenu, "submenu": row.submenu, "uri": row.uri}
            for row in granted
            if row.uri not in withheld
        ]
        if APPLICATION_URI not in withheld and all(item["uri"] != APPLICATION_URI for item in menu):
            entry = _job_application_entry(session)
            if entry:
                menu.append(entry)
        return JsonResponse(menu, safe=False, status=200)
    except Exception as error:
        return JsonResponse({"error": str(error)}, status=500)
    finally:
        session.close()
