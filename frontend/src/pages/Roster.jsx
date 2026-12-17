import { useMemo, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { StationSelect, useStations } from "../shared";
import { Card, ErrorNote, Field, Modal, Page, useAction, useLoad } from "../ui";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const iso = (d) => d.toISOString().slice(0, 10);
const addDays = (s, n) => { const d = new Date(`${s}T00:00:00`); d.setDate(d.getDate() + n); return iso(d); };
const PALETTE = ["#E3F4FD", "#FEF4DC", "#E8F5E9", "#F3E8FD", "#FDECEA", "#E0F2F1"];
const INK = ["#0078B8", "#8A6100", "#1B7A35", "#6B3FA0", "#A0281C", "#0F766E"];
const LEAVE_LABEL = { casual: "CL", sick: "SL", earned: "EL", unpaid: "LWP", outdoor_duty: "OD" };

/** Shift roster + nozzle allotment for one branch: policy, auto-generate, a staff × day grid with manual overrides. */
export default function Roster() {
  const { can } = useAuth();
  const canEdit = can("shifts.write");
  const stations = useStations();
  const [station, setStation] = useState("");
  const st = station || stations[0]?.id || "";
  const [start, setStart] = useState(() => iso(new Date()));
  const [days, setDays] = useState(14);
  const end = addDays(start, days - 1);
  const grid = useLoad(() => (st ? api.get("/api/roster/grid", { station_id: st, start, end }) : null), [st, start, end]);
  const [cell, setCell] = useState(null);
  const [showPolicy, setShowPolicy] = useState(false);
  const run = useAction();
  const g = grid.data;

  const colour = useMemo(() => {
    const m = {};
    (g?.shifts || []).forEach((s, i) => { m[s.id] = i % PALETTE.length; });
    return m;
  }, [g]);
  const flagged = useMemo(() => {
    const m = {};
    (g?.flags || []).forEach((f) => { (m[f.staff_id] ||= []).push(f); });
    return m;
  }, [g]);

  const generate = () => run(async () => {
    const r = await api.post("/api/roster/generate", { station_id: st, start, end });
    grid.reload();
    return r;
  }, "Roster generated for the selected dates");

  return (
    <Page
      title="Roster & Nozzles"
      actions={
        <div className="row">
          <StationSelect value={st} onChange={setStation} required />
          <input type="date" value={start} onChange={(e) => setStart(e.target.value)} aria-label="From" />
          <select value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Days">
            {[7, 14, 21, 28].map((n) => <option key={n} value={n}>{n} days</option>)}
          </select>
        </div>
      }
    >
      <ErrorNote error={grid.error} />
      {g && (
        <>
          <Card
            title="Roster policy"
            actions={canEdit && (
              <span className="row">
                <button className="btn small" onClick={() => setShowPolicy(true)}>Edit policy</button>
                {can("roster.generate") && <button className="btn small primary" onClick={generate}>Generate {days} days</button>}
              </span>
            )}
          >
            <PolicySummary policy={g.policy} thresholds={g.thresholds} shifts={g.shifts} />
          </Card>

          {g.flags.length > 0 && (
            <div className="alert">
              <b>{g.flags.length} repetitive-duty warning{g.flags.length > 1 ? "s" : ""}: </b>
              {g.flags.map((f) => {
                const who = g.staff.find((s) => s.id === f.staff_id)?.name;
                return `${who} on ${f.kind} ${f.value} for ${f.days} days`;
              }).join(" · ")}
            </div>
          )}

          <Card title={`${g.station.name} · ${g.staff.length} staff`}>
            <div className="row" style={{ flexWrap: "wrap", gap: 12, marginBottom: 10 }}>
              {g.shifts.map((s) => (
                <span key={s.id} className="badge" style={{ background: PALETTE[colour[s.id]], color: INK[colour[s.id]] }}>
                  {s.name} {s.start_time}–{s.end_time}
                </span>
              ))}
              <span className="muted">Dashed border = set by hand (kept when regenerating) · ⛽ = nozzle · OD = outdoor duty</span>
            </div>
            {g.shifts.length === 0 ? (
              <div className="empty">No active shifts for this branch. Create one under Shifts first.</div>
            ) : (
              <div className="table-wrap">
                <table className="roster">
                  <thead>
                    <tr>
                      <th className="roster-name">Staff</th>
                      {g.dates.map((d) => {
                        const dt = new Date(`${d}T00:00:00`);
                        const wd = (dt.getDay() + 6) % 7;
                        const off = g.policy?.weekly_off_weekday === wd;
                        return (
                          <th key={d} className={off ? "roster-off" : ""}>
                            <div>{WEEKDAYS[wd]}</div>
                            <div className="muted">{dt.getDate()}</div>
                          </th>
                        );
                      })}
                    </tr>
                  </thead>
                  <tbody>
                    {g.staff.map((s) => (
                      <tr key={s.id}>
                        <td className="roster-name">
                          <b>{s.name}</b>
                          <div className="muted">{s.employee_code}{flagged[s.id] && <span className="badge warn" style={{ marginLeft: 6 }}>repetitive</span>}</div>
                        </td>
                        {g.dates.map((d) => {
                          const c = g.cells[`${s.id}|${d}`] || {};
                          const sh = c.shift && g.shifts.find((x) => x.id === c.shift.shift_id);
                          const i = sh ? colour[sh.id] : null;
                          return (
                            <td key={d}>
                              <button
                                className="roster-cell"
                                disabled={!canEdit}
                                onClick={() => setCell({ staff: s, date: d, c })}
                                style={sh ? { background: PALETTE[i], color: INK[i], borderStyle: c.shift.generated_by === "manual" ? "dashed" : "solid", borderColor: INK[i] } : undefined}
                                title={sh ? `${sh.name}${c.nozzle ? ` · nozzle ${c.nozzle.number}` : ""}` : "Not rostered"}
                              >
                                {c.leave ? <span className="roster-leave">{LEAVE_LABEL[c.leave] || "L"}</span> : null}
                                {sh ? <span>{sh.name.slice(0, 3)}</span> : !c.leave && <span className="muted">–</span>}
                                {c.nozzle && <small style={{ borderStyle: c.nozzle.generated_by === "manual" ? "dashed" : "solid" }}>⛽{c.nozzle.number}</small>}
                              </button>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
      {showPolicy && g && (
        <PolicyDialog station={st} policy={g.policy} onClose={() => setShowPolicy(false)} onSaved={() => { setShowPolicy(false); grid.reload(); }} />
      )}
      {cell && g && (
        <CellDialog cell={cell} grid={g} onClose={() => setCell(null)} onSaved={() => { setCell(null); grid.reload(); }} />
      )}
    </Page>
  );
}

function PolicySummary({ policy, thresholds, shifts }) {
  if (!policy) {
    return <p className="muted">No policy yet - defaults apply (rotate every 7 days, no nozzles). Click Edit policy to set nozzles and automation.</p>;
  }
  return (
    <div className="kv" style={{ gridTemplateColumns: "150px 1fr" }}>
      <span>Shift rotation</span><b>every {policy.rotation_days} days across {shifts.length} shift(s)</b>
      <span>Weekly off</span><b>{policy.weekly_off_weekday === null || policy.weekly_off_weekday === undefined ? "None" : WEEKDAYS[policy.weekly_off_weekday]}</b>
      <span>Nozzles</span><b>{policy.nozzle_count ? `${policy.nozzle_count} (move after ${policy.max_consecutive_same_nozzle} day(s) on one)` : "Not used"}</b>
      <span>Automation</span><b>{policy.auto_generate ? `On - kept ${policy.horizon_days} days ahead every night` : "Off - generate by hand"}</b>
      <span>Alerts</span><b>same shift ≥ {thresholds.shift} days, same nozzle ≥ {thresholds.nozzle} days</b>
    </div>
  );
}

function PolicyDialog({ station, policy, onClose, onSaved }) {
  const run = useAction();
  const [p, setP] = useState({
    rotation_days: 7, max_consecutive_same_shift: 7, max_consecutive_same_nozzle: 3, weekly_off_weekday: null,
    nozzle_count: 0, auto_generate: false, horizon_days: 14, ...(policy || {}),
  });
  const num = (k) => (e) => setP({ ...p, [k]: Number(e.target.value) });
  const save = async () => {
    const body = { station_id: station, name: p.name || "Default", rotation_days: p.rotation_days,
      max_consecutive_same_shift: p.max_consecutive_same_shift, max_consecutive_same_nozzle: p.max_consecutive_same_nozzle,
      weekly_off_weekday: p.weekly_off_weekday, nozzle_count: p.nozzle_count, auto_generate: p.auto_generate, horizon_days: p.horizon_days };
    if (await run(() => api.put("/api/roster-policies", body), "Policy saved")) onSaved();
  };
  return (
    <Modal title="Roster policy" onClose={onClose}>
      <div className="form-grid">
        <Field label="Rotate shift every (days)"><input type="number" min="1" max="60" value={p.rotation_days} onChange={num("rotation_days")} /></Field>
        <Field label="Weekly off">
          <select value={p.weekly_off_weekday ?? ""} onChange={(e) => setP({ ...p, weekly_off_weekday: e.target.value === "" ? null : Number(e.target.value) })}>
            <option value="">None</option>
            {WEEKDAYS.map((w, i) => <option key={w} value={i}>{w}</option>)}
          </select>
        </Field>
        <Field label="Number of nozzles" hint="0 = don't allot nozzles"><input type="number" min="0" max="60" value={p.nozzle_count} onChange={num("nozzle_count")} /></Field>
        <Field label="Max days on the same nozzle"><input type="number" min="1" value={p.max_consecutive_same_nozzle} onChange={num("max_consecutive_same_nozzle")} /></Field>
        <Field label="Max days on the same shift"><input type="number" min="1" value={p.max_consecutive_same_shift} onChange={num("max_consecutive_same_shift")} /></Field>
        <Field label="Auto-generate every night">
          <label className="row"><input type="checkbox" checked={p.auto_generate} onChange={(e) => setP({ ...p, auto_generate: e.target.checked })} /> keep the roster ready</label>
        </Field>
        <Field label="Days ahead"><input type="number" min="1" max="60" value={p.horizon_days} onChange={num("horizon_days")} disabled={!p.auto_generate} /></Field>
      </div>
      <div className="row end"><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" onClick={save}>Save policy</button></div>
    </Modal>
  );
}

function CellDialog({ cell, grid, onClose, onSaved }) {
  const run = useAction();
  const { staff, date, c } = cell;
  const [shiftId, setShiftId] = useState(c.shift?.shift_id || grid.shifts[0]?.id || "");
  const [nozzle, setNozzle] = useState(c.nozzle?.number || "");
  const count = grid.policy?.nozzle_count || 0;
  const save = async () => {
    const ok = await run(async () => {
      if (shiftId && shiftId !== c.shift?.shift_id) {
        await api.post("/api/assignments", { staff_id: staff.id, shift_id: shiftId, date });
      }
      if (nozzle && nozzle !== c.nozzle?.number) {
        await api.post("/api/nozzles", { staff_id: staff.id, shift_id: shiftId, nozzle_number: String(nozzle), date });
      }
      if (!nozzle && c.nozzle) await api.del(`/api/nozzles/${c.nozzle.id}`);
      return true;
    }, "Roster updated");
    if (ok) onSaved();
  };
  const clear = async () => {
    if (await run(async () => {
      if (c.nozzle) await api.del(`/api/nozzles/${c.nozzle.id}`);
      if (c.shift) await api.del(`/api/assignments/${c.shift.assignment_id}`);
      return true;
    }, "Removed from roster")) onSaved();
  };
  return (
    <Modal title={`${staff.name} · ${new Date(`${date}T00:00:00`).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" })}`} onClose={onClose}>
      {c.leave && <div className="note">On approved {c.leave.replace("_", " ")} this day.</div>}
      <Field label="Shift">
        <select value={shiftId} onChange={(e) => setShiftId(e.target.value)}>
          {grid.shifts.map((s) => <option key={s.id} value={s.id}>{s.name} ({s.start_time}–{s.end_time})</option>)}
        </select>
      </Field>
      <Field label="Nozzle" hint={count ? `Branch has ${count} nozzles` : "Set the number of nozzles in the policy to rotate them automatically"}>
        {count ? (
          <select value={nozzle} onChange={(e) => setNozzle(e.target.value)}>
            <option value="">None</option>
            {Array.from({ length: count }, (_, i) => String(i + 1)).map((n) => <option key={n} value={n}>Nozzle {n}</option>)}
          </select>
        ) : (
          <input value={nozzle} onChange={(e) => setNozzle(e.target.value)} placeholder="e.g. 3" />
        )}
      </Field>
      <p className="muted">Changes made here are manual and are kept when the roster is regenerated.</p>
      <div className="row end">
        {(c.shift || c.nozzle) && <button className="btn danger" onClick={clear}>Remove</button>}
        <button className="btn" onClick={onClose}>Cancel</button>
        <button className="btn primary" onClick={save}>Save</button>
      </div>
    </Modal>
  );
}
