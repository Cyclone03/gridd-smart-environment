import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { errorMessage } from "../../requests/httpClient";
import { getAdminSession, loginAdmin, logoutAdmin, type AdminSession } from "../../services/adminSessionService";

export function AdminAccess({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<AdminSession | null>(null);
  const [loading, setLoading] = useState(true);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void getAdminSession(controller.signal)
      .then(setSession)
      .catch((cause: unknown) => setError(errorMessage(cause, "Impossible de vérifier les droits administrateur.")))
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setError(null);
    try {
      setSession(await loginAdmin(username, password));
      setPassword("");
    } catch (cause: unknown) {
      // Message de l'API tel quel : un refus d'identifiants et un refus CSRF
      // (configuration) ne doivent pas s'afficher de la même façon.
      setError(errorMessage(cause, "Connexion impossible."));
    } finally {
      setPending(false);
    }
  }

  async function logout() {
    setPending(true);
    setError(null);
    try {
      await logoutAdmin();
      setSession({ authenticated: false, is_admin: false, username: null });
    } catch (cause: unknown) {
      setError(errorMessage(cause, "Déconnexion impossible."));
    } finally {
      setPending(false);
    }
  }

  if (loading) return <main className="dashboard page-view"><p role="status">Vérification des droits…</p></main>;
  if (!session?.is_admin) {
    return (
      <main className="dashboard page-view">
        <section className="admin-login-card">
          <span className="section-kicker">Administration protégée</span>
          <h1>Connexion administrateur</h1>
          <p>Connectez-vous avec un compte GRIDD disposant du rôle administrateur.</p>
          {error && <p className="error-message" role="alert">{error}</p>}
          <form onSubmit={submit}>
            <label className="field">
              <span>Identifiant</span>
              <input autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} required />
            </label>
            <label className="field">
              <span>Mot de passe</span>
              <input
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
              />
            </label>
            <button className="primary-button" type="submit" disabled={pending}>
              {pending ? "Connexion…" : "Se connecter"}
            </button>
          </form>
        </section>
      </main>
    );
  }

  return (
    <>
      <div className="admin-session-bar">
        <span>Administrateur : {session.username}</span>
        <button type="button" onClick={() => void logout()} disabled={pending}>
          Déconnexion
        </button>
      </div>
      {error && <p className="error-message" role="alert">{error}</p>}
      {children}
    </>
  );
}
