"""Recovery workflow on real payments. One payment link per case, ever, so a customer cannot pay two of ours."""
import os, re, secrets
from datetime import datetime, timedelta, timezone
from . import guardian, intent, ledger, planner, vault
from .db import tx
from .diagnosis import diagnose
from .razorpay import Client, RazorpayError, valid_signature

IST = timezone(timedelta(hours=5, minutes=30))
OPEN = ("approve", "scheduled", "sent", "human")
class Invalid(Exception): pass
class NotFound(Exception): pass

def now(): return datetime.now(timezone.utc)
def base_url():
    host = os.environ.get("VERCEL_PROJECT_PRODUCTION_URL")
    return (os.environ.get("BASE_URL") or (f"https://{host}" if host else "http://localhost:8000")).rstrip("/")

# ---------- lookups ----------
def shop_of(con, sid): return con.execute("SELECT * FROM shops WHERE id=%s", (sid,)).fetchone()
def customer_of(con, cid): return con.execute("SELECT * FROM customers WHERE id=%s", (cid,)).fetchone()
def case_of(con, shop, cid, lock=False):
    c = con.execute("SELECT * FROM cases WHERE id=%s AND shop_id=%s AND mode=%s" + (" FOR UPDATE" if lock else ""), (cid, shop["id"], shop["mode"])).fetchone()
    if not c: raise NotFound()
    return c
def client(shop):
    if not shop["key_id"]: raise Invalid("Connect Razorpay in Settings first.")
    return Client(shop["key_id"], vault.unlock(shop["key_secret"]))
def put(con, cid, **f): con.execute(f"UPDATE cases SET {', '.join(k + '=%s' for k in f)} WHERE id=%s", (*f.values(), cid))
def log(con, c, kind, amount=0, **d): ledger.append(con, c["shop_id"], c["mode"], c["id"], kind, amount, now(), **d)

# ---------- people ----------
def clean_phone(p):
    d = re.sub(r"\D", "", p or "")
    if len(d) == 11 and d[0] == "0": d = d[1:]
    if len(d) == 10: d = "91" + d
    return "+" + d if 11 <= len(d) <= 14 else None
def clean_email(e):
    e = (e or "").strip().lower()
    return e if re.fullmatch(r"[^@\s,]+@[^@\s,]+\.[^@\s,]+", e) and not e.startswith("void@") else None

def customer(con, sid, name, phone, email):
    phone, email = clean_phone(phone), clean_email(email)
    key = phone or email or "unknown-" + secrets.token_hex(6)
    return con.execute("""INSERT INTO customers(shop_id,contact,name,phone,email) VALUES(%s,%s,%s,%s,%s) ON CONFLICT(shop_id,contact) DO UPDATE SET
        name=CASE WHEN excluded.name<>'' THEN excluded.name ELSE customers.name END, email=COALESCE(excluded.email,customers.email), phone=COALESCE(excluded.phone,customers.phone)
        RETURNING *""", (sid, key, (name or "").strip()[:80], phone, email)).fetchone()

# ---------- new cases ----------
def schedule(con, shop, c):
    p = planner.plan(c["cause"], c["amount"], planner.history(con, shop["id"], shop["mode"]), shop["min_amount"])
    due = now() + timedelta(hours=p["delay"])
    if p["action"] == "leave":
        put(con, c["id"], status="stopped", action="leave", why=p["why"], note="Left alone")
    else:
        put(con, c["id"], status="scheduled" if shop["auto_send"] else "approve", action=p["action"], why=p["why"], chance=p["chance"], next_at=due)
        log(con, c, "planned", 0, action=p["action"], real_results_used=p["seen"])       # starting guesses never go on the record

def add_case(con, shop, source, cust, amount, item, reason=None, method=None, payment_id=None, order_id=None, failed_at=None):
    """Returns the case and whether it is new. Several failures of one order stay one case."""
    cause, at = diagnose(reason), failed_at or now()
    if payment_id and con.execute("SELECT 1 FROM cases WHERE shop_id=%s AND payment_id=%s", (shop["id"], payment_id)).fetchone():
        return None, False
    if order_id:
        old = con.execute("SELECT * FROM cases WHERE shop_id=%s AND order_id=%s FOR UPDATE", (shop["id"], order_id)).fetchone()
        if old:
            if old["status"] in OPEN and at > old["failed_at"]:
                put(con, old["id"], failures=old["failures"] + 1, reason=reason, cause=cause, method=method, failed_at=at, payment_id=payment_id)
            return old, False
    c = con.execute("""INSERT INTO cases(shop_id,mode,customer_id,token,ref,source,payment_id,order_id,amount,item,reason,cause,method,failed_at)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""", (shop["id"], shop["mode"], cust["id"], secrets.token_urlsafe(18), "NL-" + secrets.token_hex(6).upper(),
        source, payment_id, order_id, amount, (item or "your order").strip()[:120], reason, cause, method, at)).fetchone()
    log(con, c, "failed", amount, cause=cause, reason=reason, source=source)
    schedule(con, shop, c)
    return c, True

def is_ours(p):
    n = p.get("notes")
    return isinstance(n, dict) and n.get("source") == "never-lost"

def link_of(p):
    """Payments made on a payment link carry the link's ID as '#...' in the description."""
    d = p.get("description") or ""
    return "plink_" + d[1:] if re.fullmatch(r"#\w+", d) else None

def ours(con, shop, p):
    """The case whose recovery link this payment was made on, if any. Razorpay does not always copy the link's notes to the payment."""
    who = clean_phone(p.get("contact")) or clean_email(p.get("email"))
    return con.execute("""SELECT c.* FROM cases c JOIN customers u ON u.id=c.customer_id WHERE c.shop_id=%s AND c.mode=%s AND c.link_id IS NOT NULL AND (c.link_order=%s OR c.link_id=%s
        OR (u.contact=%s AND c.amount=%s AND c.status='sent' AND c.last_message<=%s)) ORDER BY c.id DESC LIMIT 1""",
        (shop["id"], shop["mode"], p.get("order_id"), link_of(p), who, p["amount"], datetime.fromtimestamp(p["created_at"], timezone.utc))).fetchone()

def add_payment(con, shop, p):
    if p.get("status") != "failed" or p.get("currency", "INR") != "INR" or is_ours(p) or ours(con, shop, p): return None, False
    n = p["notes"] if isinstance(p.get("notes"), dict) else {}
    made = con.execute("SELECT * FROM collects WHERE shop_id=%s AND mode=%s AND (link_id=%s OR order_id=%s)", (shop["id"], shop["mode"], link_of(p), p.get("order_id"))).fetchone() or {}
    cust = customer(con, shop["id"], str(n.get("name") or n.get("customer_name") or made.get("name") or (p.get("card") or {}).get("name") or ""), p.get("contact"), p.get("email"))
    item = made.get("item") or n.get("item") or (None if link_of(p) else p.get("description"))
    return add_case(con, shop, "razorpay", cust, p["amount"], item, p.get("error_reason"), p.get("method"), p["id"], p.get("order_id"),
                    datetime.fromtimestamp(p["created_at"], timezone.utc))

def pull(sid, start):
    """Bring in what Razorpay has since `start`: new failures, and payments that have now gone through."""
    with tx() as con: shop = shop_of(con, sid)
    api, end, items = client(shop), int(now().timestamp()), []
    for page in range(20):
        got = api.payments(start, end, page * 100)
        items += got
        if len(got) < 100: break
    good = [p for p in items if p["status"] in ("captured", "authorized", "refunded")]
    orders = {p["order_id"] for p in good if p.get("order_id")}
    later = {}
    for p in good:
        k = (clean_phone(p.get("contact")) or clean_email(p.get("email")), p["amount"])
        later[k] = max(later.get(k, 0), p["created_at"])
    new, skipped, check = [], 0, {}
    with tx() as con:
        same = con.execute("SELECT * FROM shops WHERE id=%s FOR UPDATE", (sid,)).fetchone()      # one import at a time for each shop
        if same["key_id"] != shop["key_id"]: raise Invalid("The Razorpay key was changed. Try again.")
        shop = same
        for p in sorted(items, key=lambda x: x["created_at"]):
            if p["status"] != "failed": continue
            k = (clean_phone(p.get("contact")) or clean_email(p.get("email")), p["amount"])
            if p.get("order_id") in orders or (k[0] and later.get(k, 0) > p["created_at"]): skipped += 1; continue
            c, fresh = add_payment(con, shop, p)
            if fresh: new.append({"id": c["id"], "amount": c["amount"]})
        for p in good:
            c = ours(con, shop, p) or con.execute("SELECT * FROM cases WHERE shop_id=%s AND mode=%s AND (payment_id=%s OR order_id=%s) LIMIT 1", (sid, shop["mode"], p["id"], p.get("order_id"))).fetchone()
            if c and c["status"] not in ("paid", "elsewhere"): check[c["id"]] = c["amount"]
        con.execute("UPDATE shops SET synced_at=%s WHERE id=%s", (now(), sid))
    paid = []
    for cid, amount in list(check.items())[:8]:                 # Razorpay's own answer decides, not this list
        try:
            if refresh(sid, cid) == "paid_link": paid.append({"id": cid, "amount": amount})
        except RazorpayError: pass
    return {"new": new, "paid": paid, "changed": bool(new or check), "skipped": skipped, "checked": len(items)}

def sync(sid, days):
    r = pull(sid, int(now().timestamp()) - days * 86400)
    return {"added": len(r["new"]), "paid_later": r["skipped"], "checked": r["checked"], "more": r["checked"] >= 2000}

def live(sid):
    """Called every few seconds while someone has the app open. However many tabs are open, Razorpay is asked once each time."""
    with tx() as con:
        t = now()
        shop = con.execute("UPDATE shops SET polled_at=%s WHERE id=%s AND key_id IS NOT NULL AND (polled_at IS NULL OR polled_at<%s) RETURNING *", (t, sid, t - timedelta(seconds=12))).fetchone()
    if not shop: return {"new": [], "paid": [], "changed": False}
    # A payment can turn to failed some time after it began, so look back two hours further.
    since = max(shop["synced_at"] - timedelta(hours=2), t - timedelta(days=30)) if shop["synced_at"] else t - timedelta(days=7)
    return {**pull(sid, int(since.timestamp())), "at": now().isoformat()}

def collect(sid, name, item, amount, phone, email):
    """A normal Razorpay payment link for a sale. The merchant shares it; we message nobody."""
    with tx() as con: shop = shop_of(con, sid)
    who = {k: v for k, v in (("name", name.strip()), ("contact", clean_phone(phone)), ("email", clean_email(email))) if v}
    l = client(shop).create_link({"amount": amount, "currency": "INR", "reference_id": "NLC-" + secrets.token_hex(6).upper(), "description": f"{item.strip()} - {shop['name']}",
        "customer": who, "notify": {"sms": False, "email": False}, "reminder_enable": False, "notes": {"source": "never-lost-sale", "item": item.strip(), "name": name.strip()}})
    with tx() as con:
        con.execute("INSERT INTO collects VALUES(%s,%s,%s,%s,%s,%s,%s,%s)", (l["id"], sid, shop["mode"], l.get("order_id"), name.strip(), item.strip(), amount, now()))
    return {"url": l["short_url"], "mode": shop["mode"]}

# ---------- sending ----------
def gateway_status(api, c):
    """paid, processing, failed, or None when Razorpay cannot confirm."""
    try:
        if c["link_id"]:
            if api.link(c["link_id"])["status"] in ("paid", "partially_paid"): return "paid"
        if c["order_id"]: found = [p["status"] for p in api.order_payments(c["order_id"])]
        elif c["payment_id"]: found = [api.payment(c["payment_id"])["status"]]
        else: return "failed"            # added by the merchant, who vouches for it
    except RazorpayError:
        return None
    if any(s in ("captured", "refunded") for s in found): return "paid"
    return "processing" if any(s in ("authorized", "created") for s in found) else "failed"

def hours_since(c): return (now() - c["last_message"]).total_seconds() / 3600 if c["last_message"] else None
def verdict(c, cust, shop, gateway): return guardian.check(c, cust, shop, gateway, now().astimezone(IST), hours_since(c))
def next_open(shop):
    t = now().astimezone(IST)
    d = t.replace(hour=shop["open_hour"], minute=0, second=0, microsecond=0)
    return d if t < d else d + timedelta(days=1)

def claim(sid, cid):
    with tx() as con:
        shop = shop_of(con, sid)
        c = case_of(con, shop, cid, lock=True)
        if c["status"] not in OPEN: raise Invalid("This case is already closed.")
        if c["busy_until"] and c["busy_until"] > now(): raise Invalid("This payment is being handled right now. Try again in a minute.")
        put(con, cid, busy_until=now() + timedelta(seconds=90))
        return shop, c, customer_of(con, c["customer_id"])

def blocked(con, shop, c, v):
    r = v["blocked_by"]
    log(con, c, "blocked", 0, rule=r)
    if r == "paid": return                 # send() asks Razorpay which payment it was
    if r in ("claim", "dispute"): put(con, c["id"], status="human", note=v["reason"])
    elif r in ("optout", "contact", "limit"): put(con, c["id"], status="stopped", note=v["reason"]); outcome(con, c, False)
    else:
        wait = {"hours": next_open(shop), "gap": (c["last_message"] or now()) + timedelta(hours=shop["gap_hours"]), "processing": now() + timedelta(hours=1)}.get(r, now() + timedelta(minutes=30))
        put(con, c["id"], status="sent" if c["link_id"] else "scheduled", next_at=wait, note=v["reason"])

def send(sid, cid, by):
    """Send the link, or a reminder for the same link. The Guardian runs on fresh Razorpay data first."""
    shop, c, cust = claim(sid, cid)
    try:
        api = client(shop)
        gateway = gateway_status(api, c)
        with tx() as con:                                       # re-read: a reply may have arrived meanwhile
            shop = shop_of(con, sid); c = case_of(con, shop, cid, lock=True); cust = customer_of(con, c["customer_id"])
            v = verdict(c, cust, shop, gateway)
            if by == "merchant": put(con, cid, approved=True)
            if not v["allowed"]:
                blocked(con, shop, c, v)
        if not v["allowed"]:
            if v["blocked_by"] == "paid": refresh(sid, cid)
            return {"sent": False, "guardian": v}
        media = [m for m, x in (("sms", cust["phone"]), ("email", cust["email"])) if x]
        if c["link_id"]:
            done = 0
            for m in media:
                try: api.remind(c["link_id"], m); done += 1
                except RazorpayError as e: err = e
            if not done: raise err
            link = None
        else:
            who = {k: v2 for k, v2 in (("name", cust["name"]), ("contact", cust["phone"]), ("email", cust["email"])) if v2}
            link = api.create_link({"amount": c["amount"], "currency": "INR", "reference_id": c["ref"],
                "description": f"{c['item']} - {shop['name']}. Paid already or need help? {base_url()}/c/{c['token']}", "customer": who,
                "notify": {"sms": "sms" in media, "email": "email" in media}, "reminder_enable": False, "expire_by": int((now() + timedelta(days=30)).timestamp()),
                "notes": {"source": "never-lost", "case": c["ref"]}, "callback_url": f"{base_url()}/c/{c['token']}", "callback_method": "get"})
        with tx() as con:
            put(con, cid, status="sent", approved=False, messages=c["messages"] + 1, last_message=now(), next_at=now() + timedelta(hours=shop["gap_hours"]),
                note="Reminder sent" if not link else "Payment link sent", **({"link_id": link["id"], "link_url": link["short_url"], "link_order": link.get("order_id")} if link else {}))
            log(con, c, "sent", c["amount"], by=by, channels=media, link=link["id"] if link else c["link_id"], reminder=not link)
            con.execute("INSERT INTO outcomes(case_id,shop_id,mode,cause,action) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING", (cid, sid, c["mode"], c["cause"], c["action"] if c["action"] in ("now", "later") else "now"))
        return {"sent": True, "guardian": v}
    finally:
        with tx() as con: put(con, cid, busy_until=None)

def outcome(con, c, paid): con.execute("UPDATE outcomes SET paid=%s WHERE case_id=%s AND (paid IS NULL OR %s)", (paid, c["id"], paid))
def mark_paid(con, c, source):
    if c["status"] in ("paid", "elsewhere"): return False
    put(con, c["id"], status="paid", paid_at=now(), next_at=None, note="Paid through your link")
    log(con, c, "paid", c["amount"], source=source); outcome(con, c, True)
    return True
def close_elsewhere(con, c):
    if c["status"] in ("paid", "elsewhere"): return
    put(con, c["id"], status="elsewhere", next_at=None, note="Paid without our link. Not counted as recovered")
    log(con, c, "elsewhere", 0)
    con.execute("DELETE FROM outcomes WHERE case_id=%s AND paid IS NULL", (c["id"],))

def refresh(sid, cid):
    """Ask Razorpay what happened to this case."""
    with tx() as con:
        shop = shop_of(con, sid); c = case_of(con, shop, cid)
    api = client(shop)
    link = api.link(c["link_id"]) if c["link_id"] else None
    state = "paid_link" if link and link["status"] == "paid" else gateway_status(api, {**c, "link_id": None})
    if state is None: raise RazorpayError("Could not confirm the status with Razorpay. Try again in a minute.")
    cancel = False
    with tx() as con:
        c = case_of(con, shop, cid, lock=True)
        if state == "paid_link" and link.get("amount_paid", c["amount"]) >= c["amount"]: mark_paid(con, c, "razorpay check")
        elif state == "paid": close_elsewhere(con, c); cancel = bool(c["link_id"])
        elif link and link["status"] in ("expired", "cancelled") and c["status"] in OPEN:
            put(con, cid, status="lost", next_at=None, note="Link " + link["status"]); outcome(con, c, False)
    if cancel: drop_link(shop, c)
    return state

def drop_link(shop, c):
    if c["link_id"]:
        try: client(shop).cancel_link(c["link_id"])
        except (RazorpayError, Invalid): pass          # paid or already closed

def tick(sid, limit=15):
    """Do whatever is due. Safe to call often."""
    with tx() as con:
        shop = shop_of(con, sid)
        if not shop["key_id"] or shop["paused"]: return {"handled": 0}
        due = con.execute("""SELECT id, status, messages FROM cases WHERE shop_id=%s AND mode=%s AND next_at<=%s AND (busy_until IS NULL OR busy_until<%s)
            AND (status='sent' OR (status='scheduled' AND (approved OR %s))) ORDER BY next_at LIMIT %s""", (sid, shop["mode"], now(), now(), shop["auto_send"], limit)).fetchall()
        con.execute("UPDATE cases SET status='approve' WHERE shop_id=%s AND mode=%s AND status='scheduled' AND next_at<=%s AND NOT approved AND NOT %s", (sid, shop["mode"], now(), shop["auto_send"]))
    n = 0
    for d in due:
        try:
            if d["status"] == "sent":
                refresh(sid, d["id"])
                with tx() as con:
                    c = case_of(con, shop, d["id"], lock=True)
                    if c["status"] != "sent": n += 1; continue
                    if c["messages"] >= shop["max_messages"]:
                        # Stop messaging, but the link stays open and can still be paid.
                        put(con, c["id"], status="lost", next_at=None, note="No payment after the last message"); outcome(con, c, False); n += 1; continue
                    if not (shop["auto_send"] or c["approved"]):
                        put(con, c["id"], status="approve", note="Send a reminder?"); n += 1; continue
            send(sid, d["id"], "schedule"); n += 1
        except (RazorpayError, Invalid):
            with tx() as con: put(con, d["id"], next_at=now() + timedelta(minutes=30))
    return {"handled": n}

# ---------- customer replies ----------
ANSWER = {"paid_ok": "Thank you. Razorpay confirms your payment, so we will not ask again.", "already_paid": "Thank you for telling us. We have stopped reminders while the shop checks.",
          "needs_time": "No problem. We will not remind you before then.", "change_method": "You can pay by UPI, card or net banking with the pay button.",
          "dispute": "Sorry about this. We have stopped reminders and told the shop.", "stop_contact": "Done. This shop will not send you payment messages again.", "unclear": "Thank you. The shop will read your message."}

def reply(token, text=None, choice=None, date=None):
    with tx() as con:
        c = con.execute("SELECT * FROM cases WHERE token=%s", (token,)).fetchone()
        if not c: raise NotFound()
        if con.execute("SELECT COUNT(*) n FROM replies WHERE case_id=%s AND who='customer'", (c["id"],)).fetchone()["n"] >= 20: raise Invalid("Too many messages. Please contact the shop.")
        shop = shop_of(con, c["shop_id"])
    found = {"intent": choice, "retry_after": None, "provider": "button"} if choice in intent.INTENTS else intent.classify(text or "")
    name, gateway = found["intent"], None
    if name == "already_paid" and shop["key_id"] and shop["mode"] == c["mode"]: gateway = gateway_status(client(shop), c)
    drop, key = False, name
    with tx() as con:
        c = con.execute("SELECT * FROM cases WHERE id=%s FOR UPDATE", (c["id"],)).fetchone()
        t = now()
        shown = text or {"already_paid": "I have already paid", "needs_time": "I need more time", "dispute": "This charge is wrong", "stop_contact": "Do not message me"}.get(name, name)
        con.execute("INSERT INTO replies(case_id,who,text,intent,at) VALUES(%s,'customer',%s,%s,%s)", (c["id"], shown[:500], name, t))
        log(con, c, "reply", 0, intent=name, reader=found["provider"])
        if name == "stop_contact":
            con.execute("UPDATE customers SET opted_out=true WHERE id=%s", (c["customer_id"],))
            con.execute("UPDATE cases SET status='stopped', next_at=NULL, note='Customer asked us to stop' WHERE customer_id=%s AND status IN ('approve','scheduled','sent','human','lost')", (c["customer_id"],)); drop = True
        elif c["status"] in OPEN + ("lost",):
            if name == "already_paid":
                if gateway == "paid": key = "paid_ok"
                put(con, c["id"], paid_claim=True, status="human", next_at=None, note="Customer says it is paid. Please check")
            elif name == "dispute": put(con, c["id"], dispute=True, status="human", next_at=None, note="Customer disputes this. Please check"); drop = True
            elif c["dispute"] or c["paid_claim"]: pass            # later messages never lift an earlier stop
            elif name == "needs_time":
                day = t.astimezone(IST) + timedelta(days=3)
                try:
                    y, m, d = map(int, (date or "").split("-")); picked = day.replace(year=y, month=m, day=d)
                    if t.astimezone(IST).date() < picked.date() <= (t + timedelta(days=45)).date(): day = picked
                except ValueError: pass
                put(con, c["id"], status="scheduled" if not c["link_id"] else "sent", next_at=day.replace(hour=max(shop["open_hour"], 10) if shop["close_hour"] > 10 else shop["open_hour"], minute=0), note=f"Customer asked for time until {day:%d %b}")
            elif name == "unclear": put(con, c["id"], status="human", note="Customer wrote a message. Please read it")
        con.execute("INSERT INTO replies(case_id,who,text,at) VALUES(%s,'shop',%s,%s)", (c["id"], ANSWER[key], t))
    if drop and shop["mode"] == c["mode"]: drop_link(shop, c)
    if gateway == "paid": 
        try: refresh(shop["id"], c["id"])
        except (RazorpayError, Invalid): pass
    return {"intent": name, "answer": ANSWER[key]}

# ---------- webhooks ----------
def webhook(hook, raw, signature, event_id):
    import json
    drop = None
    with tx() as con:
        shop = con.execute("SELECT * FROM shops WHERE hook=%s", (hook,)).fetchone()
        if not shop or not valid_signature(raw, signature, vault.unlock(shop["webhook_secret"])): raise PermissionError()
        if not event_id: raise Invalid("Missing event ID.")
        if not con.execute("INSERT INTO events(shop_id,event_id) VALUES(%s,%s) ON CONFLICT DO NOTHING", (shop["id"], event_id)).rowcount: return "duplicate"
        con.execute("UPDATE shops SET hook_seen=%s WHERE id=%s", (now(), shop["id"]))
        body = json.loads(raw); event, pay = body.get("event"), body.get("payload", {})
        result, case = "ignored", None
        if event == "payment.failed":
            case, new = add_payment(con, shop, pay["payment"]["entity"]); result = "added" if new else "known"
        elif event in ("payment.captured", "order.paid"):
            oid = pay.get("payment", {}).get("entity", {}).get("order_id") or pay.get("order", {}).get("entity", {}).get("id")
            c = oid and con.execute("SELECT * FROM cases WHERE shop_id=%s AND order_id=%s FOR UPDATE", (shop["id"], oid)).fetchone()
            if c and c["status"] not in ("paid", "elsewhere"): close_elsewhere(con, c); drop = c; result = "closed"
        elif event and event.startswith("payment_link."):
            l = pay["payment_link"]["entity"]
            c = con.execute("SELECT * FROM cases WHERE shop_id=%s AND link_id=%s FOR UPDATE", (shop["id"], l["id"])).fetchone()
            if c and event == "payment_link.paid" and l.get("amount_paid", 0) >= c["amount"]: mark_paid(con, c, "razorpay webhook"); result = "paid"
            elif c and event in ("payment_link.expired", "payment_link.cancelled") and c["status"] == "sent":
                put(con, c["id"], status="lost", next_at=None, note="Link " + event.split(".")[1]); outcome(con, c, False); result = "closed"
    if drop: drop_link(shop, drop)
    if result == "added" and shop["auto_send"]:
        try: tick(shop["id"], 3)
        except Exception: pass                         # the case is saved; the next tick retries
    return result
