import { useEffect, useRef, useState } from "react";
import { api, CAUSE, go, rupees, STATUS, when, who, type Case } from "./api";
import { A, Dialog, Status, useAct, useLoad, Wait } from "./ui";

export default function Payments() {
  const [status, setStatus] = useState(""), [text, setText] = useState(""), [q, setQ] = useState(""), [page, setPage] = useState(0), [open, setOpen] = useState<"" | "add" | "file">("");
  useEffect(() => { const t = setTimeout(() => { setQ(text); setPage(0); }, 300); return () => clearTimeout(t); }, [text]);
  const { data, error, again } = useLoad(() => api<{ counts: Record<string, number>; cases: Case[]; more: boolean }>(`/cases?${new URLSearchParams({ status, q, page: String(page) })}`), [status, q, page]);
  if (!data) return <Wait error={error} again={again} />;
  const total = Object.values(data.counts).reduce((a, b) => a + b, 0);
  return <><div className="page-head"><div><h1>Payments</h1><p>Every failed payment, and what happened to it.</p></div><div className="actions"><button className="btn" onClick={() => setOpen("add")}>Add one</button><button className="btn quiet" onClick={() => setOpen("file")}>Import a file</button></div></div>
    {total > 0 && <div className="filters"><input type="search" placeholder="Search name, phone or item" aria-label="Search payments" value={text} onChange={(e) => setText(e.target.value)} />
      <div className="chips"><button aria-pressed={!status} onClick={() => { setStatus(""); setPage(0); }}>All {total}</button>{Object.keys(STATUS).filter((s) => data.counts[s]).map((s) => <button key={s} aria-pressed={status === s} onClick={() => { setStatus(s); setPage(0); }}>{STATUS[s]} {data.counts[s]}</button>)}</div></div>}
    {data.cases.length ? <ul className="pays">{data.cases.map((c) => <li key={c.id}><A to={`/payment/${c.id}`}><span className="who"><b>{who(c)}</b><small>{c.item}</small></span><span className="amt num">{rupees(c.amount)}</span><span className="cause">{CAUSE[c.cause]}</span><span className="plan">{when(c.failed_at)}</span><Status s={c.status} /></A></li>)}</ul>
      : <div className="empty"><p>{total ? "No payment matches this search." : "No failed payments yet. They arrive from Razorpay by themselves, or you can add them."}</p></div>}
    {(page > 0 || data.more) && <div className="actions">{page > 0 && <button className="btn quiet" onClick={() => setPage(page - 1)}>Newer</button>}{data.more && <button className="btn quiet" onClick={() => setPage(page + 1)}>Older</button>}</div>}
    {open === "add" && <Add onClose={() => setOpen("")} />}{open === "file" && <File_ onClose={() => { setOpen(""); again(); }} />}</>;
}
const CODE: Record<string, string> = { unknown: "", bank_downtime: "issuer_down", insufficient_funds: "insufficient_funds", card_expired: "card_expired", auth_failed: "authentication_failed", session_expired: "payment_timed_out", technical: "server_error" };
function Add({ onClose }: { onClose: () => void }) {
  const [f, setF] = useState({ name: "", phone: "", email: "", amount: "", item: "", cause: "unknown" }), { busy, act } = useAct();
  const set = (k: keyof typeof f) => ({ value: f[k], onChange: (e: any) => setF({ ...f, [k]: e.target.value }) });
  return <Dialog title="Add a failed payment" onClose={onClose}><form onSubmit={(e) => { e.preventDefault(); act("add", async () => { const r = await api("/cases", "POST", { ...f, amount: +f.amount, reason: CODE[f.cause] }); go(`/payment/${r.id}`); }); }}>
    <label>Customer name<input maxLength={80} {...set("name")} /></label><div className="pair"><label>Phone<input type="tel" inputMode="tel" placeholder="98765 43210" {...set("phone")} /></label><label>Email<input type="email" {...set("email")} /></label></div>
    <div className="pair"><label>Amount in rupees<input required type="number" min={1} max={500000} step="0.01" inputMode="decimal" {...set("amount")} /></label><label>Why it failed<select {...set("cause")}>{Object.keys(CODE).map((c) => <option key={c} value={c}>{CAUSE[c]}</option>)}</select></label></div>
    <label>What they were buying<input required maxLength={120} {...set("item")} /></label><p className="hint">Only add people who tried to buy from you. Razorpay cannot check payments added by hand, so be sure this one is unpaid.</p><button className="btn" disabled={!!busy}>{busy ? "Adding" : "Add payment"}</button></form></Dialog>;
}
function File_({ onClose }: { onClose: () => void }) {
  const [text, setText] = useState(""), [done, setDone] = useState<{ added: number; skipped: number[] } | null>(null), { busy, act } = useAct(), file = useRef<HTMLInputElement>(null);
  return <Dialog title="Import a file" onClose={onClose}>{done ? <><p className="verdict good">{done.added} added.</p>{done.skipped.length > 0 && <p>Lines not added: {done.skipped.join(", ")}. Each needs an amount, an item, and a phone or email.</p>}</>
    : <form onSubmit={(e) => { e.preventDefault(); act("file", async () => setDone(await api("/import", "POST", { text }))); }}><p>Choose a CSV file, or paste rows. The first line names the columns.</p><label className="sr" htmlFor="csv">CSV file</label><input id="csv" ref={file} type="file" accept=".csv,text/csv" onChange={async () => { const x = file.current?.files?.[0]; if (x) setText(await x.text()); }} />
      <label>Rows<textarea required rows={7} value={text} onChange={(e) => setText(e.target.value)} placeholder={"name,phone,email,amount,item\nRavi,9876543210,,1499,Running shoes"} /></label><button className="btn" disabled={!!busy || !text.trim()}>{busy ? "Importing" : "Import"}</button></form>}</Dialog>;
}
