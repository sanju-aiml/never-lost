import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { api, CAUSE, INTENT, KIND, RULE, rupees, when, who, type Case, type Guardian, type Me } from "./api";
import { Backdrop } from "./Scene";
import { Band, type Flow } from "./Thread";
import { NewLink } from "./Payments";
import { A, LiveDot, Money, Status, useAct, useLoad, Wait } from "./ui";

type Data = { totals: Record<string, number>; todo: Case[]; news: { kind: string; amount: number; detail: string; at: string; id: number; name: string; phone: string | null; email: string | null }[] };
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export default function Home({ me, reload }: { me: Me; reload: () => void }) {
  const { data, error, again } = useLoad(() => api<Data>("/home"));
  const { busy, act, toast } = useAct(), [flow, setFlow] = useState<Flow>({ stage: -1, result: "none" }), [cur, setCur] = useState<Case | null>(null), [held, setHeld] = useState(""), alive = useRef(true), [link, setLink] = useState(false);
  useEffect(() => {
    alive.current = true;
    const t = () => { if (me.connected && !document.hidden) api("/tick", "POST").then((r) => r.handled && again()).catch(() => {}); };
    t(); const i = setInterval(() => { t(); if (!document.hidden) again(); }, 60000);
    return () => { alive.current = false; clearInterval(i); };
  }, [me.connected]);
  if (!data) return <Wait error={error} again={again} />;
  const t = data.totals, setup = [["Connect Razorpay", me.connected, "/settings"], ["Get your first failed payment", t.total > 0, ""], ["Turn on instant updates", !!me.hook_seen, "/settings"]] as const;
  const send = (c: Case) => act("send" + c.id, async () => {
    setCur(c); setHeld(""); setFlow({ stage: 0, result: "none" });
    const job = api<{ sent: boolean; guardian: Guardian }>(`/cases/${c.id}/send`, "POST"); job.catch(() => {});
    for (const s of [1, 2, 3]) { await sleep(420); if (alive.current) setFlow({ stage: s, result: "none" }); }
    try { const r = await job; r.sent ? setFlow({ stage: 4, result: "good" }) : (setFlow({ stage: 3, result: "bad" }), setHeld(r.guardian.reason ?? "")); }
    catch (e) { setFlow({ stage: 3, result: "bad" }); setHeld("Could not send"); throw e; } finally { await again(); }
  });
  const names = ["Failed", cur && flow.stage >= 1 ? CAUSE[cur.cause] : "Cause", "Plan", flow.result === "bad" ? "Guardian held it" : "Guardian check", flow.result === "good" ? "Message sent" : "Message"];
  return <>
    <section className="stage"><Backdrop /><div className="stage-head"><div><h1><Money value={t.recovered} /> recovered</h1>
      <p>{t.total ? `${t.paid} payment${t.paid === 1 ? "" : "s"} came back. ${rupees(t.open_amount)} still open in ${t.open}.` : "Your recovered money will show here."}</p></div>
      <div className="actions">{me.connected && <button className="btn" onClick={() => setLink(true)}>New payment link</button>}<A className="btn ghost" to="/chat">Practice chat</A>{me.connected && <button className="btn ghost" disabled={!!busy} onClick={() => act("sync", async () => { const r = await api("/sync", "POST", { days: me.synced_at ? 7 : 30 }); toast(r.added ? `${r.added} failed payment${r.added === 1 ? "" : "s"} added` : r.checked ? "No new failed payments" : "No payments in this Razorpay account yet"); await again(); reload(); })}>{busy === "sync" ? "Checking Razorpay" : "Check Razorpay"}</button>}</div></div>
      {me.connected && <LiveDot />}<Band flow={flow} /><ol className="stops">{names.map((n, i) => <li key={i} className={(i <= flow.stage ? "past" : "") + (i === flow.stage ? " now" : "") + (flow.result === "bad" && i === 3 ? " bad" : "")}>{n}</li>)}</ol>
      <div className="now-line" aria-live="polite">{cur ? <><b>{who(cur)}</b><span>{cur.item}, {rupees(cur.amount)}</span>{held && <span>{held}</span>}</> : <span>{t.approve ? "Send a payment below to watch its checks run." : t.total ? "Nothing is waiting for you." : "Finish the steps below to begin."}</span>}</div></section>
    {link && <NewLink me={me} onClose={() => setLink(false)} />}
    {me.paused && <p className="verdict bad">Sending is paused. <A to="/settings">Turn it on in Settings</A></p>}
    {setup.some((s) => !s[1]) && <section><h2>Set up your shop</h2><ol className="setup">{setup.map(([n, done, to], i) => <li key={n} className={done ? "done" : ""}><span className="num">{done ? "✓" : i + 1}</span><b>{n}</b>
      {!done && (to ? <A className="btn quiet" to={to}>{i ? "Set up" : "Connect"}</A> : me.connected ? <button className="btn quiet" onClick={() => setLink(true)}>Make a link</button> : <A className="btn quiet" to="/payments">Add by hand</A>)}</li>)}</ol></section>}
    {data.todo.length > 0 && <section><div className="row wrap"><h2>Waiting for you</h2>{t.approve > 1 && me.connected && <button className="btn" disabled={!!busy} onClick={() => confirm(`Send payment messages for up to 10 payments that are ready now?`) && act("all", async () => { const r = await api("/send-ready", "POST"); toast(`${r.sent} sent, ${r.held} held back`); await again(); })}>{busy === "all" ? "Sending" : "Send all that are ready"}</button>}</div>
      <ul className="todo"><AnimatePresence initial={false}>{data.todo.map((c) => <motion.li layout key={c.id} exit={{ opacity: 0, x: 40 }}><A to={`/payment/${c.id}`} className="who"><b>{who(c)} <span className="num">{rupees(c.amount)}</span></b><small>{c.status === "human" ? c.note : c.messages ? c.note : c.why ?? CAUSE[c.cause]}</small></A>
        {c.status === "human" ? <A className="btn dark" to={`/payment/${c.id}`}>Look at it</A> : me.connected ? <button className="btn" disabled={!!busy} onClick={() => send(c)}>{busy === "send" + c.id ? "Checking" : c.messages ? "Send reminder" : c.next_at && new Date(c.next_at) > new Date() ? "Send anyway" : "Send link"}</button> : <Status s={c.status} />}</motion.li>)}</AnimatePresence></ul></section>}
    {data.news.length > 0 && <section><h2>Latest</h2><ul className="recent">{data.news.map((n, i) => { const d = JSON.parse(n.detail); return <li key={n.at + i}><A to={`/payment/${n.id}`}><i className={n.kind} /><b>{who(n)}</b><span>{KIND[n.kind]}{n.kind === "reply" ? `: ${INTENT[d.intent]}` : n.kind === "blocked" ? `: ${RULE[d.rule]}` : n.amount ? ` ${rupees(n.amount)}` : ""}</span><small>{when(n.at)}</small></A></li>; })}</ul></section>}
  </>;
}
