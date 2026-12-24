import PageBreadcrumb from "../../components/common/PageBreadCrumb";
import ComponentCard from "../../components/common/ComponentCard";
import PageMeta from "../../components/common/PageMeta";
import EnhancedDataTable from "../../components/tables/DataTables/DataTableOne";
import DateField from "../../components/form/DateField";
import Label from "../../components/form/Label";
import Select from "../../components/form/Select";
import axios from "../../api/axios";
import { useEffect, useState } from "react";
import moment from "moment";
import { ColumnDef } from "@tanstack/react-table";
import { biometricLabel, exportFrequentAbsenteesExcel, exportFrequentAbsenteesPdf } from "./frequentAbsenteesExport";

/**
 * Frequent Absentees: employees with unexplained absences in a date range,
 * most absent first, for HR to see who is not marking attendance.
 *
 * Worked out on the server (attendance/absence.py) with the same day rules as
 * the Section report:
 * - Working days come from the calendar: weekdays that are not public holidays.
 * - Absent = a working day with no punch at all and no approved leave or
 *   official work.
 * - Attendance % = (Present + Official Work) / (Working Days - Leave).
 * - Today is left out until it is over.
 */

// Kept in step with SECTION_REPORT_MAX_DAYS in attendance/views.py.
const MAX_DAYS = 93;

export type Row = {
  erp_id: number;
  name: string;
  designation: string;
  grade: string;
  section: string;
  working_days: number;
  present_days: number;
  leave_days: number;
  official_days: number;
  /** Working days with a leave / official work application awaiting approval. */
  pending_days: number;
  absent_days: number;
  absence_percentage: number;
  attendance_percentage: number | null;
  longest_absent_streak: number;
  absent_around_weekend: number;
  missing_checkin: number;
  missing_checkout: number;
  late_days: number;
  off_days_worked: number;
  last_attendance: string | null;
  absent_dates: string[];
  /** Any punch ever recorded on a device against this employee's biometric ID. */
  biometric_registered: boolean;
};

type Result = {
  counted_to: string;
  working_days: number;
  employees_checked: number;
  biometric_counts?: { registered: number; unregistered: number };
  rows: Row[];
};

const yesterday = () => moment().subtract(1, "day").format("YYYY-MM-DD");

const absenceTone = (value: number) =>
  value >= 50
    ? "bg-error-50 text-error-600 dark:bg-error-500/15 dark:text-error-500"
    : value >= 20
    ? "bg-warning-50 text-warning-600 dark:bg-warning-500/15 dark:text-warning-500"
    : "bg-gray-100 text-gray-600 dark:bg-white/5 dark:text-gray-400";

const shortDate = (value: string) => moment(value).format("DD MMM");

const BIOMETRIC = [
  { value: "all", label: "All employees" },
  { value: "registered", label: "Registered on biometric" },
  { value: "unregistered", label: "Not registered on biometric" },
];

const THRESHOLDS = [1, 2, 3, 5, 10].map((n) => ({
  value: String(n),
  label: `${n} or more absent day${n === 1 ? "" : "s"}`,
}));

export default function FrequentAbsentees() {
  const [fromDate, setFromDate] = useState(moment().subtract(1, "day").startOf("month").format("YYYY-MM-DD"));
  const [toDate, setToDate] = useState(yesterday());
  const [section, setSection] = useState("all");
  const [minAbsent, setMinAbsent] = useState("3");
  const [biometric, setBiometric] = useState("all");
  const [sections, setSections] = useState<{ value: string; label: string }[]>([]);
  const [result, setResult] = useState<Result | null>(null);
  const [loading, setLoading] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    axios
      .get("/sections/get/")
      .then((response) =>
        setSections([
          { value: "all", label: "All sections" },
          ...(Array.isArray(response.data) ? response.data : []).map((item: any) => ({
            value: String(item.id),
            label: item.name,
          })),
        ])
      )
      .catch(() => setSections([{ value: "all", label: "All sections" }]));
  }, []);

  useEffect(() => {
    if (!fromDate || !toDate) return;
    if (toDate < fromDate) {
      setProblem("The To date is before the From date");
      setResult(null);
      return;
    }
    if (moment(toDate).diff(moment(fromDate), "days") + 1 > MAX_DAYS) {
      setProblem(`Choose a range of at most ${MAX_DAYS} days`);
      setResult(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    const token = localStorage.getItem("token");
    axios
      .post(
        "/attendance/frequent-absentees/",
        { fromdate: fromDate, todate: toDate, section, min_absent: Number(minAbsent), biometric },
        { headers: token ? { Authorization: `Bearer ${token}` } : undefined }
      )
      .then((response) => {
        if (cancelled) return;
        setResult(response.data);
        setProblem(null);
      })
      .catch((error) => {
        if (cancelled) return;
        setResult(null);
        setProblem(error?.response?.data?.error ?? "The report could not be loaded");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [fromDate, toDate, section, minAbsent, biometric]);

  const rows = result?.rows ?? [];
  const neverMarked = rows.filter((row) => row.present_days === 0 && row.official_days === 0).length;

  const columns: ColumnDef<Row>[] = [
    { accessorKey: "erp_id", header: "ERP ID" },
    { accessorKey: "name", header: "Name" },
    { accessorKey: "designation", header: "Designation" },
    { accessorKey: "grade", header: "Grade" },
    { accessorKey: "section", header: "Section" },
    {
      accessorKey: "biometric_registered",
      header: "Biometric",
      cell: ({ getValue }) =>
        getValue<boolean>() ? (
          <span className="inline-flex whitespace-nowrap rounded-full bg-success-50 px-3 py-1 text-xs font-medium text-success-600 dark:bg-success-500/15 dark:text-success-500">
            Registered
          </span>
        ) : (
          <span className="inline-flex whitespace-nowrap rounded-full bg-gray-100 px-3 py-1 text-xs font-medium text-gray-700 dark:bg-white/5 dark:text-gray-300">
            Not registered
          </span>
        ),
    },
    { accessorKey: "working_days", header: "Working Days" },
    { accessorKey: "present_days", header: "Present" },
    { accessorKey: "leave_days", header: "Approved Leave" },
    { accessorKey: "official_days", header: "Official Work" },
    { accessorKey: "pending_days", header: "Leave Pending" },
    {
      accessorKey: "absent_days",
      header: "Absent (Unexplained)",
      cell: ({ getValue }) => (
        <span className="inline-flex items-center justify-center rounded-full bg-error-50 px-4 py-1 font-semibold text-error-600 dark:bg-error-500/15 dark:text-error-500">
          {getValue<number>()}
        </span>
      ),
    },
    {
      accessorKey: "absence_percentage",
      header: "Absence %",
      cell: ({ getValue }) => {
        const value = getValue<number>();
        return (
          <span className={`inline-flex items-center justify-center rounded-full px-3 py-1 font-semibold ${absenceTone(value)}`}>
            {value.toFixed(1)}%
          </span>
        );
      },
    },
    {
      accessorKey: "attendance_percentage",
      header: "Attendance %",
      cell: ({ getValue }) => {
        const value = getValue<number | null>();
        return value == null ? "-" : `${value.toFixed(1)}%`;
      },
    },
    { accessorKey: "longest_absent_streak", header: "Longest Absent Streak (days)" },
    { accessorKey: "absent_around_weekend", header: "Absent on Mon / Fri" },
    { accessorKey: "missing_checkin", header: "Missing Check-in" },
    { accessorKey: "missing_checkout", header: "Missing Check-out" },
    { accessorKey: "late_days", header: "Late Arrivals" },
    { accessorKey: "off_days_worked", header: "Weekend / Holiday Days Worked" },
    {
      accessorKey: "last_attendance",
      header: "Last Attendance",
      cell: ({ getValue }) => {
        const value = getValue<string | null>();
        return value ? moment(value).format("DD-MM-YYYY") : <span className="text-error-500">None in range</span>;
      },
    },
    {
      accessorKey: "absent_dates",
      header: "Absent Dates",
      enableSorting: false,
      cell: ({ getValue }) => (
        <div className="max-w-72 text-xs leading-snug text-gray-500 dark:text-gray-400">
          {getValue<string[]>().map(shortDate).join(", ")}
        </div>
      ),
    },
  ];

  const sectionLabel = sections.find((s) => s.value === section)?.label ?? "All sections";
  const periodLabel = `${moment(fromDate).format("DD MMM YYYY")} to ${moment(result?.counted_to ?? toDate).format(
    "DD MMM YYYY"
  )}`;
  const criteria = `${periodLabel} (${result?.working_days ?? "-"} working days)  |  ${sectionLabel}  |  ${minAbsent} or more absent days  |  ${
    BIOMETRIC.find((b) => b.value === biometric)?.label ?? "All employees"
  }`;
  const fileStem = `Frequent_Absentees_${fromDate}_to_${result?.counted_to ?? toDate}`;
  const exportMeta = () => ({
    criteria,
    fileStem,
    workingDays: result?.working_days ?? null,
    employeesChecked: result?.employees_checked ?? null,
  });
  const exportPdf = (list: Row[]) => exportFrequentAbsenteesPdf(list, exportMeta());
  const exportExcel = (list: Row[]) => exportFrequentAbsenteesExcel(list, exportMeta());

  const tiles = [
    { label: "Working days in range", value: result?.working_days ?? "-" },
    { label: "Employees checked", value: result?.employees_checked ?? "-" },
    { label: "Employees listed", value: result ? rows.length : "-" },
    { label: "No attendance at all in range", value: result ? neverMarked : "-" },
    {
      label: "Registered / not registered on biometric (checked)",
      value: result?.biometric_counts
        ? `${result.biometric_counts.registered} / ${result.biometric_counts.unregistered}`
        : "-",
    },
  ];

  return (
    <>
      <PageMeta
        title="ISMO - Frequent Absentees Report"
        description="ISMO Admin Dashboard - employees frequently absent in a date range"
      />
      <PageBreadcrumb pageTitle="Frequent Absentees Report" />
      <div className="space-y-6">
        <ComponentCard
          title={`Frequent Absentees - ${moment(fromDate).format("DD MMM YYYY")} to ${moment(
            result?.counted_to ?? toDate
          ).format("DD MMM YYYY")}`}
          desc="Employees with unexplained absences, most absent first. Working days are weekdays that are not public holidays. Absent means a working day with no check-in or check-out and no approved leave or official work. Attendance % = (Present + Official Work) / (Working Days - Approved Leave). Today is not counted until it is over."
        >
          <div className="mb-4 grid grid-cols-1 gap-4 md:grid-cols-3 xl:grid-cols-5">
            <div>
              <Label htmlFor="fa-from">From</Label>
              <DateField id="fa-from" value={fromDate} maxDate={yesterday()} onChange={setFromDate} placeholder="From date" />
            </div>
            <div>
              <Label htmlFor="fa-to">To</Label>
              <DateField
                id="fa-to"
                value={toDate}
                minDate={fromDate || undefined}
                maxDate={yesterday()}
                onChange={setToDate}
                placeholder="To date"
              />
            </div>
            <div>
              <Label>Section</Label>
              <Select options={sections} value={section} onChange={setSection} placeholder="All sections" className="dark:bg-dark-900" />
            </div>
            <div>
              <Label>Show employees with</Label>
              <Select options={THRESHOLDS} value={minAbsent} onChange={setMinAbsent} placeholder="3 or more absent days" className="dark:bg-dark-900" />
            </div>
            <div>
              <Label>Biometric registration</Label>
              <Select options={BIOMETRIC} value={biometric} onChange={setBiometric} placeholder="All employees" className="dark:bg-dark-900" />
            </div>
          </div>

          {problem ? (
            <p className="mb-4 rounded-lg border border-warning-200 bg-warning-50 px-4 py-3 text-sm text-warning-700 dark:border-warning-500/30 dark:bg-warning-500/10 dark:text-warning-400">
              {problem}
            </p>
          ) : null}

          {biometric === "unregistered" ? (
            <p className="mb-4 rounded-lg border border-gray-200 bg-gray-50 px-4 py-3 text-sm text-gray-600 dark:border-gray-800 dark:bg-white/[0.03] dark:text-gray-400">
              Not registered = no punch has ever been recorded on any biometric device against the employee's biometric ID.
              They are in HRIS but not enrolled on a device (or their HRIS biometric ID does not match the device), so
              every working day without leave or official work shows as absent.
            </p>
          ) : null}

          <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-5">
            {tiles.map((tile) => (
              <div key={tile.label} className="rounded-xl border border-gray-200 px-4 py-3 dark:border-gray-800">
                <div className="text-xs text-gray-500 dark:text-gray-400">{tile.label}</div>
                <div className="mt-1 text-lg font-semibold text-gray-800 dark:text-white/90">
                  {loading ? "…" : tile.value}
                </div>
              </div>
            ))}
          </div>

          {loading ? (
            <p className="py-8 text-center text-sm text-gray-400">Loading…</p>
          ) : (
            <EnhancedDataTable<Row>
              data={rows}
              columns={columns}
              onExportPdf={exportPdf}
              onExportExcel={exportExcel}
              getExportHeaders={() => [
                "ERP ID", "Name", "Designation", "Grade", "Section", "Biometric", "Working Days", "Present",
                "Approved Leave", "Official Work", "Leave Pending", "Absent (Unexplained)", "Absence %", "Attendance %",
                "Longest Absent Streak (days)", "Absent on Mon / Fri", "Missing Check-in",
                "Missing Check-out", "Late Arrivals", "Weekend / Holiday Days Worked",
                "Last Attendance", "Absent Dates",
              ]}
              getExportRows={(data) =>
                data.map((row) => [
                  row.erp_id, row.name, row.designation, row.grade, row.section, biometricLabel(row.biometric_registered), row.working_days,
                  row.present_days, row.leave_days, row.official_days, row.pending_days ?? 0, row.absent_days,
                  `${row.absence_percentage.toFixed(1)}%`,
                  row.attendance_percentage == null ? "-" : `${row.attendance_percentage.toFixed(1)}%`,
                  row.longest_absent_streak, row.absent_around_weekend, row.missing_checkin,
                  row.missing_checkout, row.late_days, row.off_days_worked,
                  row.last_attendance ? moment(row.last_attendance).format("DD-MM-YYYY") : "None in range",
                  row.absent_dates.map(shortDate).join(", "),
                ])
              }
            />
          )}
        </ComponentCard>
      </div>
    </>
  );
}
