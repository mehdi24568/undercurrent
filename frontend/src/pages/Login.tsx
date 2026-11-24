import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Mark, POSITIONING } from "../components/Brand";
import { initials } from "../lib/format";

// Currents running beneath a surface line, from near the surface to depth: the brand idea, drawn large and quiet.
function Currents() {
  const lines = Array.from({ length: 10 }, (_, i) => i);
  return (
    // Anchored bottom-right; the surface line starts right of the headline and the teal node sits above the footer note,
    // so neither crosses text at small window sizes (e.g. a 1366×768 laptop).
    <svg viewBox="0 0 600 600" style={{ position: "absolute", right: -160, bottom: -190, width: 680, opacity: 0.9 }} aria-hidden="true">
      <path d="M200 120 H560" stroke="#f3f1e9" strokeOpacity=".22" strokeWidth="2" />
      {lines.map((i) => (
        <path key={i} fill="none" stroke="#a9c9be" strokeOpacity={0.05 + i * 0.02} strokeWidth={1.2}
          d={`M60 ${180 + i * 18} C 260 ${180 + i * 18}, 300 ${360 + i * 20}, 540 ${360 + i * 20}`} />
      ))}
      <circle cx="60" cy="342" r="6" fill="#3b8580" />
      <circle cx="540" cy="540" r="7" fill="#a99468" /><circle cx="540" cy="540" r="20" fill="none" stroke="#a99468" strokeOpacity=".4" />
    </svg>
  );
}

export function Login() {
  const { login } = useAuth();
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const users = useQuery({ queryKey: ["demo-users"], queryFn: () => api.get("/api/auth/demo-users") });
  const go = async (u: string, p?: string) => {
    setBusy(u);
    setErr(null);
    try { await login(u, p); } catch (e: any) { setErr(e.message || "Sign-in failed"); } finally { setBusy(null); }
  };
  const demo = users.data?.mode === "demo";
  return (
    <div className="login">
      <section className="login-art">
        <Currents />
        <div style={{ position: "relative", display: "flex", alignItems: "center", gap: 12 }}>
          <Mark size={40} reverse />
          <div><div style={{ font: "600 22px/1 var(--font-serif)" }}>Undercurrent</div>
            <div className="eyebrow" style={{ color: "#a9c9be", marginTop: 6 }}>Financial intelligence &amp; decision platform</div></div>
        </div>
        <div style={{ position: "relative" }}>
          <h1>See what connects. <i>Understand what changes.</i> Act with evidence.</h1>
          <p className="mt16">Undercurrent links fragmented financial records (loan systems, fund reports, registries, statements) into one picture of positions and relationships, surfaces what changed, traces every figure to its source and carries the work through investigation to a reviewed decision.</p>
        </div>
        <div className="footer-note" style={{ position: "relative", color: "#8fa5a6" }}>Demonstration build · synthetic dataset · all organisations fictional · decision support only</div>
      </section>
      <section className="login-form">
        <div className="eyebrow">Sign in</div>
        <h2 className="page-title" style={{ marginBottom: 16 }}>Halvane Bank <em>· portfolio intelligence</em></h2>
        {demo ? (
          <>
            <p className="lede small" style={{ marginBottom: 16 }}>Demo mode: choose a persona. Roles are enforced on the server: analysts investigate and draft, credit officers approve (four-eyes), administrators manage settings.</p>
            {(users.data?.users || []).map((u: any) => (
              <button key={u.username} className="persona" onClick={() => go(u.username)} disabled={!!busy}>
                <span className="avatar">{initials(u.display_name)}</span>
                <span><b>{u.display_name}</b><span>{u.title} · {u.role.replace("_", " ")}</span></span>
                <ArrowRight size={16} />
              </button>
            ))}
          </>
        ) : (
          <form className="stack" onSubmit={(e) => { e.preventDefault(); go(username, password); }}>
            <label className="field">Username<input className="input" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" /></label>
            <label className="field">Password<input className="input" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" /></label>
            <button className="btn primary" disabled={!username || !password || !!busy}>Sign in</button>
          </form>
        )}
        {users.isError && <div className="errorbox mt16">The local service is not reachable yet. If you started it yourself, check that it is running.</div>}
        {err && <div className="errorbox mt16">{err}</div>}
        <p className="footer-note" style={{ marginTop: 24 }}>{POSITIONING}</p>
      </section>
    </div>
  );
}
