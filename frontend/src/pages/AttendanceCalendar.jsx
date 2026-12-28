import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { StationSelect, hm } from "../shared";
import { Card, ErrorNote, Modal, Page, useLoad } from "../ui";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const ym = (y, m) => `${y}-${String(m + 1).padStart(2, "0")}`;

const LEGEND = [
  ["present", "Present"], ["half_day", "Half day"], ["absent", "Absent"], ["missing_punch", "Missing punch"],
  ["leave", "Leave"], ["holiday", "Holiday"], ["weekly_off", "Weekly off"], ["in_progress", "In progress (today)"],
  ["not_marked", "Not marked / upcoming"],
];
const STATUS_TEXT = Object.fromEntries(LEGEND);
STATUS_TEXT.upcoming = "Upcoming";
STATUS_TEXT.not_joined = "Not joined yet";
const MAX_TEAM = 60;

/** Month view of one employee's attendance + a compact month view of the branch team. */
export default function AttendanceCalendar() {
  const now = new Date();
  const todayIso = `${ym(now.getFullYear(), now.getMonth())}-${String(now.getDate()).padStart(2, "0")}`;
  const [branch, setBranch] = useState("");
  const [staffId, setStaffId] = useState("");
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth());
  const [day, setDay] = useState(null);
  const period = ym(year, month);

  const staff = useLoad(() => api.get("/api/staff", { station_id: branch, limit: 500 }), [branch]);
  const people = staff.data?.items || [];
  useEffect(() => {
    if (people.length && !people.some((p) => p.id === staffId)) setStaffId(people[0].id);
    if (staff.data && !people.length) setStaffId("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [staff.data]);

  const cal = useLoad(() => (staffId ? api.get(`/api/staff/${staffId}/calendar`, { month: period }) : null), [staffId, period]);
  const c = cal.data;

  const go = (delta) => {
    let m = month + delta, y = year;
    if (m < 0) { m = 11; y -= 1; } else if (m > 11) { m = 0; y += 1; }
    setMonth(m); setYear(y);
  };

  const first = new Date(year, month, 1);
  const lead = (first.getDay() + 6) % 7;
  const cells = c ? [...Array(lead).fill(null), ...c.days] : [];
  while (cells.length % 7) cells.push(null);
  const s = c?.summary;

  return (
    <Page title="Attendance Calendar" actions={
      <>
        <StationSelect value={branch} onChange={setBranch} />
        <select value={staffId} onChange={(e) => setStaffId(e.target.value)} aria-label="Employee" style={{ minWidth: 220 }}>
          {!people.length && <option value="">No employees</option>}
          {people.map((p) => <option key={p.id} value={p.id}>{p.name} · {p.employee_code}</option>)}
        </select>
      </>
    }>
      <ErrorNote error={staff.error || cal.error} />
      <Card
        title={`${c?.staff?.name ? `${c.staff.name} · ` : ""}${MONTHS[month]} ${year}`}
        actions={
          <span className="row">
            <button className="btn small" onClick={() => go(-1)}>‹ Prev</button>
            <button className="btn small" onClick={() => { setMonth(now.getMonth()); setYear(now.getFullYear()); }}>Today</button>
            <button className="btn small" onClick={() => go(1)}>Next ›</button>
          </span>
        }
      >
        {!staffId ? <div className="empty">Pick an employee</div> : !c ? <div className="empty">Loading…</div> : (
          <>
            {c.shift && (
              <div className="muted" style={{ marginBottom: 10 }}>
                Shift <b>{c.shift.name}</b> {c.shift.start_time}–{c.shift.end_time} · grace {c.shift.grace_minutes} min ·
                full day {hm(c.shift.full_day_minutes)} · half day {hm(c.shift.half_day_minutes)} ·
                weekly off {(c.shift.weekly_offs || []).map((d) => DAYS[d]).join(", ") || "none"}
              </div>
            )}
            <div className="att-chips">
              <Chip st="present" n={s.present} label="Present" />
              <Chip n={s.late} label="Late" />
              <Chip st="half_day" n={s.half_day} label="Half day" />
              <Chip st="absent" n={s.absent} label="Absent" />
              <Chip st="missing_punch" n={s.missing_punch} label="Missing punch" />
              <Chip st="leave" n={s.leave} label="Leave" />
              <Chip st="holiday" n={s.holiday} label="Holidays" />
              <Chip st="weekly_off" n={s.weekly_off} label="Weekly off" />
              <Chip n={hm(s.worked_minutes)} label="Worked" />
              <Chip n={`${s.paid_days} / ${s.days_in_month}`} label="Paid days" />
              <Chip n={s.lop_days} label="LOP days" />
            </div>
            <div className="cal">
              {DAYS.map((d, i) => <div key={d} className={`cal-head ${i >= 5 ? "weekend" : ""}`}>{d}</div>)}
              {cells.map((d, i) => d ? (
                <div key={d.date} className={`att-cell st-${d.status} ${d.date === todayIso ? "att-today" : ""}`} onClick={() => setDay(d)} title={d.label}>
                  <div className="cal-day">
                    <span>{Number(d.date.slice(8))}</span>
                    <span className="row" style={{ gap: 3 }}>
                      {d.late_by_minutes > 0 && <span className="att-mark" title={`Late by ${d.late_by_minutes} min`}>late</span>}
                      {d.regularization_pending && <span className="att-mark reg" title="Regularization pending">reg</span>}
                    </span>
                  </div>
                  <div className="att-lbl">{d.status === "holiday" ? d.holiday || "Holiday" : d.status === "leave" ? `Leave${d.leave_type ? ` · ${d.leave_type}` : ""}` : d.label}</div>
                  {d.worked_minutes > 0 && <div className="att-hrs">{hm(d.worked_minutes)}</div>}
                </div>
              ) : <div key={`e${i}`} className="cal-cell empty" />)}
            </div>
            <Legend />
          </>
        )}
      </Card>

      <TeamMonth people={people} period={period} selected={staffId} onPick={(id) => { setStaffId(id); window.scrollTo({ top: 0, behavior: "smooth" }); }} />

      {day && <DayModal d={day} onClose={() => setDay(null)} />}
    </Page>
  );
}

function Chip({ st, n, label }) {
  return (
    <div className="att-chip">
      {st && <span className={`att-sw st-${st}`} />}
      <b>{n ?? 0}</b><span>{label}</span>
    </div>
  );
}

function Legend() {
  return (
    <div className="row muted" style={{ marginTop: 10, fontSize: 12, flexWrap: "wrap" }}>
      {LEGEND.map(([k, l]) => <span key={k} className="row" style={{ gap: 4 }}><span className={`att-sw st-${k}`} />{l}</span>)}
      <span className="row" style={{ gap: 4 }}><span className="att-mark">late</span>late arrival</span>
      <span className="row" style={{ gap: 4 }}><span className="att-mark reg">reg</span>regularization pending</span>
    </div>
  );
}

function DayModal({ d, onClose }) {
  const dateText = new Date(`${d.date}T00:00:00`).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  return (
    <Modal title={dateText} onClose={onClose}>
      <div className="kv">
        <span>Status</span><span><span className={`att-sw st-${d.status}`} style={{ marginRight: 6, verticalAlign: "middle" }} /><b>{d.label || STATUS_TEXT[d.status]}</b></span>
        {d.shift && <><span>Shift</span><span>{d.shift.name} · {d.shift.start_time}–{d.shift.end_time}</span></>}
        <span>First in</span><span>{d.first_in || "-"}</span>
        <span>Last out</span><span>{d.last_out || "-"}</span>
        <span>Worked</span><span>{d.worked_minutes ? hm(d.worked_minutes) : "-"}</span>
        <span>Late by</span><span>{d.late_by_minutes > 0 ? `${d.late_by_minutes} min` : "-"}</span>
        {d.holiday && <><span>Holiday</span><span>{d.holiday}</span></>}
        {d.leave_type && <><span>Leave</span><span>{d.leave_type}{d.unpaid ? " (unpaid)" : ""}</span></>}
        {d.lop > 0 && <><span>Loss of pay</span><span>{d.lop} day</span></>}
      </div>
      <b>Punches</b>
      {d.punches?.length ? (
        <div className="punch-list">
          {d.punches.map((p, i) => (
            <div key={i}>
              <b style={{ width: 48 }}>{p.time}</b>
              <span className={`badge ${p.punch_type === "in" ? "good" : "muted"}`}>{String(p.punch_type).toUpperCase()}</span>
              {p.method && <span className="muted">{p.method}</span>}
              {p.regularized && <span className="badge warn">regularized</span>}
            </div>
          ))}
        </div>
      ) : <div className="muted" style={{ margin: "6px 0 10px" }}>No punches</div>}
      {d.regularization_pending && <div className="note" style={{ marginBottom: 8 }}>A regularization request for this day is waiting for approval.</div>}
      {d.can_regularize && !d.regularization_pending && (
        <div className="note" style={{ marginBottom: 8 }}>
          This day can be regularized. The employee raises the request from the app, and the manager approves it on the{" "}
          <Link to="/regularization">Regularization</Link> page.
        </div>
      )}
      <div className="row end"><button className="btn ghost" onClick={onClose}>Close</button></div>
    </Modal>
  );
}

function TeamMonth({ people, period, selected, onPick }) {
  const list = useMemo(() => people.slice(0, MAX_TEAM), [people]);
  const ids = list.map((p) => p.id).join(",");
  const team = useLoad(
    () => (list.length
      ? Promise.all(list.map((p) => api.get(`/api/staff/${p.id}/calendar`, { month: period }).then((c) => ({ p, c })).catch(() => null)))
      : []),
    [ids, period],
  );
  const rows = (team.data || []).filter(Boolean); // each row carries its own person, so data and names always match
  const days = rows[0]?.c.days || [];

  return (
    <Card title="Team month view">
      {people.length > MAX_TEAM && <div className="muted" style={{ marginBottom: 8 }}>Showing the first {MAX_TEAM} of {people.length} employees. Pick a branch to narrow down.</div>}
      <ErrorNote error={team.error} />
      {!team.data ? <div className="empty">Loading…</div> : !rows.length ? <div className="empty">No employees</div> : (
        <div className="table-wrap">
          <table className="team-grid">
            <thead>
              <tr>
                <th>Employee</th>
                <th>
                  <div className="team-days">{days.map((d) => <span key={d.date} style={{ width: 16, textAlign: "center", fontSize: 10 }}>{Number(d.date.slice(8))}</span>)}</div>
                </th>
                <th>P</th><th>HD</th><th>A</th><th>Late</th><th>Paid</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(({ p, c }) => (
                <tr key={p.id} className="clickable" onClick={() => onPick(p.id)} style={p.id === selected ? { outline: "2px solid var(--brand)" } : undefined}>
                  <td><b>{p.name}</b> <span className="muted">{p.employee_code}</span></td>
                  <td>
                    <div className="team-days">
                      {c.days.map((d) => <span key={d.date} className={`team-day st-${d.status}`} title={`${d.date} · ${d.label}${d.worked_minutes ? ` · ${hm(d.worked_minutes)}` : ""}`} />)}
                    </div>
                  </td>
                  <td>{c.summary.present}</td>
                  <td>{c.summary.half_day}</td>
                  <td>{c.summary.absent}</td>
                  <td>{c.summary.late}</td>
                  <td>{c.summary.paid_days}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Legend />
    </Card>
  );
}
