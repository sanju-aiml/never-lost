import base64, hashlib, os
from cryptography.fernet import Fernet

def _box():
    s = os.environ.get("APP_SECRET", "")
    if len(s) < 16:
        raise RuntimeError("APP_SECRET is missing or too short")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(s.encode()).digest()))

def lock(text): return _box().encrypt(text.encode()).decode()
def unlock(text): return _box().decrypt(text.encode()).decode() if text else ""
