import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Card, ErrorNote, Field, Modal, Page, Status, Table, fmt, useAction, useLoad } from "../ui";

export default function Config() {
  const { can } = useAuth();
  const tabs = [
    can("stations.manage") || can("geofence.manage") ? ["stations", "Branches & geo-fence", StationsTab] : null,
    can("regions.manage") ? ["regions", "Regions", RegionsTab] : null,
    // Control rooms belong to the original fuel-station hierarchy; hidden in the general HRMS (API still available).
    can("staff_fields.manage") ? ["staff-fields", "Staff fields", StaffFieldsTab] : null,
    can("vendors.manage") ? ["vendors", "Vendors", VendorsTab] : null,
    can("devices.manage") ? ["devices", "Devices", DevicesTab] : null,
    can("users.manage") ? ["users", "Users", UsersTab] : null,
    can("users.manage") || can("roles.manage") ? ["roles", "Roles & permissions", RolesTab] : null,
    can("settings.manage") ? ["leave-types", "Leave types", LeaveTypesTab] : null,
    can("settings.manage") ? ["settings", "System settings", SettingsTab] : null,
  ].filter(Boolean);
  const [tab, setTab] = useState(tabs[0][0]);
  const Current = tabs.find((t) => t[0] === tab)[2];
  return (
    <Page title="Configuration">
      <div className="tabs">{tabs.map(([k, label]) => <button key={k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{label}</button>)}</div>
      <Current />
    </Page>
  );
}

// ---------------------------------------------------------------- stations
function StationsTab() {
  const { can } = useAuth();
  const stations = useLoad(() => api.get("/api/stations"), []);
  const regions = useLoad(() => api.get("/api/regions"), []).data || [];
  const controlRooms = useLoad(() => api.get("/api/control-rooms"), []).data || [];
  const amos = useLoad(() => (can("stations.manage") ? api.get("/api/users/amos") : []), []).data || [];
  const [edit, setEdit] = useState(null);
  const regionName = (id) => regions.find((z) => z.id === id)?.name || "-";
  return (
    <Card title="Branches" actions={can("stations.manage") && <button className="btn small primary" onClick={() => setEdit({})}>+ Branch</button>}>
      <ErrorNote error={stations.error} />
      <Table rows={stations.data} onRow={setEdit} columns={[
        { title: "Code", key: "code" }, { title: "Name", key: "name" }, { title: "Region", render: (s) => regionName(s.region_id) },
        { title: "Timezone", key: "timezone" },
        { title: "Geo-fence", render: (s) => (s.geo_fence ? (s.geo_fence.type === "circle" ? `circle ${s.geo_fence.radius_m} m` : `polygon (${s.geo_fence.coordinates.length} pts)`) : <span className="badge bad">not set</span>) },
        { title: "Status", render: (s) => <Status value={s.status} /> },
      ]} />
      {edit && <StationForm station={edit} regions={regions} controlRooms={controlRooms} amos={amos} onClose={() => setEdit(null)} onDone={stations.reload} />}
    </Card>
  );
}

function StationForm({ station, regions, controlRooms, amos, onClose, onDone }) {
  const { can } = useAuth();
  const run = useAction();
  const isNew = !station.id;
  const [f, setF] = useState({ code: station.code || "", name: station.name || "", region_id: station.region_id || regions[0]?.id || "", control_room_id: station.control_room_id || "", amo_user_id: station.amo_user_id || "", address: station.address || "", timezone: station.timezone || "Asia/Kolkata", status: station.status || "active" });
  const [fence, setFence] = useState(JSON.stringify(station.geo_fence || { type: "circle", center: [28.6139, 77.209], radius_m: 150 }, null, 2));
  const [overrides, setOverrides] = useState(JSON.stringify(station.settings || {}, null, 2));
  const [probe, setProbe] = useState({ lat: "", lon: "" });
  const [probeRes, setProbeRes] = useState(null);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const parse = (txt) => { try { return JSON.parse(txt); } catch { throw new Error("Invalid JSON"); } };

  return (
    <Modal wide title={isNew ? "New branch" : `Edit ${station.name}`} onClose={onClose}>
      {can("stations.manage") && (
        <>
          <div className="form-grid">
            <Field label="Code"><input value={f.code} onChange={set("code")} /></Field>
            <Field label="Name"><input value={f.name} onChange={set("name")} /></Field>
            <Field label="Region"><select value={f.region_id} onChange={(e) => setF({ ...f, region_id: e.target.value, control_room_id: "" })}>{regions.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}</select></Field>
            <Field label="Timezone"><input value={f.timezone} onChange={set("timezone")} /></Field>
            <Field label="Status"><select value={f.status} onChange={set("status")}><option>active</option><option>inactive</option></select></Field>
            <Field label="Address"><input value={f.address} onChange={set("address")} /></Field>
          </div>
          <div className="row end">
            <button className="btn primary" onClick={async () => {
              const ok = await run(async () => (isNew ? api.post("/api/stations", { ...f, control_room_id: f.control_room_id || null, amo_user_id: f.amo_user_id || null, geo_fence: can("geofence.manage") ? parse(fence) : null }) : api.put(`/api/stations/${station.id}`, { ...f, control_room_id: f.control_room_id || null, amo_user_id: f.amo_user_id || null, geo_fence: null })), "Branch saved");
              if (ok) { onDone(); onClose(); }
            }}>{isNew ? "Create" : "Save details"}</button>
          </div>
        </>
      )}
      {!isNew && can("geofence.manage") && (
        <Card title="Geo-fence">
          <Field label="Fence (circle: center [lat, lon] + radius_m · polygon: coordinates [[lat, lon], …])"><textarea rows={6} value={fence} onChange={(e) => setFence(e.target.value)} /></Field>
          <div className="row">
            <input placeholder="lat" size={10} value={probe.lat} onChange={(e) => setProbe({ ...probe, lat: e.target.value })} />
            <input placeholder="lon" size={10} value={probe.lon} onChange={(e) => setProbe({ ...probe, lon: e.target.value })} />
            <button className="btn small" onClick={async () => { const r = await run(() => api.post(`/api/stations/${station.id}/geofence/check`, { lat: +probe.lat, lon: +probe.lon })); if (r) setProbeRes(r); }}>Test point</button>
            {probeRes && <span className={`badge ${probeRes.inside ? "good" : "bad"}`}>{probeRes.inside ? "inside" : "outside"}{probeRes.distance_to_center_m != null ? ` · ${Math.round(probeRes.distance_to_center_m)} m from centre` : ""}</span>}
            <span style={{ flex: 1 }} />
            <button className="btn primary" onClick={async () => { if (await run(async () => api.put(`/api/stations/${station.id}/geofence`, parse(fence)), "Geo-fence updated")) onDone(); }}>Save geo-fence</button>
          </div>
        </Card>
      )}
      {!isNew && can("settings.manage") && (
        <Card title="Per-branch setting overrides">
          <Field label="JSON of setting → value (e.g. face_match_threshold, audit_probability_per_tick)"><textarea rows={4} value={overrides} onChange={(e) => setOverrides(e.target.value)} /></Field>
          <div className="row end"><button className="btn" onClick={async () => { if (await run(async () => api.put(`/api/stations/${station.id}/settings`, parse(overrides)), "Overrides saved")) onDone(); }}>Save overrides</button></div>
        </Card>
      )}
    </Modal>
  );
}

// ---------------------------------------------------------------- regions / vendors
function RegionsTab() {
  const run = useAction();
  const regions = useLoad(() => api.get("/api/regions"), []);
  const [edit, setEdit] = useState(null);
  return (
    <Card title="Regions" actions={<button className="btn small primary" onClick={() => setEdit({ code: "", name: "", support_contact: "" })}>+ Region</button>}>
      <Table rows={regions.data} onRow={setEdit} columns={[{ title: "Code", key: "code" }, { title: "Name", key: "name" }, { title: "On-site support contact", render: (z) => z.support_contact || "-" }]} />
      {edit && (
        <Modal title={edit.id ? "Edit region" : "New region"} onClose={() => setEdit(null)}>
          <Field label="Code"><input value={edit.code} onChange={(e) => setEdit({ ...edit, code: e.target.value })} /></Field>
          <Field label="Name"><input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
          <Field label="On-site support contact" hint="One per region during rollout"><input value={edit.support_contact || ""} onChange={(e) => setEdit({ ...edit, support_contact: e.target.value })} /></Field>
          <div className="row end">
            <button className="btn primary" onClick={async () => {
              const body = { code: edit.code, name: edit.name, support_contact: edit.support_contact || null, amo_user_id: edit.amo_user_id || null };
              if (await run(() => (edit.id ? api.put(`/api/regions/${edit.id}`, body) : api.post("/api/regions", body)), "Region saved")) { regions.reload(); setEdit(null); }
            }}>Save</button>
          </div>
        </Modal>
      )}
    </Card>
  );
}

function VendorsTab() {
  const run = useAction();
  const vendors = useLoad(() => api.get("/api/vendors"), []);
  const [f, setF] = useState({ code: "", name: "" });
  return (
    <Card title="Vendors">
      <Table rows={vendors.data} columns={[{ title: "Code", key: "code" }, { title: "Name", key: "name" }, { title: "Status", render: (v) => <Status value={v.status} /> }]} />
      <div className="row" style={{ marginTop: 12 }}>
        <input placeholder="Code" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} />
        <input placeholder="Name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <button className="btn primary" disabled={!f.code || !f.name} onClick={async () => { if (await run(() => api.post("/api/vendors", f), "Vendor added")) { setF({ code: "", name: "" }); vendors.reload(); } }}>Add vendor</button>
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- devices
function DevicesTab() {
  const run = useAction();
  const devices = useLoad(() => api.get("/api/devices"), []);
  const stations = useLoad(() => api.get("/api/stations"), []).data || [];
  const [f, setF] = useState({ device_code: "", station_id: "", kind: "kiosk" });
  const [key, setKey] = useState(null);
  return (
    <Card title="Kiosk & mobile devices">
      <ErrorNote error={devices.error} />
      <Table rows={devices.data} columns={[
        { title: "Code", key: "device_code" }, { title: "Kind", key: "kind" }, { title: "Branch", render: (d) => stations.find((s) => s.id === d.station_id)?.name || "-" },
        { title: "Status", render: (d) => <Status value={d.status} /> }, { title: "Last seen", render: (d) => fmt.dt(d.last_seen_at) },
        { title: "", render: (d) => d.status === "active" && <button className="btn small danger" onClick={() => run(async () => { await api.post(`/api/devices/${d.id}/disable`); devices.reload(); }, "Device disabled")}>Disable</button> },
      ]} />
      <div className="row" style={{ marginTop: 12 }}>
        <input placeholder="Device code" value={f.device_code} onChange={(e) => setF({ ...f, device_code: e.target.value })} />
        <select value={f.station_id} onChange={(e) => setF({ ...f, station_id: e.target.value })}><option value="">Branch…</option>{stations.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        <select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option>kiosk</option><option>mobile</option></select>
        <button className="btn primary" disabled={!f.device_code || !f.station_id} onClick={async () => { const r = await run(() => api.post("/api/devices", f)); if (r) { setKey(r); devices.reload(); } }}>Register device</button>
      </div>
      {key && (
        <Modal title="Device API key" onClose={() => setKey(null)}>
          <p>Copy this key into the device now. It is <b>not shown again</b>.</p>
          <pre>{key.api_key}</pre>
        </Modal>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- users
function UsersTab() {
  const run = useAction();
  const users = useLoad(() => api.get("/api/users"), []);
  const roles = useLoad(() => api.get("/api/roles"), []).data || [];
  const stations = useLoad(() => api.get("/api/stations"), []).data || [];
  const regions = useLoad(() => api.get("/api/regions"), []).data || [];
  const controlRooms = useLoad(() => api.get("/api/control-rooms"), []).data || [];
  const vendors = useLoad(() => api.get("/api/vendors"), []).data || [];
  const [edit, setEdit] = useState(null);
  const level = roles.find((r) => r.name === edit?.role)?.scope_level;
  const toggle = (k, id) => setEdit({ ...edit, [k]: edit[k].includes(id) ? edit[k].filter((x) => x !== id) : [...edit[k], id] });
  return (
    <Card title="Dashboard users" actions={<button className="btn small primary" onClick={() => setEdit({ email: "", name: "", password: "", role: roles[0]?.name || "", scope_station_ids: [], scope_control_room_ids: [], scope_region_ids: [], vendor_id: "", status: "active" })}>+ User</button>}>
      <ErrorNote error={users.error} />
      <Table rows={users.data} onRow={(u) => setEdit({ ...u, password: "", vendor_id: u.vendor_id || "" })} columns={[
        { title: "Name", key: "name" }, { title: "Email", key: "email" }, { title: "Role", key: "role" }, { title: "Status", render: (u) => <Status value={u.status} /> },
      ]} />
      {edit && (
        <Modal title={edit.id ? "Edit user" : "New user"} onClose={() => setEdit(null)}>
          <div className="form-grid">
            <Field label="Name"><input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
            <Field label="Email"><input value={edit.email} disabled={!!edit.id} onChange={(e) => setEdit({ ...edit, email: e.target.value })} /></Field>
            <Field label={edit.id ? "New password (optional)" : "Password"} hint="Minimum 8 characters"><input type="password" value={edit.password} onChange={(e) => setEdit({ ...edit, password: e.target.value })} /></Field>
            <Field label="Role"><select value={edit.role} onChange={(e) => setEdit({ ...edit, role: e.target.value })}>{roles.map((r) => <option key={r.name} value={r.name}>{r.label}</option>)}</select></Field>
            <Field label="Status"><select value={edit.status} onChange={(e) => setEdit({ ...edit, status: e.target.value })}><option>active</option><option>disabled</option></select></Field>
          </div>
          {level === "station" && <Field label="Branches"><div className="caps">{stations.map((s) => <label key={s.id}><input type="checkbox" checked={edit.scope_station_ids.includes(s.id)} onChange={() => toggle("scope_station_ids", s.id)} />{s.name}</label>)}</div></Field>}
          {level === "control_room" && <Field label="Control rooms"><div className="caps">{controlRooms.map((c) => <label key={c.id}><input type="checkbox" checked={(edit.scope_control_room_ids || []).includes(c.id)} onChange={() => toggle("scope_control_room_ids", c.id)} />{c.name}</label>)}</div></Field>}
          {level === "amo" && <p className="muted">An AMO sees the branches that are mapped to them (Configuration → Branches → AMO). Optionally tick extra branches below.</p>}
          {level === "amo" && <Field label="Extra branches (optional)"><div className="caps">{stations.map((s) => <label key={s.id}><input type="checkbox" checked={edit.scope_station_ids.includes(s.id)} onChange={() => toggle("scope_station_ids", s.id)} />{s.name}</label>)}</div></Field>}
          {level === "region" && <Field label="Regions"><div className="caps">{regions.map((z) => <label key={z.id}><input type="checkbox" checked={edit.scope_region_ids.includes(z.id)} onChange={() => toggle("scope_region_ids", z.id)} />{z.name}</label>)}</div></Field>}
          {level === "vendor" && <Field label="Vendor"><select value={edit.vendor_id} onChange={(e) => setEdit({ ...edit, vendor_id: e.target.value })}><option value="">Select…</option>{vendors.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select></Field>}
          <div className="row end">
            <button className="btn primary" onClick={async () => {
              const body = { email: edit.email, name: edit.name, role: edit.role, status: edit.status, password: edit.password || null, scope_station_ids: level === "station" || level === "amo" ? edit.scope_station_ids : [], scope_control_room_ids: level === "control_room" ? edit.scope_control_room_ids || [] : [], scope_region_ids: level === "region" ? edit.scope_region_ids : [], vendor_id: level === "vendor" ? edit.vendor_id || null : null };
              if (await run(() => (edit.id ? api.put(`/api/users/${edit.id}`, body) : api.post("/api/users", body)), "User saved")) { users.reload(); setEdit(null); }
            }}>Save</button>
          </div>
        </Modal>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- roles
function RolesTab() {
  const { can } = useAuth();
  const run = useAction();
  const roles = useLoad(() => api.get("/api/roles"), []);
  const catalogue = useLoad(() => api.get("/api/meta/capabilities"), []).data || {};
  const [edit, setEdit] = useState(null);
  const blank = { name: "", label: "", scope_level: "station", capabilities: [], protected: false, isNew: true };
  return (
    <Card title="Roles → capabilities" actions={can("roles.manage") && <button className="btn small primary" onClick={() => setEdit(blank)}>+ Role</button>}>
      <p className="muted">A role is just a list of capabilities plus a scope level. New roles need no code change; edits apply on the user’s next request.</p>
      <Table rows={roles.data} onRow={can("roles.manage") ? (r) => setEdit(r) : undefined} columns={[
        { title: "Role", key: "label" }, { title: "Key", render: (r) => <code>{r.name}</code> }, { title: "Scope", key: "scope_level" },
        { title: "Protected", render: (r) => (r.protected ? "yes" : "") }, { title: "Capabilities", render: (r) => r.capabilities.length },
      ]} />
      {edit && (
        <Modal wide title={edit.isNew ? "New role" : `Edit ${edit.label}`} onClose={() => setEdit(null)}>
          <div className="form-grid">
            <Field label="Key"><input value={edit.name} disabled={!edit.isNew} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
            <Field label="Label"><input value={edit.label} onChange={(e) => setEdit({ ...edit, label: e.target.value })} /></Field>
            <Field label="Scope level" hint="What data people with this role can see. Managers also see the branches of the people they manage.">
              <select value={edit.scope_level} onChange={(e) => setEdit({ ...edit, scope_level: e.target.value })}>{[["station", "Assigned branches"], ["region", "Assigned regions"], ["global", "All branches"]].concat(["control_room", "amo", "vendor"].includes(edit.scope_level) ? [[edit.scope_level, edit.scope_level]] : []).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
            </Field>
            <Field label="Protected" hint="Only Super Admin can edit this role or assign it"><input type="checkbox" checked={edit.protected} onChange={(e) => setEdit({ ...edit, protected: e.target.checked })} /></Field>
          </div>
          <Field label="Capabilities">
            <div className="caps">
              {Object.entries(catalogue).map(([cap, desc]) => (
                <label key={cap} title={desc}>
                  <input type="checkbox" checked={edit.capabilities.includes(cap)} onChange={(e) => setEdit({ ...edit, capabilities: e.target.checked ? [...edit.capabilities, cap] : edit.capabilities.filter((c) => c !== cap) })} />
                  {cap}
                </label>
              ))}
            </div>
          </Field>
          <div className="row end">
            <button className="btn primary" onClick={async () => {
              const body = { name: edit.name, label: edit.label, scope_level: edit.scope_level, capabilities: edit.capabilities, protected: edit.protected };
              if (await run(() => (edit.isNew ? api.post("/api/roles", body) : api.put(`/api/roles/${edit.name}`, body)), "Role saved")) { roles.reload(); setEdit(null); }
            }}>Save</button>
          </div>
        </Modal>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- settings
function SettingsTab() {
  const run = useAction();
  const settings = useLoad(() => api.get("/api/settings"), []);
  const [draft, setDraft] = useState({});
  const data = settings.data;
  if (!data) return null;
  const val = (k) => (k in draft ? draft[k] : data[k]);
  const dirty = Object.keys(draft);
  return (
    <Card title="System settings" actions={<button className="btn primary" disabled={!dirty.length} onClick={async () => { if (await run(() => api.put("/api/settings", draft), "Settings saved")) { setDraft({}); settings.reload(); } }}>Save {dirty.length ? `(${dirty.length})` : ""}</button>}>
      <div className="form-grid">
        {Object.entries(data).map(([k, v]) => (
          <Field key={k} label={k}>
            {typeof v === "boolean" ? (
              <input type="checkbox" checked={!!val(k)} onChange={(e) => setDraft({ ...draft, [k]: e.target.checked })} />
            ) : typeof v === "string" ? (
              <input value={val(k)} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} />
            ) : (
              <input type="number" step="any" value={val(k)} onChange={(e) => setDraft({ ...draft, [k]: e.target.value === "" ? 0 : Number(e.target.value) })} />
            )}
          </Field>
        ))}
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- control rooms
function ControlRoomsTab() {
  const run = useAction();
  const rooms = useLoad(() => api.get("/api/control-rooms"), []);
  const regions = useLoad(() => api.get("/api/regions"), []).data || [];
  const [edit, setEdit] = useState(null);
  const [usersOf, setUsersOf] = useState(null);
  return (
    <Card title="Control rooms" actions={<button className="btn small primary" onClick={() => setEdit({ code: "", name: "", region_id: regions[0]?.id || "", status: "active" })}>+ Control room</button>}>
      <p className="muted">Hierarchy: Region → Control room → Branch. Each branch is linked to one control room (and one AMO) from the Branches tab.</p>
      <ErrorNote error={rooms.error} />
      <Table rows={rooms.data} columns={[
        { title: "Code", key: "code" }, { title: "Name", key: "name" },
        { title: "Region", render: (c) => regions.find((r) => r.id === c.region_id)?.name || "-" },
        { title: "Status", render: (c) => <Status value={c.status} /> },
        { title: "", render: (c) => <span className="row"><button className="btn small" onClick={() => setUsersOf(c)}>Users / logins</button><button className="btn small ghost" onClick={() => setEdit(c)}>Edit</button></span> },
      ]} />
      {usersOf && <ControlRoomUsers room={usersOf} onClose={() => setUsersOf(null)} />}
      {edit && (
        <Modal title={edit.id ? "Edit control room" : "New control room"} onClose={() => setEdit(null)}>
          <Field label="Code"><input value={edit.code} onChange={(e) => setEdit({ ...edit, code: e.target.value })} /></Field>
          <Field label="Name"><input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
          <Field label="Region"><select value={edit.region_id} onChange={(e) => setEdit({ ...edit, region_id: e.target.value })}>{regions.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select></Field>
          <Field label="Status"><select value={edit.status} onChange={(e) => setEdit({ ...edit, status: e.target.value })}><option>active</option><option>inactive</option></select></Field>
          <div className="row end">
            <button className="btn primary" disabled={!edit.code || !edit.name || !edit.region_id} onClick={async () => {
              const body = { code: edit.code, name: edit.name, region_id: edit.region_id, status: edit.status };
              if (await run(() => (edit.id ? api.put(`/api/control-rooms/${edit.id}`, body) : api.post("/api/control-rooms", body)), "Control room saved")) { rooms.reload(); setEdit(null); }
            }}>Save</button>
          </div>
        </Modal>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- configurable staff fields
const FIELD_TYPES = ["text", "number", "date", "select", "boolean"];

function StaffFieldsTab() {
  const run = useAction();
  const fields = useLoad(() => api.get("/api/staff-fields", { include_inactive: true }), []);
  const [edit, setEdit] = useState(null);
  const [removing, setRemoving] = useState(null);
  const blank = { isNew: true, key: "", label: "", field_type: "text", required: false, options: "", show_in_list: false, sort_order: 100, active: true };
  return (
    <Card title="Staff fields" actions={<button className="btn small primary" onClick={() => setEdit(blank)}>+ Field</button>}>
      <p className="muted">
        Extra fields shown on the staff form, staff profile, bulk-upload template and (optionally) the branch-wise staff report.
        Code, name, contact number, branch and vendor are built in. <b>Archive</b> hides a field but keeps its data; <b>Delete permanently</b> also erases the stored values.
      </p>
      <ErrorNote error={fields.error} />
      <Table rows={fields.data} empty="No custom fields yet — add one" onRow={(f) => setEdit({ ...f, options: (f.options || []).join(", ") })} columns={[
        { title: "Order", key: "sort_order" }, { title: "Key", render: (f) => <code>{f.key}</code> }, { title: "Label", key: "label" },
        { title: "Type", key: "field_type" }, { title: "Required", render: (f) => (f.required ? "yes" : "") },
        { title: "In list/report", render: (f) => (f.show_in_list ? "yes" : "") },
        { title: "Status", render: (f) => <Status value={f.active ? "active" : "inactive"} /> },
        { title: "", render: (f) => <button className="btn small danger" onClick={(e) => { e.stopPropagation(); setRemoving(f); }}>Remove</button> },
      ]} />
      {edit && (
        <Modal title={edit.isNew ? "New staff field" : `Edit ${edit.label}`} onClose={() => setEdit(null)}>
          <div className="form-grid">
            <Field label="Key" hint="lowercase letters, digits, _ — used as the bulk-upload column name"><input value={edit.key} disabled={!edit.isNew} onChange={(e) => setEdit({ ...edit, key: e.target.value })} /></Field>
            <Field label="Label"><input value={edit.label} onChange={(e) => setEdit({ ...edit, label: e.target.value })} /></Field>
            <Field label="Type" hint={edit.isNew ? "" : "Cannot be changed after creation"}>
              <select value={edit.field_type} disabled={!edit.isNew} onChange={(e) => setEdit({ ...edit, field_type: e.target.value })}>{FIELD_TYPES.map((t) => <option key={t}>{t}</option>)}</select>
            </Field>
            <Field label="Order"><input type="number" value={edit.sort_order} onChange={(e) => setEdit({ ...edit, sort_order: Number(e.target.value) })} /></Field>
          </div>
          {edit.field_type === "select" && <Field label="Options" hint="Comma separated"><input value={edit.options} onChange={(e) => setEdit({ ...edit, options: e.target.value })} /></Field>}
          <div className="row" style={{ marginBottom: 10 }}>
            <label className="row"><input type="checkbox" checked={edit.required} onChange={(e) => setEdit({ ...edit, required: e.target.checked })} /> Required when adding staff</label>
            <label className="row"><input type="checkbox" checked={edit.show_in_list} onChange={(e) => setEdit({ ...edit, show_in_list: e.target.checked })} /> Show in staff list &amp; report</label>
            <label className="row"><input type="checkbox" checked={edit.active} onChange={(e) => setEdit({ ...edit, active: e.target.checked })} /> Active</label>
          </div>
          <div className="row end">
            <button className="btn primary" disabled={!edit.key || !edit.label} onClick={async () => {
              const body = { key: edit.key, label: edit.label, field_type: edit.field_type, required: edit.required, show_in_list: edit.show_in_list, sort_order: edit.sort_order, active: edit.active, options: edit.field_type === "select" ? edit.options.split(",").map((o) => o.trim()).filter(Boolean) : [] };
              if (await run(() => (edit.isNew ? api.post("/api/staff-fields", body) : api.put(`/api/staff-fields/${edit.key}`, body)), "Field saved")) { fields.reload(); setEdit(null); }
            }}>Save</button>
          </div>
        </Modal>
      )}
      {removing && (
        <Modal title={`Remove “${removing.label}”`} onClose={() => setRemoving(null)}>
          <p><b>Archive</b> hides the field everywhere but keeps the data already entered (you can re-activate it). <b>Delete permanently</b> also erases the value from every staff record.</p>
          <div className="row end">
            <button className="btn ghost" onClick={() => setRemoving(null)}>Cancel</button>
            <button className="btn" onClick={async () => { if (await run(() => api.del(`/api/staff-fields/${removing.key}`), "Field archived")) { fields.reload(); setRemoving(null); } }}>Archive</button>
            <button className="btn danger" onClick={async () => { if (await run(() => api.del(`/api/staff-fields/${removing.key}?purge=true`), "Field deleted")) { fields.reload(); setRemoving(null); } }}>Delete permanently</button>
          </div>
        </Modal>
      )}
    </Card>
  );
}

function ControlRoomUsers({ room, onClose }) {
  const run = useAction();
  const users = useLoad(() => api.get(`/api/control-rooms/${room.id}/users`), [room.id]);
  const [f, setF] = useState({ name: "", email: "", password: "" });
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  return (
    <Modal wide title={`${room.name} — users`} onClose={onClose}>
      <p className="muted">These logins belong to this control room and see only its branches. Each control room has its own set of users.</p>
      <ErrorNote error={users.error} />
      <Table rows={users.data} empty="No users yet — add the first login below" columns={[
        { title: "Name", key: "name" }, { title: "Email", key: "email" }, { title: "Role", key: "role" }, { title: "Status", render: (u) => <Status value={u.status} /> },
      ]} />
      <h3 style={{ marginTop: 16 }}>Add a login</h3>
      <div className="form-grid">
        <Field label="Name"><input value={f.name} onChange={set("name")} /></Field>
        <Field label="Email"><input value={f.email} onChange={set("email")} /></Field>
        <Field label="Password" hint="Minimum 8 characters"><input type="password" value={f.password} onChange={set("password")} /></Field>
      </div>
      <div className="row end">
        <button className="btn primary" disabled={!f.name || !f.email || f.password.length < 8} onClick={async () => {
          if (await run(() => api.post(`/api/control-rooms/${room.id}/users`, f), "Login created")) { setF({ name: "", email: "", password: "" }); users.reload(); }
        }}>Create login</button>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- leave types
function LeaveTypesTab() {
  const run = useAction();
  const types = useLoad(() => api.get("/api/leave-types", { include_inactive: true }), []);
  const [edit, setEdit] = useState(null);
  const blank = { code: "", name: "", annual_quota: "", requires_reason: false, description: "", sort_order: 10, active: true, isNew: true };
  return (
    <Card title="Leave types" actions={<button className="btn small primary" onClick={() => setEdit(blank)}>+ Leave type</button>}>
      <p className="muted">Shown to staff in the app. A yearly quota gives each staff member a balance (pending requests are held against it). Leave types are never deleted — deactivate them instead.</p>
      <Table
        rows={types.data}
        onRow={(t) => setEdit({ ...t, annual_quota: t.annual_quota ?? "" })}
        columns={[
          { title: "Code", key: "code" }, { title: "Name", key: "name" },
          { title: "Days / year", render: (t) => (t.annual_quota ?? "no limit") },
          { title: "Reason required", render: (t) => (t.requires_reason ? "yes" : "no") },
          { title: "Description", key: "description" },
          { title: "Status", render: (t) => <Status value={t.active ? "active" : "inactive"} /> },
        ]}
      />
      {edit && (
        <Modal title={edit.isNew ? "New leave type" : `Edit ${edit.name}`} onClose={() => setEdit(null)}>
          <div className="form-grid">
            <Field label="Code" hint="lowercase, e.g. comp_off"><input value={edit.code} disabled={!edit.isNew} onChange={(e) => setEdit({ ...edit, code: e.target.value })} /></Field>
            <Field label="Name"><input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
            <Field label="Days per year" hint="empty = no limit"><input type="number" min="0" value={edit.annual_quota} onChange={(e) => setEdit({ ...edit, annual_quota: e.target.value })} /></Field>
            <Field label="Order"><input type="number" value={edit.sort_order} onChange={(e) => setEdit({ ...edit, sort_order: e.target.value })} /></Field>
          </div>
          <Field label="Description"><input value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field>
          <label className="row"><input type="checkbox" checked={edit.requires_reason} onChange={(e) => setEdit({ ...edit, requires_reason: e.target.checked })} /> Reason required</label>
          <label className="row"><input type="checkbox" checked={edit.active} onChange={(e) => setEdit({ ...edit, active: e.target.checked })} /> Active</label>
          <div className="row end">
            <button className="btn ghost" onClick={() => setEdit(null)}>Cancel</button>
            <button className="btn primary" disabled={!edit.code || !edit.name} onClick={async () => {
              const body = { code: edit.code, name: edit.name, annual_quota: edit.annual_quota === "" ? null : Number(edit.annual_quota),
                requires_reason: edit.requires_reason, description: edit.description || "", sort_order: Number(edit.sort_order) || 0, active: edit.active };
              if (await run(() => api.put(`/api/leave-types/${edit.code}`, body), "Leave type saved")) { setEdit(null); types.reload(); }
            }}>Save</button>
          </div>
        </Modal>
      )}
    </Card>
  );
}
