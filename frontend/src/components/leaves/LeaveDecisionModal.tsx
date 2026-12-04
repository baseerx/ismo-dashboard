import { useEffect, useState } from "react";
import axios from "../../api/axios";
import { Modal } from "../ui/modal";
import Button from "../ui/button/Button";
import Label from "../form/Label";
import TextArea from "../form/input/TextArea";
import SearchableDropdown from "../form/input/SearchableDropDown";

/**
 * Approve, reject or forward one pending leave.
 *
 * Remarks are required to reject (the server enforces the same rule) and
 * optional to approve. Forwarding hands the leave to another officer in the
 * applicant's or the approver's section, e.g. when it reached the wrong
 * person; remarks are optional there too.
 */

export type DecisionAction = "approve" | "reject" | "forward";

export type DecisionTarget = {
  id: number;
  employee_name?: string;
  erp_id?: number | string;
  leave_type?: string;
  start_date?: string;
  end_date?: string;
};

type Officer = { erp_id: number; name: string; designation: string; grade: string; section: string };

const MIN_REMARKS = 3;

const authHeaders = () => {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : undefined;
};

const TITLES: Record<DecisionAction, string> = {
  approve: "Approve leave",
  reject: "Reject leave",
  forward: "Forward leave",
};

export default function LeaveDecisionModal({
  target,
  action,
  onClose,
  onDone,
}: {
  target: DecisionTarget | null;
  action: DecisionAction;
  onClose: () => void;
  /** Called with the server's summary of the updated leave. */
  onDone: (action: DecisionAction, leave: Record<string, unknown>) => void;
}) {
  const [remarks, setRemarks] = useState("");
  const [officer, setOfficer] = useState<string | number>("");
  const [officers, setOfficers] = useState<Officer[]>([]);
  const [loadingOfficers, setLoadingOfficers] = useState(false);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    setRemarks("");
    setOfficer("");
    setProblem(null);
    if (!target || action !== "forward") return;
    let cancelled = false;
    setLoadingOfficers(true);
    axios
      .get(`/leaves/forward-options/${target.id}/`, { headers: authHeaders() })
      .then((response) => !cancelled && setOfficers(response.data?.options ?? []))
      .catch((error) => !cancelled && setProblem(error?.response?.data?.error ?? "Could not load officers"))
      .finally(() => !cancelled && setLoadingOfficers(false));
    return () => {
      cancelled = true;
    };
    // Keyed on the id: the parent passes a fresh object on every render, and
    // re-running this would wipe the remarks being typed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target?.id, action]);

  if (!target) return null;

  // Only a rejection must give a reason; approving and forwarding don't.
  const needsRemarks = action === "reject";
  const remarksMissing = needsRemarks && remarks.trim().length < MIN_REMARKS;
  const canSubmit = !saving && !remarksMissing && (action !== "forward" || !!officer);

  const submit = async () => {
    if (!canSubmit) return;
    setSaving(true);
    setProblem(null);
    try {
      const response =
        action === "forward"
          ? await axios.post(
              "/leaves/forward/",
              { recordid: target.id, to_erp_id: Number(officer), remarks: remarks.trim() },
              { headers: authHeaders() }
            )
          : await axios.post(
              "/leaves/approve/",
              { recordid: target.id, action, remarks: remarks.trim() },
              { headers: authHeaders() }
            );
      onDone(action, response.data?.leave ?? {});
    } catch (error) {
      setProblem((error as { response?: { data?: { error?: string } } })?.response?.data?.error ?? `Could not ${action} this leave`);
    } finally {
      setSaving(false);
    }
  };

  const period =
    target.start_date && target.end_date && target.start_date !== target.end_date
      ? `${target.start_date} to ${target.end_date}`
      : target.start_date;

  return (
    <Modal isOpen onClose={saving ? () => {} : onClose} className="max-w-[560px] m-4">
      <div className="p-6 sm:p-8">
        <h4 className="mb-1 text-xl font-semibold text-gray-800 dark:text-white/90">{TITLES[action]}</h4>
        <p className="mb-5 text-sm text-gray-500 dark:text-gray-400">
          {target.employee_name} (ERP {target.erp_id}) · {target.leave_type} · {period}
        </p>

        {action === "forward" && (
          <div className="mb-4">
            <Label>Forward to</Label>
            <SearchableDropdown
              options={officers.map((o) => ({
                value: o.erp_id,
                label: `${o.name} (${o.erp_id}) - ${o.designation}${o.grade ? `, ${o.grade}` : ""} · ${o.section}`,
              }))}
              value={officer}
              onChange={setOfficer}
              placeholder={loadingOfficers ? "Loading officers..." : "Search an officer in the section"}
              disabled={loadingOfficers}
            />
          </div>
        )}

        <div className="mb-2">
          <Label htmlFor="leave-remarks">
            Remarks {needsRemarks ? <span className="text-error-500">*</span> : <span className="text-gray-400">(optional)</span>}
          </Label>
          <TextArea
            id="leave-remarks"
            rows={3}
            value={remarks}
            onChange={setRemarks}
            placeholder={
              action === "forward"
                ? "e.g. Sent to me by mistake; please decide"
                : action === "approve"
                ? "e.g. Approved; arrange your work handover"
                : "e.g. Rejected due to project deadline"
            }
            error={needsRemarks && remarks.length > 0 && remarksMissing}
            hint={needsRemarks ? "Required. The employee will see these remarks." : ""}
          />
        </div>

        {problem && <p className="mb-3 text-sm text-error-500">{problem}</p>}

        <div className="mt-5 flex justify-end gap-3">
          <Button size="sm" variant="outline" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button size="sm" variant="primary" onClick={submit} disabled={!canSubmit}>
            {saving ? "Saving..." : TITLES[action].split(" ")[0]}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
