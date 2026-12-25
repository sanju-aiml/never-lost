import { animate, motion } from "motion/react";
import { createContext, useContext, useEffect, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { go, rupees, STATUS, type Guardian } from "./api";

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
  useEffect(() => { again(); }, deps);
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
