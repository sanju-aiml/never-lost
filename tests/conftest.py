import os, sys, threading, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import psycopg, pytest, uvicorn
sys.path.insert(0, str(Path(__file__).parent))
os.environ.setdefault("DATABASE_URL", "postgresql://postgres@127.0.0.1:5544/test")
os.environ.update(APP_SECRET="test-secret-test-secret", CRON_SECRET="cron-secret-cron-secret", RAZORPAY_API="http://127.0.0.1:8198", BASE_URL="https://nl.example", INTENT_PROVIDER="")
import fake_razorpay as fr
from fastapi.testclient import TestClient
from backend import engine
from backend.main import app

@pytest.fixture(scope="session", autouse=True)
def servers():
    s = uvicorn.Server(uvicorn.Config(fr.fake, port=8198, log_level="error")); threading.Thread(target=s.run, daemon=True).start()
    while not s.started: time.sleep(.02)
class Clock:
    t = datetime(2026, 12, 28, 6, 0, tzinfo=timezone.utc)          # 11:30 am in India
    def go(self, **k): self.t += timedelta(**k)
@pytest.fixture(autouse=True)
def clock(monkeypatch):
    c = Clock(); monkeypatch.setattr(engine, "now", lambda: c.t)
    fr.DB.update(payments={}, links={}, reminders=[], down=False)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as con:
        if con.execute("SELECT to_regclass('collects')").fetchone()[0]:
            con.execute("TRUNCATE shops, users, customers, cases, replies, outcomes, events, throttle, invites, sessions, ledger, collects RESTART IDENTITY CASCADE")
    return c
@pytest.fixture
def shop():
    c = TestClient(app)
    assert c.post("/api/signup", json={"name": "Sanjay", "shop": "Akividu Sarees", "email": "s@shop.in", "password": "longenough"}).status_code == 200
    assert c.put("/api/settings/razorpay", json={"key_id": "rzp_test_abc", "key_secret": "good"}).status_code == 200
    return c
