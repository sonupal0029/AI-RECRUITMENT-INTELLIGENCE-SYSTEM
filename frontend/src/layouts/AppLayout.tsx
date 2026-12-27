import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { Button } from "../components/ui";

const NAV = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/jobs", label: "Jobs", permission: "jobs:read" as const },
  { to: "/upload", label: "Upload resumes", permission: "candidates:upload" as const },
  { to: "/candidates", label: "Candidates", permission: "candidates:read" as const },
  { to: "/analytics", label: "Analytics", permission: "analytics:read" as const },
  { to: "/reports", label: "Reports", permission: "reports:read" as const },
  { to: "/change-password", label: "Change Password" },
];

export default function AppLayout() {
  const { logout, hasPermission } = useAuth();

  const visibleNav = NAV.filter(
    (item) => !item.permission || hasPermission(item.permission),
  );

  return (
    <div className="flex min-h-screen bg-slate-50">
      <aside className="flex w-60 shrink-0 flex-col bg-slate-950 px-4 py-6 text-slate-100">
        <div className="mb-9 px-2">
          <p className="text-lg font-bold tracking-tight">
            Recruitment AI
          </p>
          <p className="mt-1 text-xs text-slate-400">
            Intelligence platform
          </p>
        </div>

        <p className="mb-3 px-3 text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-500">
          Workspace
        </p>

        <nav aria-label="Main" className="flex flex-1 flex-col gap-1">
          {visibleNav.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                  isActive
                    ? "bg-indigo-600 text-white shadow-sm"
                    : "text-slate-300 hover:bg-slate-800 hover:text-white"
                }`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="mt-8 border-t border-slate-800 pt-4">
          <Button
            variant="secondary"
            className="w-full"
            onClick={logout}
          >
            Sign out
          </Button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <div
          role="note"
          className="border-b border-amber-200 bg-amber-50 px-6 py-2.5 text-xs text-amber-900"
        >
          Decision support only — scores and summaries help you review candidates.
          A human recruiter makes every hiring decision.
        </div>

        <main className="w-full flex-1 p-5 sm:p-7 lg:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
