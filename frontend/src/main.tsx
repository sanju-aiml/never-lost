import "@fontsource-variable/anek-latin/wdth.css";
import "@fontsource-variable/anek-telugu";
import "@fontsource-variable/anek-devanagari";
import "./style.css";
import { AnimatePresence, motion, MotionConfig } from "motion/react";
import { useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, type Me } from "./api";
import Customer from "./Customer";
import Home from "./Home";
import Login from "./Login";
import { Customers, Proof, Reports, Settings } from "./More";
import Payment from "./Payment";
import Payments from "./Payments";
import Chat from "./Chat";
import { Mark } from "./Scene";
import { A, Toast, useRazorpay } from "./ui";

const NAV = [["", "Home"], ["payments", "Payments"], ["customers", "Customers"], ["reports", "Reports"], ["settings", "Settings"]];
const Splash = () => <div className="splash" role="status"><svg viewBox="0 0 120 60" width="150" aria-hidden="true"><path d="M0 30C20 0 40 0 60 30S100 60 120 30"/><path d="M0 30C20 60 40 60 60 30S100 0 120 30"/><path d="M0 30H120"/></svg><b>NEVER LOST</b><span>Opening your shop</span></div>;
function App() {
  const [path, setPath] = useState(location.pathname), [me, setMe] = useState<Me | null | undefined>(undefined), [down, setDown] = useState(""), [note, setNote] = useState<{ t: string; bad?: boolean; id: number } | null>(null);
  const [, page = "", arg = ""] = path.split("/"), open = page === "c";
  const load = useCallback(() => api<Me>("/me").then((m) => { setMe(m); setDown(""); }).catch((e) => (e.message.startsWith("Log in") ? setMe(null) : setDown(e.message))), []);
  useEffect(() => { const f = () => { setPath(location.pathname); if (!/^\/c(\/|$)/.test(location.pathname)) load(); }, out = () => setMe(null); addEventListener("popstate", f); addEventListener("signed-out", out); if (!open) load(); return () => { removeEventListener("popstate", f); removeEventListener("signed-out", out); }; }, []);
  const toast = useCallback((t: string, bad?: boolean) => setNote({ t, bad, id: Date.now() }), []);
  useRazorpay(!!me?.connected && !open, toast);
  useEffect(() => { if (note) { const t = setTimeout(() => setNote(null), 5000); return () => clearTimeout(t); } }, [note]);
  const body = open ? <Customer token={arg} /> : down && !me ? <div className="empty tall"><p>{down}</p><button className="btn" onClick={load}>Try again</button></div> : me === undefined ? <Splash /> : (page === "chat" || page === "try" || (!me && page === "")) ? <Chat me={me ?? null} reload={load} /> : !me || page === "join" ? <Login onIn={load} invite={page === "join" ? arg : undefined} /> : <>
    <header><A className="brand" to="/"><Mark />NEVER LOST</A><nav aria-label="Main">{NAV.map(([k, n]) => { const on = page === k || (!k && (page === "home" || page === "login")) || (k === "payments" && page === "payment") || (k === "reports" && page === "proof"); return <A key={k} to={"/" + k} aria-current={on ? "page" : undefined}>{on && <motion.span layoutId="nav" className="nav-bg" />}<span>{n}</span></A>; })}</nav>
      <div className="me"><span>{me.shop}</span><button onClick={async () => { await api("/logout", "POST").catch(() => {}); setMe(null); }}>Log out</button></div></header>
    {me.connected && me.mode === "test" && <p className="synthetic">Test mode. No real money moves.</p>}
    <main className="page" key={path + me.mode}>{page === "" || page === "home" || page === "login" ? <Home me={me} reload={load} /> : page === "payments" ? <Payments me={me} /> : page === "payment" && +arg ? <Payment id={+arg} me={me} /> : page === "customers" ? <Customers /> : page === "reports" ? <Reports me={me} /> : page === "proof" ? <Proof /> : page === "settings" ? <Settings me={me} reload={load} /> : <div className="empty"><p>This page does not exist.</p><A className="btn" to="/">Go home</A></div>}</main></>;
  return <MotionConfig reducedMotion="user"><Toast.Provider value={toast}>{body}<AnimatePresence>{note && <motion.div key={note.id} role="status" className={"toast" + (note.bad ? " bad" : "")} initial={{ opacity: 0, y: 30 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 12 }}>{note.t}</motion.div>}</AnimatePresence></Toast.Provider></MotionConfig>;
}
createRoot(document.getElementById("root")!).render(<App />);
