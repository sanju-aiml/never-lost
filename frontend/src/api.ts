export type Case = { id: number; ref: string; token: string; source: string; amount: number; item: string; cause: string; method: string | null; failures: number; failed_at: string; status: string; action: string | null; why: string | null; chance: number | null;
  next_at: string | null; messages: number; last_message: string | null; link_url: string | null; paid_at: string | null; note: string; name: string; phone: string | null; email: string | null; opted_out: boolean; customer_id: number };
export type Guardian = { allowed: boolean; checks: { rule: string; label: string; ok: boolean }[]; blocked_by: string | null; reason: string | null };
export type Option = { action: string; chance: number; rate: number | null; worth: number; paid: number; seen: number; delay: number };
export type Entry = { id: number; seq: number; case_id: number; kind: string; amount: number; detail: string; at: string; hash: string; name: string; phone: string | null; email: string | null };
export type Me = { name: string; role: string; shop: string; mode: string; connected: boolean; paused: boolean; auto_send: boolean; hook_seen: string | null; synced_at: string | null };

export async function api<T = any>(path: string, method = "GET", body?: unknown): Promise<T> {
  let r: Response;
  const stop = new AbortController(), timer = setTimeout(() => stop.abort(), 40000);
  try { r = await fetch("/api" + path, { signal: stop.signal, method, headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined }); }
  catch { throw new Error(stop.signal.aborted ? "This is taking too long. Try again." : "No connection. Check your internet and try again."); }
  finally { clearTimeout(timer); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) {
    if (r.status === 401 && !["/me", "/login"].includes(path)) dispatchEvent(new Event("signed-out"));
    throw new Error(typeof d.detail === "string" ? d.detail : r.status === 422 ? "Check the form: one of the values is not valid." : "Something went wrong on our side. Try again in a minute.");
  }
  return d;
}
export const rupees = (p: number) => "₹" + (p / 100).toLocaleString("en-IN", { minimumFractionDigits: p % 100 ? 2 : 0, maximumFractionDigits: 2 });
export const pct = (x: number) => Math.round(x * 100) + "%";
export const who = (c: { name: string; phone: string | null; email: string | null }) => c.name || c.phone || c.email || "Unknown customer";
export const when = (s: string) => new Date(s).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });
export const CAUSE: Record<string, string> = { bank_downtime: "Bank was down", insufficient_funds: "Low balance", card_expired: "Card expired", auth_failed: "OTP or PIN failed", session_expired: "Checkout timed out", card_declined: "Card declined", cancelled: "Customer cancelled", technical: "Technical fault", unknown: "Cause not known" };
export const STATUS: Record<string, string> = { approve: "Needs your OK", scheduled: "Scheduled", sent: "Link sent", human: "Needs you", paid: "Recovered", elsewhere: "Paid elsewhere", stopped: "Stopped", lost: "Not paid" };
export const ACTION: Record<string, string> = { now: "Send link now", later: "Wait, then send", leave: "Leave it alone" };
export const INTENT: Record<string, string> = { already_paid: "Already paid", needs_time: "Needs time", change_method: "Wants another way to pay", dispute: "Disputes the charge", stop_contact: "Wants no more messages", unclear: "Please read this one" };
export const KIND: Record<string, string> = { failed: "Payment failed", planned: "Plan made", sent: "Message sent", paid: "Recovered", elsewhere: "Paid elsewhere", blocked: "Held back by Guardian", reply: "Customer replied", stopped: "Stopped", reviewed: "Checked by you" };
export const RULE: Record<string, string> = { status: "Status not confirmed", paid: "Already paid", processing: "Payment in progress", claim: "Customer says paid", dispute: "Disputed", optout: "Asked us to stop", contact: "No contact details", limit: "Message limit", gap: "Too soon", hours: "Outside hours", paused: "Sending paused" };
export const go = (path: string) => { history.pushState(null, "", path); dispatchEvent(new PopStateEvent("popstate")); scrollTo(0, 0); };
