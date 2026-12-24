import PageBreadcrumb from "../../components/common/PageBreadCrumb";
import ComponentCard from "../../components/common/ComponentCard";
import PageMeta from "../../components/common/PageMeta";
import EnhancedDataTable from "../../components/tables/DataTables/DataTableOne";
import axios from "../../api/axios";
import { useEffect, useMemo, useState } from "react";
import moment from "moment";
import { ToastContainer, toast } from "react-toastify";
import { ColumnDef } from "@tanstack/react-table";
import DatePicker from "../../components/form/date-picker";
import Label from "../../components/form/Label";
import Select from "../../components/form/Select";

/**
 * Shared page for the three-shift attendance reports (NCC Attendance and
 * RCC (North) Shift Attendance): shifts A, B, C and D rotating through
 * Morning, Evening, Night and Rest. Each report passes its endpoint, titles
 * and duty timings; the schedule, members and matching live on the server
 * (attendance/shift_schedule.py). A Night is dated by the morning it ends: it
 * runs from 21:00 the evening before.
 */

export type ShiftReportConfig = {
  /** Page and breadcrumb title, e.g. "NCC Attendance". */
  title: string;
  /** Used in the card title, e.g. "NCC shift attendance". */
  heading: string;
  /** Backend endpoint, e.g. "/attendance/ncc-attendance/". */
  endpoint: string;
  /** Description under the card title. */
  description: string;
  /** Second line of the printed header. */
  printTitle: string;
  /** Duty timings, e.g. { Morning: "07:00 - 14:00", ... }. */
  timings: { Morning: string; Evening: string; Night: string };
  /** Toast / element id prefix. */
  id: string;
};

type DutyRow = {
  date: string;
  weekday: string;
  group: string;
  duty: string;
  shift_start: string;
  shift_end: string;
  erp_id: number;
  name: string;
  role: string;
  mobile?: string;
  designation: string;
  checkin_time: string | null;
  checkout_time: string | null;
  worked_hours: number | null;
  status: string;
  status_type: string;
  late_in: boolean;
  early_out: boolean;
  missing_checkout: boolean;
  remarks: string;
  rostered: boolean;
};

type SummaryRow = {
  erp_id: number;
  name: string;
  group: string;
  role: string;
  mobile?: string;
  designation: string;
  rostered_duties: number;
  morning_duties: number;
  evening_duties: number;
  night_duties: number;
  present: number;
  absent: number;
  leave: number;
  official: number;
  future: number;
  late_in: number;
  early_out: number;
  missing_checkout: number;
  extra_duties: number;
  worked_hours: number;
  attendance_percentage: number | null;
};

type ShiftOverview = {
  group: string;
  members: number;
  route: string | null;
  driver: string | null;
  duties: number;
  present: number;
  absent: number;
  leave: number;
  late_in: number;
  attendance_percentage: number | null;
};

const TONES: Record<string, string> = {
  present: "bg-success-50 text-success-600 dark:bg-success-500/15 dark:text-success-500",
  extra: "bg-blue-50 text-blue-600 dark:bg-blue-500/15 dark:text-blue-400",
  leave: "bg-warning-50 text-warning-600 dark:bg-warning-500/15 dark:text-warning-500",
  // Leave / official work applied, awaiting approval: not absent.
  pending: "bg-orange-50 text-orange-600 dark:bg-orange-500/15 dark:text-orange-400",
  official: "bg-blue-50 text-blue-600 dark:bg-blue-500/15 dark:text-blue-400",
  absent: "bg-error-50 text-error-600 dark:bg-error-500/15 dark:text-error-500",
  future: "bg-gray-100 text-gray-600 dark:bg-white/5 dark:text-gray-400",
};

const badge = (tone: string, text: string | number) => (
  <span className={`inline-flex items-center justify-center px-3 py-0.5 rounded-full font-semibold whitespace-nowrap ${tone}`}>
    {text}
  </span>
);

const time = (value: string | null) => (value ? moment(value).format("DD-MM HH:mm") : "-");
const hours = (value: number | null) => (value == null ? "-" : value.toFixed(2));
const percentText = (value: number | null) => (value == null ? "-" : `${value.toFixed(1)}%`);

const GROUP_OPTIONS = [
  { value: "all", label: "All shifts" },
  { value: "A", label: "Shift A" },
  { value: "B", label: "Shift B" },
  { value: "C", label: "Shift C" },
  { value: "D", label: "Shift D" },
];


const authHeaders = () => {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : undefined;
};

export default function ShiftScheduleReport({ config }: { config: ShiftReportConfig }) {
  const DUTY_OPTIONS = [
    { value: "all", label: "Morning, Evening and Night" },
    { value: "Morning", label: `Morning (${config.timings.Morning})` },
    { value: "Evening", label: `Evening (${config.timings.Evening})` },
    { value: "Night", label: `Night (${config.timings.Night})` },
  ];
  const [fromdate, setFromdate] = useState(moment().startOf("month").format("YYYY-MM-DD"));
  const [todate, setTodate] = useState(moment().format("YYYY-MM-DD"));
  const [group, setGroup] = useState("all");
  const [dutyKind, setDutyKind] = useState("all");
  const [rows, setRows] = useState<DutyRow[]>([]);
  const [summary, setSummary] = useState<SummaryRow[]>([]);
  const [shifts, setShifts] = useState<ShiftOverview[]>([]);
  const [unrostered, setUnrostered] = useState<string[]>([]);

  useEffect(() => {
    if (fromdate > todate) {
      toast.error("From date cannot be after To date");
      return;
    }
    fetchReport();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fromdate, todate]);

  const fetchReport = async () => {
    try {
      toast.loading(`Fetching ${config.title} from ${fromdate} to ${todate}`, { toastId: config.id });
      const response = await axios.post(config.endpoint, { fromdate, todate }, { headers: authHeaders() });
      setRows(response.data.rows ?? []);
      setSummary(response.data.summary ?? []);
      setShifts(response.data.shifts ?? []);
      setUnrostered(response.data.unrostered_dates ?? []);
      toast.dismiss(config.id);
    } catch (err: any) {
      toast.dismiss(config.id);
      setRows([]);
      setSummary([]);
      setShifts([]);
      setUnrostered([]);
      toast.error(err?.response?.data?.error ?? `Failed to fetch the ${config.title} report.`);
    }
  };

  const visibleRows = useMemo(
    () =>
      rows.filter(
        (row) => (group === "all" || row.group === group) && (dutyKind === "all" || row.duty === dutyKind)
      ),
    [rows, group, dutyKind]
  );
  const visibleSummary = useMemo(
    () => summary.filter((row) => group === "all" || row.group === group),
    [summary, group]
  );
  const hasMobile = summary.some((row) => row.mobile);
  const visibleShifts = useMemo(
    () => shifts.filter((row) => group === "all" || row.group === group),
    [shifts, group]
  );

  const summaryColumns: ColumnDef<SummaryRow>[] = [
    { accessorKey: "group", header: "Shift" },
    { accessorKey: "erp_id", header: "ERP ID" },
    { accessorKey: "name", header: "Name" },
    { accessorKey: "role", header: "Designation (Roster)" },
    ...(hasMobile ? [{ accessorKey: "mobile", header: "Mob No" } as ColumnDef<SummaryRow>] : []),
    { accessorKey: "rostered_duties", header: "Rostered Duties" },
    { accessorKey: "morning_duties", header: "Morning" },
    { accessorKey: "evening_duties", header: "Evening" },
    { accessorKey: "night_duties", header: "Night" },
    { accessorKey: "present", header: "Present", cell: ({ getValue }) => badge(TONES.present, getValue<number>()) },
    { accessorKey: "absent", header: "Absent", cell: ({ getValue }) => badge(TONES.absent, getValue<number>()) },
    { accessorKey: "leave", header: "Leave", cell: ({ getValue }) => badge(TONES.leave, getValue<number>()) },
    { accessorKey: "official", header: "Official Work" },
    { accessorKey: "late_in", header: "Late In" },
    { accessorKey: "early_out", header: "Early Out" },
    { accessorKey: "missing_checkout", header: "No Check-Out" },
    { accessorKey: "extra_duties", header: "Extra Duties" },
    { accessorKey: "worked_hours", header: "Hours Worked", cell: ({ getValue }) => hours(getValue<number>()) },
    {
      accessorKey: "attendance_percentage",
      header: "Attendance %",
      cell: ({ getValue }) => percentText(getValue<number | null>()),
    },
  ];

  const columns: ColumnDef<DutyRow>[] = [
    { accessorKey: "date", header: "Date", cell: ({ row }) => `${moment(row.original.date).format("DD-MM-YYYY")} ${row.original.weekday}` },
    { accessorKey: "group", header: "Shift" },
    {
      accessorKey: "duty",
      header: "Duty",
      cell: ({ row }) =>
        `${row.original.duty} (${moment(row.original.shift_start).format("HH:mm")}-${moment(row.original.shift_end).format("HH:mm")})`,
    },
    { accessorKey: "erp_id", header: "ERP ID" },
    { accessorKey: "name", header: "Name" },
    { accessorKey: "role", header: "Designation (Roster)" },
    { accessorKey: "checkin_time", header: "Check-in", cell: ({ getValue }) => time(getValue<string | null>()) },
    { accessorKey: "checkout_time", header: "Check-out", cell: ({ getValue }) => time(getValue<string | null>()) },
    { accessorKey: "worked_hours", header: "Hours", cell: ({ getValue }) => hours(getValue<number | null>()) },
    {
      accessorKey: "status",
      header: "Status",
      cell: ({ row }) => badge(TONES[row.original.status_type] ?? TONES.future, row.original.status),
    },
    {
      accessorKey: "remarks",
      header: "Late / Early",
      cell: ({ row }) => {
        const { remarks, late_in, early_out, missing_checkout } = row.original;
        const flagged = late_in || early_out || missing_checkout || remarks.includes("No Check-In");
        return remarks === "-" ? "-" : badge(flagged ? TONES.leave : TONES.present, remarks);
      },
    },
  ];

  return (
    <>
      <PageMeta title={`ISMO - ${config.title}`} description={`ISMO Admin Dashboard - ${config.title}`} />
      <PageBreadcrumb pageTitle={config.title} />
      <div className="space-y-6">
        <ComponentCard
          title={`${config.heading}, ${moment(fromdate).format("DD MMM YYYY")} to ${moment(todate).format("DD MMM YYYY")}`}
          desc={config.description}
        >
          <ToastContainer position="bottom-right" />

          <div className="no-print grid grid-cols-1 gap-3 mb-4 md:grid-cols-4">
            <DatePicker
              id="from-date-picker"
              defaultDate={fromdate}
              label="From date"
              placeholder="Select a date"
              onChange={(_dates, value) => setFromdate(value)}
            />
            <DatePicker
              id="to-date-picker"
              defaultDate={todate}
              label="To date"
              placeholder="Select a date"
              onChange={(_dates, value) => setTodate(value)}
            />
            <div>
              <Label>Shift</Label>
              <Select options={GROUP_OPTIONS} defaultValue="all" onChange={setGroup} />
            </div>
            <div>
              <Label>Duty</Label>
              <Select options={DUTY_OPTIONS} defaultValue="all" onChange={setDutyKind} />
            </div>
          </div>

          {unrostered.length > 0 && (
            <div className="no-print mb-4 rounded-lg border border-warning-300 bg-warning-50 px-4 py-2 text-sm text-warning-700 dark:border-warning-500/30 dark:bg-warning-500/10 dark:text-warning-400">
              No shift schedule has been entered for {unrostered.length} day(s) in this range (
              {moment(unrostered[0]).format("DD MMM YYYY")}
              {unrostered.length > 1 ? ` to ${moment(unrostered[unrostered.length - 1]).format("DD MMM YYYY")}` : ""}
              ); those days are not in the report.
            </div>
          )}

          <div className="print-area">
            <div className="print-only mb-3 border-b border-gray-300 pb-2 text-center">
              <div className="text-[13pt] font-bold">Independent System &amp; Market Operator (ISMO)</div>
              <div className="text-[10pt] font-semibold">{config.printTitle}</div>
              <div className="text-[7pt] text-gray-600">
                {moment(fromdate).format("DD-MMM-YYYY")} – {moment(todate).format("DD-MMM-YYYY")} · Morning {config.timings.Morning} ·
                Evening {config.timings.Evening} · Night {config.timings.Night} · Generated {moment().format("DD-MMM-YYYY HH:mm")}
              </div>
            </div>

            {visibleShifts.length > 0 && (
              <>
                <h3 className="mb-2 text-sm font-semibold text-gray-700 dark:text-gray-300">Shifts</h3>
                <div className="mb-6 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
                  {visibleShifts.map((s) => (
                    <div key={s.group} className="rounded-xl border border-gray-200 bg-white p-4 dark:border-gray-800 dark:bg-white/[0.03]">
                      <div className="flex items-center justify-between">
                        <div className="text-base font-bold text-gray-800 dark:text-white/90">Shift {s.group}</div>
                        {badge(
                          s.attendance_percentage == null ? TONES.future : s.attendance_percentage >= 90 ? TONES.present : s.attendance_percentage >= 75 ? TONES.leave : TONES.absent,
                          percentText(s.attendance_percentage)
                        )}
                      </div>
                      <div className="mt-2 text-sm text-gray-600 dark:text-gray-400">
                        {s.members} members · {s.duties} duties · {s.present} present · {s.absent} absent
                        {s.leave ? ` · ${s.leave} leave` : ""} · {s.late_in} late in
                      </div>
                      {s.route && (
                        <div className="mt-2 text-xs text-gray-500 dark:text-gray-400">
                          <span className="font-medium">Route:</span> {s.route}
                        </div>
                      )}
                      {s.driver && (
                        <div className="text-xs text-gray-500 dark:text-gray-400">
                          <span className="font-medium">Driver:</span> {s.driver}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </>
            )}

            <h3 className="mb-2 text-sm font-semibold text-gray-700 dark:text-gray-300">Summary by employee</h3>
            <EnhancedDataTable<SummaryRow>
              data={visibleSummary}
              columns={summaryColumns}
              pageSize={20}
              getExportHeaders={() => [
                "Shift", "ERP ID", "Name", "Designation (Roster)", ...(hasMobile ? ["Mob No"] : []), "Rostered Duties", "Morning", "Evening",
                "Night", "Present", "Absent", "Leave", "Official Work", "Late In", "Early Out", "No Check-Out",
                "Extra Duties", "Hours Worked", "Attendance %",
              ]}
              getExportRows={(data) =>
                data.map((r) => [
                  r.group, r.erp_id, r.name, r.role, ...(hasMobile ? [r.mobile || "-"] : []), r.rostered_duties, r.morning_duties, r.evening_duties,
                  r.night_duties, r.present, r.absent, r.leave, r.official, r.late_in, r.early_out,
                  r.missing_checkout, r.extra_duties, hours(r.worked_hours), percentText(r.attendance_percentage),
                ])
              }
            />

            <h3 className="mb-2 mt-6 text-sm font-semibold text-gray-700 dark:text-gray-300">Duty by duty</h3>
            <EnhancedDataTable<DutyRow>
              data={visibleRows}
              columns={columns}
              fromdate={fromdate}
              todate={todate}
              printable
              getExportHeaders={() => [
                "Date", "Day", "Shift", "Duty", "Shift Start", "Shift End", "ERP ID", "Name",
                "Designation (Roster)", "Designation (ERP)", "Check-in", "Check-out", "Hours", "Status",
                "Late / Early",
              ]}
              getExportRows={(data) =>
                data.map((r) => [
                  moment(r.date).format("DD-MM-YYYY"), r.weekday, r.group, r.duty,
                  moment(r.shift_start).format("DD-MM-YYYY HH:mm"), moment(r.shift_end).format("DD-MM-YYYY HH:mm"),
                  r.erp_id, r.name, r.role, r.designation,
                  r.checkin_time ? moment(r.checkin_time).format("DD-MM-YYYY HH:mm:ss") : "-",
                  r.checkout_time ? moment(r.checkout_time).format("DD-MM-YYYY HH:mm:ss") : "-",
                  hours(r.worked_hours), r.status, r.remarks,
                ])
              }
            />
          </div>
        </ComponentCard>
      </div>
    </>
  );
}
