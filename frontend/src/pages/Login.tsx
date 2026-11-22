import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { initials } from "../lib/format";

function Contours() {
  const lines = Array.from({ length: 14 }, (_, i) => i);
  return (
    <svg viewBox="0 0 600 600" style={{ position: "absolute", right: -260, top: -170, width: 760, opacity: 0.5 }} aria-hidden="true">
      {lines.map((i) => (
        <path key={i} fill="none" stroke="#ece8df" strokeOpacity={0.08 + i * 0.012} strokeWidth={1}
          d={`M${40 + i * 6},${300 - i * 4} C ${140 + i * 10},${120 - i * 8} ${360 - i * 6},${90 + i * 4} ${470 - i * 8},${230 + i * 3} S ${400 - i * 5},${520 - i * 9} ${220 + i * 4},${470 - i * 7} S ${40 + i * 6},${400 - i * 4} ${40 + i * 6},${300 - i * 4}`} />
      ))}
      <circle cx="388" cy="296" r="7" fill="#ef6a42" />
      <circle cx="388" cy="296" r="22" fill="none" stroke="#ef6a42" strokeOpacity=".5" />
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
        <Contours />
        <div style={{ position: "relative" }}>
          <div className="eyebrow" style={{ color: "#8a867c" }}><span className="dot" />Connected-exposure early warning</div>
        </div>
        <div style={{ position: "relative" }}>
          <h1>See what your book <i>owes</i> beneath the surface.</h1>
          <p className="mt16">Undercurrent resolves every borrower across loan systems, fund look-through reports and collateral registries, then shows what a failure would actually cost you, and why, with every number traced to a source.</p>
        </div>
        <div className="footer-note" style={{ position: "relative", color: "#8a867c" }}>Demonstration build · synthetic dataset · all organisations fictional</div>
      </section>
      <section className="login-form">
        <div className="eyebrow">Sign in</div>
        <h2 className="page-title" style={{ marginBottom: 16 }}>Halvane Bank <em>· credit portfolio</em></h2>
        {demo ? (
          <>
            <p className="lede small" style={{ marginBottom: 16 }}>Demo mode: choose a persona. Roles are enforced server-side. Analysts draft; credit officers approve (four-eyes).</p>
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
        {users.isError && <div className="errorbox mt16">API unreachable. Is the server running? (<span className="mono">run.ps1</span> / <span className="mono">run.sh</span>)</div>}
        {err && <div className="errorbox mt16">{err}</div>}
      </section>
    </div>
  );
}
