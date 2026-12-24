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
 * Jamshoro Shift Report: RCC(S) ISMO Jamshoro control room officers and staff
 * against their monthly Shift Duty Roster (groups A, B, C and D), not office
 * hours.
 *
 *   Day shift    08:00 - 20:00
 *   Night shift  20:00 - 08:00 (next morning)
 *
 * The roster and the ERP ID of every group member live on the server
 * (attendance/jamshoro_shifts.py), which pairs each duty's check-in and
 * check-out by time around the shift, so a night duty's 08:00 punch the next
 * morning is its check-out.
 */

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
  designation: string;
  rostered_duties: number;
  day_duties: number;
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
  { value: "all", label: "All groups" },
  { value: "A", label: "Shift A" },
  { value: "B", label: "Shift B" },
  { value: "C", label: "Shift C" },
  { value: "D", label: "Shift D" },
];

const DUTY_OPTIONS = [
  { value: "all", label: "Day and Night" },
  { value: "Day", label: "Day (08:00 - 20:00)" },
  { value: "Night", label: "Night (20:00 - 08:00)" },
];

export default function JamshoroShiftReport() {
  const [fromdate, setFromdate] = useState(moment().startOf("month").format("YYYY-MM-DD"));
  const [todate, setTodate] = useState(moment().format("YYYY-MM-DD"));
  const [group, setGroup] = useState("all");
  const [dutyKind, setDutyKind] = useState("all");
  const [rows, setRows] = useState<DutyRow[]>([]);
  const [summary, setSummary] = useState<SummaryRow[]>([]);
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
      toast.loading(`Fetching shift attendance from ${fromdate} to ${todate}`, { toastId: "jamshoro-shift" });
      const response = await axios.post("/attendance/jamshoro-shift-report/", { fromdate, todate });
      setRows(response.data.rows ?? []);
      setSummary(response.data.summary ?? []);
      setUnrostered(response.data.unrostered_dates ?? []);
      toast.dismiss("jamshoro-shift");
    } catch (err: any) {
      toast.dismiss("jamshoro-shift");
      setRows([]);
      setSummary([]);
      setUnrostered([]);
      toast.error(err?.response?.data?.error ?? "Failed to fetch the shift report.");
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

  const summaryColumns: ColumnDef<SummaryRow>[] = [
    { accessorKey: "group", header: "Shift" },
    { accessorKey: "erp_id", header: "ERP ID" },
    { accessorKey: "name", header: "Name" },
    { accessorKey: "role", header: "Shift Role" },
    { accessorKey: "rostered_duties", header: "Rostered Duties" },
    { accessorKey: "day_duties", header: "Day" },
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
    { accessorKey: "role", header: "Shift Role" },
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
      <PageMeta
        title="ISMO - Jamshoro Shift Report"
        description="ISMO Admin Dashboard - RCC(S) Jamshoro shift duty attendance"
      />
      <PageBreadcrumb pageTitle="Jamshoro Shift Report" />
      <div className="space-y-6">
        <ComponentCard
          title={`RCC(S) Jamshoro shift attendance, ${moment(fromdate).format("DD MMM YYYY")} to ${moment(todate).format("DD MMM YYYY")}`}
          desc="Control room officers and staff measured against the Shift Duty Roster: Day shift 08:00-20:00, Night shift 20:00-08:00 (next morning). Late In = check-in more than 30 minutes after the shift start; Early Out = check-out before the shift end. Punches on a rest day, or on the other shift, are listed as extra duty."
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
              <Label>Shift group</Label>
              <Select options={GROUP_OPTIONS} defaultValue="all" onChange={setGroup} />
            </div>
            <div>
              <Label>Duty</Label>
              <Select options={DUTY_OPTIONS} defaultValue="all" onChange={setDutyKind} />
            </div>
          </div>

          {unrostered.length > 0 && (
            <div className="no-print mb-4 rounded-lg border border-warning-300 bg-warning-50 px-4 py-2 text-sm text-warning-700 dark:border-warning-500/30 dark:bg-warning-500/10 dark:text-warning-400">
              No shift roster has been entered for {unrostered.length} day(s) in this range (
              {moment(unrostered[0]).format("DD MMM YYYY")}
              {unrostered.length > 1 ? ` to ${moment(unrostered[unrostered.length - 1]).format("DD MMM YYYY")}` : ""}
              ); those days are not in the report.
            </div>
          )}

          <div className="print-area">
            <div className="print-only mb-3 border-b border-gray-300 pb-2 text-center">
              <div className="text-[13pt] font-bold">Independent System &amp; Market Operator (ISMO)</div>
              <div className="text-[10pt] font-semibold">
                Shift Duty Attendance - Control Room Officers &amp; Staff, RCC(S) ISMO Jamshoro
              </div>
              <div className="text-[7pt] text-gray-600">
                {moment(fromdate).format("DD-MMM-YYYY")} – {moment(todate).format("DD-MMM-YYYY")} · Day 0800-2000 Hrs ·
                Night 2000-0800 Hrs · Generated {moment().format("DD-MMM-YYYY HH:mm")}
              </div>
            </div>

            <h3 className="mb-2 text-sm font-semibold text-gray-700 dark:text-gray-300">Summary by employee</h3>
            <EnhancedDataTable<SummaryRow>
              data={visibleSummary}
              columns={summaryColumns}
              pageSize={20}
              getExportHeaders={() => [
                "Shift", "ERP ID", "Name", "Shift Role", "Rostered Duties", "Day", "Night", "Present",
                "Absent", "Leave", "Official Work", "Late In", "Early Out", "No Check-Out",
                "Extra Duties", "Hours Worked", "Attendance %",
              ]}
              getExportRows={(data) =>
                data.map((r) => [
                  r.group, r.erp_id, r.name, r.role, r.rostered_duties, r.day_duties, r.night_duties,
                  r.present, r.absent, r.leave, r.official, r.late_in, r.early_out, r.missing_checkout,
                  r.extra_duties, hours(r.worked_hours), percentText(r.attendance_percentage),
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
                "Date", "Day", "Shift", "Duty", "Shift Start", "Shift End", "ERP ID", "Name", "Shift Role",
                "Designation (ERP)", "Check-in", "Check-out", "Hours", "Status", "Late / Early",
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
