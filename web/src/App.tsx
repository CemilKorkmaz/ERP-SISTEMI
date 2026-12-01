import type { ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth";
import { Layout } from "./components/Layout";
import { LiveProvider } from "./liveContext";
import { AlarmsPage } from "./pages/Alarms";
import { Dashboard } from "./pages/Dashboard";
import { FurnaceDetail } from "./pages/FurnaceDetail";
import { GatewaysPage } from "./pages/Gateways";
import { Login } from "./pages/Login";
import { ReportsPage } from "./pages/Reports";
import { UsersPage } from "./pages/Users";

function RequireAuth({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const location = useLocation();
  if (!user) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }
  return <>{children}</>;
}

function RequireAdmin({ children }: { children: ReactNode }) {
  const { isAdmin } = useAuth();
  if (!isAdmin) return <Navigate to="/" replace />;
  return <>{children}</>;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route
        element={
          <RequireAuth>
            <LiveProvider>
              <Layout />
            </LiveProvider>
          </RequireAuth>
        }
      >
        <Route index element={<Dashboard />} />
        <Route path="firin/:code" element={<FurnaceDetail />} />
        <Route path="alarmlar" element={<AlarmsPage />} />
        <Route path="raporlar" element={<ReportsPage />} />
        <Route path="gateway" element={<GatewaysPage />} />
        <Route
          path="kullanicilar"
          element={
            <RequireAdmin>
              <UsersPage />
            </RequireAdmin>
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
