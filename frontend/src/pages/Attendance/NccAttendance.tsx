import ShiftScheduleReport, { ShiftReportConfig } from "./ShiftScheduleReport";

/**
 * NCC Attendance: NCC shift staff (System Operation) against the Revised
 * Shift Schedule of NCC (Office Order /DPC dated 29-06-2026).
 * Schedule and members: backend/attendance/ncc_shifts.py.
 */
const NCC: ShiftReportConfig = {
  title: "NCC Attendance",
  heading: "NCC shift attendance",
  endpoint: "/attendance/ncc-attendance/",
  description:
    "NCC shift staff measured against the Revised Shift Schedule of NCC (Office Order /DPC dated 29-06-2026): Morning 07:00-14:00, Evening 14:00-21:00, Night 21:00-07:00 (from the evening before the date). Late In = check-in more than 30 minutes after the shift start; Early Out = check-out before the shift end. Punches on a rest day, or on another shift, are listed as extra duty.",
  printTitle: "NCC Attendance - Shift Schedule of NCC, System Operation",
  timings: { Morning: "07:00 - 14:00", Evening: "14:00 - 21:00", Night: "21:00 - 07:00" },
  id: "ncc-attendance",
};

export default function NccAttendance() {
  return <ShiftScheduleReport config={NCC} />;
}
