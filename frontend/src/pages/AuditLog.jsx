import { useState } from "react";
import { api } from "../api";
import { StationSelect } from "../shared";
import { Card, ErrorNote, Page, Table, fmt, useLoad } from "../ui";

const ACTIONS = ["", "staff_create", "staff_update", "staff_app_login_create", "staff_app_login_reset", "staff_activate", "staff_blacklist", "staff_whitelist", "staff_deactivate", "face_template_delete", "face_template_enroll", "role_change", "audit_trigger", "audit_response", "audit_timeout", "geofence_change", "settings_change", "attendance_rejected", "bulk_upload", "login_failed"];

export default function AuditLog() {
  const [station, setStation] = useState("");
  const [action, setAction] = useState("");
  const [offset, setOffset] = useState(0);
  const limit = 50;
  const { data, error } = useLoad(() => api.get("/api/audit-log", { station_id: station, action, limit, offset }), [station, action, offset]);
  const [open, setOpen] = useState(null);

  return (
    <Page title="Compliance Audit Log">
      <Card>
        <div className="row" style={{ marginBottom: 12 }}>
          <StationSelect value={station} onChange={(v) => { setStation(v); setOffset(0); }} />
          <select value={action} onChange={(e) => { setAction(e.target.value); setOffset(0); }}>
            {ACTIONS.map((a) => <option key={a} value={a}>{a || "All actions"}</option>)}
          </select>
        </div>
        <ErrorNote error={error} />
        <Table
          rows={data?.items}
          onRow={(r) => setOpen(open === r.id ? null : r.id)}
          columns={[
            { title: "When", render: (r) => fmt.dt(r.timestamp) },
            { title: "Actor", key: "actor" },
            { title: "Action", key: "action" },
            { title: "Target", render: (r) => `${r.target_type} ${String(r.target_id).slice(0, 8)}` },
            { title: "Reason", render: (r) => r.reason || "" },
            { title: "Detail", render: (r) => (open === r.id ? <pre>{JSON.stringify(r.detail, null, 2)}</pre> : r.detail ? "▸" : "") },
          ]}
        />
        {data && (
          <div className="row end">
            <span className="muted">{data.total} entries</span>
            <button className="btn small" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - limit))}>Prev</button>
            <button className="btn small" disabled={offset + limit >= data.total} onClick={() => setOffset(offset + limit)}>Next</button>
          </div>
        )}
      </Card>
    </Page>
  );
}
