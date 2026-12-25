import { useRef, useState } from "react";
import { api, go } from "./api";
import { Backdrop } from "./Scene";
import { A, copy } from "./ui";

type Mode = "login" | "signup" | "recover";
/** chat: opened from the chat, so it stays on that page and asks for less. */
export function Account({ onIn, invite, chat }: { onIn: () => void; invite?: string; chat?: boolean }) {
  const [mode, setMode] = useState<Mode>(invite || chat ? "signup" : "login"), [f, setF] = useState({ name: "", shop: "", email: "", password: "", code: "" });
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [show, setShow] = useState(false), [code, setCode] = useState(""), [copied, setCopied] = useState(false);
  const set = (k: keyof typeof f) => ({ value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  const done = () => { if (!chat) go("/"); onIn(); };
  const send = async (e: any) => {
    e.preventDefault(); setBusy(true); setError("");
    try { const r = await api("/" + mode, "POST", { ...f, shop: chat ? `${f.name.trim()}'s shop`.slice(0, 80) : f.shop, invite: invite ?? "" }); r.recovery ? setCode(r.recovery) : done(); } catch (x: any) { setError(x.message); }
    setBusy(false);
  };
  return <div className="account">{code ? <><h2>Save your recovery code</h2><p>This is the only way back in if you forget your password. It is shown once.</p><p className="code">{code}</p>
      <div className="actions"><button className="btn quiet" onClick={async () => setCopied(await copy(code))}>{copied ? "Copied" : "Copy code"}</button><button className="btn" onClick={done}>I saved it, continue</button></div></>
      : <><div className="tabs">{([["login", "Log in"], ["signup", invite ? "Join the shop" : "Create account"]] as [Mode, string][]).map(([m, n]) => <button key={m} aria-pressed={mode === m} onClick={() => { setMode(m); setError(""); }}>{n}</button>)}</div>
        <form onSubmit={send}>
          {mode === "signup" && !invite && !chat && <label>Shop name<input required maxLength={80} autoComplete="organization" placeholder="Customers will see this" {...set("shop")} /></label>}
          {mode === "signup" && <label>Your name<input required maxLength={80} autoComplete="name" {...set("name")} /></label>}
          <label>Email<input required type="email" autoComplete="email" {...set("email")} /></label>
          {mode === "recover" && <label>Recovery code<input required autoComplete="off" {...set("code")} /></label>}
          <label>{mode === "recover" ? "New password" : "Password"}<span className="pw"><input required minLength={mode === "login" ? 1 : 8} type={show ? "text" : "password"} autoComplete={mode === "login" ? "current-password" : "new-password"} {...set("password")} /><button type="button" onClick={() => setShow(!show)}>{show ? "Hide" : "Show"}</button></span></label>
          {mode !== "login" && <p className="hint">At least 8 characters.</p>}{error && <p className="error" role="alert">{error}</p>}
          <button className="btn big" disabled={busy}>{busy ? "One moment" : { login: "Log in", signup: invite ? "Join" : "Create account", recover: "Set new password" }[mode]}</button></form>
        <button className="plain" onClick={() => { setMode(mode === "recover" ? "login" : "recover"); setError(""); }}>{mode === "recover" ? "Back to log in" : "Forgot password?"}</button></>}</div>;
}

export default function Login({ onIn, invite }: { onIn: () => void; invite?: string }) {
  const mark = useRef<HTMLDivElement>(null);
  return <main className="login"><section className="login-art"><Backdrop mark={mark} /><div className="login-mark" ref={mark} /><div className="login-words"><p className="brand">NEVER LOST</p><h1>A failed payment is a broken thread. Tie it back.</h1>
    <p>Connect Razorpay. See every payment that failed, send one safe link, and keep proof of what came back.</p></div></section>
    <section className="login-form"><Account onIn={onIn} invite={invite} />{!invite && <A className="btn quiet" to="/chat">Open the chat</A>}</section></main>;
}
