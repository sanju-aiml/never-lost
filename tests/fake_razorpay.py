"""A small stand-in for Razorpay's API, following its documented fields."""
import itertools, time
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
fake = FastAPI(); DB = {"payments": {}, "links": {}, "reminders": [], "down": False}; n = itertools.count(1)

@fake.middleware("http")
async def gate(request: Request, call_next):
    if request.url.path.startswith("/x/"): return await call_next(request)
    if DB["down"]: return JSONResponse({"error": {"description": "down"}}, 500)
    if not request.headers.get("authorization", "").startswith("Basic ") or "YmFk" in request.headers["authorization"]: return JSONResponse({"error": {"description": "Authentication failed"}}, 401)
    return await call_next(request)
def pay(status="failed", amount=49900, reason="incorrect_otp", contact="+919876543210", email="asha@example.com", order=None, ago=3600, **kw):
    i = f"pay_{next(n)}"
    DB["payments"][i] = {"id": i, "entity": "payment", "amount": amount, "currency": "INR", "status": status, "order_id": order, "method": "upi", "description": "Cotton saree", "email": email, "contact": contact,
                         "notes": [], "error_reason": reason if status == "failed" else None, "created_at": int(time.time()) - ago, **kw}
    return DB["payments"][i]
@fake.get("/payments")
def pays(count: int = 10, skip: int = 0): v = sorted(DB["payments"].values(), key=lambda p: -p["created_at"]); return {"items": v[skip:skip + count]}
@fake.get("/payments/{i}")
def one(i: str): return DB["payments"][i]
@fake.get("/orders/{o}/payments")
def order(o: str): return {"items": [p for p in DB["payments"].values() if p["order_id"] == o]}
@fake.get("/payment_links")
def links(reference_id: str = ""): return {"payment_links": [l for l in DB["links"].values() if l["reference_id"] == reference_id]}
@fake.post("/payment_links")
def create(b: dict):
    if any(l["reference_id"] == b["reference_id"] for l in DB["links"].values()): return JSONResponse({"error": {"description": "reference_id already exists"}}, 400)
    i = f"plink_{next(n)}"; DB["links"][i] = {**b, "id": i, "short_url": f"http://127.0.0.1:8199/x/pay/{i}", "status": "created", "amount_paid": 0, "order_id": f"order_{i}"}
    return DB["links"][i]
@fake.get("/payment_links/{i}")
def link(i: str): return DB["links"][i]
@fake.post("/payment_links/{i}/cancel")
def cancel(i: str):
    if DB["links"][i]["status"] != "created": return JSONResponse({"error": {"description": "cannot cancel"}}, 400)
    DB["links"][i]["status"] = "cancelled"; return DB["links"][i]
@fake.post("/payment_links/{i}/notify_by/{m}")
def notify(i: str, m: str): DB["reminders"].append((i, m)); return {"success": True}
@fake.get("/x/pay/{i}")
def settle(i: str): DB["links"][i].update(status="paid", amount_paid=DB["links"][i]["amount"]); return {"paid": i}
