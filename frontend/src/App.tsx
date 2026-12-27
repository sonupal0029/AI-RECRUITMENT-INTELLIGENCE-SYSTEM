import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth/AuthContext";
import AppLayout from "./layouts/AppLayout";
import Analytics from "./pages/Analytics";
import CandidateDetail from "./pages/CandidateDetail";
import CandidatesList from "./pages/CandidatesList";
import Dashboard from "./pages/Dashboard";
import JobDetail from "./pages/JobDetail";
import JobForm from "./pages/JobForm";
import JobsList from "./pages/JobsList";
import Login from "./pages/Login";
import ResumeUpload from "./pages/ResumeUpload";
import Reports from "./pages/Reports";
import ChangePassword from "./pages/ChangePassword";

export default function App() {
  const { isAuthenticated, isLoading, user, hasPermission } = useAuth();

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <p className="text-sm text-slate-600">Restoring session…</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <Routes>
        <Route path="*" element={<Login />} />
      </Routes>
    );
  }

  if (user?.must_change_password) {
    return (
      <Routes>
        <Route path="/change-password" element={<ChangePassword />} />
        <Route
          path="*"
          element={<Navigate to="/change-password" replace />}
        />
      </Routes>
    );
  }

  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<Dashboard />} />
        <Route path="change-password" element={<ChangePassword />} />
        <Route path="jobs" element={<JobsList />} />
        <Route path="jobs/new" element={<JobForm />} />
        <Route path="jobs/:id" element={<JobDetail />} />
        <Route path="jobs/:id/edit" element={<JobForm />} />
        <Route path="upload" element={<ResumeUpload />} />
        <Route path="candidates" element={<CandidatesList />} />
        <Route path="candidates/:id" element={<CandidateDetail />} />
        <Route
          path="reports"
          element={
            hasPermission("reports:read") ? (
              <Reports />
            ) : (
              <Navigate to="/" replace />
            )
          }
        />
        <Route
          path="analytics"
          element={
            hasPermission("analytics:read") ? (
              <Analytics />
            ) : (
              <Navigate to="/" replace />
            )
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
