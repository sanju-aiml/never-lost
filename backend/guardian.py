"""Plain rules, no AI. Nothing is sent unless every rule passes."""
def check(case, customer, shop, gateway, now_local, hours_since):
    rules = [
        ("status", "Razorpay confirmed the payment status", "Could not confirm the status with Razorpay", gateway is not None),
        ("paid", "Not paid yet", "Already paid", gateway != "paid"),
        ("processing", "No payment in progress", "A payment is still in progress", gateway != "processing"),
        ("claim", "Customer has not said it is paid", "Customer says it is paid", not case["paid_claim"]),
        ("dispute", "No open dispute", "Customer disputes this", not case["dispute"]),
        ("optout", "Customer accepts messages", "Customer asked us to stop", not customer["opted_out"]),
        ("contact", "Phone or email on file", "No phone or email on file", bool(customer["phone"] or customer["email"])),
        ("limit", f"Under {shop['max_messages']} messages", f"Already sent {shop['max_messages']} messages", case["messages"] < shop["max_messages"]),
        ("gap", f"{shop['gap_hours']} hours since the last message", "Too soon after the last message", hours_since is None or hours_since >= shop["gap_hours"]),
        ("hours", f"Between {shop['open_hour']}:00 and {shop['close_hour']}:00", "Outside your message hours", shop["open_hour"] <= now_local.hour < shop["close_hour"]),
        ("paused", "Sending is on", "Sending is paused for your shop", not shop["paused"])]
    checks = [{"rule": r, "label": ok if passed else bad, "ok": bool(passed)} for r, ok, bad, passed in rules]
    bad = next((c for c in checks if not c["ok"]), None)
    return {"allowed": bad is None, "checks": checks, "blocked_by": bad and bad["rule"], "reason": bad and bad["label"]}
