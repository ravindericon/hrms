import { Navigate, NavLink, Outlet, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import StaffList from "./pages/StaffList";
import StaffDetail from "./pages/StaffDetail";
import BulkUpload from "./pages/BulkUpload";
import Kyc from "./pages/Kyc";
import Shifts from "./pages/Shifts";
import AuditAttendance from "./pages/AuditAttendance";
import Leave from "./pages/Leave";
import Regularization from "./pages/Regularization";
import HolidayCalendar from "./pages/HolidayCalendar";
import ManagerMapping from "./pages/ManagerMapping";
import Feed from "./pages/Feed";
import Reports from "./pages/Reports";
import AuditLog from "./pages/AuditLog";
import Config from "./pages/Config";
import Harness from "./pages/Harness";
import AttendanceCalendar from "./pages/AttendanceCalendar";
import Payroll from "./pages/Payroll";
import Roster from "./pages/Roster";
import Compliance from "./pages/Compliance";

// Navigation is driven by capabilities (role -> capability list from the server), never by role name.
const NAV = [
  { to: "/", label: "Live Attendance", cap: "dashboard.read", end: true },
  { to: "/staff", label: "Staff", cap: "staff.read" },
  { to: "/kyc", label: "KYC & Documents", cap: "staff.read" },
  { to: "/bulk-upload", label: "Bulk Upload", cap: "staff.bulk_upload" },
  { to: "/shifts", label: "Shifts", cap: "shifts.read" },
  { to: "/roster", label: "Roster & Nozzles", cap: "shifts.read" },
  { to: "/attendance-calendar", label: "Attendance Calendar", cap: "attendance.read" },
  { to: "/audit-attendance", label: "Audit Attendance", cap: "audit_attendance.read" },
  { to: "/leave", label: "Leave", cap: "leave.read" },
  { to: "/regularization", label: "Regularization", cap: "attendance.read" },
  { to: "/holidays", label: "Holiday Calendar", cap: "dashboard.read" },
  { to: "/feed", label: "Feed & Announcements", cap: "feed.post" },
  { to: "/manager-mapping", label: "Manager Mapping", cap: "staff.write" },
  { to: "/payroll", label: "Payroll", cap: "payroll.manage" },
  { to: "/reports", label: "Reports", cap: "reports.read" },
  { to: "/compliance", label: "Compliance & Automation", cap: "reports.read" },
  { to: "/audit-log", label: "Compliance Log", cap: "auditlog.read" },
  { to: "/config", label: "Configuration", cap: ["stations.manage", "regions.manage", "control_rooms.manage", "staff_fields.manage", "users.manage", "roles.manage", "settings.manage", "devices.manage", "vendors.manage", "geofence.manage"] },
  // "/harness" (kiosk/device test tool) stays reachable by URL but is not in the menu
];

function Layout() {
  const { user, logout, can } = useAuth();
  const allowed = (cap) => (Array.isArray(cap) ? cap.some(can) : can(cap));
  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <img src="/mark-white.svg" alt="" width="30" height="30" />
          <span><b>EMP</b><span className="brand-vanta">vanta</span><small>HRMS</small></span>
        </div>
        <nav>
          {NAV.filter((n) => allowed(n.cap)).map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => (isActive ? "active" : "")}>
              {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="me">
          <div className="me-name">{user.name}</div>
          <div className="me-role">{user.role_label}</div>
          <div className="me-role">
            {user.scope.global ? (user.scope.vendor_id ? "Own vendor staff" : "All branches") : `${user.scope.station_ids.length} branch(es)`}
          </div>
          <button className="btn ghost small" onClick={logout}>Sign out</button>
        </div>
      </aside>
      <main className="main">
        <Outlet />
      </main>
    </div>
  );
}

function Guard({ cap, children }) {
  const { can } = useAuth();
  const ok = Array.isArray(cap) ? cap.some(can) : can(cap);
  return ok ? children : <div className="page"><div className="alert">Your role does not have access to this screen.</div></div>;
}

export default function App() {
  const { user, ready } = useAuth();
  if (!ready) return <div className="empty">Loading…</div>;
  if (!user) {
    return (
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    );
  }
  const G = (cap, el) => <Guard cap={cap}>{el}</Guard>;
  return (
    <Routes>
      <Route path="/login" element={<Navigate to="/" replace />} />
      <Route element={<Layout />}>
        <Route index element={G("dashboard.read", <Dashboard />)} />
        <Route path="staff" element={G("staff.read", <StaffList />)} />
        <Route path="staff/:id" element={G("staff.read", <StaffDetail />)} />
        <Route path="kyc" element={G("staff.read", <Kyc />)} />
        <Route path="bulk-upload" element={G("staff.bulk_upload", <BulkUpload />)} />
        <Route path="shifts" element={G("shifts.read", <Shifts />)} />
        <Route path="attendance-calendar" element={G("attendance.read", <AttendanceCalendar />)} />
        <Route path="payroll" element={G("payroll.manage", <Payroll />)} />
        <Route path="audit-attendance" element={G("audit_attendance.read", <AuditAttendance />)} />
        <Route path="leave" element={G("leave.read", <Leave />)} />
        <Route path="regularization" element={G("attendance.read", <Regularization />)} />
        <Route path="holidays" element={G("dashboard.read", <HolidayCalendar />)} />
        <Route path="feed" element={G("feed.post", <Feed />)} />
        <Route path="manager-mapping" element={G("staff.write", <ManagerMapping />)} />
        <Route path="reports" element={G("reports.read", <Reports />)} />
        <Route path="compliance" element={G("reports.read", <Compliance />)} />
        <Route path="roster" element={G("shifts.read", <Roster />)} />
        <Route path="audit-log" element={G("auditlog.read", <AuditLog />)} />
        <Route path="config" element={G(["stations.manage", "regions.manage", "control_rooms.manage", "staff_fields.manage", "users.manage", "roles.manage", "settings.manage", "devices.manage", "vendors.manage", "geofence.manage"], <Config />)} />
        <Route path="harness" element={G("attendance.ingest", <Harness />)} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
