import csv, hashlib, hmac, io, json, os, re, secrets, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field
from . import chat, engine as E, intent, ledger, planner, razorpay, vault
from .db import tx, url

app = FastAPI(title="NEVER LOST", docs_url=None, redoc_url=None, openapi_url=None)
DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"

def err(code): return lambda _, e: JSONResponse({"detail": str(e) or "Not found."}, code)
app.add_exception_handler(E.NotFound, lambda *_: JSONResponse({"detail": "This page or payment does not exist."}, 404))
app.add_exception_handler(E.Invalid, err(400))
app.add_exception_handler(razorpay.RazorpayError, err(502))
app.add_exception_handler(RuntimeError, lambda _, e: JSONResponse({"detail": f"Setup is not finished: {e}."}, 503))

@app.middleware("http")
async def headers(request, call_next):
    r = await call_next(request)
    r.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"})
    if request.url.path.startswith("/api/"): r.headers["Cache-Control"] = "no-store"
    return r

# ---------- accounts ----------
def sha(t): return hashlib.sha256(t.encode()).hexdigest()
def pw_hash(p, salt): return hashlib.scrypt(p.encode(), salt=salt, n=2**14, r=8, p=1)
def ip(request): return (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()

def throttle(key, limit, minutes=10):
    with tx() as con:
        con.execute("DELETE FROM throttle WHERE at<%s", (E.now() - timedelta(hours=1),))
        n = con.execute("SELECT COUNT(*) n FROM throttle WHERE key=%s AND at>%s", (key, E.now() - timedelta(minutes=minutes))).fetchone()["n"]
        if n < limit: con.execute("INSERT INTO throttle VALUES(%s,%s)", (key, E.now()))
    if n >= limit: raise HTTPException(429, f"Too many tries. Wait {minutes} minutes and try again.")

class Me(dict): pass
def me(request: Request):
    with tx() as con:
        u = con.execute("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=%s AND s.expires>%s", (sha(request.cookies.get("nl", "")), E.now())).fetchone()
    if not u: raise HTTPException(401, "Log in to continue.")
    return Me(u)
def owner(u=Depends(me)):
    if u["role"] != "owner": raise HTTPException(403, "Only the shop owner can do this.")
    return u

def session(con, request, response, uid):
    t = secrets.token_urlsafe(32)
    con.execute("DELETE FROM sessions WHERE expires<%s", (E.now(),))
    con.execute("INSERT INTO sessions VALUES(%s,%s,%s)", (sha(t), uid, E.now() + timedelta(days=30)))
    secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    response.set_cookie("nl", t, max_age=30 * 86400, httponly=True, samesite="lax", secure=secure)

class Login(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)
class Signup(Login):
    name: str = Field(min_length=1, max_length=80)
    shop: str = Field(default="", max_length=80)
    invite: str = Field(default="", max_length=100)
class Recover(Login):
    code: str = Field(max_length=100)
class Passwords(BaseModel):
    old: str = Field(max_length=200)
    new: str = Field(min_length=8, max_length=200)

def set_password(con, uid, p):
    salt = secrets.token_bytes(16)
    con.execute("UPDATE users SET salt=%s, pw=%s WHERE id=%s", (salt, pw_hash(p, salt), uid))
def new_code(con, uid):
    code = "-".join(secrets.token_hex(2).upper() for _ in range(5))
    con.execute("UPDATE users SET recovery=%s WHERE id=%s", (sha(code), uid))
    return code

@app.post("/api/signup")
def signup(b: Signup, request: Request, response: Response):
    email = b.email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email): raise HTTPException(400, "Enter a full email address, like name@shop.in.")
    if len(b.password) < 8: raise HTTPException(400, "Use a password with at least 8 characters.")
    if not b.invite and not b.shop.strip(): raise HTTPException(400, "Enter your shop name. Customers will see it.")
    throttle("signup" + ip(request), 8)
    vault.lock("check")
    try:
        with tx() as con:
            if b.invite:
                i = con.execute("DELETE FROM invites WHERE token=%s AND expires>%s RETURNING shop_id", (sha(b.invite), E.now())).fetchone()
                if not i: raise HTTPException(400, "This invite has been used or has expired. Ask for a new one.")
                sid, role = i["shop_id"], "staff"
            else:
                sid, role = con.execute("INSERT INTO shops(name,hook) VALUES(%s,%s) RETURNING id", (b.shop.strip(), secrets.token_urlsafe(18))).fetchone()["id"], "owner"
            salt = secrets.token_bytes(16)
            uid = con.execute("INSERT INTO users(shop_id,email,name,role,salt,pw) VALUES(%s,%s,%s,%s,%s,%s) RETURNING id", (sid, email, b.name.strip(), role, salt, pw_hash(b.password, salt))).fetchone()["id"]
            session(con, request, response, uid)
            return {"recovery": new_code(con, uid)}
    except UniqueViolation:
        raise HTTPException(409, "This email already has an account. Log in instead.")

@app.post("/api/login")
def login(b: Login, request: Request, response: Response):
    email = b.email.strip().lower()
    throttle("login" + ip(request), 20); throttle("login" + email, 10)
    with tx() as con:
        u = con.execute("SELECT * FROM users WHERE email=%s", (email,)).fetchone()
        ok = hmac.compare_digest(pw_hash(b.password, u["salt"] if u else b"0" * 16), u["pw"] if u else b"0" * 64)
        if not (u and ok): raise HTTPException(401, "Email or password is wrong.")
        session(con, request, response, u["id"])
    return {"ok": True}

@app.post("/api/recover")
def recover(b: Recover, request: Request, response: Response):
    email = b.email.strip().lower()
    throttle("recover" + ip(request), 5); throttle("recover" + email, 5)
    if len(b.password) < 8: raise HTTPException(400, "Use a password with at least 8 characters.")
    with tx() as con:
        u = con.execute("SELECT * FROM users WHERE email=%s", (email,)).fetchone()
        if not u or not hmac.compare_digest(u["recovery"] or "", sha(b.code.strip().upper())): raise HTTPException(400, "Email or recovery code is wrong.")
        set_password(con, u["id"], b.password); con.execute("DELETE FROM sessions WHERE user_id=%s", (u["id"],))
        session(con, request, response, u["id"])
        return {"recovery": new_code(con, u["id"])}

@app.post("/api/logout")
def logout(request: Request, response: Response):
    with tx() as con: con.execute("DELETE FROM sessions WHERE token=%s", (sha(request.cookies.get("nl", "")),))
    response.delete_cookie("nl")
    return {}
@app.post("/api/password")
def password(b: Passwords, request: Request, response: Response, u=Depends(me)):
    throttle(f"pw{u['id']}", 8)
    if not hmac.compare_digest(pw_hash(b.old, u["salt"]), u["pw"]): raise HTTPException(400, "Your current password is wrong.")
    with tx() as con:
        set_password(con, u["id"], b.new); con.execute("DELETE FROM sessions WHERE user_id=%s", (u["id"],)); session(con, request, response, u["id"])
    return {}

# ---------- views ----------
def view(c):
    keep = "id ref token source amount item cause method failures failed_at status action why chance next_at messages last_message link_url paid_at note name phone email opted_out customer_id".split()
    return {k: c[k] for k in keep if k in c}
LIST = "SELECT c.*, p.name, p.phone, p.email, p.opted_out FROM cases c JOIN customers p ON p.id=c.customer_id WHERE c.shop_id=%s AND c.mode=%s"

@app.get("/api/me")
def whoami(u=Depends(me)):
    with tx() as con: s = E.shop_of(con, u["shop_id"])
    return {"name": u["name"], "role": u["role"], "shop": s["name"], "mode": s["mode"], "connected": bool(s["key_id"]), "paused": s["paused"], "auto_send": s["auto_send"], "hook_seen": s["hook_seen"], "synced_at": s["synced_at"]}

@app.get("/api/home")
def home(u=Depends(me)):
    with tx() as con:
        s = E.shop_of(con, u["shop_id"]); a = (s["id"], s["mode"])
        t = con.execute("""SELECT COALESCE(SUM(amount) FILTER (WHERE status='paid'),0)::bigint recovered, COUNT(*) FILTER (WHERE status='paid') paid,
            COALESCE(SUM(amount) FILTER (WHERE status IN ('approve','scheduled','sent','human')),0)::bigint open_amount, COUNT(*) FILTER (WHERE status IN ('approve','scheduled','sent','human')) open,
            COUNT(*) FILTER (WHERE status='approve') approve, COUNT(*) FILTER (WHERE status='human') human, COUNT(*) FILTER (WHERE status='sent') sent, COUNT(*) FILTER (WHERE status='scheduled') scheduled,
            COUNT(*) FILTER (WHERE status='elsewhere') elsewhere, COUNT(*) total FROM cases WHERE shop_id=%s AND mode=%s""", a).fetchone()
        todo = con.execute(LIST + " AND c.status IN ('approve','human') ORDER BY c.status='human' DESC, c.next_at NULLS FIRST, c.amount DESC LIMIT 30", a).fetchall()
        news = con.execute("""SELECT l.kind, l.amount, l.detail, l.at, c.id, p.name, p.phone, p.email FROM ledger l JOIN cases c ON c.id=l.case_id JOIN customers p ON p.id=c.customer_id
            WHERE l.shop_id=%s AND l.mode=%s AND l.kind<>'planned' ORDER BY l.seq DESC LIMIT 8""", a).fetchall()
    return {"totals": t, "todo": [view(c) for c in todo], "news": news}

@app.get("/api/cases")
def cases(status: str = "", q: str = "", page: int = 0, u=Depends(me)):
    with tx() as con:
        s = E.shop_of(con, u["shop_id"]); a = [s["id"], s["mode"]]
        counts = {r["status"]: r["n"] for r in con.execute("SELECT status, COUNT(*) n FROM cases WHERE shop_id=%s AND mode=%s GROUP BY status", a)}
        sql = LIST
        if status: sql += " AND c.status=%s"; a.append(status)
        if q:
            like = "%" + re.sub(r"([%_\\])", r"\\\1", q[:80]) + "%"
            sql += " AND (p.name ILIKE %s OR p.phone ILIKE %s OR p.email ILIKE %s OR c.item ILIKE %s OR c.ref ILIKE %s)"; a += [like] * 5
        rows = con.execute(sql + " ORDER BY c.failed_at DESC, c.id DESC LIMIT 51 OFFSET %s", a + [max(page, 0) * 50]).fetchall()
    return {"counts": counts, "cases": [view(c) for c in rows[:50]], "more": len(rows) > 50}

class NewCase(BaseModel):
    name: str = Field(default="", max_length=80)
    phone: str = Field(default="", max_length=20)
    email: str = Field(default="", max_length=200)
    amount: float = Field(ge=1, le=500000)
    item: str = Field(min_length=1, max_length=120)
    reason: str = Field(default="", max_length=60)

@app.post("/api/cases")
def new_case(b: NewCase, u=Depends(me)):
    if not (E.clean_phone(b.phone) or E.clean_email(b.email)): raise HTTPException(400, "Enter a phone number or an email, so the customer can be reached.")
    with tx() as con:
        s = E.shop_of(con, u["shop_id"])
        c, _ = E.add_case(con, s, "added by you", E.customer(con, s["id"], b.name, b.phone, b.email), round(b.amount * 100), b.item, b.reason)
        return {"id": c["id"]}

class Csv(BaseModel): text: str = Field(max_length=500_000)
@app.post("/api/import")
def import_csv(b: Csv, u=Depends(me)):
    rows = list(csv.DictReader(io.StringIO(b.text.lstrip("\ufeff").strip())))
    if not rows or not {"amount", "item"} <= {(k or "").strip().lower() for k in rows[0]}: raise HTTPException(400, "The first line must name the columns: name, phone, email, amount, item.")
    if len(rows) > 500: raise HTTPException(400, "Import up to 500 rows at a time.")
    added, again, bad = 0, 0, []
    with tx() as con:
        s = E.shop_of(con, u["shop_id"])
        for i, raw in enumerate(rows, 2):
            r = {(k or "").strip().lower(): (v or "").strip() if isinstance(v, str) else "" for k, v in raw.items()}
            try: amount = round(float(r["amount"].replace(",", "").replace("₹", "")) * 100)
            except ValueError: amount = 0
            if not 100 <= amount <= 50_000_000 or not r.get("item") or not (E.clean_phone(r.get("phone")) or E.clean_email(r.get("email"))): bad.append(i); continue
            who = E.customer(con, s["id"], r.get("name"), r.get("phone"), r.get("email"))
            # The same customer, item and amount, not yet finished, means this row was imported before.
            if con.execute("SELECT 1 FROM cases WHERE shop_id=%s AND mode=%s AND customer_id=%s AND amount=%s AND item=%s AND status NOT IN ('paid','elsewhere','lost')", (s["id"], s["mode"], who["id"], amount, r["item"][:120])).fetchone(): again += 1; continue
            E.add_case(con, s, "file", who, amount, r["item"], r.get("reason")); added += 1
    return {"added": added, "already": again, "skipped": bad}

@app.get("/api/cases/{cid}")
def case(cid: int, u=Depends(me)):
    with tx() as con:
        s = E.shop_of(con, u["shop_id"]); c = E.case_of(con, s, cid); p = E.customer_of(con, c["customer_id"])
        past = planner.history(con, s["id"], s["mode"])
        return {"case": view({**c, **{k: p[k] for k in ("name", "phone", "email", "opted_out")}}), "options": planner.options(c["cause"], c["amount"], past),
            "guardian": E.verdict(c, p, s, "paid" if c["status"] in ("paid", "elsewhere") else "failed"), "page": f"{E.base_url()}/c/{c['token']}",
            "replies": con.execute("SELECT who,text,intent,at FROM replies WHERE case_id=%s ORDER BY id", (cid,)).fetchall(),
            "history": con.execute("SELECT seq,kind,amount,detail,at FROM ledger WHERE case_id=%s ORDER BY seq", (cid,)).fetchall()}

@app.post("/api/cases/{cid}/send")
def send(cid: int, u=Depends(me)): return E.send(u["shop_id"], cid, "merchant")
@app.post("/api/cases/{cid}/check")
def check(cid: int, u=Depends(me)): return {"state": E.refresh(u["shop_id"], cid)}

class Later(BaseModel): days: int = Field(ge=1, le=45)
@app.post("/api/cases/{cid}/later")
def later(cid: int, b: Later, u=Depends(me)):
    with tx() as con:
        s = E.shop_of(con, u["shop_id"]); c = E.case_of(con, s, cid, lock=True)
        if c["status"] not in E.OPEN: raise E.Invalid("This case is already closed.")
        t = (E.now().astimezone(E.IST) + timedelta(days=b.days)).replace(hour=s["open_hour"], minute=30)
        E.put(con, cid, status="scheduled", approved=True, next_at=t, note=f"You scheduled this for {t:%d %b}")
    return {}
class Close(BaseModel): paid: bool
@app.post("/api/cases/{cid}/close")
def close(cid: int, b: Close, u=Depends(me)):
    with tx() as con:
        s = E.shop_of(con, u["shop_id"]); c = E.case_of(con, s, cid, lock=True)
        if c["status"] in ("paid", "elsewhere"): raise E.Invalid("This case is already closed.")
        if b.paid: E.close_elsewhere(con, c)
        else: E.put(con, cid, status="stopped", next_at=None, note="You stopped this"); E.log(con, c, "stopped", 0, by="merchant")
    E.drop_link(s, c)
    return {}
@app.post("/api/cases/{cid}/reopen")
def reopen(cid: int, u=Depends(me)):
    with tx() as con:
        s = E.shop_of(con, u["shop_id"]); c = E.case_of(con, s, cid, lock=True)
        if c["status"] != "human": raise E.Invalid("Only a case that needs you can go back in the queue.")
        E.put(con, cid, status="approve", paid_claim=False, dispute=False, note="You checked this"); E.log(con, c, "reviewed", 0, by=u["name"])
    return {}

@app.get("/api/cases/{cid}/whatsapp")
def whatsapp(cid: int, u=Depends(me)):
    """A ready message the merchant sends from their own WhatsApp. Same Guardian, same limits."""
    with tx() as con: s = E.shop_of(con, u["shop_id"]); c = E.case_of(con, s, cid)
    gateway = E.gateway_status(E.client(s), c)
    with tx() as con:
        c = E.case_of(con, s, cid, lock=True); p = E.customer_of(con, c["customer_id"])
        if c["status"] not in E.OPEN: raise E.Invalid("This case is already closed.")
        v = E.verdict(c, p, s, gateway)
        if not v["allowed"]: raise E.Invalid(f"The Guardian stopped this: {v['reason']}.")
        if not p["phone"]: raise E.Invalid("There is no phone number for this customer.")
        if not c["link_url"]: raise E.Invalid("Send the payment link first. Then you can also share it on WhatsApp.")
        E.put(con, cid, messages=c["messages"] + 1, last_message=E.now(), next_at=E.now() + timedelta(hours=s["gap_hours"]))
        E.log(con, c, "sent", c["amount"], by="merchant", channels=["whatsapp"], link=c["link_id"], reminder=True)
    text = f"Hi{' ' + p['name'].split()[0] if p['name'] else ''}, your payment of ₹{c['amount'] / 100:,.2f} for {c['item']} at {s['name']} did not go through. You can pay or reply here: {E.base_url()}/c/{c['token']}"
    return {"url": f"https://wa.me/{p['phone'].lstrip('+')}?text={quote(text)}"}

@app.post("/api/send-ready")
def send_ready(u=Depends(me)):
    with tx() as con:
        s = E.shop_of(con, u["shop_id"])
        ids = [r["id"] for r in con.execute("SELECT id FROM cases WHERE shop_id=%s AND mode=%s AND status='approve' AND next_at<=%s ORDER BY amount DESC LIMIT 10", (s["id"], s["mode"], E.now()))]
    out = {"sent": 0, "held": 0}
    for i in ids:
        try: out["sent" if E.send(s["id"], i, "merchant")["sent"] else "held"] += 1
        except (E.Invalid, razorpay.RazorpayError): out["held"] += 1
    return out
@app.post("/api/live")
def live(u=Depends(me)): return E.live(u["shop_id"])
class Sale(BaseModel):
    name: str = Field(default="", max_length=80)
    phone: str = Field(default="", max_length=20)
    email: str = Field(default="", max_length=200)
    amount: float = Field(ge=1, le=500000)
    item: str = Field(min_length=1, max_length=120)
@app.post("/api/collect")
def collect(b: Sale, u=Depends(me)):
    throttle(f"collect{u['shop_id']}", 40)
    return E.collect(u["shop_id"], b.name, b.item, round(b.amount * 100), b.phone, b.email)
@app.post("/api/tick")
def tick(u=Depends(me)): return E.tick(u["shop_id"], 5)

# ---------- customers, reports, proof ----------
@app.get("/api/customers")
def customers(q: str = "", u=Depends(me)):
    with tx() as con:
        s = E.shop_of(con, u["shop_id"]); like = "%" + re.sub(r"([%_\\])", r"\\\1", q[:80]) + "%"
        return con.execute("""SELECT p.id,p.name,p.phone,p.email,p.opted_out,COUNT(c.id) cases,COUNT(*) FILTER (WHERE c.status='paid') paid,COALESCE(SUM(c.amount) FILTER (WHERE c.status='paid'),0)::bigint recovered,
            COALESCE(SUM(c.amount) FILTER (WHERE c.status IN ('approve','scheduled','sent','human')),0)::bigint open FROM customers p JOIN cases c ON c.customer_id=p.id AND c.mode=%s
            WHERE p.shop_id=%s AND (p.name ILIKE %s OR p.phone ILIKE %s OR p.email ILIKE %s) GROUP BY p.id ORDER BY open DESC, p.id DESC LIMIT 200""", (s["mode"], s["id"], like, like, like)).fetchall()

@app.get("/api/reports")
def reports(days: int = 30, u=Depends(me)):
    days = min(max(days, 7), 365)
    with tx() as con:
        s = E.shop_of(con, u["shop_id"]); a = (s["id"], s["mode"]); since = E.now() - timedelta(days=days)
        by_day = con.execute("SELECT (paid_at AT TIME ZONE 'Asia/Kolkata')::date AS day, SUM(amount)::bigint amount FROM cases WHERE shop_id=%s AND mode=%s AND status='paid' AND paid_at>=%s GROUP BY 1 ORDER BY 1", (*a, since)).fetchall()
        causes = con.execute("""SELECT cause, COUNT(*) n, SUM(amount)::bigint lost, COALESCE(SUM(amount) FILTER (WHERE status='paid'),0)::bigint back FROM cases
            WHERE shop_id=%s AND mode=%s AND failed_at>=%s GROUP BY cause ORDER BY lost DESC""", (*a, since)).fetchall()
        t = con.execute("""SELECT COUNT(*) n, COALESCE(SUM(amount),0)::bigint failed, COALESCE(SUM(amount) FILTER (WHERE messages>0),0)::bigint sent, COALESCE(SUM(amount) FILTER (WHERE status='paid'),0)::bigint paid,
            COALESCE(SUM(amount) FILTER (WHERE status='elsewhere'),0)::bigint elsewhere, COALESCE(SUM(messages),0) messages FROM cases WHERE shop_id=%s AND mode=%s AND failed_at>=%s""", (*a, since)).fetchone()
        held = con.execute("SELECT detail::json->>'rule' rule, COUNT(*) n FROM ledger WHERE shop_id=%s AND mode=%s AND kind='blocked' AND at>=%s GROUP BY 1 ORDER BY 2 DESC", (*a, since.isoformat())).fetchall()
        past = planner.history(con, *a)
    learn = [{"cause": c, **{o["action"]: o for o in planner.options(c, 100, past)}} for c in planner.GUESS]
    return {"days": days, "by_day": by_day, "causes": causes, "totals": t, "held": held, "learned": learn}

@app.get("/api/ledger")
def get_ledger(before: int = 2**31 - 1, u=Depends(me)):
    with tx() as con:
        s = E.shop_of(con, u["shop_id"])
        return con.execute("""SELECT l.*, p.name, p.phone, p.email FROM ledger l JOIN cases c ON c.id=l.case_id JOIN customers p ON p.id=c.customer_id
            WHERE l.shop_id=%s AND l.mode=%s AND l.seq<%s ORDER BY l.seq DESC LIMIT 60""", (s["id"], s["mode"], before)).fetchall()
@app.get("/api/ledger/verify")
def verify(u=Depends(me)):
    with tx() as con: s = E.shop_of(con, u["shop_id"]); return ledger.verify(ledger.rows(con, s["id"], s["mode"]))

@app.get("/api/export.csv")
def export(u=Depends(owner)):
    with tx() as con: s = E.shop_of(con, u["shop_id"]); rows = con.execute(LIST + " ORDER BY c.id", (s["id"], s["mode"])).fetchall()
    out = io.StringIO(); w = csv.writer(out); w.writerow(["reference", "customer", "phone", "email", "item", "amount_rupees", "cause", "status", "messages", "failed_at", "paid_at"])
    safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" and v else v
    for c in rows: w.writerow([safe(x) for x in (c["ref"], c["name"], c["phone"], c["email"], c["item"], c["amount"] / 100, c["cause"], c["status"], c["messages"], c["failed_at"], c["paid_at"])])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="never-lost-payments.csv"'})

# ---------- settings ----------
class Rules(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    auto_send: bool
    paused: bool
    max_messages: int = Field(ge=1, le=5)
    gap_hours: int = Field(ge=12, le=168)
    open_hour: int = Field(ge=8, le=18)
    close_hour: int = Field(ge=9, le=20)
    min_amount: int = Field(ge=100, le=1_000_000)
class Keys(BaseModel):
    key_id: str = Field(max_length=100)
    key_secret: str = Field(max_length=100)
    live_ok: bool = False
class Days(BaseModel): days: int = Field(ge=1, le=90)

@app.get("/api/settings")
def settings(u=Depends(me)):
    with tx() as con:
        s = E.shop_of(con, u["shop_id"]); team = con.execute("SELECT id,name,email,role FROM users WHERE shop_id=%s ORDER BY id", (s["id"],)).fetchall()
    r = {k: s[k] for k in Rules.model_fields} | {"mode": s["mode"], "key": s["key_id"] and s["key_id"][:9] + "…" + s["key_id"][-4:], "hook_seen": s["hook_seen"], "team": team, "reader": os.environ.get("INTENT_PROVIDER") or "rules"}
    if u["role"] == "owner": r |= {"hook_url": f"{E.base_url()}/api/hooks/{s['hook']}", "hook_secret": vault.unlock(s["webhook_secret"])}
    return r
@app.put("/api/settings")
def save(b: Rules, u=Depends(owner)):
    if b.close_hour <= b.open_hour: raise HTTPException(400, "The closing hour must be after the opening hour.")
    v = b.model_dump()
    with tx() as con: con.execute(f"UPDATE shops SET {', '.join(k + '=%s' for k in v)} WHERE id=%s", (*v.values(), u["shop_id"]))
    return {}
@app.put("/api/settings/razorpay")
def connect(b: Keys, u=Depends(owner)):
    key, secret = (re.sub(r"\s", "", x) for x in (b.key_id, b.key_secret))      # pasted text often brings spaces
    if re.fullmatch(r"rzp_(test|live)_?", key): raise HTTPException(400, "The key ID is not complete. Copy all of it, including the letters after rzp_test_ or rzp_live_.")
    if secret.startswith("rzp_"): raise HTTPException(400, "The key secret box has a key ID in it. The secret is the other value, and it does not start with rzp_.")
    if "*" in secret or "•" in secret: raise HTTPException(400, "This is a hidden copy of the secret. Razorpay shows the real one only when you generate the key, so generate a new one.")
    mode = razorpay.mode_of(key)
    if mode == "live" and not b.live_ok: raise HTTPException(400, "This is a live key. Tick the box to confirm that real customers will get messages.")
    try: razorpay.Client(key, secret).test()
    except razorpay.RazorpayError as e:
        print("razorpay connect failed:", mode, "secret length", len(secret), "-", e)      # never log the secret
        if "rejected" in str(e):
            raise HTTPException(400, f"Razorpay did not accept this key ID and secret together. The secret you entered has {len(secret)} characters. Generate a new {mode} key and copy both values from that same screen.")
        raise
    with tx() as con:
        s = E.shop_of(con, u["shop_id"])
        # Changing to live always starts with sending by hand, and with a new webhook secret so that test updates cannot reach live records.
        con.execute("UPDATE shops SET key_id=%s, key_secret=%s, mode=%s, webhook_secret=CASE WHEN mode=%s AND webhook_secret IS NOT NULL THEN webhook_secret ELSE %s END, auto_send=auto_send AND mode=%s, hook_seen=CASE WHEN mode=%s THEN hook_seen END, synced_at=CASE WHEN key_id=%s THEN synced_at END, polled_at=NULL WHERE id=%s",
                    (key, vault.lock(secret), mode, mode, vault.lock(secrets.token_urlsafe(24)), mode, mode, key, s["id"]))
    return {"mode": mode}
@app.delete("/api/settings/razorpay")
def disconnect(u=Depends(owner)):
    with tx() as con: con.execute("UPDATE shops SET key_id=NULL, key_secret=NULL, auto_send=false WHERE id=%s", (u["shop_id"],))
    return {}
@app.post("/api/sync")
def sync(b: Days, u=Depends(me)): throttle(f"sync{u['shop_id']}", 10); return E.sync(u["shop_id"], b.days)
@app.post("/api/invite")
def invite(u=Depends(owner)):
    t = secrets.token_urlsafe(20)
    with tx() as con: con.execute("INSERT INTO invites VALUES(%s,%s,%s)", (sha(t), u["shop_id"], E.now() + timedelta(days=3)))
    return {"url": f"{E.base_url()}/join/{t}"}
@app.delete("/api/team/{uid}")
def remove(uid: int, u=Depends(owner)):
    if uid == u["id"]: raise HTTPException(400, "You cannot remove yourself.")
    with tx() as con: con.execute("DELETE FROM users WHERE id=%s AND shop_id=%s", (uid, u["shop_id"]))
    return {}

# ---------- customer page, webhooks, daily job ----------
class Reply(BaseModel):
    text: str = Field(default="", max_length=500)
    choice: str = Field(default="", max_length=20)
    date: str = Field(default="", max_length=10)
@app.get("/api/public/{token}")
def public(token: str):
    with tx() as con:
        c = con.execute("SELECT c.*, s.name shop, s.key_id FROM cases c JOIN shops s ON s.id=c.shop_id WHERE token=%s", (token,)).fetchone()
        if not c: raise E.NotFound()
        replies = con.execute("SELECT who,text FROM replies WHERE case_id=%s ORDER BY id", (c["id"],)).fetchall()
    if c["status"] == "sent" and c["link_id"]:                 # the customer may have just paid
        try:
            if E.refresh(c["shop_id"], c["id"]) in ("paid", "paid_link"): c["status"] = "paid"
        except Exception: pass
    done = c["status"] in ("paid", "elsewhere")
    return {"shop": c["shop"], "item": c["item"], "amount": c["amount"], "test": c["mode"] == "test", "paid": done, "pay_url": None if done or c["dispute"] or c["paid_claim"] else c["link_url"], "replies": replies}
@app.post("/api/public/{token}/reply")
def public_reply(token: str, b: Reply, request: Request):
    if not b.text.strip() and b.choice not in intent.INTENTS: raise HTTPException(400, "Write a message or choose an answer.")
    throttle("reply" + ip(request), 20)
    return E.reply(token, b.text.strip() or None, b.choice or None, b.date)

class Chat(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    quick: bool = False
@app.post("/api/chat")
def chat_reply(b: Chat, u=Depends(me)):
    """Practice chat for logged-in people. Saves nothing and never touches a payment."""
    if not b.text.strip(): raise HTTPException(400, "Write a message first.")
    throttle(f"chat{u['id']}", 60); throttle("chat-all", 600, 60)
    return chat.answer(b.text, b.quick)

@app.post("/api/hooks/{hook}")
async def hooks(hook: str, request: Request):
    from starlette.concurrency import run_in_threadpool
    raw = await request.body()
    try: return {"result": await run_in_threadpool(E.webhook, hook, raw, request.headers.get("x-razorpay-signature"), request.headers.get("x-razorpay-event-id"))}
    except PermissionError: raise HTTPException(401, "Invalid signature.")

@app.get("/api/cron")
def cron(request: Request):
    secret = os.environ.get("CRON_SECRET", "")
    if len(secret) < 16 or not hmac.compare_digest(request.headers.get("authorization", ""), f"Bearer {secret}"): raise HTTPException(401, "Unauthorized.")
    with tx() as con:
        con.execute("DELETE FROM events WHERE at<now()-interval '30 days'")
        ids = [r["id"] for r in con.execute("SELECT id FROM shops WHERE key_id IS NOT NULL AND NOT paused ORDER BY id")]
    start, n = E.now(), 0
    for i in ids:
        if (E.now() - start).seconds > 40: break
        try: n += E.tick(i)["handled"]
        except Exception as e: print("cron", i, type(e).__name__)
    return {"handled": n}

@app.get("/api/health")
def health():
    vault.lock("check")
    t = time.perf_counter()
    with tx() as con: con.execute("SELECT 1")
    first = time.perf_counter()
    with tx() as con: con.execute("SELECT 1")
    # Where the app and the database run, to spot a slow distance between them. No secrets.
    host = re.search(r"\.([a-z]+-[a-z]+-\d)\.", url())
    return {"ok": True, "reader": os.environ.get("INTENT_PROVIDER") or "rules", "app_region": os.environ.get("VERCEL_REGION"), "db_region": host and host.group(1),
            "first_ms": round((first - t) * 1000), "next_ms": round((time.perf_counter() - first) * 1000)}

if (DIST / "assets").exists(): app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")
@app.get("/{path:path}")
def site(path: str):
    if path.startswith("api/"): raise HTTPException(404, "Not found.")
    # The host gives every build the same file date, so an ETag would let browsers keep an old page that asks for deleted files.
    return Response((DIST / "index.html").read_bytes(), media_type="text/html", headers={"Cache-Control": "no-store"})
