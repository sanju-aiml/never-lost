import { animate, motion } from "motion/react";
import { createContext, useContext, useEffect, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { api, go, rupees, STATUS, type Guardian } from "./api";

export const Toast = createContext<(t: string, bad?: boolean) => void>(() => {});
export const useToast = () => useContext(Toast);
export function A({ to, children, ...p }: { to: string; children: ReactNode; className?: string; "aria-current"?: "page" }) {
  return <a href={to} {...p} onClick={(e: MouseEvent) => { if (e.metaKey || e.ctrlKey || e.shiftKey) return; e.preventDefault(); go(to); }}>{children}</a>;
}
export function Money({ value }: { value: number }) {
  const ref = useRef<HTMLSpanElement>(null), last = useRef(0);
  useEffect(() => {
    const a = animate(last.current, value, { duration: matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 0.8, ease: "easeOut", onUpdate: (v) => { last.current = v; if (ref.current) ref.current.textContent = rupees(v === value ? v : Math.round(v / 100) * 100); } });
    return () => a.stop();
  }, [value]);
  return <span ref={ref} className="num">{rupees(value)}</span>;
}
export const Status = ({ s }: { s: string }) => <span className={`status s-${s}`}>{STATUS[s] ?? s}</span>;
export function Bar({ part, of, tone = "peacock" }: { part: number; of: number; tone?: string }) {
  return <div className="bar"><motion.div className={`fill ${tone}`} initial={{ width: 0 }} animate={{ width: `${of ? Math.max(0, Math.min(100, (part / of) * 100)) : 0}%` }} transition={{ duration: 0.7, ease: "easeOut" }} /></div>;
}
export function Checks({ g, run }: { g: Guardian; run: string | number }) {
  return <ul className="checks">{g.checks.map((c, i) => <motion.li key={run + c.rule} className={c.ok ? "ok" : "no"} initial={{ opacity: 0.15 }} animate={{ opacity: 1 }} transition={{ delay: i * 0.05, duration: 0.15 }}>
    <svg viewBox="0 0 16 16" aria-hidden="true"><motion.path d={c.ok ? "M3 8.5l3.2 3L13 4.5" : "M4 4l8 8M12 4l-8 8"} initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ delay: i * 0.05, duration: 0.2 }} /></svg>
    <span>{c.label}<span className="sr">{c.ok ? ": passed" : ": failed"}</span></span></motion.li>)}</ul>;
}
export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  return <dialog ref={ref} onClose={onClose} onClick={(e) => e.target === ref.current && ref.current?.close()} aria-label={title}><div className="dialog"><div className="row"><h2>{title}</h2><button className="btn quiet" onClick={() => ref.current?.close()}>Close</button></div>{children}</div></dialog>;
}
export function useLoad<T>(load: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null), [error, setError] = useState(""), turn = useRef(0);
  const again = () => { const t = ++turn.current; return load().then((d) => { if (t === turn.current) { setData(d); setError(""); } }).catch((e) => { if (t === turn.current) setError(e.message); }); };
  useEffect(() => { again(); const f = () => { if (!location.pathname.startsWith("/settings")) again(); }; addEventListener("razorpay-news", f); return () => removeEventListener("razorpay-news", f); }, deps);
  return { data, error, again, setData };
}
export function Wait({ error, again }: { error: string; again: () => void }) {
  return error ? <div className="empty"><p>{error}</p><button className="btn" onClick={again}>Try again</button></div> : <div className="skeleton" role="status" aria-label="Loading"><i /><i /><i /></div>;
}
export function useAct() {
  const [busy, setBusy] = useState(""), toast = useToast();
  const act = async (name: string, f: () => Promise<unknown>) => { setBusy(name); try { await f(); } catch (e: any) { toast(e.message, true); } setBusy(""); };
  return { busy, act, toast };
}
export async function copy(text: string) { try { await navigator.clipboard.writeText(text); return true; } catch { return false; } }
type News = { new: { id: number; amount: number }[]; paid: { id: number; amount: number }[]; changed: boolean; at?: string };
let lastCheck = { at: "", error: "" };
/** Asks Razorpay for news every 15 seconds while the app is on screen. */
export function useRazorpay(on: boolean, toast: (t: string, bad?: boolean) => void) {
  useEffect(() => {
    if (!on) return; let gone = false, busy = false;
    const check = async () => {
      if (busy || document.hidden) return; busy = true;
      try {
        const r = await api<News>("/live", "POST"); if (gone) return;
        if (r.at) lastCheck = { at: r.at, error: "" };
        if (r.changed) dispatchEvent(new Event("razorpay-news"));
        const sum = (l: { amount: number }[]) => rupees(l.reduce((a, x) => a + x.amount, 0));
        if (r.paid.length) toast(`${sum(r.paid)} recovered`); else if (r.new.length) toast(r.new.length === 1 ? `A payment of ${sum(r.new)} just came in as failed` : `${r.new.length} failed payments came in, ${sum(r.new)}`);
      } catch (e: any) { if (!gone) lastCheck = { ...lastCheck, error: e.message }; } finally { busy = false; }
      if (!gone) dispatchEvent(new Event("razorpay-checked"));
    };
    check(); const i = setInterval(check, 15000); document.addEventListener("visibilitychange", check);
    return () => { gone = true; clearInterval(i); document.removeEventListener("visibilitychange", check); lastCheck = { at: "", error: "" }; };
  }, [on]);
}
export function LiveDot() {
  const [c, setC] = useState(lastCheck);
  useEffect(() => { const f = () => setC({ ...lastCheck }); addEventListener("razorpay-checked", f); return () => removeEventListener("razorpay-checked", f); }, []);
  return <p className={"livedot" + (c.error ? " off" : "")}><i />{c.error ? c.error : c.at ? `Connected to Razorpay. Checked at ${new Date(c.at).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", second: "2-digit", timeZone: "Asia/Kolkata" })}` : "Asking Razorpay"}</p>;
}
