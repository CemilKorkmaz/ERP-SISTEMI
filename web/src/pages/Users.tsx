import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api, type User } from "../api";
import { formatDateTime } from "../lib/format";
import { EmptyState, SectionCard } from "../components/ui";

export function UsersPage() {
  const [users, setUsers] = useState<User[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({ username: "", full_name: "", password: "", role: "operator" });
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setUsers(await api.users());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Kullanıcılar alınamadı");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const create = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    try {
      await api.createUser(form);
      setForm({ username: "", full_name: "", password: "", role: "operator" });
      setMessage("Kullanıcı oluşturuldu");
      await load();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Kullanıcı oluşturulamadı");
    } finally {
      setBusy(false);
    }
  };

  const toggleActive = async (user: User) => {
    await api.updateUser(user.id, { is_active: !user.is_active });
    await load();
  };

  const changeRole = async (user: User, role: string) => {
    await api.updateUser(user.id, { role });
    await load();
  };

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Kullanıcılar</h1>
          <p className="page-sub">İşçi, müdür ve yönetici hesapları · rol bazlı yetkilendirme</p>
        </div>
      </div>

      {error ? <EmptyState title="Liste alınamadı" hint={error} /> : null}

      <div className="two-column">
        <SectionCard title="Hesaplar" subtitle="Operatör salt-okunur; müdür alarm onaylar; yönetici kullanıcı yönetir.">
          {users.length === 0 ? (
            <EmptyState title="Kullanıcı yok" />
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Kullanıcı</th>
                  <th>Rol</th>
                  <th>Durum</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {users.map((user) => (
                  <tr key={user.id}>
                    <td>
                      <div className="user-cell">
                        <strong>{user.username}</strong>
                        <span>{user.full_name || "—"}</span>
                      </div>
                    </td>
                    <td>
                      <select value={user.role} onChange={(event) => void changeRole(user, event.target.value)}>
                        <option value="operator">Operatör</option>
                        <option value="manager">Müdür</option>
                        <option value="admin">Yönetici</option>
                      </select>
                    </td>
                    <td>
                      <span className={`chip chip-${user.is_active ? "ok" : "muted"} chip-sm`}>
                        {user.is_active ? "Aktif" : "Pasif"}
                      </span>
                    </td>
                    <td className="cell-right">
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => void toggleActive(user)}>
                        {user.is_active ? "Devre dışı" : "Etkinleştir"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </SectionCard>

        <SectionCard title="Yeni kullanıcı" subtitle="Şifre en az 6 karakter olmalı.">
          <form className="form" onSubmit={create}>
            <label>
              Kullanıcı adı
              <input
                value={form.username}
                onChange={(event) => setForm({ ...form, username: event.target.value })}
                required
                minLength={3}
              />
            </label>
            <label>
              Ad soyad
              <input
                value={form.full_name}
                onChange={(event) => setForm({ ...form, full_name: event.target.value })}
              />
            </label>
            <label>
              Şifre
              <input
                type="password"
                value={form.password}
                onChange={(event) => setForm({ ...form, password: event.target.value })}
                required
                minLength={6}
              />
            </label>
            <label>
              Rol
              <select
                value={form.role}
                onChange={(event) => setForm({ ...form, role: event.target.value })}
              >
                <option value="operator">Operatör</option>
                <option value="manager">Müdür</option>
                <option value="admin">Yönetici</option>
              </select>
            </label>
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? "Oluşturuluyor…" : "Kullanıcı oluştur"}
            </button>
            {message ? <div className="form-hint">{message}</div> : null}
          </form>
          <p className="safety-note">
            Üretimde varsayılan demo şifrelerini değiştirin ve JWT_SECRET değerini yenileyin.
            Son giriş bilgisi sunucu kayıtlarında tutulur: {formatDateTime(new Date().toISOString())}.
          </p>
        </SectionCard>
      </div>
    </div>
  );
}
