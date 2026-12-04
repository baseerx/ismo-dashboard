"""Every application, job by job, in one Excel workbook.

Sheets:
  Jobs            one row per vacancy with its applicant count
  Applications    one row per application, grouped by job, with every field
                  of the form exactly as submitted (sections 1, 2, 5, 6 and
                  the declaration), plus short Education / Experience lists
  Education       one row per qualification      } each row carries the job,
  Experience      one row per position held      } the application reference
  Certifications  one row per certification      } and the applicant, so a
  Trainings       one row per training           } filter on any of them works
  Record Changes  prefilled fields the applicant changed from the HR record

The same filters as the report list apply, so the file holds exactly the
applications on screen.
"""
import io
import re
from datetime import date, datetime

from django.http import FileResponse, JsonResponse
from django.views.decorators.http import require_GET
# openpyxl is imported softly: if a server is missing it, only this export
# fails (with a message saying so) instead of the whole backend refusing to
# start, which is what an import error here would otherwise do.
try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    OPENPYXL_MISSING = None
except ImportError as missing:  # pragma: no cover - depends on the server
    OPENPYXL_MISSING = str(missing)

from .form_text import ACK_DATA_ACCURACY, ACK_MANAGER_NOTIFIED
from .reports_permissions import require_applications_viewer
from .reports_views import (
    FilterError,
    _apply_filters,
    _base_queryset,
    _total_experience,
    record_changes,
)

# Characters Excel refuses inside a cell (control characters).
_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_MAX_CELL = 32000

if not OPENPYXL_MISSING:
    HEADER_FILL = PatternFill("solid", fgColor="1F3864")
    HEADER_FONT = Font(bold=True, color="FFFFFF")
    # Alternating band per job, so where one job's applicants end is visible.
    BAND_FILLS = (PatternFill("solid", fgColor="EEF3FB"), PatternFill(fill_type=None))
    THIN = Side(style="thin", color="D0D5DD")
    BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
    WRAP = Alignment(wrap_text=True, vertical="top")


def _job(application):
    return application.vacancy_position_title or application.target_job_req.title


def _yes(value):
    return "Yes" if value else "No"


def _clean(value):
    """A value Excel will store as typed: text stays text (never a formula)."""
    if value is None:
        return ""
    if isinstance(value, (bool,)):
        return _yes(value)
    if isinstance(value, (int, float, date, datetime)):
        return value
    text = _ILLEGAL.sub("", str(value))
    return text[:_MAX_CELL]


def _sheet(workbook, title, columns, rows, band_key=None, first=False):
    """columns: [(header, width)], rows: [[values]]; band_key(row) groups rows."""
    sheet = workbook.active if first else workbook.create_sheet()
    sheet.title = title
    for index, (header, width) in enumerate(columns, start=1):
        cell = sheet.cell(row=1, column=index, value=header)
        cell.fill, cell.font, cell.border = HEADER_FILL, HEADER_FONT, BORDER
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        sheet.column_dimensions[get_column_letter(index)].width = width

    band, last_key = 0, object()
    for row_index, values in enumerate(rows, start=2):
        if band_key is not None:
            key = band_key(values)
            if key != last_key:
                band, last_key = band + 1, key
        fill = BAND_FILLS[band % 2]
        for col_index, value in enumerate(values, start=1):
            value = _clean(value)
            cell = sheet.cell(row=row_index, column=col_index, value=value)
            if isinstance(value, str):
                cell.data_type = "s"  # "=..." typed by an applicant stays text
            elif isinstance(value, datetime):
                cell.number_format = "dd-mmm-yyyy hh:mm"
            elif isinstance(value, date):
                cell.number_format = "dd-mmm-yyyy"
            cell.alignment, cell.border = WRAP, BORDER
            if fill.fill_type:
                cell.fill = fill

    sheet.freeze_panes = "C2" if len(columns) > 2 else "A2"
    if rows:
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{len(rows) + 1}"
    return sheet


def build_workbook(applications) -> bytes:
    applications = sorted(
        applications,
        key=lambda a: (_job(a).lower(), a.target_job_req_id, (a.full_name or "").lower(), a.id),
    )
    workbook = Workbook()

    # ---- Jobs -----------------------------------------------------------------
    jobs = {}
    for a in applications:
        job = jobs.setdefault(a.target_job_req_id, {"app": a, "count": 0})
        job["count"] += 1
    _sheet(
        workbook, "Jobs",
        [("Job Requisition / Opening", 42), ("Advertisement / Reference No.", 24), ("Grade", 10),
         ("Department / Function", 28), ("Date of Advertisement", 16), ("Closing Date", 14),
         ("Applicants", 12)],
        [[_job(j["app"]), j["app"].vacancy_reference_no, j["app"].vacancy_grade,
          j["app"].vacancy_department, j["app"].vacancy_advertisement_date,
          j["app"].vacancy_closing_date, j["count"]] for j in jobs.values()]
        + [["Total", "", "", "", None, None, len(applications)]],
        first=True,
    )

    # ---- Applications -------------------------------------------------------
    app_columns = [
        ("Job Requisition / Opening", 34), ("Application Reference No.", 22),
        ("Employee Full Name", 26), ("Employee ID", 11), ("Submitted On", 17),
        ("Status", 14), ("HR Verification", 18),
        # 1. target position
        ("Advertisement / Reference No.", 20), ("Grade", 9), ("Department / Function", 22),
        ("Date of Advertisement", 14), ("Closing Date", 13),
        # internal validation
        ("Current Department", 22), ("Current Position Title", 24), ("Current Grade", 10),
        ("Current Supervisor ERP ID", 12), ("Current Supervisor Name", 22),
        ("Date of Joining ISMO", 14), ("Date of Joining Current Position", 15),
        ("Date of Appointment to Current Grade", 15), ("Total Service in ISMO", 16),
        ("Total Relevant Experience", 14),
        # 2. personal & contact
        ("Contact Phone Number", 15), ("Corporate Email Address", 28),
        ("Personal Email Address", 26), ("Internal Communication Channel", 16),
        ("Father's / Husband's Name", 22), ("CNIC No.", 17), ("Date of Birth", 13),
        ("Gender", 9), ("Current Office / Location", 20), ("Emergency Contact No.", 15),
        # 3 / 4 at a glance (full rows on their own sheets)
        ("Education", 50), ("Professional Experience", 60), ("Total Professional Experience", 16),
        # 5. skills & certifications
        ("Core Technical Skills", 40), ("Soft Skills / Leadership Capabilities", 40),
        ("Certifications", 40), ("Trainings", 40),
        # 6. statement of purpose & acknowledgements
        ("Why are you applying for this position?", 80),
        (ACK_MANAGER_NOTIFIED, 16), (ACK_DATA_ACCURACY, 16),
        # declaration
        ("Declaration Accepted", 12), ("Applicant Signature", 22),
        ("Changed from Employee Record", 40),
    ]
    app_rows, edu_rows, exp_rows, cert_rows, train_rows, change_rows = [], [], [], [], [], []
    for a in applications:
        job, ref, name = _job(a), a.application_reference_no or "", a.full_name
        tag = [job, ref, name, a.emp_id]
        education = list(a.education.all())
        experience = list(a.experience.all())
        certifications = list(a.certifications.all())
        trainings = list(a.trainings.all())
        changes = record_changes(a)
        as_of = a.created_at.date() if a.created_at else date.today()

        app_rows.append(tag + [
            a.created_at, a.status, a.hr_verification_status,
            a.vacancy_reference_no, a.vacancy_grade, a.vacancy_department,
            a.vacancy_advertisement_date, a.vacancy_closing_date,
            a.department_function, a.current_designation, a.current_grade,
            a.current_supervisor_erp_id, a.current_supervisor_name,
            a.date_of_joining_ismo, a.date_of_joining_current_position,
            a.date_of_appointment_to_current_grade, a.total_service_ismo,
            a.total_relevant_experience,
            a.mobile_no, a.official_email, a.personal_email, a.preferred_contact_method,
            a.father_or_husband_name, a.cnic, a.date_of_birth, a.gender,
            a.current_office_location, a.emergency_contact_no,
            "\n".join(
                f"{i}. {e.degree_qualification} ({e.major_field_of_study}) - "
                f"{e.institution_university}, {e.country}, {e.year_of_completion}, {e.cgpa_division}"
                for i, e in enumerate(education, start=1)
            ),
            "\n".join(
                f"{i}. {x.designation} - {x.organization_employer}"
                f"{f' ({x.grade})' if x.grade else ''}, "
                f"{x.from_date:%b %Y} to {'Present' if x.is_current else (f'{x.to_date:%b %Y}' if x.to_date else '-')}"
                f"{f', {x.duration}' if x.duration else ''}"
                for i, x in enumerate(experience, start=1)
            ),
            _total_experience(experience, as_of) if experience else "",
            ", ".join(a.technical_skills), ", ".join(a.soft_skills),
            "\n".join(f"{i}. {c.certification_membership} - {c.certifying_body}"
                      for i, c in enumerate(certifications, start=1)),
            "\n".join(f"{i}. {t.training_title} - {t.training_provider}"
                      for i, t in enumerate(trainings, start=1)),
            a.application_rationale_sop,
            _yes(a.ack_manager_notified_bool), _yes(a.ack_data_accuracy_bool),
            _yes(a.declaration_accepted), a.applicant_signature,
            "\n".join(f"{c['label']}: {c['record']} -> {c['submitted']}" for c in changes),
        ])
        for i, e in enumerate(education, start=1):
            edu_rows.append(tag + [i, e.degree_qualification, e.major_field_of_study,
                                   e.institution_university, e.country, e.year_of_completion,
                                   e.cgpa_division])
        for i, x in enumerate(experience, start=1):
            exp_rows.append(tag + [i, x.designation, x.organization_employer, x.grade,
                                   x.from_date, None if x.is_current else x.to_date,
                                   _yes(x.is_current), x.duration,
                                   x.key_responsibilities, x.key_achievements])
        for i, c in enumerate(certifications, start=1):
            cert_rows.append(tag + [i, c.certification_membership, c.certifying_body,
                                    c.date_obtained, c.expiry_date, c.registration_no])
        for i, t in enumerate(trainings, start=1):
            train_rows.append(tag + [i, t.training_title, t.training_provider, t.duration,
                                     t.date_or_year, _yes(t.relevant_to_position)])
        for c in changes:
            change_rows.append(tag + [c["label"], c["record"], c["submitted"]])

    by_job = lambda row: (row[0], row[1])  # noqa: E731 - band per application
    by_job_only = lambda row: row[0]  # noqa: E731
    _sheet(workbook, "Applications", app_columns, app_rows, band_key=by_job_only)

    tag_cols = [("Job Requisition / Opening", 32), ("Application Reference No.", 22),
                ("Employee Full Name", 24), ("Employee ID", 11)]
    _sheet(workbook, "Education", tag_cols + [
        ("#", 5), ("Degree / Certificate Earned", 30), ("Major / Field of Study", 26),
        ("Institution / University", 32), ("Country", 12), ("Graduation Year", 11),
        ("CGPA / Percentage / Grade", 14)], edu_rows, band_key=by_job)
    _sheet(workbook, "Experience", tag_cols + [
        ("#", 5), ("Job Position Title", 32), ("Organization / Company", 30), ("Grade", 9),
        ("Start Date", 13), ("End Date", 13), ("Present Role", 9), ("Duration", 16),
        ("Key Responsibilities & Roles", 80), ("Key Achievements & Projects", 70)],
        exp_rows, band_key=by_job)
    _sheet(workbook, "Certifications", tag_cols + [
        ("#", 5), ("Certification / Membership", 32), ("Certifying / Professional Body", 30),
        ("Date Obtained", 13), ("Expiry Date", 13), ("Registration / Membership No.", 22)],
        cert_rows, band_key=by_job)
    _sheet(workbook, "Trainings", tag_cols + [
        ("#", 5), ("Training / Course Title", 40), ("Training Provider / Institute", 32),
        ("Duration", 14), ("Date / Year", 12), ("Relevant to Position", 11)],
        train_rows, band_key=by_job)
    _sheet(workbook, "Record Changes", tag_cols + [
        ("Field", 24), ("Employee Record", 30), ("Submitted", 30)],
        change_rows, band_key=by_job)

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


@require_GET
def applications_excel(request):
    _, refusal = require_applications_viewer(request)
    if refusal:
        return JsonResponse({"error": refusal}, status=403)
    if OPENPYXL_MISSING:
        return JsonResponse(
            {"error": "Excel export is not installed on the server "
                      "(run: pip install openpyxl==3.1.5, then restart the backend)."},
            status=503,
        )
    try:
        queryset = _apply_filters(request, _base_queryset())
    except FilterError as problem:
        return JsonResponse({"error": str(problem)}, status=400)

    applications = list(queryset)
    if not applications:
        return JsonResponse({"error": "No applications match the current filters"}, status=404)

    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    return FileResponse(
        io.BytesIO(build_workbook(applications)),
        as_attachment=True,
        filename=f"job_applications_by_job_{stamp}.xlsx",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
