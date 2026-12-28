import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { CustomFieldInputs, LoginFields, StationSelect, loginReady, showValue, stationName, useStaffFields, useStations } from "../shared";
import { Card, ErrorNote, Field, Modal, Page, Status, Table, useAction, useLoad } from "../ui";

const STATUSES = ["", "active", "pending_kyc", "blacklisted", "inactive"];

export default function StaffList() {
  const { can } = useAuth();
  const nav = useNavigate();
  const stations = useStations();
  const fieldDefs = useStaffFields();
  const [station, setStation] = useState("");
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [creating, setCreating] = useState(false);
  const limit = 25;
  const { data, error, reload } = useLoad(() => api.get("/api/staff", { station_id: station, status, q, limit, offset }), [station, status, q, offset]);

  return (
    <Page title="Staff" actions={can("staff.write") && <button className="btn primary" onClick={() => setCreating(true)}>+ Add staff</button>}>
      <Card>
        <div className="row" style={{ marginBottom: 12 }}>
          <StationSelect value={station} onChange={(v) => { setStation(v); setOffset(0); }} />
          <select value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }}>
            {STATUSES.map((s) => <option key={s} value={s}>{s ? s.replace("_", " ") : "Any status"}</option>)}
          </select>
          <input placeholder="Search name, code, phone" value={q} onChange={(e) => { setQ(e.target.value); setOffset(0); }} />
        </div>
        <ErrorNote error={error} />
        <Table
          rows={data?.items}
          onRow={(r) => nav(`/staff/${r.id}`)}
          columns={[
            { title: "Code", key: "employee_code" },
            { title: "Name", key: "name" },
            { title: "Branch", render: (r) => stationName(stations, r.station_id) },
            { title: "Phone", key: "contact_number" },
            { title: "Status", render: (r) => <Status value={r.status} /> },
            { title: "Face", render: (r) => (r.has_face_template ? "enrolled" : "—") },
            { title: "Enrolled via", key: "enrolled_via" },
            ...fieldDefs.filter((d) => d.show_in_list).map((d) => ({ title: d.label, render: (r) => showValue(d, r.custom_fields?.[d.key]) })),
          ]}
        />
        {data && (
          <div className="row end">
            <span className="muted">{data.total} total</span>
            <button className="btn small" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - limit))}>Prev</button>
            <button className="btn small" disabled={offset + limit >= data.total} onClick={() => setOffset(offset + limit)}>Next</button>
          </div>
        )}
      </Card>
      {creating && <CreateStaff onClose={() => setCreating(false)} onDone={reload} defaultStation={station} />}
    </Page>
  );
}

function CreateStaff({ onClose, onDone, defaultStation }) {
  const run = useAction();
  const vendors = useLoad(() => api.get("/api/vendors"), []).data || [];
  const defs = useStaffFields();
  const [custom, setCustom] = useState({});
  const [f, setF] = useState({ employee_code: "", name: "", contact_number: "", station_id: defaultStation || "", vendor_id: "" });
  const [login, setLogin] = useState({ email: "", password: "" });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const submit = async () => {
    const ok = await run(() => api.post("/api/staff", {
      ...f, vendor_id: f.vendor_id || null, custom_fields: custom,
      app_email: login.email.trim() || null, app_password: login.password || null,
    }), login.email ? "Staff and app login created" : "Staff created");
    if (ok) { onDone(); onClose(); }
  };
  return (
    <Modal wide title="Add staff member" onClose={onClose}>
      <div className="form-grid">
        <Field label="Employee code"><input value={f.employee_code} onChange={set("employee_code")} /></Field>
        <Field label="Name"><input value={f.name} onChange={set("name")} /></Field>
        <Field label="Contact number" hint="10–15 digits"><input value={f.contact_number} onChange={set("contact_number")} /></Field>
        <Field label="Branch"><StationSelect required value={f.station_id} onChange={(v) => setF({ ...f, station_id: v })} /></Field>
        {vendors.length > 0 && (
          <Field label="Vendor">
            <select value={f.vendor_id} onChange={set("vendor_id")}>
              <option value="">None</option>
              {vendors.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
            </select>
          </Field>
        )}
        <CustomFieldInputs defs={defs} values={custom} onChange={setCustom} />
      </div>
      <h3 style={{ margin: "14px 0 2px" }}>Mobile app login</h3>
      <p className="muted" style={{ marginTop: 0 }}>The employee signs in to the Empvanta HRMS app with this. Leave both empty to add it later from the staff page.</p>
      <LoginFields value={login} onChange={setLogin} />
      <div className="row end">
        <button className="btn ghost" onClick={onClose}>Cancel</button>
        <button className="btn primary" onClick={submit} disabled={!f.employee_code || !f.name || !f.contact_number || !f.station_id || !(loginReady(login) || (!login.email && !login.password))}>Create</button>
      </div>
    </Modal>
  );
}
