import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { StationSelect } from "../shared";
import { Card, ErrorNote, Page, Status, Table, fmt, useLoad } from "../ui";

export default function Dashboard() {
  const { can } = useAuth();
  const [station, setStation] = useState("");
  const sum = useLoad(() => api.get("/api/dashboard/summary", { station_id: station }), [station], { poll: 15000 });
  const live = useLoad(() => (can("attendance.read") ? api.get("/api/dashboard/live", { station_id: station }) : []), [station], { poll: 8000 });
  const s = sum.data;
  const stat = (label, value, tone) => (
    <div className="stat"><b style={tone ? { color: `var(--${tone})` } : undefined}>{value ?? "-"}</b><span>{label}</span></div>
  );
  const audits = s?.audits_last_24h || {};

  return (
    <Page title="Live Attendance" actions={<StationSelect value={station} onChange={setStation} />}>
      <ErrorNote error={sum.error} />
      <div className="grid">
        {stat("Staff in scope", s?.total_staff)}
        {stat("Present (last 24h)", s?.present_last_24h, "good")}
        {stat("Accepted punches (24h)", s?.punches_last_24h)}
        {stat("Rejected punches (24h)", s?.rejected_last_24h, s?.rejected_last_24h ? "bad" : undefined)}
        {stat("Pending KYC", s?.pending_kyc, s?.pending_kyc ? "warn" : undefined)}
        {stat("Docs expiring / expired", s?.documents_expiring_or_expired, s?.documents_expiring_or_expired ? "warn" : undefined)}
        {stat("Audits verified (24h)", audits.verified || 0, "good")}
        {stat("Audits missed / failed (24h)", (audits.timed_out || 0) + (audits.non_compliant || 0), (audits.timed_out || audits.non_compliant) ? "bad" : undefined)}
      </div>
      <Card title="Recent punches" actions={<span className="muted">auto-refreshes every 8 s</span>}>
        <ErrorNote error={live.error} />
        <Table
          rows={live.data}
          columns={[
            { title: "Time", render: (r) => fmt.dt(r.captured_at_utc) },
            { title: "Staff", render: (r) => `${r.staff_name} (${r.employee_code})` },
            { title: "Punch", key: "punch_type" },
            { title: "Method", render: (r) => `${r.capture_method}${r.is_offline_captured ? " · offline" : ""}` },
            { title: "Face score", render: (r) => fmt.score(r.face_match_score) },
            { title: "Geo", render: (r) => (r.geo_fence_result === null ? "-" : r.geo_fence_result ? "inside" : "outside") },
            { title: "Result", render: (r) => <Status value={r.status} /> },
            { title: "Reason", render: (r) => r.reject_reason || "" },
          ]}
        />
      </Card>
    </Page>
  );
}
