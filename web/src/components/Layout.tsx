import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth";
import { useLiveFeed } from "../liveContext";
import { roleLabel } from "../lib/format";
import { ConnectionPill } from "./ui";

const NAV = [
  { to: "/", label: "Kontrol Paneli", icon: "▤" },
  { to: "/alarmlar", label: "Alarmlar", icon: "⚠" },
  { to: "/raporlar", label: "Raporlar", icon: "▦" },
  { to: "/gateway", label: "Gateway", icon: "⇄" },
];

const ADMIN_NAV = [{ to: "/kullanicilar", label: "Kullanıcılar", icon: "☰" }];

export function Layout() {
  const { user, logout, isAdmin } = useAuth();
  const { connection, alarms } = useLiveFeed();
  const [clock, setClock] = useState(() => new Date());
  const location = useLocation();

  useEffect(() => {
    const timer = window.setInterval(() => setClock(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, [location.pathname]);

  const openAlarms = alarms.filter((alarm) => alarm.is_open).length;
  const initials = (user?.full_name || user?.username || "?")
    .split(" ")
    .map((part) => part[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();

  const items = isAdmin ? [...NAV, ...ADMIN_NAV] : NAV;

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M12 2c3.2 4.2 6 5.6 6 10a6 6 0 1 1-12 0c0-2.6 1.4-4.1 2.8-6.3.9 2.6 2.1 3 2.6 1.2.4-1.6.4-3.6.6-4.9Z" />
            </svg>
          </div>
          <div>
            <div className="brand-name">FIRIN ERP</div>
            <div className="brand-sub">Endüstriyel İzleme</div>
          </div>
        </div>

        <nav className="nav">
          {items.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}
            >
              <span className="nav-icon">{item.icon}</span>
              <span>{item.label}</span>
              {item.to === "/alarmlar" && openAlarms > 0 ? (
                <span className="nav-badge">{openAlarms}</span>
              ) : null}
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="user-card">
            <div className="avatar">{initials}</div>
            <div className="user-meta">
              <div className="user-name">{user?.full_name || user?.username}</div>
              <div className="user-role">{roleLabel(user?.role)}</div>
            </div>
          </div>
          <button type="button" className="btn btn-ghost" onClick={logout}>
            Çıkış yap
          </button>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <span className="topbar-eyebrow">Üretim Sahası</span>
            <span className="topbar-title">Fırın İzleme Sistemi</span>
          </div>
          <div className="topbar-right">
            <ConnectionPill state={connection} />
            <span className="clock">
              {clock.toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
            </span>
            <button type="button" className="btn btn-ghost mobile-only" onClick={logout}>
              Çıkış
            </button>
          </div>
        </header>

        <main className="content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
