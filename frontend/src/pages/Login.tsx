import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Mark } from "../components/Brand";
import { initials } from "../lib/format";

// A surface line with currents running beneath it to depth: the brand idea, drawn large and quiet.
function Currents() {
  return (
    <svg viewBox="0 0 700 460" preserveAspectRatio="xMaxYMax slice" className="currents" aria-hidden="true">
      <path d="M0 60H700" stroke="#94a3b8" strokeOpacity=".3" strokeWidth="1.5" />
      {Array.from({ length: 12 }, (_, i) => <path key={i} fill="none" stroke="#2dd4bf" strokeOpacity={0.06 + i * 0.018} strokeWidth={1.2} d={`M0 ${104 + i * 17}C250 ${104 + i * 17} 330 ${250 + i * 18} 700 ${250 + i * 18}`} />)}
      <circle cx="90" cy="60" r="5" fill="#f1f5f9" /><circle cx="560" cy="425" r="7" fill="#2dd4bf" />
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
        <div className="row" style={{ position: "relative", gap: 12 }}><Mark size={34} /><b style={{ fontSize: 17, letterSpacing: "-0.02em" }}>Undercurrent</b></div>
        <div style={{ position: "relative" }}>
          <h1>See what connects. <i>Understand what changes.</i> Act with evidence.</h1>
          <p className="mt16">Loan systems, fund reports, registries and company accounts, joined into one view of who we are exposed to and why. Every figure leads back to the record it came from.</p>
        </div>
      </section>
      <section className="login-form">
        <h2 className="page-title" style={{ margin: "0 0 6px" }}>Halvane Bank N.A.</h2>
        <p className="small ink2" style={{ margin: "0 0 18px" }}><span className="chip synthetic" style={{ marginRight: 8 }}>Synthetic data</span>The bank, its borrowers and every other organisation are fictional.</p>
        {demo ? (
          <>
            <p className="small" style={{ margin: "0 0 10px" }}>Choose who to work as. Each role can do different things.</p>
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
      </section>
    </div>
  );
}
