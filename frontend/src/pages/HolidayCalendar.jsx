import { useMemo, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Card, ErrorNote, Field, Modal, Page, useAction, useLoad } from "../ui";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const KINDS = ["national", "festival", "regional", "company"];
const iso = (y, m, d) => `${y}-${String(m + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;

/** Month-view holiday calendar. Admins (settings.manage) click a day to add a holiday, or a holiday to remove it. */
export default function HolidayCalendar() {
  const { can } = useAuth();
  const canEdit = can("settings.manage");
  const run = useAction();
  const now = new Date();
  const todayIso = iso(now.getFullYear(), now.getMonth(), now.getDate());
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth());
  const [adding, setAdding] = useState(null);
  const [selected, setSelected] = useState(null);
  const holidays = useLoad(() => api.get("/api/holidays", { year }), [year]);
  const regions = useLoad(() => api.get("/api/regions").catch(() => []), []).data || [];
  const byDate = useMemo(() => {
    const m = {};
    (holidays.data || []).forEach((h) => { (m[h.date] = m[h.date] || []).push(h); });
    return m;
  }, [holidays.data]);

  const first = new Date(year, month, 1);
  const lead = (first.getDay() + 6) % 7; // Monday-first grid
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const cells = [...Array(lead).fill(null), ...Array.from({ length: daysInMonth }, (_, i) => i + 1)];
  while (cells.length % 7) cells.push(null);

  const go = (delta) => {
    let m = month + delta, y = year;
    if (m < 0) { m = 11; y -= 1; } else if (m > 11) { m = 0; y += 1; }
    setMonth(m); setYear(y);
  };
  const monthList = (holidays.data || []).filter((h) => Number(h.date.slice(5, 7)) === month + 1);
  const upcoming = (holidays.data || []).filter((h) => h.date >= todayIso).slice(0, 5);

  return (
    <Page title="Holiday Calendar" actions={canEdit && <button className="btn primary" onClick={() => setAdding({ date: iso(year, month, 1) })}>+ Add holiday</button>}>
      <ErrorNote error={holidays.error} />
      <div className="cal-layout">
        <Card title={`${MONTHS[month]} ${year}`} actions={
          <span className="row">
            <button className="btn small" onClick={() => go(-1)}>‹ Prev</button>
            <button className="btn small" onClick={() => { setMonth(now.getMonth()); setYear(now.getFullYear()); }}>Today</button>
            <button className="btn small" onClick={() => go(1)}>Next ›</button>
          </span>
        }>
          <div className="cal">
            {DAYS.map((d, i) => <div key={d} className={`cal-head ${i >= 5 ? "weekend" : ""}`}>{d}</div>)}
            {cells.map((d, i) => {
              if (!d) return <div key={i} className="cal-cell empty" />;
              const key = iso(year, month, d);
              const hs = byDate[key] || [];
              const weekend = i % 7 >= 5;
              return (
                <div key={i}
                  className={`cal-cell ${weekend ? "weekend" : ""} ${hs.length ? "holiday" : ""} ${key === todayIso ? "today" : ""} ${canEdit || hs.length ? "clickable" : ""}`}
                  onClick={() => (hs.length ? setSelected(hs[0]) : canEdit && setAdding({ date: key }))}
                  title={hs.map((h) => h.name).join(", ") || (canEdit ? "Click to add a holiday" : "")}>
                  <div className="cal-day">{d}</div>
                  {hs.map((h) => <div key={h.id} className={`cal-tag ${h.kind}`}>{h.name}</div>)}
                </div>
              );
            })}
          </div>
          <div className="row muted" style={{ marginTop: 10, fontSize: 12 }}>
            {KINDS.map((k) => <span key={k} className="row" style={{ gap: 4 }}><span className={`cal-dot ${k}`} />{k}</span>)}
            <span>· Holidays are not counted as leave days and show in the employee app.</span>
          </div>
        </Card>

        <div className="page">
          <Card title="Upcoming">
            {upcoming.length === 0 ? <div className="empty">No upcoming holidays in {year}</div> : upcoming.map((h) => (
              <div key={h.id} className="hol-row clickable" onClick={() => setSelected(h)}>
                <div className={`hol-date ${h.kind}`}><b>{Number(h.date.slice(8))}</b><span>{MONTHS[Number(h.date.slice(5, 7)) - 1].slice(0, 3)}</span></div>
                <div><div><b>{h.name}</b></div><div className="muted">{h.weekday} · {h.region_name}</div></div>
              </div>
            ))}
          </Card>
          <Card title={`${MONTHS[month]} (${monthList.length})`}>
            {monthList.length === 0 ? <div className="empty">No holidays this month</div> : monthList.map((h) => (
              <div key={h.id} className="hol-row clickable" onClick={() => setSelected(h)}>
                <div className={`hol-date ${h.kind}`}><b>{Number(h.date.slice(8))}</b><span>{h.weekday.slice(0, 3)}</span></div>
                <div><div><b>{h.name}</b></div><div className="muted">{h.kind} · {h.region_name}</div></div>
              </div>
            ))}
            <div className="muted" style={{ marginTop: 8 }}>{(holidays.data || []).length} holidays in {year}</div>
          </Card>
        </div>
      </div>

      {adding && <AddHoliday initial={adding} regions={regions} onClose={() => setAdding(null)} onDone={(d) => {
        const y = Number(d.slice(0, 4));
        if (y !== year) setYear(y); else holidays.reload();
        setMonth(Number(d.slice(5, 7)) - 1);
      }} />}
      {selected && (
        <Modal title={selected.name} onClose={() => setSelected(null)}>
          <p><b>{selected.weekday}, {selected.date}</b></p>
          <p className="muted">Type: {selected.kind} · Applies to: {selected.region_name}</p>
          <div className="row end">
            <button className="btn ghost" onClick={() => setSelected(null)}>Close</button>
            {canEdit && <button className="btn danger" onClick={async () => {
              if (await run(() => api.del(`/api/holidays/${selected.id}`), "Holiday removed")) { setSelected(null); holidays.reload(); }
            }}>Remove holiday</button>}
          </div>
        </Modal>
      )}
    </Page>
  );
}

function AddHoliday({ initial, regions, onClose, onDone }) {
  const run = useAction();
  const [f, setF] = useState({ date: initial.date, name: "", kind: "festival", region_id: "" });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  return (
    <Modal title="Add holiday" onClose={onClose}>
      <div className="form-grid">
        <Field label="Date"><input type="date" value={f.date} onChange={set("date")} /></Field>
        <Field label="Type"><select value={f.kind} onChange={set("kind")}>{KINDS.map((k) => <option key={k}>{k}</option>)}</select></Field>
      </div>
      <Field label="Holiday name"><input autoFocus value={f.name} onChange={set("name")} placeholder="e.g. Diwali" /></Field>
      <Field label="Applies to" hint="All regions = every branch">
        <select value={f.region_id} onChange={set("region_id")}>
          <option value="">All regions</option>
          {regions.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
        </select>
      </Field>
      <div className="row end">
        <button className="btn ghost" onClick={onClose}>Cancel</button>
        <button className="btn primary" disabled={!f.date || f.name.trim().length < 2} onClick={async () => {
          if (await run(() => api.post("/api/holidays", { ...f, name: f.name.trim(), region_id: f.region_id || null }), "Holiday added")) { onDone(f.date); onClose(); }
        }}>Add</button>
      </div>
    </Modal>
  );
}
