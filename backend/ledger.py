"""Append-only proof. Each entry holds the hash of the one before it."""
import hashlib, json

GENESIS = "0" * 64

def _hash(e):
    return hashlib.sha256(json.dumps([e["seq"], e["case_id"], e["kind"], e["amount"], e["detail"], e["at"], e["prev"]],
                                     ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()

def append(con, shop_id, mode, case_id, kind, amount, at, **detail):
    con.execute("SELECT pg_advisory_xact_lock(1, %s)", (shop_id,))
    last = con.execute("SELECT seq, hash FROM ledger WHERE shop_id=%s AND mode=%s ORDER BY seq DESC LIMIT 1", (shop_id, mode)).fetchone()
    e = {"seq": last["seq"] + 1 if last else 1, "case_id": case_id, "kind": kind, "amount": int(amount),
         "detail": json.dumps(detail, ensure_ascii=False, sort_keys=True), "at": at.isoformat(timespec="seconds"), "prev": last["hash"] if last else GENESIS}
    con.execute("INSERT INTO ledger(shop_id,mode,seq,case_id,kind,amount,detail,at,prev,hash) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (shop_id, mode, *e.values(), _hash(e)))

def rows(con, shop_id, mode):
    return con.execute("SELECT * FROM ledger WHERE shop_id=%s AND mode=%s ORDER BY seq", (shop_id, mode)).fetchall()

def verify(entries):
    prev = GENESIS
    for i, e in enumerate(entries, 1):
        if e["seq"] != i or e["prev"] != prev or e["hash"] != _hash(e):
            return {"ok": False, "checked": i, "broken_at": e["seq"]}
        prev = e["hash"]
    return {"ok": True, "checked": len(entries), "broken_at": None}
