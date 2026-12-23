from django.urls import path
from . import absence, jamshoro_shifts, manual_entry, my_report, ncc_shifts, rcc_north_shifts, team_report
from .views import AttendanceView

urlpatterns = [
    path('get/', AttendanceView.get),
    path('today/', AttendanceView.todays_attendance),
    path('overview/<int:erpid>/', AttendanceView.attendance_overview),
    path('history/', AttendanceView.attendance_history),
    path('sections/', AttendanceView.attendance_section),
    # Location report: one row per employee at an office, and the office list.
    path('location/', AttendanceView.attendance_location),
    path('locations/', AttendanceView.attendance_locations),
    path('status/', AttendanceView.attendance_status),
    path('individual/', AttendanceView.attendance_individual),
    path('detailed/', AttendanceView.attendance_detailed),
    # Team Level: the signed-in section head's own team (team_report.py).
    path('team-level/', team_report.team_level_report),
    path('total-absent/', AttendanceView.attendance_total_absent),
    # Section-by-day absence counts, and the employees most often absent (absence.py).
    path('detailed-absent-report/', absence.detailed_absent_report),
    path('frequent-absentees/', absence.frequent_absentees),
    path('individual-user/', AttendanceView.attendance_individual_user),
    # My Detailed Attendance Report: the signed-in employee only (from the token).
    path('my-detailed/', my_report.my_detailed_report),
    path('section-monthly/', AttendanceView.attendance_section_monthly),
    path('monthly-summary/', AttendanceView.attendance_monthly_summary),
    path('monthly-employee-days/', AttendanceView.attendance_monthly_employee_days),
    path('get-shifts/', AttendanceView.getshifts),
    path('shift-details/', AttendanceView.shift_details),
    path('shift-history/', AttendanceView.shift_history),
    # RCC(S) Jamshoro control room: duties against the monthly Shift Duty Roster.
    path('jamshoro-shift-report/', jamshoro_shifts.jamshoro_shift_report),
    # NCC Attendance: NCC shift staff against the Revised Shift Schedule (ncc_shifts.py).
    path('ncc-attendance/', ncc_shifts.ncc_attendance_report),
    # RCC (North) Shift Attendance: RCC(N) control room against its Shift Duty Roster.
    path('rcc-north-attendance/', rcc_north_shifts.rcc_north_attendance_report),
    path('current_attendance/', AttendanceView.current_attendance),
    path('my-today/', AttendanceView.my_attendance_today),
    path('shift_add/', AttendanceView.shift_add),
    path('shift_update/', AttendanceView.shift_update),
    # Update Attendance: insert or correct one employee's day (administrators).
    path('manual-entry/', manual_entry.manual_entry_day),
    path('manual-entry/save/', manual_entry.manual_entry_save),
]
