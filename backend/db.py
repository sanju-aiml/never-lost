import os, threading, time
from contextlib import contextmanager
import psycopg
from psycopg.rows import dict_row

SCHEMA = """
CREATE TABLE IF NOT EXISTS shops(
  id serial PRIMARY KEY, name text NOT NULL, mode text NOT NULL DEFAULT 'test', key_id text, key_secret text,
  webhook_secret text, hook text UNIQUE NOT NULL, auto_send boolean NOT NULL DEFAULT false, paused boolean NOT NULL DEFAULT false,
  max_messages int NOT NULL DEFAULT 3, gap_hours int NOT NULL DEFAULT 24, open_hour int NOT NULL DEFAULT 9, close_hour int NOT NULL DEFAULT 20,
  min_amount bigint NOT NULL DEFAULT 5000, hook_seen timestamptz, synced_at timestamptz, created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS users(
  id serial PRIMARY KEY, shop_id int NOT NULL REFERENCES shops ON DELETE CASCADE, email text UNIQUE NOT NULL, name text NOT NULL,
  role text NOT NULL, salt bytea NOT NULL, pw bytea NOT NULL, recovery text);
CREATE TABLE IF NOT EXISTS sessions(token text PRIMARY KEY, user_id int NOT NULL REFERENCES users ON DELETE CASCADE, expires timestamptz NOT NULL);
CREATE TABLE IF NOT EXISTS invites(token text PRIMARY KEY, shop_id int NOT NULL REFERENCES shops ON DELETE CASCADE, expires timestamptz NOT NULL);
CREATE TABLE IF NOT EXISTS throttle(key text NOT NULL, at timestamptz NOT NULL);
CREATE INDEX IF NOT EXISTS throttle_key ON throttle(key, at);
CREATE TABLE IF NOT EXISTS customers(
  id serial PRIMARY KEY, shop_id int NOT NULL REFERENCES shops ON DELETE CASCADE, contact text NOT NULL, name text NOT NULL DEFAULT '',
  phone text, email text, opted_out boolean NOT NULL DEFAULT false, UNIQUE(shop_id, contact));
CREATE TABLE IF NOT EXISTS cases(
  id serial PRIMARY KEY, shop_id int NOT NULL REFERENCES shops ON DELETE CASCADE, mode text NOT NULL, customer_id int NOT NULL REFERENCES customers,
  token text UNIQUE NOT NULL, ref text UNIQUE NOT NULL, source text NOT NULL, payment_id text, order_id text, amount bigint NOT NULL CHECK(amount > 0),
  item text NOT NULL, reason text, cause text NOT NULL, method text, failures int NOT NULL DEFAULT 1, failed_at timestamptz NOT NULL,
  status text NOT NULL DEFAULT 'approve', action text, why text, chance real, approved boolean NOT NULL DEFAULT false, next_at timestamptz,
  messages int NOT NULL DEFAULT 0, last_message timestamptz, link_id text, link_url text, link_order text, dispute boolean NOT NULL DEFAULT false,
  paid_claim boolean NOT NULL DEFAULT false, busy_until timestamptz, paid_at timestamptz, note text NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS case_payment ON cases(shop_id, payment_id) WHERE payment_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS case_order ON cases(shop_id, order_id) WHERE order_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS case_due ON cases(shop_id, mode, status, next_at);
CREATE TABLE IF NOT EXISTS replies(id serial PRIMARY KEY, case_id int NOT NULL REFERENCES cases ON DELETE CASCADE, who text NOT NULL, text text NOT NULL, intent text, at timestamptz NOT NULL);
CREATE TABLE IF NOT EXISTS outcomes(case_id int PRIMARY KEY REFERENCES cases ON DELETE CASCADE, shop_id int NOT NULL, mode text NOT NULL, cause text NOT NULL, action text NOT NULL, paid boolean);
CREATE TABLE IF NOT EXISTS ledger(
  id bigserial PRIMARY KEY, shop_id int NOT NULL, mode text NOT NULL, seq int NOT NULL, case_id int NOT NULL, kind text NOT NULL, amount bigint NOT NULL,
  detail text NOT NULL, at text NOT NULL, prev text NOT NULL, hash text NOT NULL, UNIQUE(shop_id, mode, seq));
CREATE UNIQUE INDEX IF NOT EXISTS one_paid ON ledger(case_id) WHERE kind = 'paid';
CREATE TABLE IF NOT EXISTS events(shop_id int NOT NULL, event_id text NOT NULL, at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(shop_id, event_id));
ALTER TABLE shops ADD COLUMN IF NOT EXISTS polled_at timestamptz;
CREATE TABLE IF NOT EXISTS collects(link_id text PRIMARY KEY, shop_id int NOT NULL REFERENCES shops ON DELETE CASCADE, mode text NOT NULL, order_id text, name text NOT NULL, item text NOT NULL, amount bigint NOT NULL, at timestamptz NOT NULL);
CREATE OR REPLACE FUNCTION ledger_locked() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'ledger is append-only'; END $$;
DROP TRIGGER IF EXISTS ledger_lock ON ledger;
CREATE TRIGGER ledger_lock BEFORE UPDATE OR DELETE ON ledger FOR EACH ROW EXECUTE FUNCTION ledger_locked();
"""
_ready = False
_idle, _guard = [], threading.Lock()          # open connections kept between requests

def url():
    u = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
    if not u:
        raise RuntimeError("DATABASE_URL is not set")
    return u

def _take():
    """Reuse a recently used connection. An older one may be dead after the server slept, and waiting on it can hang, so drop it."""
    while True:
        with _guard:
            if not _idle: break
            con, used = _idle.pop()
        if not con.closed and time.time() - used < 20:       # wall clock: it keeps running while the server sleeps
            return con
        con.close()
    return psycopg.connect(url(), row_factory=dict_row, prepare_threshold=None, connect_timeout=10,
                           keepalives=1, keepalives_idle=20, keepalives_interval=5, keepalives_count=3, tcp_user_timeout=8000)

def _give(con):
    with _guard:
        if not con.closed and len(_idle) < 5:
            _idle.append((con, time.time())); return
    con.close()

@contextmanager
def tx():
    """Commits on success, rolls back on error."""
    global _ready
    con = _take()
    try:
        if not _ready:
            con.execute("SELECT pg_advisory_xact_lock(7082)")
            if not con.execute("SELECT to_regclass('collects') AS t").fetchone()["t"]:
                con.execute(SCHEMA)
            con.commit()
            _ready = True
        yield con
        con.commit()
    except BaseException:
        try: con.rollback()
        except psycopg.Error: con.close()
        raise
    finally:
        _give(con)
