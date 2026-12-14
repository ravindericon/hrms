import { useMemo, useState } from "react";
import { api } from "../api";
import { StationSelect, stationName, useStations } from "../shared";
import { Card, ErrorNote, Page, useAction, useLoad } from "../ui";

/** Who reports to whom. A reporting manager approves the employee's leave and attendance corrections. */
export default function ManagerMapping() {
  const run = useAction();
  const stations = useStations();
  const [branch, setBranch] = useState("");
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState("all");
  const [picked, setPicked] = useState(new Set());
  const [bulkManager, setBulkManager] = useState("");
  const staff = useLoad(() => api.get("/api/staff", { station_id: branch, q, limit: 500 }), [branch, q]);
  const candidates = useLoad(() => api.get("/api/staff/manager-candidates"), []).data || [];

  const rows = useMemo(() => {
    const items = staff.data?.items || [];
    return filter === "none" ? items.filter((s) => !s.manager_user_id) : filter === "has" ? items.filter((s) => s.manager_user_id) : items;
  }, [staff.data, filter]);
  const unassigned = (staff.data?.items || []).filter((s) => !s.manager_user_id).length;
  // team sizes per manager (from what is loaded)
  const teamSize = useMemo(() => {
    const m = {};
    (staff.data?.items || []).forEach((s) => { if (s.manager_user_id) m[s.manager_user_id] = (m[s.manager_user_id] || 0) + 1; });
    return m;
  }, [staff.data]);

  const toggle = (id) => { const n = new Set(picked); n.has(id) ? n.delete(id) : n.add(id); setPicked(n); };
  const allPicked = rows.length > 0 && rows.every((r) => picked.has(r.id));
  const assignOne = (s, managerId) => run(async () => {
    await api.put(`/api/staff/${s.id}/manager`, { manager_user_id: managerId || null });
    staff.reload();
  }, managerId ? "Manager assigned" : "Manager removed");

  const managerOptions = (selfEmail) => candidates.filter((u) => u.email !== selfEmail).map((u) => (
    <option key={u.id} value={u.id}>{u.name} · {u.role_label}{teamSize[u.id] ? ` (${teamSize[u.id]})` : ""}</option>
  ));

  return (
    <Page title="Manager Mapping">
      <Card>
        <div className="row" style={{ marginBottom: 12 }}>
          <StationSelect value={branch} onChange={(v) => { setBranch(v); setPicked(new Set()); }} />
          <input placeholder="Search name / code" value={q} onChange={(e) => setQ(e.target.value)} />
          <select value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="all">Everyone</option>
            <option value="none">Without a manager {unassigned ? `(${unassigned})` : ""}</option>
            <option value="has">With a manager</option>
          </select>
          <span className="muted">The reporting manager approves leave and attendance corrections, in the dashboard and in the app.</span>
        </div>

        {picked.size > 0 && (
          <div className="bulk-bar">
            <b>{picked.size} selected</b>
            <select value={bulkManager} onChange={(e) => setBulkManager(e.target.value)}>
              <option value="">— remove manager —</option>
              {managerOptions(null)}
            </select>
            <button className="btn primary" onClick={async () => {
              const r = await run(() => api.put("/api/staff/manager-bulk", { staff_ids: [...picked], manager_user_id: bulkManager || null }), "Managers updated");
              if (r) { setPicked(new Set()); staff.reload(); }
            }}>{bulkManager ? "Assign manager" : "Remove manager"}</button>
            <button className="btn ghost" onClick={() => setPicked(new Set())}>Clear</button>
          </div>
        )}

        <ErrorNote error={staff.error} />
        {!staff.data ? <div className="empty">Loading…</div> : rows.length === 0 ? <div className="empty">No employees</div> : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th style={{ width: 32 }}><input type="checkbox" checked={allPicked} onChange={() => setPicked(allPicked ? new Set() : new Set(rows.map((r) => r.id)))} /></th>
                  <th>Employee</th><th>Branch</th><th>Department</th><th>Reporting manager</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((s) => (
                  <tr key={s.id}>
                    <td><input type="checkbox" checked={picked.has(s.id)} onChange={() => toggle(s.id)} /></td>
                    <td><b>{s.name}</b> <span className="muted">{s.employee_code}</span><div className="muted">{s.custom_fields?.designation || ""}</div></td>
                    <td>{stationName(stations, s.station_id)}</td>
                    <td>{s.custom_fields?.department || "-"}</td>
                    <td>
                      <select value={s.manager_user_id || ""} onChange={(e) => assignOne(s, e.target.value)} style={{ minWidth: 220 }}>
                        <option value="">— none —</option>
                        {managerOptions(s.app_login_email)}
                      </select>
                      {!s.manager_user_id && <span className="badge warn" style={{ marginLeft: 6 }}>no manager</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </Page>
  );
}
