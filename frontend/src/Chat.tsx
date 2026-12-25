import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { api, INTENT, type Me } from "./api";
import { Account } from "./Login";
import { Backdrop } from "./Scene";
import { A, Dialog } from "./ui";

type Msg = { from: "me" | "bot"; text: string; note?: string };
const FIRST: Msg = { from: "bot", text: "Hi! Your payment of ₹1,499 for a gym plan did not go through. Would you like to finish it?" };
const SAMPLES = ["Nenu already pay chesanu", "Salary 1st ki vastundi, appudu pay chestha", "Card nahi chal raha, UPI se kar sakta hu?", "నేను ఈ ఆర్డర్ చేయలేదు"];
const READER: Record<string, string> = { bujji: "read by Bujji", rules: "read by word rules", disagree: "Bujji and the rules disagreed" };

export default function Chat({ me, reload }: { me: Me | null; reload: () => Promise<unknown> }) {
  const [log, setLog] = useState<Msg[]>([FIRST]), [text, setText] = useState(""), [busy, setBusy] = useState(false), [ask, setAsk] = useState(false), [spin, setSpin] = useState(0);
  const mark = useRef<HTMLDivElement>(null), waiting = useRef(""), box = useRef<HTMLDivElement>(null), input = useRef<HTMLInputElement>(null);
  useEffect(() => { box.current?.scrollTo({ top: box.current.scrollHeight, behavior: "smooth" }); }, [log.length, busy]);
  const answer = async (t: string) => {
    setBusy(true);
    type R = { intent: string; provider: string; reply: string; final?: boolean };
    const line = (r: R, note?: string): Msg => ({ from: "bot", text: r.reply, note: INTENT[r.intent] ? `${INTENT[r.intent]}, ${note ?? READER[r.provider] ?? "read by AI"}` : undefined });
    try {
      // The rules answer at once. Bujji reads the same words and corrects the reply if needed.
      const first = await api<R>("/chat", "POST", { text: t, quick: true }), shown = first.final || first.intent !== "unclear";
      if (shown) setLog((l) => [...l, line(first, first.final ? undefined : "Bujji is checking")]);
      if (!first.final) {
        if (shown) setBusy(false);
        const r = await api<R>("/chat", "POST", { text: t }).catch(() => first);
        setLog((l) => { if (!shown) return [...l, line(r)]; const k = l.map((m) => m.note?.endsWith("Bujji is checking") && m.text === first.reply).lastIndexOf(true); return k < 0 ? l : l.map((m, x) => (x === k ? line(r) : m)); });
      }
      setSpin((n) => n + 1);
    } catch (e: any) {
      if (e.message.startsWith("Log in")) { waiting.current = t; setAsk(true); }
      else setLog((l) => [...l, { from: "bot", text: e.message }]);
    }
    setBusy(false);
  };
  const send = (t: string) => {
    t = t.trim(); if (!t || busy || waiting.current) return;
    setLog((l) => [...l, { from: "me", text: t }]); setText("");
    if (me) answer(t); else { waiting.current = t; setAsk(true); }
  };
  const loggedIn = async () => { history.replaceState(null, "", "/chat"); dispatchEvent(new PopStateEvent("popstate")); await reload(); setAsk(false); const t = waiting.current; waiting.current = ""; if (t) answer(t); };
  // Closing the login box keeps the words, so nothing has to be typed again.
  const closed = () => { setAsk(false); reload(); const t = waiting.current; if (t) { waiting.current = ""; setLog((l) => l.slice(0, -1)); setText(t); input.current?.focus(); } };
  const fresh = log.length === 1;
  return <main className={"chatpage" + (fresh ? " fresh" : "")}><Backdrop mark={mark} kick={spin} /><header className="cust-top"><A className="brand" to="/">NEVER LOST</A><A to={me ? "/home" : "/login"}>{me ? "My shop" : "Log in"}</A></header>
    <div className="hero"><div className="hero-mark" ref={mark} /><div className="hero-words"><h1>Failed payments, brought back.</h1><p>Reply the way your customer would, and see how Bujji answers.</p></div></div>
    <div className="chatlog" ref={box} aria-live="polite"><AnimatePresence initial={false}>{log.map((m, i) => <motion.p key={i} className={m.from === "me" ? "customer" : "us"} initial={{ opacity: 0, y: 14, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }}>{m.text}{m.note && <small>{m.note}</small>}</motion.p>)}
      {busy && <motion.p key="dots" className="us dots" aria-label="Writing a reply" initial={{ opacity: 0 }} animate={{ opacity: 1 }}><i /><i /><i /></motion.p>}</AnimatePresence></div>
    <div className="chatbar">{fresh && !text && <div className="try">{SAMPLES.map((s) => <button key={s} onClick={() => send(s)}>{s}</button>)}</div>}
      <form onSubmit={(e) => { e.preventDefault(); send(text); }}><input ref={input} aria-label="Your message" maxLength={300} placeholder="Telugu, Hindi or English" value={text} onChange={(e) => setText(e.target.value)} /><button className="btn" disabled={busy || !text.trim()}>Send</button></form>
      <p className="hint">Practice chat. No real payment, and messages are not saved.</p></div>
    {ask && <Dialog title="Log in to get your reply" onClose={closed}><p>Your message is ready. The reply comes as soon as you are in.</p><Account chat onIn={loggedIn} /></Dialog>}</main>;
}
