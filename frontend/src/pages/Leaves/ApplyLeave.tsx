import PageBreadcrumb from "../../components/common/PageBreadCrumb";
import ComponentCard from "../../components/common/ComponentCard";
import PageMeta from "../../components/common/PageMeta";
import EnhancedDataTable from "../../components/tables/DataTables/DataTableOne";
import axios from "../../api/axios"; // Adjust the import path as necessary
import { useState, useEffect, useMemo, useRef } from "react";
import { useLocation } from "react-router";
import moment from "moment";
import _ from "lodash";
import { ToastContainer, toast } from "react-toastify";
import { ColumnDef } from "@tanstack/react-table";
import DatePicker from "../../components/form/date-picker";
import SearchableDropdown from "../../components/form/input/SearchableDropDown";
import Button from "../../components/ui/button/Button";
import Label from "../../components/form/Label";
import Select from "../../components/form/Select";
import TextArea from "../../components/form/input/TextArea";
import Input from "../../components/form/input/InputField";
import Badge from "../../components/ui/badge/Badge";
import { LeaveIcon, InfoIcon } from "../../icons";
import { applicantChoices, findApprovingAuthority, isLeaveAdmin, sectionApproverChoices } from "../../utils/sectionHead";
import { useDepartmentSectionId } from "../../utils/useDepartmentSection";
import LeaveDecisionModal, { DecisionAction } from "../../components/leaves/LeaveDecisionModal";
import LeaveTimelineModal from "../../components/leaves/LeaveTimelineModal";

// Leave types that may carry a supporting medical document. Kept in step with
// MEDICAL_LEAVE_TYPES in leaves/views.py, which enforces the same rule.
const MEDICAL_LEAVE_TYPES = ["medical leave", "sick leave"];

// Mirrors LEAVE_ATTACHMENT_* in hris/settings.py. Checked here for immediate
// feedback; the backend re-checks because this can be bypassed.
const ATTACHMENT_EXTENSIONS = [
  ".pdf", ".jpg", ".jpeg", ".png", ".webp", ".heic", ".doc", ".docx",
];
const ATTACHMENT_MAX_MB = 5;

// A short leave is part of one day, so it takes a date plus the hours away
// instead of a date range. Kept in step with SHORT_LEAVE in leaves/views.py,
// which enforces the same rule.
const SHORT_LEAVE = "short leave";

type AttendanceRow = {
  id?: number;
  employee_id: any;
  has_attachment?: boolean;
  attachment_name?: string | null;
  attachment_url?: string | null;
  erp_id: any;
  employee_name?: string;
  entry_made_by?: any;
  leave_type: string;
  start_date: string;
  end_date: string;
  // "HH:mm", short leave only.
  start_time?: string | null;
  end_time?: string | null;
  // "H:MM" between start_time and end_time, from the backend.
  short_leave_hours?: string | null;
  head?: any;
  head_erpid?: any;
  reason: string;
  status?: string;
  approved_by?: string;
  created_at?: string;
  head_name?: string | null;
  // The approver's remarks on an approved / rejected leave, and who decided it.
  remarks?: string;
  decided_by_name?: string | null;
  decided_at?: string | null;
};

export default function IndividualAttendance() {
  const [leaves, setLeaves] = useState<AttendanceRow[]>([]);
  const user = JSON.parse(localStorage.getItem("user") || "{}");

  const [options, setOptions] = useState<{ label: string; value: string }[]>(
    []
  );
  // "Official Work" is deliberately absent: it has its own module and its own
  // table, and is no longer applied for through this form. The backend rejects
  // it too, so no new 'Official Work' rows can reach the `leaves` table.
  // Historical rows already there are untouched and still appear in reports.
  const leavetype = [
    "Medical Leave",
    "Casual Leave",
    "Annual Leave",
    "Maternity Leave First",
    "Maternity Leave Second",
    "Maternity Leave Third",
    "External Meeting",
    "Umrah Leave",
    "Hajj Leave",
    "Shift Leave",
    "Rest & Recreational Leave",
    "IDDAT Leave",
    "Compensatory Leave",
    "Short Leave",
    "Study Leave",
    "Marriage Leave",
    "Paternity Leave",
    "Earned Leave",
    "Beareavement Leave",
  ];

  const approvedby = [
    "CEO ISMO",
    "ED (HR) ISMO",
    "ED (MO) ISMO",
    "ED (SO) ISMO",
    "SECTION HEAD",
  ];

  // Leave types restricted to a specific employee gender ("M"/"F")
  const genderRestrictedLeaveTypes: Record<string, "M" | "F"> = {
    "Maternity Leave First": "F",
    "Maternity Leave Second": "F",
    "Maternity Leave Third": "F",
    "IDDAT Leave": "F",
    "Paternity Leave": "M",
  };

  const [employeesData, setEmployeesData] = useState<any[]>([]);
  // The ISMO section, which holds the department head (CEO).
  const departmentSectionId = useDepartmentSectionId();
  const [balance, setBalance] = useState<{
    total_allowed: number | null;
    used_days: number;
    remaining_leaves: number | null;
    financial_year: string;
  } | null>(null);
  const initializedSelf = useRef(false);
  // The logged-in user's own employee and section-head values. Remembered so
  // a reset can restore them immediately — the effect below that derives them
  // runs once and must not be relied on to re-populate the form.
  const selfDefaults = useRef<Partial<AttendanceRow>>({});

  // A blank form, built fresh on every call so a reset picks up today's date
  // rather than the date the page happened to be opened on.
  const buildBlankForm = (): AttendanceRow => ({
    erp_id: 0,
    employee_id: 0,
    entry_made_by: user.erpid,
    leave_type: "",
    reason: "",
    // Same approval rule for every grade: an application is created as
    // pending and goes to the section head. Grade 9 and above used to be
    // auto-approved with themselves as the approver. The backend now fixes
    // the status regardless of what is posted.
    status: "pending",
    approved_by: "",
    head: "",
    start_date: moment().format("YYYY-MM-DD").toString(),
    end_date: moment().format("YYYY-MM-DD").toString(),
    start_time: "",
    end_time: "",
  });

  const buildBlankFieldErrors = (): AttendanceRow => ({
    erp_id: "",
    employee_id: "",
    leave_type: "",
    reason: "",
    head: "",
    status: "",
    approved_by: "",
    start_date: "",
    end_date: "",
    start_time: "",
    end_time: "",
  });

  const [data, setData] = useState<AttendanceRow>(buildBlankForm);
  const [fielderror, setFieldError] =
    useState<AttendanceRow>(buildBlankFieldErrors);

  // The table lists the current financial year only; the server decides which
  // year that is and reports it back so the heading can say so.
  const [financialYear, setFinancialYear] = useState<{
    start: string;
    end: string;
    label: string;
  } | null>(null);

  // Supporting medical record, only offered for medical / sick leave.
  const [attachment, setAttachment] = useState<File | null>(null);
  const [attachmentError, setAttachmentError] = useState("");
  // Bumped on reset to clear the native file input, which cannot be
  // controlled from state.
  const [attachmentKey, setAttachmentKey] = useState(0);

  const attachmentAllowed = MEDICAL_LEAVE_TYPES.includes(
    (data.leave_type || "").trim().toLowerCase()
  );

  const isShortLeave =
    (data.leave_type || "").trim().toLowerCase() === SHORT_LEAVE;

  // "H:MM" between the picked start and end time, or "" until both are set
  // and in order. Same sum as short_leave_hours in leaves/views.py.
  const shortLeaveHours = (() => {
    const toMinutes = (hhmm?: string | null) => {
      const [h, m] = (hhmm || "").split(":").map(Number);
      return Number.isFinite(h) && Number.isFinite(m) ? h * 60 + m : NaN;
    };
    const minutes = toMinutes(data.end_time) - toMinutes(data.start_time);
    if (!isShortLeave || !(minutes > 0)) return "";
    return `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}`;
  })();

  const pickAttachment = (file: File | null) => {
    if (!file) {
      setAttachment(null);
      setAttachmentError("");
      return;
    }

    const extension = `.${(file.name.split(".").pop() || "").toLowerCase()}`;
    if (!ATTACHMENT_EXTENSIONS.includes(extension)) {
      setAttachment(null);
      setAttachmentError(
        `Unsupported file type. Allowed: ${ATTACHMENT_EXTENSIONS.join(", ")}`
      );
      return;
    }
    if (file.size > ATTACHMENT_MAX_MB * 1024 * 1024) {
      setAttachment(null);
      setAttachmentError(`File must be ${ATTACHMENT_MAX_MB} MB or smaller.`);
      return;
    }

    setAttachment(file);
    setAttachmentError("");
  };

  // Return the form to exactly the state a fresh page load produces.
  //
  // The previous reset rebuilt `data` from a partial literal that omitted
  // entry_made_by, approved_by and head, and set status to "". Those fields
  // are required by the validation above, and two of them are never edited
  // directly — so the next Apply always failed on fields the user could not
  // see or fix, which is why the page had to be reloaded between entries.
  // (It also let a leave through with an empty status.)
  const resetForm = () => {
    setData({ ...buildBlankForm(), ...selfDefaults.current });
    setFieldError(buildBlankFieldErrors());
    setBalance(null);
    setAttachment(null);
    setAttachmentError("");
    // Remounts the file input; its value cannot be cleared from state.
    setAttachmentKey((key) => key + 1);
  };

  // Drop a chosen file if the leave type changes to one that cannot carry an
  // attachment, so a medical record is never posted against another type.
  useEffect(() => {
    if (!attachmentAllowed && (attachment || attachmentError)) {
      setAttachment(null);
      setAttachmentError("");
      setAttachmentKey((key) => key + 1);
    }
  }, [attachmentAllowed]);

  useEffect(() => {
    fetchEmployeesOptions();
    getEmployeesLeaves();
  }, []);

  // Auto-select the logged in user as the employee, and default their Section
  // Head to the most senior person in their own section - which is themselves
  // when they are that person. From MG-10 up (section heads and above), the
  // default is the department head (CEO) in the ISMO section instead.
  useEffect(() => {
    if (initializedSelf.current || employeesData.length === 0) return;
    if (departmentSectionId === undefined) return; // wait for the section list

    const self = employeesData.find(
      (e: any) => Number(e.erp_id) === Number(user.erpid)
    );
    if (!self) return;

    initializedSelf.current = true;

    const head = findApprovingAuthority(employeesData, self, departmentSectionId);

    selfDefaults.current = {
      employee_id: self.id,
      erp_id: self.erp_id,
      // A head is always found now, including the applicant themselves; the
      // fallback only covers an employee missing from the list entirely.
      head: head ? head.erp_id : "",
    };

    setData((prev) => ({ ...prev, ...selfDefaults.current }));
  }, [employeesData, departmentSectionId]);

  // Section Head choices: only officers in the applicant's own section, most
  // senior first (plus the CEO for MG-10 and above). The applicant is whoever
  // the form is for, which may be a colleague when entered on their behalf.
  // The server refuses an approver outside the section as well.
  const applicant = useMemo(
    () =>
      employeesData.find((e: any) => Number(e.erp_id) === Number(data.erp_id)) ??
      employeesData.find((e: any) => Number(e.erp_id) === Number(user.erpid)),
    [employeesData, data.erp_id, user.erpid]
  );
  const headOptions = useMemo(
    () =>
      sectionApproverChoices(employeesData, applicant, departmentSectionId).map((e: any) => ({
        label: `${e.name} (${e.erp_id})${e.grade ? ` · ${e.grade}` : ""}`,
        value: `${e.erp_id}-${e.id}`,
      })),
    [employeesData, applicant, departmentSectionId]
  );

  // When the applicant changes to someone in another section, the chosen head
  // is no longer allowed: switch to that applicant's default approver.
  useEffect(() => {
    if (!applicant || headOptions.length === 0 || !data.head) return;
    const allowed = headOptions.some((opt) => opt.value.split("-")[0] === String(data.head));
    if (allowed) return;
    const fallback = findApprovingAuthority(employeesData, applicant, departmentSectionId);
    setData((prev) => ({ ...prev, head: fallback ? fallback.erp_id : "" }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [applicant, headOptions]);

  const selectedEmployee = employeesData.find(
    (e: any) => Number(e.erp_id) === Number(data.erp_id)
  );

  const filteredLeaveTypes = leavetype.filter((type) => {
    const restriction = genderRestrictedLeaveTypes[type];
    if (!restriction) return true;
    if (!selectedEmployee) return true;
    return (selectedEmployee.gender || "").toUpperCase() === restriction;
  });

  // Clear the selected leave type if it's not applicable to the currently
  // selected employee's gender (e.g. employee was changed after selection)
  useEffect(() => {
    if (data.leave_type && !filteredLeaveTypes.includes(data.leave_type)) {
      setData((prev) => ({ ...prev, leave_type: "" }));
    }
  }, [selectedEmployee?.gender]);

  // Fetch leave balance whenever the selected employee/leave type changes
  useEffect(() => {
    if (!data.leave_type || !data.erp_id) {
      setBalance(null);
      return;
    }

    const fetchBalance = async () => {
      try {
        const response = await axios.post("/leaves/balance/", {
          erp_id: data.erp_id,
          leave_type: data.leave_type,
        });
        setBalance(response.data);
      } catch (error) {
        console.error("Error fetching leave balance:", error);
        setBalance(null);
      }
    };

    fetchBalance();
  }, [data.leave_type, data.erp_id]);

  // Severity of the remaining balance: plenty left / running low / exhausted
  const balanceTotal = balance?.total_allowed ?? null;
  const balanceRemaining = balance?.remaining_leaves ?? null;
  const balanceUsedPct =
    balanceTotal && balanceTotal > 0
      ? Math.min(100, Math.max(0, ((balance?.used_days || 0) / balanceTotal) * 100))
      : 0;

  let balanceSeverity: "good" | "warning" | "critical" = "good";
  if (balanceTotal !== null) {
    if (balanceRemaining === null || balanceRemaining <= 0) {
      balanceSeverity = "critical";
    } else if (balanceRemaining <= balanceTotal * 0.2) {
      balanceSeverity = "warning";
    }
  }

  const balanceSeverityStyles = {
    good: {
      fill: "bg-success-500",
      track: "bg-success-50 dark:bg-success-500/15",
      text: "text-success-600 dark:text-success-500",
      badge: "success" as const,
    },
    warning: {
      fill: "bg-warning-500",
      track: "bg-warning-50 dark:bg-warning-500/15",
      text: "text-warning-600 dark:text-orange-400",
      badge: "warning" as const,
    },
    critical: {
      fill: "bg-error-500",
      track: "bg-error-50 dark:bg-error-500/15",
      text: "text-error-600 dark:text-error-500",
      badge: "error" as const,
    },
  }[balanceSeverity];

  // The approve / reject / forward dialog and the progress (Track) dialog.
  const [decision, setDecision] = useState<{ row: AttendanceRow; action: DecisionAction } | null>(null);
  const [trackId, setTrackId] = useState<number | null>(null);

  // Update just this row instead of reloading the list, so the table stays on
  // the page the approver is working through.
  const handleDecisionDone = (action: DecisionAction, leave: Record<string, any>) => { // eslint-disable-line @typescript-eslint/no-explicit-any
    const id = decision?.row.id;
    setDecision(null);
    if (!id) return;
    setLeaves((current) =>
      current.map((row) =>
        row.id !== id
          ? row
          : action === "forward"
          ? { ...row, head_erpid: leave.head_erpid ?? row.head_erpid, head_name: leave.head_name ?? row.head_name }
          : {
              ...row,
              status: leave.status ?? (action === "approve" ? "approved" : "rejected"),
              remarks: leave.remarks ?? row.remarks,
              decided_by_name: leave.decided_by_name ?? row.decided_by_name,
              decided_at: leave.decided_at ?? row.decided_at,
            }
      )
    );
    toast.success(
      action === "approve"
        ? "Leave approved"
        : action === "reject"
        ? "Leave rejected"
        : `Leave forwarded to ${leave.head_name ?? "the selected officer"}`
    );
  };

  /** Pending, and this user is the employee, entered it for them, or is ERP 546. */
  const canCancel = (row: AttendanceRow) =>
    row.status?.toLowerCase() === "pending" &&
    (Number(row.erp_id) === Number(user.erpid) ||
      Number(row.entry_made_by) === Number(user.erpid) ||
      isLeaveAdmin(user.erpid));

  const cancelLeave = async (row: AttendanceRow) => {
    if (!window.confirm(`Cancel this ${row.leave_type} request (${row.start_date} to ${row.end_date})? The approver will be told.`)) return;
    try {
      const token = localStorage.getItem("token");
      await axios.post("/leaves/cancel/", { id: row.id }, {
        headers: token ? { Authorization: `Bearer ${token}` } : undefined,
      });
      toast.success("Leave request cancelled");
    } catch (error: any) {
      toast.error(error?.response?.data?.error || "Failed to cancel the leave request");
    }
    getEmployeesLeaves();
  };

  /** Pending, and this user is the one who approves it. */
  const awaitsMe = (row: AttendanceRow) =>
    row.status?.toLowerCase() === "pending" && String(row.head_erpid) === String(user.erpid);

  // Status tabs above the table: each status on its own, with its count.
  type StatusTab = "awaiting" | "pending" | "approved" | "rejected" | "cancelled" | "all";
  // Approved records by default; the other tabs are one click away.
  const [statusTab, setStatusTab] = useState<StatusTab>("approved");
  const statusOf = (row: AttendanceRow) => (row.status ?? "").toLowerCase();

  // A notification opens this page with the leave it is about
  // (location.state.focusId): that leave is shown in a panel above the table,
  // with Approve / Forward / Reject while it still waits on this user, and is
  // listed first in the table.
  const location = useLocation();
  const [leavesLoaded, setLeavesLoaded] = useState(false);
  const [focusId, setFocusId] = useState<number | null>(null);
  const focusPanel = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    const id = Number((location.state as { focusId?: number } | null)?.focusId);
    if (id > 0) setFocusId(id);
  }, [location.key]); // eslint-disable-line react-hooks/exhaustive-deps
  const focusedRow = useMemo(
    () => (focusId ? leaves.find((row) => Number(row.id) === focusId) ?? null : null),
    [leaves, focusId]
  );
  useEffect(() => {
    if (focusId && leavesLoaded) focusPanel.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [focusId, leavesLoaded]);

  // The leave a notification pointed to first, then requests waiting for this
  // user's decision, then other pending ones, then the rest, each group in the
  // order the server gave.
  const rank = (row: AttendanceRow) =>
    focusId && Number(row.id) === focusId ? -1 : awaitsMe(row) ? 0 : row.status?.toLowerCase() === "pending" ? 1 : 2;
  const awaitingCount = useMemo(() => leaves.filter(awaitsMe).length, [leaves]); // eslint-disable-line react-hooks/exhaustive-deps
  const statusCounts = useMemo(
    () => ({
      awaiting: awaitingCount,
      pending: leaves.filter((row) => statusOf(row) === "pending").length,
      approved: leaves.filter((row) => statusOf(row) === "approved").length,
      rejected: leaves.filter((row) => statusOf(row) === "rejected").length,
      cancelled: leaves.filter((row) => statusOf(row) === "cancelled").length,
      all: leaves.length,
    }),
    [leaves, awaitingCount]
  );
  const tableRows = useMemo(() => {
    const ordered = leaves
      .map((row, index) => ({ row, index }))
      .sort((a, b) => rank(a.row) - rank(b.row) || a.index - b.index)
      .map(({ row }) => row);
    if (statusTab === "all") return ordered;
    if (statusTab === "awaiting") return ordered.filter(awaitsMe);
    return ordered.filter((row) => statusOf(row) === statusTab);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [leaves, statusTab, focusId]);

  const getEmployeesLeaves = async () => {
    try {
      // The server decides what this user may see from the sign-in.
      const token = localStorage.getItem("token");
      const response = await axios.get(`/leaves/get/${user.erpid}/`, {
        headers: token ? { Authorization: `Bearer ${token}` } : undefined,
      });

      const cleanedData: AttendanceRow[] = response.data.leaves.map(
        (item: any) => {
          const picked = _.pick(item, [
            "id",
            "employee_name",
            "erp_id",
            "leave_type",
            "start_date",
            "head_erpid",
            "end_date",
            "start_time",
            "end_time",
            "reason",
            "status",
            "created_at",
            // Needed by the Attachment column — this pick list is a
            // whitelist, so new fields must be added here to survive.
            "has_attachment",
            "attachment_name",
            "attachment_url",
            "short_leave_hours",
            "head_name",
            "remarks",
            "decided_by_name",
            "decided_at",
            // Whoever entered it may cancel it while pending.
            "entry_made_by",
          ]);
          return picked;
        }
      );
      setLeaves(cleanedData);
      setLeavesLoaded(true);
      setFinancialYear(response.data.financial_year ?? null);
    } catch (error) {
      console.error("Error fetching employee leaves:", error);
      toast.error("Failed to load employee leaves");
    }
  };
  const leaveDays = (row: AttendanceRow) =>
    moment(row.end_date).diff(moment(row.start_date), "days") + 1;

  const columns: ColumnDef<AttendanceRow>[] = [
    {
      header: "ERP ID",
      accessorKey: "erp_id",
    },
    {
      header: "Head ERP ID",
      accessorKey: "head_erpid",
    },
    {
      header: "Name",
      accessorKey: "employee_name",
    },
    {
      header: "Applied On",
      accessorKey: "created_at",
      cell: ({ getValue }) => {
        const value = getValue<string>();
        return value ? (
          <span className="whitespace-nowrap">{moment(value).format("DD MMM YYYY, hh:mm A")}</span>
        ) : (
          <span className="text-gray-400 dark:text-gray-500">—</span>
        );
      },
    },

    {
      header: "Leave Type",
      accessorKey: "leave_type",
    },
    {
      header: "Start Date",
      accessorKey: "start_date",
    },
    {
      header: "End Date",
      accessorKey: "end_date",
    },
    {
      header: "Time",
      id: "time",
      cell: ({ row }) =>
        row.original.start_time && row.original.end_time ? (
          `${row.original.start_time} - ${row.original.end_time}${
            row.original.short_leave_hours
              ? ` (${row.original.short_leave_hours} hrs)`
              : ""
          }`
        ) : (
          <span className="text-gray-400 dark:text-gray-500">—</span>
        ),
    },
    {
      header: "Leave Count",
      accessorKey: "leave_count",
      cell: ({ row }) => leaveDays(row.original), // includes the start date
    },
    {
      header: "Reason",
      accessorKey: "reason",
    },
    {
      header: "Attachment",
      id: "attachment",
      cell: ({ row }) =>
        row.original.has_attachment && row.original.attachment_url ? (
          <a
            href={row.original.attachment_url}
            target="_blank"
            rel="noopener noreferrer"
            title={row.original.attachment_name || "Attachment"}
            className="inline-flex items-center gap-1 rounded-full bg-blue-50 px-3 py-0.5 text-sm font-medium text-blue-600 hover:underline dark:bg-blue-500/15 dark:text-blue-400"
          >
            View
          </a>
        ) : (
          <span className="text-gray-400 dark:text-gray-500">—</span>
        ),
    },
    {
      header: "Status",
      accessorKey: "status",
      cell: ({ getValue }) => {
        const value = getValue<string>();
        const color =
          value?.toLowerCase() === "cancelled"
            ? "inline-flex items-center px-6 py-0.5 justify-center gap-1 rounded-full font-semibold text-theme-lg bg-gray-100 text-gray-600 dark:bg-white/5 dark:text-gray-400"
            : value?.toLowerCase() === "pending"
            ? "inline-flex items-center px-6 py-0.5 justify-center gap-1 rounded-full font-semibold text-theme-lg bg-warning-50 text-warning-600 dark:bg-warning-500/15 dark:text-warning-500"
            : value?.toLowerCase() === "rejected"
            ? "inline-flex items-center px-6 py-0.5 justify-center gap-1 rounded-full font-semibold text-theme-lg bg-error-50 text-error-600 dark:bg-error-500/15 dark:text-error-500"
            : value?.toLowerCase() === "approved"
              ? "inline-flex items-center px-6 py-0.5 justify-center gap-1 rounded-full font-semibold text-theme-lg bg-success-50 text-success-600 dark:bg-success-500/15 dark:text-success-500"
              : "";
        return <span className={color}>{value}</span>;
      },
    },
    {
      header: "Remarks",
      accessorKey: "remarks",
      cell: ({ row }) => {
        const { remarks, decided_by_name, decided_at } = row.original;
        if (!remarks) return <span className="text-gray-400 dark:text-gray-500">—</span>;
        return (
          <div className="max-w-64 leading-snug">
            <div className="text-gray-800 dark:text-white/90">{remarks}</div>
            {(decided_by_name || decided_at) && (
              <div className="mt-0.5 text-xs text-gray-500">
                {decided_by_name}
                {decided_at ? `${decided_by_name ? ", " : ""}${moment(decided_at).format("DD MMM YYYY")}` : ""}
              </div>
            )}
          </div>
        );
      },
    },
    // Approve / Forward / Reject only on requests waiting for this user's
    // decision; Track on every row.
    {
      header: "Actions",
      id: "actions-approve",
      cell: ({ row }) => (
        <div className="flex flex-wrap gap-2 whitespace-nowrap">
          {awaitsMe(row.original) && (
            <>
              <Button size="xs" variant="primary" onClick={() => setDecision({ row: row.original, action: "approve" })}>
                Approve
              </Button>
              <Button size="xs" variant="outline" onClick={() => setDecision({ row: row.original, action: "forward" })}>
                Forward
              </Button>
              <Button size="xs" variant="outline" onClick={() => setDecision({ row: row.original, action: "reject" })}>
                Reject
              </Button>
            </>
          )}
          {canCancel(row.original) && (
            <Button size="xs" variant="outline" onClick={() => cancelLeave(row.original)}>
              Cancel
            </Button>
          )}
          <button
            type="button"
            onClick={() => row.original.id && setTrackId(row.original.id)}
            className="inline-flex items-center rounded-lg border border-brand-200 px-3 py-1 text-xs font-medium text-brand-600 hover:bg-brand-50 dark:border-brand-500/30 dark:text-brand-400 dark:hover:bg-brand-500/10"
            title={row.original.head_name ? `With ${row.original.head_name}` : "Show progress"}
          >
            Track
          </button>
        </div>
      ),
    },
  ];

  const exportHeaders = () => [
    "ERP ID", "Name", "Applied On", "Leave Type", "Start Date", "End Date", "Time", "Days",
    "Reason", "Approver ERP", "Status", "Remarks",
  ];
  const exportRows = (rows: AttendanceRow[]) =>
    rows.map((row) => [
      row.erp_id, row.employee_name, row.created_at ? moment(row.created_at).format("DD-MM-YYYY HH:mm") : "",
      row.leave_type, row.start_date, row.end_date,
      row.start_time && row.end_time ? `${row.start_time} - ${row.end_time}` : "",
      leaveDays(row), row.reason, row.head_erpid, row.status, row.remarks ?? "",
    ]);
  const fetchEmployeesOptions = async () => {
    try {
      const response = await axios.get("/users/employees/");
      // ERP 546 may apply for anyone; everyone else for their own section.
      const employees = applicantChoices(response.data, user.erpid).map((employee: any) => ({
        label: `${employee.name} (${employee.erp_id})`,
        value: employee.erp_id + "-" + employee.id, // Assuming employee.id is the unique identifier
      }));
      setOptions(employees);
      setEmployeesData(response.data);
    } catch (error) {
      console.error("Error fetching employee options:", error);
      toast.error("Failed to load employee options");
    }
  };

  const applyLeave = async (data: AttendanceRow) => {
    try {
      // A short leave is one day: the end date follows the date picked, and
      // the hours are required. Other leave types send no times.
      if (isShortLeave) {
        data = { ...data, end_date: data.start_date };
      } else {
        data = { ...data, start_time: null, end_time: null };
      }

      const startTimeError =
        isShortLeave && !data.start_time ? "Start Time is required" : "";
      const endTimeError = !isShortLeave
        ? ""
        : !data.end_time
          ? "End Time is required"
          : data.start_time && data.end_time <= data.start_time
            ? "End Time must be after Start Time"
            : "";

      if (
        !data.employee_id ||
        !data.leave_type ||
        !data.start_date ||
        !data.approved_by ||
        !data.end_date ||
        !data.reason ||
        !data.head ||
        startTimeError ||
        endTimeError
      ) {
        setFieldError({
          erp_id: !data.erp_id ? "ERP ID is required" : "",
          employee_id: !data.employee_id ? "Employee ID is required" : "",
          leave_type: !data.leave_type ? "Leave Type is required" : "",
          reason: !data.reason ? "Reason is required" : "",
          approved_by: !data.approved_by ? "Approved By is required" : "",
          head: !data.head ? "Section Head is required" : "",
          start_date: !data.start_date ? "Start Date is required" : "",
          end_date: !data.end_date ? "End Date is required" : "",
          start_time: startTimeError,
          end_time: endTimeError,
        });
        return;
      }

      if (attachmentError) {
        toast.error(attachmentError);
        return;
      }

      if (window.confirm("Are you sure you want to apply for this leave?")) {
        try {
          let response;
          // The server checks who is applying (ERP 546: anyone; others: their
          // own section) from the sign-in.
          const token = localStorage.getItem("token");
          const authHeader = token ? { Authorization: `Bearer ${token}` } : {};
          if (attachment && attachmentAllowed) {
            // Multipart when a medical record is attached. Content-Type is
            // left unset so the browser adds the multipart boundary — the
            // shared axios instance otherwise forces application/json.
            const form = new FormData();
            Object.entries(data).forEach(([key, value]) => {
              if (value !== undefined && value !== null) {
                form.append(key, String(value));
              }
            });
            form.append("attachment", attachment);
            response = await axios.post("/leaves/apply/", form, {
              headers: { "Content-Type": undefined, ...authHeader },
            });
          } else {
            response = await axios.post("/leaves/apply/", data, { headers: authHeader });
          }
          console.log("Leave application response:", response.data);
        } catch (error: any) {
          const errorMessage = error.response?.data?.error || "Failed to submit leave application, Either limit exceeded or leave limit not found";
          console.error("Error applying for leave:", error);
          toast.error(errorMessage);
          return;
        }
      } else {
        return;
      }

      resetForm();
      getEmployeesLeaves();
      toast.success("Leave application submitted successfully");
    } catch (error) {
      console.error("Error applying for leave:", error);
      toast.error("Failed to submit leave application");
    }
  };

  return (
    <>
      <PageMeta
        title="ISMO - Attendance History"
        description="ISMO Admin Dashboard - Attendance History"
      />
      <PageBreadcrumb pageTitle="Attendance History" />
      <div className="space-y-6">
        <ComponentCard title={`Leave Application Form`}>
          <ToastContainer position="bottom-right" />

          {data.leave_type && (
            <div className="mb-5 overflow-hidden rounded-2xl border border-gray-200 bg-white dark:border-gray-800 dark:bg-white/[0.03]">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-gray-100 px-5 py-4 dark:border-gray-800">
                <div className="flex items-center gap-3">
                  <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-brand-50 dark:bg-brand-500/15">
                    <LeaveIcon className="size-5 text-brand-500" />
                  </div>
                  <div>
                    <h4 className="font-semibold text-gray-800 dark:text-white/90">
                      {data.leave_type}
                    </h4>
                    <p className="text-sm text-gray-500 dark:text-gray-400">
                      {selectedEmployee?.name || "Selected employee"}
                      {selectedEmployee?.erp_id
                        ? ` (${selectedEmployee.erp_id})`
                        : ""}
                    </p>
                  </div>
                </div>
                {balance?.financial_year && (
                  <Badge color="light" size="sm">
                    FY {balance.financial_year}
                  </Badge>
                )}
              </div>

              <div className="px-5 py-4">
                {!balance ? (
                  <div className="flex items-center gap-2 text-sm text-gray-400 dark:text-gray-500">
                    <span className="h-2 w-2 animate-pulse rounded-full bg-gray-300 dark:bg-gray-600" />
                    Loading leave balance...
                  </div>
                ) : balanceTotal === null ? (
                  <div className="flex items-center gap-2 text-sm text-gray-500 dark:text-gray-400">
                    <InfoIcon className="size-4 shrink-0" />
                    No leave limit configured for this leave type.
                  </div>
                ) : (
                  <>
                    <div className="grid grid-cols-3 gap-4 sm:gap-6">
                      <div>
                        <span className="block text-xs text-gray-500 dark:text-gray-400">
                          Entitled
                        </span>
                        <span className="mt-1 block text-title-sm font-bold text-gray-800 dark:text-white/90">
                          {balanceTotal}
                        </span>
                      </div>
                      <div>
                        <span className="block text-xs text-gray-500 dark:text-gray-400">
                          Used
                        </span>
                        <span className="mt-1 block text-title-sm font-bold text-gray-800 dark:text-white/90">
                          {balance.used_days}
                        </span>
                      </div>
                      <div>
                        <span className="block text-xs text-gray-500 dark:text-gray-400">
                          Remaining
                        </span>
                        <span
                          className={`mt-1 block text-title-sm font-bold ${balanceSeverityStyles.text}`}
                        >
                          {balanceRemaining !== null && balanceRemaining < 0
                            ? `Over by ${Math.abs(balanceRemaining)}`
                            : balanceRemaining}
                        </span>
                      </div>
                    </div>

                    <div
                      className={`mt-4 h-2 w-full overflow-hidden rounded-full ${balanceSeverityStyles.track}`}
                    >
                      <div
                        className={`h-full rounded-full transition-all duration-500 ${balanceSeverityStyles.fill}`}
                        style={{ width: `${balanceUsedPct}%` }}
                      />
                    </div>
                  </>
                )}
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 mb-4 gap-1 justify-center items-center">
            <div className="w-full">
              <SearchableDropdown
                options={options}
                placeholder="Select a employee"
                label="Employees"
                id="employee-dropdown"
                value={
                  options.find(
                    (opt) => opt.value === `${data.erp_id}-${data.employee_id}`
                  )?.value || ""
                }
                onChange={(value) => {
                  const vals = value?.toString().split("-");
                  setData({
                    ...data,
                    employee_id: parseInt(vals[1] || "0"),
                    erp_id: parseInt(vals[0] || "0"),
                  });
                }}
                error={!!fielderror.employee_id}
                hint={fielderror.employee_id}
              />
            </div>
            <div className="w-full my-3">
              <Label>Leave Type</Label>
              <Select
                key={selectedEmployee?.gender || "no-employee"}
                options={filteredLeaveTypes.map((type) => ({
                  label: type,
                  value: type,
                }))}
                placeholder="Select an option"
                // Controlled so clearing `data` after a submission also
                // clears what the user sees.
                value={data.leave_type}
                onChange={(value) => {
                  setData({ ...data, leave_type: value?.toString() || "" });
                }}
                className="dark:bg-dark-900"
                error={!!fielderror.leave_type}
                hint={fielderror.leave_type}
              />
            </div>
            <div className="w-full my-3">
              <DatePicker
                id="from-date-picker"
                defaultDate={data.start_date.toString()}
                label={isShortLeave ? "date" : "from date"}
                placeholder="Select a date"
                onChange={(dates, currentDateString) => {
                  console.log(dates);
                  // Handle your logic
                  setData({ ...data, start_date: currentDateString });
                }}
              />
            </div>
            {isShortLeave ? (
              // Short leave: one day, so the hours away replace the To date.
              <div className="w-full grid grid-cols-2 gap-3">
                <div>
                  <Label htmlFor="short-leave-start">Start Time</Label>
                  <Input
                    id="short-leave-start"
                    type="time"
                    value={data.start_time || ""}
                    onChange={(e) => {
                      setData({ ...data, start_time: e.target.value });
                      setFieldError((prev) => ({ ...prev, start_time: "" }));
                    }}
                    error={!!fielderror.start_time}
                    hint={fielderror.start_time || ""}
                  />
                </div>
                <div>
                  <Label htmlFor="short-leave-end">End Time</Label>
                  <Input
                    id="short-leave-end"
                    type="time"
                    value={data.end_time || ""}
                    onChange={(e) => {
                      setData({ ...data, end_time: e.target.value });
                      setFieldError((prev) => ({ ...prev, end_time: "" }));
                    }}
                    error={!!fielderror.end_time}
                    hint={fielderror.end_time || ""}
                  />
                </div>
                {shortLeaveHours && (
                  <p className="col-span-2 text-sm text-gray-500 dark:text-gray-400">
                    Short leave: {shortLeaveHours} hrs
                  </p>
                )}
              </div>
            ) : (
              <div className="w-full">
                <DatePicker
                  id="to-date-picker"
                  defaultDate={data.end_date.toString()}
                  label="to date"
                  placeholder="Select a date"
                  onChange={(dates, currentDateString) => {
                    console.log(dates);
                    // Handle your logic
                    setData({ ...data, end_date: currentDateString });
                  }}
                />
              </div>
            )}
            {/* Shown for every grade — grade 9 and above used to have this
                field hidden and were auto-approved. */}
            <div className="w-full my-3">
              <SearchableDropdown
                options={headOptions}
                placeholder="select approving authority"
                label="Section Head"
                id="head-dropdown"
                value={
                  headOptions.find(
                    (opt) => opt.value.split("-")[0] === `${data.head}`
                  )?.value || ""
                }
                onChange={(value) => {
                  const vals = value?.toString().split("-");
                  setData({
                    ...data,
                    head: parseInt(vals[0]),
                  });
                }}
                error={!!fielderror.head}
                hint={fielderror.head}
              />
            </div>
            <div className="w-full my-3">
              <Label>Approved By</Label>
              <Select
                options={approvedby.map((type) => ({
                  label: type,
                  value: type,
                }))}
                placeholder="Select an option"
                value={data.approved_by}
                onChange={(value) => {
                  setData({ ...data, approved_by: value?.toString() || "" });
                }}
                className="dark:bg-dark-900"
                error={!!fielderror.approved_by}
                hint={fielderror.approved_by}
              />
            </div>
            {/* Medical record upload — only for medical / sick leave. */}
            {attachmentAllowed && (
              <div className="w-full my-3">
                <Label>
                  Medical Record{" "}
                  <span className="text-gray-400">(optional)</span>
                </Label>
                <input
                  key={attachmentKey}
                  type="file"
                  accept={ATTACHMENT_EXTENSIONS.join(",")}
                  onChange={(e) => pickAttachment(e.target.files?.[0] ?? null)}
                  className={`h-11 w-full rounded-lg border px-4 py-2.5 text-sm text-gray-800 file:mr-3 file:rounded file:border-0 file:bg-brand-50 file:px-3 file:py-1 file:text-sm file:text-brand-600 dark:bg-gray-900 dark:text-white/90 dark:file:bg-brand-500/15 dark:file:text-brand-400 ${
                    attachmentError
                      ? "border-error-500"
                      : "border-gray-300 dark:border-gray-700"
                  }`}
                />
                {attachmentError ? (
                  <p className="mt-1 text-xs text-error-600 dark:text-error-500">
                    {attachmentError}
                  </p>
                ) : (
                  <p className="mt-1 text-xs text-gray-500 dark:text-gray-400">
                    {attachment
                      ? `Selected: ${attachment.name}`
                      : `Attach a prescription or medical certificate. ${ATTACHMENT_EXTENSIONS.join(
                          ", "
                        )} up to ${ATTACHMENT_MAX_MB} MB.`}
                  </p>
                )}
              </div>
            )}

            <div className="my-5">
              <TextArea
                value={data.reason}
                placeholder="Enter reason for leave"
                onChange={(value) => {
                  setData({ ...data, reason: value });
                }}
                error={!!fielderror.reason}
                hint={fielderror.reason}
              />
            </div>
          </div>
          <div className="w-full flex justify-center items-center">
            <Button
              size="sm"
              className="w-1/3 mt-7 ml-5"
              variant="primary"
              onClick={() => {
                // Handle your logic
                applyLeave(data);
              }}
            >
              Apply
            </Button>
          </div>
          <div className="mt-8 mb-3 flex flex-wrap items-baseline justify-between gap-2">
            <h4 className="text-lg font-semibold text-gray-800 dark:text-white/90">
              Leave Records
            </h4>
            {financialYear && (
              <span className="text-sm text-gray-500 dark:text-gray-400">
                Financial year {financialYear.label} ({financialYear.start} to{" "}
                {financialYear.end})
              </span>
            )}
          </div>
          {focusId && leavesLoaded && (
            <div
              ref={focusPanel}
              className="mb-4 scroll-mt-24 rounded-lg border border-brand-200 bg-brand-50 px-4 py-3 text-sm text-gray-700 dark:border-brand-500/30 dark:bg-brand-500/10 dark:text-gray-300"
            >
              <div className="mb-2 flex items-start justify-between gap-3">
                <span className="font-semibold text-gray-800 dark:text-white/90">
                  Leave from your notification
                </span>
                <button
                  type="button"
                  className="text-xs text-gray-500 hover:text-gray-700 dark:text-gray-400"
                  onClick={() => setFocusId(null)}
                >
                  Close
                </button>
              </div>
              {focusedRow ? (
                <>
                  <p>
                    <strong>{focusedRow.employee_name}</strong> (ERP {focusedRow.erp_id}) · {focusedRow.leave_type} ·{" "}
                    {focusedRow.start_date === focusedRow.end_date
                      ? moment(focusedRow.start_date).format("DD MMM YYYY")
                      : `${moment(focusedRow.start_date).format("DD MMM YYYY")} – ${moment(focusedRow.end_date).format("DD MMM YYYY")}`}
                    {focusedRow.created_at ? ` · applied ${moment(focusedRow.created_at).format("DD MMM YYYY, hh:mm A")}` : ""}
                  </p>
                  {focusedRow.reason ? <p className="mt-1">Reason: {focusedRow.reason}</p> : null}
                  <p className="mt-1">
                    {awaitsMe(focusedRow) ? (
                      <span className="font-medium text-warning-700 dark:text-warning-400">Waiting for your approval.</span>
                    ) : focusedRow.status?.toLowerCase() === "pending" ? (
                      <>
                        Still pending, now with <strong>{focusedRow.head_name || `ERP ${focusedRow.head_erpid}`}</strong>. No action is needed from you.
                      </>
                    ) : (
                      <>
                        Already <strong className="capitalize">{focusedRow.status}</strong>
                        {focusedRow.decided_by_name ? ` by ${focusedRow.decided_by_name}` : ""}
                        {focusedRow.decided_at ? ` on ${moment(focusedRow.decided_at).format("DD MMM YYYY, hh:mm A")}` : ""}
                        . No action is needed.
                        {focusedRow.remarks ? ` Remarks: ${focusedRow.remarks}` : ""}
                      </>
                    )}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {awaitsMe(focusedRow) && (
                      <>
                        <Button size="xs" variant="primary" onClick={() => setDecision({ row: focusedRow, action: "approve" })}>
                          Approve
                        </Button>
                        <Button size="xs" variant="outline" onClick={() => setDecision({ row: focusedRow, action: "forward" })}>
                          Forward
                        </Button>
                        <Button size="xs" variant="outline" onClick={() => setDecision({ row: focusedRow, action: "reject" })}>
                          Reject
                        </Button>
                      </>
                    )}
                    <Button size="xs" variant="outline" onClick={() => setTrackId(focusId)}>
                      Track
                    </Button>
                  </div>
                </>
              ) : (
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <span>
                    This leave is not in this financial year&apos;s list (it may belong to an earlier year or have been
                    removed). Track shows its full history.
                  </span>
                  <Button size="xs" variant="outline" onClick={() => setTrackId(focusId)}>
                    Track
                  </Button>
                </div>
              )}
            </div>
          )}
          {awaitingCount > 0 && (
            <div className="mb-3 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-warning-200 bg-warning-50 px-4 py-2.5 text-sm text-warning-700 dark:border-warning-500/30 dark:bg-warning-500/10 dark:text-warning-400">
              <span>
                <strong>{awaitingCount}</strong> request{awaitingCount === 1 ? "" : "s"} waiting for your approval.
              </span>
              {statusTab !== "awaiting" && (
                <button type="button" className="font-medium underline" onClick={() => setStatusTab("awaiting")}>
                  Show them
                </button>
              )}
            </div>
          )}
          <div className="mb-3 flex flex-wrap gap-2" role="tablist" aria-label="Filter leave records by status">
            {(
              [
                { key: "awaiting", label: "Awaiting my approval", tone: "warning" },
                { key: "pending", label: "Pending", tone: "warning" },
                { key: "approved", label: "Approved", tone: "success" },
                { key: "rejected", label: "Rejected", tone: "error" },
                { key: "cancelled", label: "Cancelled", tone: "gray" },
                { key: "all", label: "All", tone: "gray" },
              ] as { key: StatusTab; label: string; tone: string }[]
            )
              // "Awaiting my approval" only for people who approve leave.
              .filter((tab) => tab.key !== "awaiting" || awaitingCount > 0 || statusTab === "awaiting")
              .map((tab) => {
                const active = statusTab === tab.key;
                const countTone: Record<string, string> = {
                  warning: "bg-warning-100 text-warning-700 dark:bg-warning-500/20 dark:text-warning-400",
                  success: "bg-success-100 text-success-700 dark:bg-success-500/20 dark:text-success-400",
                  error: "bg-error-100 text-error-700 dark:bg-error-500/20 dark:text-error-400",
                  gray: "bg-gray-100 text-gray-700 dark:bg-white/10 dark:text-gray-300",
                };
                return (
                  <button
                    key={tab.key}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setStatusTab(tab.key)}
                    className={`inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-sm font-medium transition ${
                      active
                        ? "border-brand-500 bg-brand-500 text-white"
                        : "border-gray-200 text-gray-600 hover:bg-gray-50 dark:border-gray-700 dark:text-gray-300 dark:hover:bg-white/5"
                    }`}
                  >
                    {tab.label}
                    <span
                      className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
                        active ? "bg-white/20 text-white" : countTone[tab.tone]
                      }`}
                    >
                      {statusCounts[tab.key]}
                    </span>
                  </button>
                );
              })}
          </div>
          <EnhancedDataTable<AttendanceRow>
            data={tableRows}
            columns={columns}
            keepPageOnDataChange
            pageSize={20}
            getExportHeaders={exportHeaders}
            getExportRows={exportRows}
          />
          <LeaveDecisionModal
            target={decision ? { ...decision.row, id: decision.row.id as number } : null}
            action={decision?.action ?? "approve"}
            onClose={() => setDecision(null)}
            onDone={handleDecisionDone}
          />
          <LeaveTimelineModal leaveId={trackId} onClose={() => setTrackId(null)} />
        </ComponentCard>
      </div>
    </>
  );
}
