import { useMemo, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { StationSelect, stationName, useStations } from "../shared";
import { Card, ErrorNote, Field, Modal, Page, Status, Table, useAction, useLoad } from "../ui";

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const hrs = (m) => {
  const n = Number(m) || 0;
  return `${Math.round((n / 60) * 100) / 100} h`;
};
const offs = (list) => (list?.length ? [...list].sort().map((d) => WEEKDAYS[d]).join(", ") : "None");
export const shiftRule = (s) =>
  `Present if worked ≥ ${hrs(s.full_day_minutes)} (even if late), half day if ≥ ${hrs(s.half_day_minutes)}, late after ${s.start_time} + ${s.grace_minutes} min grace`;

export default function Shifts() {
  const { can } = useAuth();
  const canEdit = can("shifts.write");
  const stations = useStations();
  const [station, setStation] = useState("");
  const [editing, setEditing] = useState(null);
  const shifts = useLoad(() => api.get("/api/shifts", { station_id: station }), [station]);
  const allShifts = useLoad(() => api.get("/api/shifts"), []);
  const reload = () => { shifts.reload(); allShifts.reload(); };
  const branchLabel = (id) => (id ? stationName(stations, id) : "All branches");

  return (
    <Page title="Shifts" actions={<StationSelect value={station} onChange={setStation} />}>
      <Card title="Shifts" actions={canEdit && <button className="btn small primary" onClick={() => setEditing({})}>+ New shift</button>}>
        <ErrorNote error={shifts.error} />
        <Table
          rows={shifts.data}
          empty="No shifts yet"
          onRow={canEdit ? (s) => setEditing(s) : undefined}
          columns={[
            { title: "Name", render: (s) => <b>{s.name}</b> },
            { title: "Timing", render: (s) => `${s.start_time} – ${s.end_time}` },
            { title: "Grace", render: (s) => `${s.grace_minutes} min` },
            { title: "Full day", render: (s) => hrs(s.full_day_minutes) },
            { title: "Half day", render: (s) => hrs(s.half_day_minutes) },
            { title: "Weekly off", render: (s) => offs(s.weekly_offs) },
            { title: "Branch", render: (s) => branchLabel(s.station_id) },
            { title: "Members", render: (s) => s.members ?? 0 },
            { title: "Status", render: (s) => <Status value={s.status} /> },
          ]}
        />
        {canEdit && shifts.data?.length > 0 && <div className="muted" style={{ marginTop: 8 }}>Click a shift to edit it.</div>}
      </Card>

      <AssignShifts shifts={allShifts.data || []} onChanged={reload} canEdit={canEdit} />

      {editing && <ShiftForm shift={editing} stations={stations} onClose={() => setEditing(null)} onDone={reload} />}
    </Page>
  );
}

function ShiftForm({ shift, stations, onClose, onDone }) {
  const run = useAction();
  const isNew = !shift.id;
  const [f, setF] = useState({
    station_id: shift.station_id || "",
    name: shift.name || "",
    start_time: shift.start_time || "09:30",
    end_time: shift.end_time || "18:30",
    status: shift.status || "active",
    grace_minutes: shift.grace_minutes ?? 15,
    full_hours: (shift.full_day_minutes ?? 540) / 60,
    half_hours: (shift.half_day_minutes ?? 270) / 60,
    weekly_offs: shift.weekly_offs || [6],
  });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const toggleDay = (d) => setF({ ...f, weekly_offs: f.weekly_offs.includes(d) ? f.weekly_offs.filter((x) => x !== d) : [...f.weekly_offs, d].sort() });
  const body = {
    station_id: f.station_id || null,
    name: f.name.trim(),
    start_time: f.start_time,
    end_time: f.end_time,
    status: f.status,
    grace_minutes: Number(f.grace_minutes) || 0,
    full_day_minutes: Math.round(Number(f.full_hours) * 60),
    half_day_minutes: Math.round(Number(f.half_hours) * 60),
    weekly_offs: f.weekly_offs,
  };
  const valid = body.name && body.start_time && body.end_time && body.full_day_minutes >= 30 && body.half_day_minutes <= body.full_day_minutes;

  return (
    <Modal title={isNew ? "New shift" : `Edit shift · ${shift.name}`} onClose={onClose}>
      <div className="form-grid">
        <Field label="Name"><input autoFocus value={f.name} onChange={set("name")} placeholder="e.g. General" /></Field>
        <Field label="Branch">
          <select value={f.station_id} onChange={set("station_id")}>
            <option value="">All branches</option>
            {stations.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </Field>
        <Field label="Start time"><input type="time" value={f.start_time} onChange={set("start_time")} /></Field>
        <Field label="End time"><input type="time" value={f.end_time} onChange={set("end_time")} /></Field>
        <Field label="Grace (minutes)"><input type="number" min="0" max="240" value={f.grace_minutes} onChange={set("grace_minutes")} /></Field>
        <Field label="Status">
          <select value={f.status} onChange={set("status")}><option value="active">Active</option><option value="inactive">Inactive</option></select>
        </Field>
        <Field label="Full day (hours)"><input type="number" min="0.5" max="24" step="0.25" value={f.full_hours} onChange={set("full_hours")} /></Field>
        <Field label="Half day (hours)"><input type="number" min="0" max="24" step="0.25" value={f.half_hours} onChange={set("half_hours")} /></Field>
      </div>
      <Field label="Weekly off">
        <div className="row">
          {WEEKDAYS.map((d, i) => (
            <label key={d} className="row" style={{ gap: 4 }}>
              <input type="checkbox" checked={f.weekly_offs.includes(i)} onChange={() => toggleDay(i)} />{d}
            </label>
          ))}
        </div>
      </Field>
      <div className="note">{shiftRule(body)}</div>
      <div className="row end" style={{ marginTop: 12 }}>
        <button className="btn ghost" onClick={onClose}>Cancel</button>
        <button className="btn primary" disabled={!valid} onClick={async () => {
          const ok = await run(() => (isNew ? api.post("/api/shifts", body) : api.put(`/api/shifts/${shift.id}`, body)), isNew ? "Shift created" : "Shift saved");
          if (ok) { onDone(); onClose(); }
        }}>{isNew ? "Create" : "Save"}</button>
      </div>
    </Modal>
  );
}

function AssignShifts({ shifts, onChanged, canEdit }) {
  const run = useAction();
  const stations = useStations();
  const [branch, setBranch] = useState("");
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState(new Set());
  const [bulkShift, setBulkShift] = useState("");
  const staff = useLoad(() => api.get("/api/staff", { station_id: branch, q, limit: 500 }), [branch, q]);
  const rows = staff.data?.items || [];
  const byId = useMemo(() => Object.fromEntries(shifts.map((s) => [s.id, s])), [shifts]);
  const usable = (stationId) => shifts.filter((s) => s.status === "active" && (!s.station_id || !stationId || s.station_id === stationId));

  const toggle = (id) => { const n = new Set(picked); n.has(id) ? n.delete(id) : n.add(id); setPicked(n); };
  const allPicked = rows.length > 0 && rows.every((r) => picked.has(r.id));
  const assign = async (ids, shiftId) => {
    const r = await run(() => api.put("/api/shifts/assign", { staff_ids: ids, shift_id: shiftId || null }), shiftId ? "Shift assigned" : "Reset to default shift");
    if (r) { staff.reload(); onChanged(); }
    return r;
  };

  return (
    <Card title="Assign shift">
      <div className="row" style={{ marginBottom: 12 }}>
        <StationSelect value={branch} onChange={(v) => { setBranch(v); setPicked(new Set()); }} />
        <input placeholder="Search name / code" value={q} onChange={(e) => setQ(e.target.value)} />
        <span className="muted">Employees without a shift follow the branch / company default.</span>
      </div>

      {canEdit && picked.size > 0 && (
        <div className="bulk-bar">
          <b>{picked.size} selected</b>
          <select value={bulkShift} onChange={(e) => setBulkShift(e.target.value)}>
            <option value="">Default (branch/company)</option>
            {usable(branch).map((s) => <option key={s.id} value={s.id}>{s.name} · {s.start_time}–{s.end_time}</option>)}
          </select>
          <button className="btn primary" onClick={async () => { if (await assign([...picked], bulkShift)) setPicked(new Set()); }}>
            {bulkShift ? "Assign shift" : "Reset to default"}
          </button>
          <button className="btn ghost" onClick={() => setPicked(new Set())}>Clear</button>
        </div>
      )}

      <ErrorNote error={staff.error} />
      {!staff.data ? <div className="empty">Loading…</div> : rows.length === 0 ? <div className="empty">No employees</div> : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                {canEdit && <th style={{ width: 32 }}><input type="checkbox" checked={allPicked} onChange={() => setPicked(allPicked ? new Set() : new Set(rows.map((r) => r.id)))} /></th>}
                <th>Employee</th><th>Branch</th><th>Department</th><th>Shift</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((s) => (
                <tr key={s.id}>
                  {canEdit && <td><input type="checkbox" checked={picked.has(s.id)} onChange={() => toggle(s.id)} /></td>}
                  <td><b>{s.name}</b> <span className="muted">{s.employee_code}</span><div className="muted">{s.custom_fields?.designation || ""}</div></td>
                  <td>{stationName(stations, s.station_id)}</td>
                  <td>{s.custom_fields?.department || "-"}</td>
                  <td>
                    {canEdit ? (
                      <select value={s.shift_id || ""} onChange={(e) => assign([s.id], e.target.value)} style={{ minWidth: 220 }}>
                        <option value="">Default (branch/company)</option>
                        {usable(s.station_id).map((sh) => <option key={sh.id} value={sh.id}>{sh.name} · {sh.start_time}–{sh.end_time}</option>)}
                        {s.shift_id && !usable(s.station_id).some((sh) => sh.id === s.shift_id) && (
                          <option value={s.shift_id}>{byId[s.shift_id]?.name || "Other shift"}</option>
                        )}
                      </select>
                    ) : s.shift_id ? (byId[s.shift_id]?.name || "Assigned") : <span className="muted">Default (branch/company)</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
