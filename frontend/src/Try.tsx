import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { api, INTENT } from "./api";
import { Band, type Flow } from "./Thread";
import { A } from "./ui";

const SAMPLES = ["Bank nunchi debit ayindi ga, malli enti", "Jeetham padagane kadatanu", "Card pani cheyatledu, vere option unda", "నేను ఈ ఆర్డర్ చేయలేదు", "मुझे थोड़ा समय चाहिए, अगले हफ्ते दूंगा", "Stop messaging me"];
const NEXT: Record<string, [string, Flow["result"]]> = {
  already_paid: ["Reminders stop. The app asks Razorpay if the money arrived, so nobody pays twice.", "bad"], needs_time: ["No reminder goes out before that day.", "soft"],
  change_method: ["The customer gets the pay button for UPI, card and net banking.", "good"], dispute: ["The link is cancelled and a person at the shop takes over.", "bad"],
  stop_contact: ["The shop can never message this customer again.", "bad"], unclear: ["Nothing is guessed. A person at the shop reads it.", "bad"] };
type R = { intent: string; retry_after: string | null; provider: string; ms: number };

export default function Try() {
  const [text, setText] = useState(""), [said, setSaid] = useState(""), [r, setR] = useState<R | null>(null), [busy, setBusy] = useState(false), [err, setErr] = useState("");
  const read = async (t: string) => { if (!t.trim() || busy) return; setText(t); setSaid(t); setBusy(true); setErr(""); setR(null); try { setR(await api<R>("/try", "POST", { text: t })); } catch (e: any) { setErr(e.message); } setBusy(false); };
  return <main className="try-page"><header className="cust-top"><A className="brand" to="/">NEVER LOST</A><A to="/">Log in</A></header>
    <section className="try-top"><h1>What did the customer mean?</h1><p>Write a reply to a failed payment message in Telugu, Hindi or English. A fine-tuned 8B model reads it. Fixed safety rules decide what happens next.</p>
      <form onSubmit={(e) => { e.preventDefault(); read(text); }}><input aria-label="Customer reply" maxLength={300} placeholder="Salary 1st ki vastundi, appudu pay chestha" value={text} onChange={(e) => setText(e.target.value)} /><button className="btn" disabled={busy || !text.trim()}>{busy ? "Reading" : "Read it"}</button></form></section>
    <div className="stage flat"><Band flow={{ stage: r ? (NEXT[r.intent][1] === "good" ? 4 : 3) : busy ? 1 : -1, result: r ? NEXT[r.intent][1] : "none" }} /></div>
    <section className="try-body"><AnimatePresence mode="wait">
      {r ? <motion.div key={said + r.ms} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} role="status"><p className="muted">“{said}”</p><p className="answer">{INTENT[r.intent]}{r.retry_after ? `: ${r.retry_after}` : ""}</p><p>{NEXT[r.intent][0]}</p>
        <p className="hint">{r.provider === "neverlost_8b" ? `Read by the NEVER LOST 8B model in ${(r.ms / 1000).toFixed(1)} seconds.` : r.provider === "disagree" ? "The 8B model and the word rules read this differently, so the app does not guess." : r.intent === "stop_contact" ? "A clear request to stop is obeyed by rule, without asking the model." : "Read by the backup word rules, because the model is busy or resting."}</p></motion.div>
        : <p key="w" className={err ? "error" : "muted"} role="status">{err || (busy ? "Waiting for a free GPU. This can take up to 25 seconds." : "Or tap one of these.")}</p>}</AnimatePresence>
      <div className="try">{SAMPLES.map((s) => <button key={s} disabled={busy} onClick={() => read(s)}>{s}</button>)}</div>
      <p className="hint">Nothing you write here is saved by this app. Please leave out names and phone numbers.</p></section></main>;
}
