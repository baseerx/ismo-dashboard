"""RCC (North) Shift Attendance: the control room officers and staff of RCC(N)
ISMO Islamabad, measured against their monthly Shift Duty Roster instead of
office hours.

Source: "Shift Duty Roster of Control Room Officers & Staff RCC(N) ISMO
Islamabad", issued monthly by Director (System Operations-RCC(N)). It splits
the staff into four shifts, A, B, C and D; every date has one shift on
Morning, one on Evening, one on Night and one at Rest. Duty timings, as
printed on the roster:

    Morning  0730 Hrs to 1400 Hrs
    Evening  1400 Hrs to 2100 Hrs
    Night    2100 Hrs to 0730 Hrs (from the evening before the date)

Adding a month: copy each shift's letters (M, E, N or R, one per date) from
the roster's MORNING / EVENING / NIGHT / REST rows into ROSTERS below. Each
member is keyed by ERP ID, so names and designations come from the employees
table; `role` is the designation printed on the roster.

Matching, statuses and extra duty: see shift_schedule.py (shared with the NCC
Attendance report).
"""

from datetime import time

from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from db import SessionLocal
from jobs.permissions import _has_menu_right

from .shift_schedule import EVENING, MORNING, NIGHT, Member, ShiftSchedule, load

PAGE_URI = "/attendance/rcc-north-attendance"

SHIFT_TIMES = {
    MORNING: (time(7, 30), time(14, 0)),
    EVENING: (time(14, 0), time(21, 0)),
    NIGHT: (time(21, 0), time(7, 30)),   # from the evening before, to the date's morning
}

SS = "Shift Supervisor"
SE = "Shift Engineer"
JE = "Junior Executive"
STS = "Senior Technical Staff"
JTS = "Junior Technical Staff"

# ---------------------------------------------------------------------------
# Shift members (Shift Duty Roster RCC(N), December 2026)
# ---------------------------------------------------------------------------

MEMBERS = {
    "A": (
        Member(577, "Mr. Muhammad Nouman", SS, "0331-7333223"),
        Member(594, "Mr. Muhammad Afnan", SE, "0337-9928635"),
        Member(991, "Mr. Wajeeh Uddin", JE, "0333-5711432"),
        Member(642, "Mr. Muhammad Asif", STS, "0344-5605304"),
        Member(716, "Mr. Muhammad Bilal", JTS, "0332-5448061"),
    ),
    "B": (
        Member(593, "Mr. Jatish Kumar", SS, "0343-9626253"),
        Member(589, "Mr. Muhammad Shehzad", SE, "0337-9928632"),
        Member(998, "Mr. Muhammad Hamza", JE, "0304-3115455"),
        Member(997, "Mr. Muhammad Shehrayar", JE, "0322-8363445"),
        Member(618, "Mr. Muhammad Mustafa", STS, "0333-5880748"),
        Member(633, "Mr. Muhammad Yaseen", STS, "0345-5438366"),
    ),
    "C": (
        Member(591, "Mr. Muhammad Sadiq", SS, "0342-3338085"),
        Member(576, "Mr. Syed Ahmed Ali", SE, "0302-5007278"),
        Member(1028, "Mr. Osama Waheed", JE, "0306-9419982"),
        Member(1017, "Mr. Muhammad Usman", JE, "0348-0112831"),
        Member(620, "Mr. Muhammad Sami", STS, "0323-9320221"),
        Member(641, "Mr. Shahab Uddin", STS, "0315-4212311"),
    ),
    "D": (
        Member(569, "Mr. Zeeshan Ali", SS, "0346-9857820"),
        Member(519, "Mr. Manzoor Afzal", SE, "0333-5088862"),
        Member(989, "Mr. Husnain Abid", JE, "0334-0813832"),
        Member(1003, "Mr. Muhammad Anas", JE, "0335-4883201"),
        Member(624, "Mr. Fazil Shah", STS, "0336-5381161"),
    ),
}

# One letter per date from the 1st: M(orning), E(vening), N(ight), R(est).
ROSTERS = {
    #           dates 1........10........20........30.
    (2026, 12): {"A": "RRRREEEEMMMMNNNNRRRREEEEMMMMNNN",
                 "B": "EEEEMMMMNNNNRRRREEEEMMMMNNNNRRR",
                 "C": "MMMMNNNNRRRREEEEMMMMNNNNRRRREEE",
                 "D": "NNNNRRRREEEEMMMMNNNNRRRREEEEMMM"},
}

SCHEDULE = ShiftSchedule("RCC (North) Shift Attendance", MEMBERS, ROSTERS, SHIFT_TIMES)

duties_on = SCHEDULE.duties_on
build_report = SCHEDULE.build_report
shift_overview = SCHEDULE.shift_overview
_load = load


@csrf_exempt
@require_POST
def rcc_north_attendance_report(request):
    """Rostered RCC(N) shift duties with check-in / check-out against the shift
    times, a per-employee summary and a per-shift overview."""
    return SCHEDULE.respond(request, _has_menu_right, SessionLocal, _load, PAGE_URI,
                            "Shift Duty Roster of Control Room Officers & Staff RCC(N) ISMO Islamabad")
