import { useState, type FormEvent } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../auth";
import { ApiError } from "../api";

export function Login() {
  const { user, login } = useAuth();
  const location = useLocation();
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("admin123");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (user) {
    const target = (location.state as { from?: string } | null)?.from ?? "/";
    return <Navigate to={target} replace />;
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Giriş yapılamadı, tekrar deneyin");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-page">
      <div className="login-glow" />
      <div className="login-card">
        <div className="login-brand">
          <div className="brand-mark">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M12 2c3.2 4.2 6 5.6 6 10a6 6 0 1 1-12 0c0-2.6 1.4-4.1 2.8-6.3.9 2.6 2.1 3 2.6 1.2.4-1.6.4-3.6.6-4.9Z" />
            </svg>
          </div>
          <div>
            <h1>FIRIN ERP</h1>
            <p>Ergitme ve homojenleştirme fırınlarının canlı takibi</p>
          </div>
        </div>

        <form onSubmit={submit} className="login-form">
          <label>
            Kullanıcı adı
            <input
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              autoComplete="username"
              required
            />
          </label>
          <label>
            Şifre
            <input
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="current-password"
              required
            />
          </label>
          {error ? <div className="form-error">{error}</div> : null}
          <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
            {busy ? "Giriş yapılıyor…" : "Giriş yap"}
          </button>
        </form>

        <div className="login-demo">
          <div className="login-demo-title">Demo hesapları</div>
          <div className="login-demo-row">
            <span>Yönetici</span>
            <code>admin / admin123</code>
          </div>
          <div className="login-demo-row">
            <span>Müdür</span>
            <code>mudur / mudur123</code>
          </div>
          <div className="login-demo-row">
            <span>Operatör</span>
            <code>operator / operator123</code>
          </div>
        </div>

        <p className="login-note">
          Sistem salt-okunurdur: ERP üzerinden PLC'ye komut gönderilmez. Fırın güvenliği PLC ve
          saha donanımında kalır.
        </p>
      </div>
    </div>
  );
}
