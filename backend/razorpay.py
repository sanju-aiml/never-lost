import hashlib, hmac, os, re
import httpx

class RazorpayError(Exception): pass

def base(): return os.environ.get("RAZORPAY_API", "https://api.razorpay.com/v1")
def mode_of(key_id):
    m = re.fullmatch(r"rzp_(test|live)_\w+", key_id)
    if not m:
        raise RazorpayError("This is not the key ID. Do not use the name of the secret. Copy the value under Public keys in Razorpay, which starts with rzp_test_ or rzp_live_.")
    return m.group(1)

class Client:
    def __init__(self, key, secret): self.auth = (key, secret)

    def call(self, method, path, **kw):
        try:
            r = httpx.request(method, base() + path, auth=self.auth, timeout=12, **kw)
        except httpx.HTTPError:
            raise RazorpayError("Could not reach Razorpay. Try again in a minute.")
        if r.status_code == 401:
            raise RazorpayError("Razorpay rejected this key. Copy the key ID and secret again.")
        if r.status_code >= 400:
            try: msg = r.json()["error"]["description"]
            except Exception: msg = f"error {r.status_code}"
            raise RazorpayError(f"Razorpay said: {msg}")
        return r.json()

    def test(self): self.call("GET", "/payments", params={"count": 1})
    def payments(self, start, end, skip=0): return self.call("GET", "/payments", params={"from": start, "to": end, "count": 100, "skip": skip})["items"]
    def payment(self, pid): return self.call("GET", f"/payments/{pid}")
    def order_payments(self, oid): return self.call("GET", f"/orders/{oid}/payments")["items"]
    def link(self, lid): return self.call("GET", f"/payment_links/{lid}")
    def cancel_link(self, lid): return self.call("POST", f"/payment_links/{lid}/cancel")
    def remind(self, lid, medium): return self.call("POST", f"/payment_links/{lid}/notify_by/{medium}")
    def create_link(self, body):
        try:
            return self.call("POST", "/payment_links", json=body)
        except RazorpayError:
            # A lost reply can hide a link that was created. The reference is unique, so look for it.
            for l in self.call("GET", "/payment_links", params={"reference_id": body["reference_id"]}).get("payment_links", []):
                if l.get("reference_id") == body["reference_id"] and l["status"] in ("created", "paid"):
                    return l
            raise

def valid_signature(raw, signature, secret):
    return bool(secret and signature) and hmac.compare_digest(hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest(), signature)
