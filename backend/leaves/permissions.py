"""Who may apply for whom, and who administers leave.

- The leave administrator (LEAVE_ADMIN_ERP_IDS: Baseer Khan, ERP 546,
  baxeerkhan@gmail.com) may apply leave and official work for any active
  employee - e.g. for employees without a login who ask him to - and has the
  All Leaves Report.
- Everyone else may apply for themselves and for colleagues in their own
  section only. The approver must be in the applicant's section as well
  (leaves.views.approver_refusal).

Used by the leave and official-work apply endpoints, and mirrored on the
Apply Leave / Official Work pages so the employee dropdown only offers who the
server will accept.
"""
from sqlalchemy import text

from db import SessionLocal

LEAVE_ADMIN_ERP_IDS = {546}


def is_leave_admin(erp_id) -> bool:
    try:
        return int(erp_id or 0) in LEAVE_ADMIN_ERP_IDS
    except (TypeError, ValueError):
        return False


def applicant_refusal(maker_erp_id, applicant_erp_id):
    """Why the signed-in user may not apply for this employee, or None."""
    try:
        maker, applicant = int(maker_erp_id or 0), int(applicant_erp_id or 0)
    except (TypeError, ValueError):
        return "Choose the employee."
    if applicant <= 0:
        return "Choose the employee."
    if is_leave_admin(maker) or maker == applicant:
        return None
    session = SessionLocal()
    try:
        row = session.execute(text("""
            SELECT
                (SELECT TOP 1 section_id FROM employees WHERE erp_id = :maker AND flag = 1) AS maker_section,
                (SELECT TOP 1 section_id FROM employees WHERE erp_id = :applicant AND flag = 1) AS applicant_section
        """), {"maker": maker, "applicant": applicant}).first()
    finally:
        session.close()
    if row is not None and row.maker_section is not None and row.maker_section == row.applicant_section:
        return None
    return ("You can apply only for employees of your own section. "
            "For anyone else, ask the leave administrator (ERP 546).")
