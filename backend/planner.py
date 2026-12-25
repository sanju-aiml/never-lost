"""Picks an action and learns from this shop's own results.

GUESS holds starting guesses, not measured facts. Each counts as only WEIGHT past payments,
so real outcomes take over quickly."""
WEIGHT = 8
GUESS = {  # cause: (send now, send later)
    "bank_downtime": (.35, .45), "insufficient_funds": (.15, .35), "card_expired": (.40, .30), "auth_failed": (.40, .30),
    "session_expired": (.40, .28), "card_declined": (.35, .25), "cancelled": (.25, .22), "technical": (.42, .38), "unknown": (.25, .20)}
DELAY = {"bank_downtime": 2, "insufficient_funds": 48, "technical": 1}   # hours for "send later"
WHY = {("bank_downtime", "later"): "The bank was down. Give it time to recover first.",
       ("insufficient_funds", "later"): "Balance was low. A later date has a better chance.",
       ("card_expired", "now"): "The card has expired. A link lets them pay by UPI or another card.",
       ("auth_failed", "now"): "OTP or PIN failed. A fresh link lets them try another way.",
       ("session_expired", "now"): "Checkout timed out. A link lets them finish quickly.",
       ("card_declined", "now"): "The bank declined the card. A link lets them pay by UPI or another card.",
       ("cancelled", "now"): "The customer closed the payment. One link makes it easy to come back.",
       ("technical", "now"): "It was a technical fault. The customer probably still wants to pay."}

def history(con, shop_id, mode):
    return {(r["cause"], r["action"]): (r["paid"], r["n"]) for r in con.execute(
        "SELECT cause, action, COUNT(*) FILTER (WHERE paid) paid, COUNT(*) n FROM outcomes WHERE shop_id=%s AND mode=%s AND paid IS NOT NULL GROUP BY cause, action", (shop_id, mode))}

def options(cause, amount, past):
    out = []
    for i, a in enumerate(("now", "later")):
        paid, n = past.get((cause, a), (0, 0))
        chance = (GUESS[cause][i] * WEIGHT + paid) / (WEIGHT + n)
        out.append({"action": a, "chance": round(chance, 3), "worth": round(chance * amount), "rate": round(paid / n, 3) if n else None, "paid": paid, "seen": n, "delay": DELAY.get(cause, 24) if a == "later" else 0})
    return out

def plan(cause, amount, past, min_amount):
    if amount < min_amount:
        return {"action": "leave", "chance": None, "delay": 0, "why": "Below your smallest amount to chase."}
    best = max(options(cause, amount, past), key=lambda o: o["chance"])
    return {**best, "why": WHY.get((cause, best["action"]), "This has the best chance so far." if best["action"] == "now" else "Waiting has the best chance so far.")}
