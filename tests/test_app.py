import hashlib, hmac, json, os
from concurrent.futures import ThreadPoolExecutor
import psycopg, pytest
from fastapi.testclient import TestClient
import fake_razorpay as fr
from backend import engine, planner
from backend.main import app

def ingest(c, **k):
    p = fr.pay(**k); r = c.post("/api/sync", json={"days": 30}).json(); return p, r
def first(c, **q): return c.get("/api/cases", params=q).json()["cases"][0]
def hook(c, event, payload, eid, secret=None):
    s = c.get("/api/settings").json(); raw = json.dumps({"event": event, "payload": payload}).encode()
    sig = hmac.new((secret or s["hook_secret"]).encode(), raw, hashlib.sha256).hexdigest()
    return c.post(s["hook_url"].replace("https://nl.example", ""), content=raw, headers={"x-razorpay-signature": sig, "x-razorpay-event-id": eid})
def token(c, cid): return c.get(f"/api/cases/{cid}").json()["page"].split("/c/")[1]
def rule(r): return r.json()["guardian"]["blocked_by"]

def test_import_skips_paid_and_joins_same_order(shop):
    fr.pay(order="o1", ago=500, contact="+919000000009"); fr.pay(order="o1", ago=400, contact="+919000000009"); fr.pay(order="o2"); fr.pay("captured", order="o2", ago=100)
    fr.pay(contact="+919000000001", ago=900); fr.pay("captured", contact="+919000000001", ago=100)
    r = shop.post("/api/sync", json={"days": 7}).json()
    assert r["added"] == 1 and r["paid_later"] == 2
    assert first(shop)["failures"] == 2
    assert shop.post("/api/sync", json={"days": 7}).json()["added"] == 0

def test_send_pay_and_count_once(shop):
    ingest(shop); c = first(shop); assert c["status"] == "approve" and c["cause"] == "auth_failed"
    assert shop.post(f"/api/cases/{c['id']}/send").json()["sent"]
    l = next(iter(fr.DB["links"].values()))
    assert l["amount"] == 49900 and l["notify"] == {"sms": True, "email": True} and "/c/" in l["description"]
    l.update(status="paid", amount_paid=49900); body = {"payment_link": {"entity": l}}
    assert hook(shop, "payment_link.paid", body, "e1").json()["result"] == "paid"
    assert hook(shop, "payment_link.paid", body, "e1").json()["result"] == "duplicate"
    hook(shop, "payment_link.paid", body, "e2"); shop.post(f"/api/cases/{c['id']}/check")
    t = shop.get("/api/home").json()["totals"]; assert t["recovered"] == 49900 and t["paid"] == 1
    assert shop.get("/api/ledger/verify").json()["ok"]
    assert shop.post(f"/api/cases/{c['id']}/send").status_code == 400

def test_paid_elsewhere_is_never_charged_or_counted(shop):
    p, _ = ingest(shop, order="o9"); c = first(shop); fr.pay("captured", order="o9")
    r = shop.post(f"/api/cases/{c['id']}/send"); assert rule(r) == "paid" and not fr.DB["links"]
    assert first(shop)["status"] == "elsewhere" and shop.get("/api/home").json()["totals"]["recovered"] == 0

def test_original_order_paid_later_cancels_link(shop):
    ingest(shop, order="o3"); c = first(shop); shop.post(f"/api/cases/{c['id']}/send")
    assert hook(shop, "payment.captured", {"payment": {"entity": {"order_id": "o3"}}}, "e1").json()["result"] == "closed"
    assert next(iter(fr.DB["links"].values()))["status"] == "cancelled"

def test_unknown_status_blocks(shop):
    ingest(shop); c = first(shop); fr.DB["down"] = True
    assert rule(shop.post(f"/api/cases/{c['id']}/send")) == "status"

def test_link_paid_while_reminder_due_counts_as_ours(shop, clock):
    ingest(shop); c = first(shop); shop.post(f"/api/cases/{c['id']}/send"); clock.go(hours=25)
    next(iter(fr.DB["links"].values())).update(status="paid", amount_paid=49900)
    assert not shop.post(f"/api/cases/{c['id']}/send").json()["sent"]
    assert first(shop)["status"] == "paid"

def test_limits_gap_and_one_link_only(shop, clock):
    ingest(shop); c = first(shop); u = f"/api/cases/{c['id']}/send"
    assert shop.post(u).json()["sent"]; assert rule(shop.post(u)) == "gap"
    for _ in range(2): clock.go(hours=24); assert shop.post(u).json()["sent"]
    clock.go(hours=24); assert rule(shop.post(u)) == "limit"
    assert len(fr.DB["links"]) == 1 and len(fr.DB["reminders"]) == 4

def test_quiet_hours_send_next_morning(shop, clock):
    ingest(shop); c = first(shop); clock.go(hours=12)
    assert rule(shop.post(f"/api/cases/{c['id']}/send")) == "hours"
    shop.post("/api/tick"); assert not fr.DB["links"]
    clock.go(hours=10); shop.post("/api/tick"); assert len(fr.DB["links"]) == 1

def test_nothing_sent_without_approval_unless_auto(shop, clock):
    ingest(shop); shop.post("/api/tick"); assert not fr.DB["links"]
    s = shop.get("/api/settings").json(); assert shop.put("/api/settings", json={**s, "auto_send": True}).status_code == 200
    p = fr.pay(contact="+919111111111", amount=70000)
    assert hook(shop, "payment.failed", {"payment": {"entity": p}}, "f1").json()["result"] == "added" and len(fr.DB["links"]) == 1
    for _ in range(4): clock.go(hours=25); shop.post("/api/tick")
    assert first(shop, q="9111111111")["status"] == "lost" and len(fr.DB["reminders"]) == 4

def test_failed_try_on_our_link_is_not_a_new_case(shop):
    ingest(shop); c = first(shop); shop.post(f"/api/cases/{c['id']}/send"); l = next(iter(fr.DB["links"].values()))
    assert hook(shop, "payment.failed", {"payment": {"entity": fr.pay(order=l["order_id"])}}, "f").json()["result"] == "known"

def test_two_sends_at_once_make_one_message(shop):
    ingest(shop); c = first(shop)
    with ThreadPoolExecutor(3) as ex: rs = list(ex.map(lambda _: shop.post(f"/api/cases/{c['id']}/send"), range(3)))
    assert sum(r.status_code == 200 and r.json()["sent"] for r in rs) == 1 and len(fr.DB["links"]) == 1 and not fr.DB["reminders"]

def test_lost_reply_does_not_make_second_link(shop, monkeypatch):
    ingest(shop); c = first(shop); cl = engine.Client; real = cl.call
    def flaky(self, m, path, **k):
        r = real(self, m, path, **k)
        if m == "POST" and path == "/payment_links": raise engine.RazorpayError("timeout")
        return r
    monkeypatch.setattr(cl, "call", flaky)
    assert shop.post(f"/api/cases/{c['id']}/send").json()["sent"] and len(fr.DB["links"]) == 1

def test_customer_replies(shop):
    pub = TestClient(app)
    ingest(shop); c = first(shop); shop.post(f"/api/cases/{c['id']}/send"); t = token(shop, c["id"])
    d = pub.get(f"/api/public/{t}").json(); assert d["pay_url"] and "phone" not in d and "email" not in json.dumps(d)
    assert pub.post(f"/api/public/{t}/reply", json={"text": "repu pay chestha"}).json()["intent"] == "needs_time"
    assert pub.post(f"/api/public/{t}/reply", json={"text": "Nenu already pay chesanu"}).json()["intent"] == "already_paid"
    assert first(shop)["status"] == "human" and rule(shop.post(f"/api/cases/{c['id']}/send")) == "claim"
    assert pub.post(f"/api/public/{t}/reply", json={"choice": "stop_contact"}).status_code == 200
    assert next(iter(fr.DB["links"].values()))["status"] == "cancelled"
    fr.pay(amount=123400); shop.post("/api/sync", json={"days": 7})
    assert rule(shop.post(f"/api/cases/{first(shop, q='')['id'] if first(shop)['amount'] == 123400 else first(shop, status='approve')['id']}/send")) == "optout"
    assert pub.get("/api/public/nope").status_code == 404

def test_needs_time_date(shop, clock):
    ingest(shop); c = first(shop); shop.post(f"/api/cases/{c['id']}/send")
    TestClient(app).post(f"/api/public/{token(shop, c['id'])}/reply", json={"choice": "needs_time", "date": "2027-01-02"})
    assert first(shop)["next_at"].startswith("2027-01-02")

def test_learning_uses_real_results():
    assert planner.plan("auth_failed", 50000, {}, 100)["action"] == "now"
    assert planner.plan("auth_failed", 50000, {("auth_failed", "now"): (0, 30), ("auth_failed", "later"): (12, 20)}, 100)["action"] == "later"

def test_webhook_needs_signature(shop): assert hook(shop, "payment.failed", {}, "x", secret="wrong").status_code == 401

def test_keys_safe(shop):
    r = shop.put("/api/settings/razorpay", json={"key_id": "rzp_live_x1", "key_secret": "good"}); assert r.status_code == 400
    with psycopg.connect(os.environ["DATABASE_URL"]) as con: assert "good" not in str(con.execute("SELECT * FROM shops").fetchall())
    assert "key_secret" not in shop.get("/api/settings").json()

def test_shops_are_separate_and_staff_limited(shop):
    ingest(shop); c = first(shop); o = TestClient(app)
    o.post("/api/signup", json={"name": "X", "shop": "Other", "email": "x@x.in", "password": "longenough"})
    assert o.get(f"/api/cases/{c['id']}").status_code == 404 and o.get("/api/home").json()["totals"]["total"] == 0
    t = shop.post("/api/invite").json()["url"].split("/join/")[1]; s = TestClient(app)
    assert s.post("/api/signup", json={"name": "Staff", "email": "st@x.in", "password": "longenough", "invite": t}).status_code == 200
    assert s.get(f"/api/cases/{c['id']}").status_code == 200 and s.post("/api/invite").status_code == 403 and "hook_secret" not in s.get("/api/settings").json()
    assert TestClient(app).post("/api/signup", json={"name": "S", "email": "q@x.in", "password": "longenough", "invite": t}).status_code == 400

def test_recovery_code(shop):
    c = TestClient(app); code = c.post("/api/signup", json={"name": "R", "shop": "R", "email": "r@x.in", "password": "longenough"}).json()["recovery"]
    n = TestClient(app); assert n.post("/api/recover", json={"email": "r@x.in", "code": code, "password": "newpassword"}).status_code == 200
    assert c.get("/api/me").status_code == 401 and n.post("/api/recover", json={"email": "r@x.in", "code": code, "password": "againagain"}).status_code == 400

def test_csv_and_export(shop):
    r = shop.post("/api/import", json={"text": 'name,phone,email,amount,item\nRavi,98765 43211,,"1,499",Shoes\n=cmd,,a@b.in,20,Pen\nBad,,,10,X'}).json(); assert r == {"added": 2, "already": 0, "skipped": [4]}
    assert "'=cmd" in shop.get("/api/export.csv").text

def test_ledger_locked(shop):
    ingest(shop)
    for q in ("UPDATE ledger SET amount=1", "DELETE FROM ledger"):
        with psycopg.connect(os.environ["DATABASE_URL"]) as con, pytest.raises(psycopg.errors.RaiseException): con.execute(q)

def test_cron_and_pages(shop):
    ingest(shop); assert shop.get("/api/cron").status_code == 401
    assert shop.get("/api/cron", headers={"authorization": "Bearer cron-secret-cron-secret"}).status_code == 200
    for u in ("/api/reports", "/api/customers", "/api/ledger", "/api/me", "/api/health"): assert shop.get(u).status_code == 200, u
    c = first(shop); assert shop.get(f"/api/cases/{c['id']}/whatsapp").status_code == 400
    shop.post(f"/api/cases/{c['id']}/later", json={"days": 2}); assert first(shop)["status"] == "scheduled"
    shop.post(f"/api/cases/{c['id']}/close", json={"paid": False}); assert first(shop)["status"] == "stopped"

@pytest.mark.parametrize("key,secret,say", [("rzp_test_", "x", "not complete"), ("rzp_test_abc", "rzp_test_abc", "key ID in it"), ("rzp_test_abc", "****abc", "hidden copy"), ("hello", "x", "under Public keys"), ("rzp_test_bad", "bad", "did not accept")])
def test_connect_explains_mistakes(shop, monkeypatch, key, secret, say):
    if secret == "bad":
        def no(self): raise engine.RazorpayError("Razorpay rejected this key.")
        monkeypatch.setattr(engine.Client, "test", no)
    r = shop.put("/api/settings/razorpay", json={"key_id": key, "key_secret": secret})
    assert r.status_code >= 400 and say in r.json()["detail"]

def test_connect_ignores_pasted_spaces(shop):
    assert shop.put("/api/settings/razorpay", json={"key_id": " rzp_test_abc\n", "key_secret": " good "}).status_code == 200

def fake_space(monkeypatch, answer, status=200):
    from fastapi import FastAPI, Response
    a = FastAPI(); seen = []
    @a.post("/gradio_api/call/classify")
    def call(b: dict): seen.append(b["data"][0]); return Response('{"event_id":"e1"}', status, media_type="application/json")
    @a.get("/gradio_api/call/classify/e1")
    def stream(): return Response(answer, media_type="text/event-stream")
    import threading, time, uvicorn
    from backend import intent
    s = uvicorn.Server(uvicorn.Config(a, port=0, log_level="error")); threading.Thread(target=s.run, daemon=True).start()
    while not s.started: time.sleep(.02)
    monkeypatch.setenv("INTENT_PROVIDER", "neverlost_space"); monkeypatch.setenv("NEVERLOST_SPACE", "x/y")
    monkeypatch.setenv("NEVERLOST_SPACE_URL", f"http://127.0.0.1:{s.servers[0].sockets[0].getsockname()[1]}")
    return intent, seen

def test_model_answer_is_used(monkeypatch):
    i, seen = fake_space(monkeypatch, 'event: heartbeat\ndata: null\n\nevent: complete\ndata: ["{\\"intent\\": \\"needs_time\\", \\"retry_after\\": \\"month end\\"}"]\n\n')
    assert i.classify("jeetham padali") == {"intent": "needs_time", "retry_after": "month end", "provider": "bujji"}
    assert i.classify("stop messaging me")["provider"] == "rules" and len(seen) == 1
    assert i.classify("Nenu already pay chesanu") == {"intent": "unclear", "retry_after": None, "provider": "disagree"}

@pytest.mark.parametrize("answer,status", [("event: error\ndata: null\n\n", 200), ("", 200), ("", 503)])
def test_model_down_falls_back_to_rules(monkeypatch, answer, status):
    i, _ = fake_space(monkeypatch, answer, status)
    assert i.classify("Nenu already pay chesanu") == {"intent": "already_paid", "retry_after": None, "provider": "rules"}

def test_chat_needs_login_then_answers_in_same_language(shop):
    assert TestClient(app).post("/api/chat", json={"text": "hi"}).status_code == 401
    say = lambda t: shop.post("/api/chat", json={"text": t}).json()
    assert say("Hi bro")["intent"] == "greet" and "Hello" in say("hello")["reply"]
    assert "malli pay" in say("Nenu already pay chesanu")["reply"].lower()
    assert "समय" not in say("maine payment kar diya hai")["reply"] and "Dobara" in say("maine payment kar diya hai")["reply"]
    assert "చెల్లించకండి" in say("నేను ఈ ఆర్డర్ చేయలేదు")["reply"]
    assert shop.get("/api/home").json()["totals"]["total"] == 0

def test_chat_has_every_answer():
    from backend import chat, intent
    assert set(chat.SAY) == {*intent.INTENTS, "greet", "thanks"} and all(set(v) == {"en", "te", "hi", "tel", "hin"} for v in chat.SAY.values())

def test_page_is_never_reused_after_an_update():
    r = TestClient(app).get("/", headers={"if-none-match": '"anything"', "if-modified-since": "Fri, 25 Dec 2026 10:00:00 GMT"})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store" and "etag" not in r.headers and "last-modified" not in r.headers
    import re
    assert all(TestClient(app).get(f).status_code == 200 for f in re.findall(r'"(/assets/[^"]+)"', r.text))

def test_live_key_works_and_never_sends_by_itself(shop):
    rules = {k: v for k, v in shop.get("/api/settings").json().items()}
    assert shop.put("/api/settings", json={**rules, "auto_send": True}).status_code == 200
    ingest(shop); assert shop.get("/api/home").json()["totals"]["total"] == 1
    key = {"key_id": "rzp_live_abc", "key_secret": "good"}
    assert "Tick the box" in shop.put("/api/settings/razorpay", json=key).json()["detail"]
    assert shop.put("/api/settings/razorpay", json={**key, "live_ok": True}).json() == {"mode": "live"}
    me = shop.get("/api/me").json(); assert me["mode"] == "live" and me["connected"] and not me["auto_send"]
    assert shop.get("/api/home").json()["totals"]["total"] == 0      # test payments stay out of live
    assert shop.get("/api/settings").json()["hook_secret"] != rules["hook_secret"]      # old test updates are refused
    ingest(shop, order="live1", contact="+919000000077"); c = first(shop)
    shop.get("/api/cron", headers={"authorization": "Bearer cron-secret-cron-secret"}); assert first(shop)["messages"] == 0
    assert shop.post(f"/api/cases/{c['id']}/send").status_code == 200 and first(shop)["messages"] == 1

def test_live_brings_failures_and_recoveries_by_itself(shop, clock):
    fr.pay(order="z1", contact="+919000000011"); r = shop.post("/api/live").json()
    assert len(r["new"]) == 1 and r["changed"] and shop.post("/api/live").json()["changed"] is False      # asked again too soon
    c = first(shop); assert shop.post(f"/api/cases/{c['id']}/send").json()["sent"]
    l = next(iter(fr.DB["links"].values())); clock.go(seconds=20)
    # a failed try on our own link stays with the same case, even when Razorpay sends no notes
    fr.pay(order="other", contact="+919000000011", description="#" + l["id"].split("_")[1]); assert shop.post("/api/live").json()["new"] == []
    assert len(shop.get("/api/cases").json()["cases"]) == 1
    fr.pay("captured", order=l["order_id"], contact="+919000000011"); l.update(status="paid", amount_paid=l["amount"]); clock.go(seconds=20)
    assert shop.post("/api/live").json()["paid"][0]["amount"] == c["amount"] and first(shop)["status"] == "paid"
    clock.go(seconds=20); assert shop.post("/api/live").json()["paid"] == []

def test_sale_link_is_real_and_its_failure_arrives(shop):
    r = shop.post("/api/collect", json={"amount": 499, "item": "Silk saree", "name": "Ravi"}).json(); l = next(iter(fr.DB["links"].values()))
    assert r["url"] == l["short_url"] and l["amount"] == 49900 and l["notify"] == {"sms": False, "email": False}
    fr.pay(order=l["order_id"], description="#" + l["id"].split("_")[1], contact="+919000000012", reason="card_declined")
    assert len(shop.post("/api/live").json()["new"]) == 1
    c = first(shop); assert (c["item"], c["name"], c["cause"], c["amount"]) == ("Silk saree", "Ravi", "card_declined", 49900)

def test_no_guess_is_shown_or_recorded(shop):
    ingest(shop); c = first(shop)
    assert all(o["rate"] is None for o in shop.get(f"/api/cases/{c['id']}").json()["options"])
    assert all(l["now"]["rate"] is None for l in shop.get("/api/reports").json()["learned"])
    assert [e["amount"] for e in shop.get("/api/ledger").json() if e["kind"] == "planned"] == [0]

def test_same_file_twice_adds_nothing(shop):
    f = lambda n: shop.post("/api/import", json={"text": f"name,phone,email,amount,item\n{n},,a@b.in,20,Pen\n{n},,a@b.in,30,Pen"}).json()
    assert f("Ravi")["added"] == 2 and f("Ravi K") == {"added": 0, "already": 2, "skipped": []}
    assert len(shop.get("/api/cases").json()["cases"]) == 2 and first(shop)["name"] == "Ravi K"

def test_quick_chat_never_waits_for_the_model(shop, monkeypatch):
    monkeypatch.setenv("INTENT_PROVIDER", "neverlost_space"); monkeypatch.setenv("NEVERLOST_SPACE", "a/b")
    from backend import intent
    monkeypatch.setattr(intent, "_space", lambda t: pytest.fail("asked the model"))
    ask = lambda t: shop.post("/api/chat", json={"text": t, "quick": True}).json()
    assert ask("nenu already pay chesanu") | {"reply": 0} == {"intent": "already_paid", "retry_after": None, "provider": "rules", "final": False, "reply": 0}
    assert ask("hi")["final"] and ask("stop messaging me")["final"]

@pytest.mark.parametrize("text,want", [("Bill lo thappu undhi", "dispute"), ("bill lo tappu undi", "dispute"), ("Naku salary paddaaka istha", "needs_time"), ("Ha naku time kavaali", "needs_time"),
    ("Nenu already pay chesanu", "already_paid"), ("repu kadathanu", "needs_time"), ("Asalu na dabbulu ela vasthai", "unclear"), ("Inkoti UPI tho pay cheyacha", "change_method"), ("messages pampakandi", "stop_contact")])
def test_everyday_spellings(text, want):
    from backend import intent as i
    assert i._rules(text)["intent"] == want

def test_model_cannot_invent_a_payment(monkeypatch):
    from backend import intent as i
    monkeypatch.setenv("INTENT_PROVIDER", "neverlost_space"); monkeypatch.setattr(i, "_space", lambda t: {"intent": "already_paid", "retry_after": None})
    for t in ("Asalu na dabbulu ela vasthai", "Bill lo thappu undhi", "idi enti"): assert i.classify(t)["intent"] == "unclear", t
    for t in ("nenu nిన్న చెల్లించాను", "amount debit ayyindi", "maine kal hi bhej diya, payment ho gaya"): assert i.classify(t)["intent"] == "already_paid", t
