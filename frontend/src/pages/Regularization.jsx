import { useState } from "react";
import { api } from "../api";
import { StationSelect } from "../shared";
import { Card, ErrorNote, Page, ReasonDialog, Status, Table, fmt, useAction, useLoad } from "../ui";

/** Attendance regularization requests (forgot to punch IN / OUT / both). Approving adds the missing punch(es). */
export default function Regularization() {
  const run = useAction();
  const [station, setStation] = useState("");
  const [status, setStatus] = useState("pending");
  const [mineOnly, setMineOnly] = useState(false);
  const [rejecting, setRejecting] = useState(null);
  const { data, error, reload } = useLoad(() => api.get("/api/regularizations", { station_id: station, status }), [station, status], { poll: 30000 });
  const rows = mineOnly ? data?.filter((r) => r.can_decide) : data;
  const waiting = data?.filter((r) => r.can_decide).length || 0;
  const times = (r) => [r.in_time && `IN ${r.in_time}`, r.out_time && `OUT ${r.out_time}`].filter(Boolean).join(" · ");

  return (
    <Page title="Attendance Regularization">
      <Card>
        <div className="row" style={{ marginBottom: 12 }}>
          <StationSelect value={station} onChange={setStation} />
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">Any status</option>
            {["pending", "approved", "rejected", "cancelled"].map((s) => <option key={s} value={s}>{s[0].toUpperCase() + s.slice(1)}</option>)}
          </select>
          <label className="row" style={{ gap: 4 }}>
            <input type="checkbox" checked={mineOnly} onChange={(e) => setMineOnly(e.target.checked)} />
            Only what I can approve {waiting > 0 && <span className="badge warn">{waiting}</span>}
          </label>
          <span className="muted">Approving adds the missing punch(es) to attendance, marked as “regularized”.</span>
        </div>
        <ErrorNote error={error} />
        <Table
          rows={rows}
          empty="No regularization requests"
          columns={[
            { title: "Staff", render: (r) => <>{r.staff_name} <span className="muted">{r.employee_code}</span></> },
            { title: "Date", key: "date" },
            { title: "Request", key: "kind_label" },
            { title: "Times", render: times },
            { title: "Reason", key: "reason" },
            { title: "Manager", render: (r) => r.approver_name || <span className="muted">none (branch approvers)</span> },
            { title: "Status", render: (r) => <Status value={r.status} /> },
            { title: "Decided", render: (r) => (r.decided_by_name ? <span title={r.decision_note || ""}>{r.decided_by_name}<div className="muted">{fmt.dt(r.decided_at)}</div></span> : "") },
            {
              title: "",
              render: (r) => r.can_decide && (
                <span className="row">
                  <button className="btn small" onClick={() => run(async () => { await api.post(`/api/regularizations/${r.id}/decide`, { status: "approved" }); reload(); }, "Approved - punches added")}>Approve</button>
                  <button className="btn small danger" onClick={() => setRejecting(r)}>Reject</button>
                </span>
              ),
            },
          ]}
        />
      </Card>
      {rejecting && <ReasonDialog danger minLength={3} title="Reject regularization" confirmLabel="Reject" onClose={() => setRejecting(null)}
        onSubmit={(reason) => run(async () => { await api.post(`/api/regularizations/${rejecting.id}/decide`, { status: "rejected", reason }); reload(); }, "Rejected")} />}
    </Page>
  );
}
