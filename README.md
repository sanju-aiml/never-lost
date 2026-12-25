# NEVER LOST

A working app that brings back failed Razorpay payments. It finds failed payments, checks with Razorpay that each is really unpaid,
sends one payment link, listens to the customer, and keeps a sealed record of what came back.

## What it does

- **Shops and teams:** accounts, staff invites, recovery codes, separate data for every shop
- **Razorpay:** imports failed payments, receives webhooks, sends links and reminders by SMS and email through Razorpay
- **Safety Guardian:** 11 fixed rules run on fresh Razorpay data before every message. No AI can override them
- **One link per payment:** two staff members, a retry or a lost reply can never create a second link
- **Customer page:** pay, ask for time, dispute or opt out, in English, Telugu or Hindi
- **Learning:** starting guesses give way to the shop's own results for each cause
- **Proof:** an append-only, hash-chained record. Only money paid through our link counts as recovered

## Deploy on Vercel

1. Import this repository in Vercel. It finds `app.py` by itself.
2. In the project, open Storage, add **Neon** Postgres and connect it. That sets `DATABASE_URL`.
3. Add `APP_SECRET` and `CRON_SECRET`: two different long random texts. Keep `APP_SECRET` safe.
4. Redeploy, then open `/api/health`. It should say `ok`.

Keep the app region in `vercel.json` next to the database region. `/api/health` shows both and the time between them.

The daily job runs at 10 am India time. Due reminders also go out while a team member has the app open.
For exact timing, call `/api/cron` more often with `Authorization: Bearer <CRON_SECRET>` from any scheduler.

## Run locally

Set the values in `.env.example` as environment variables, then `pip install -r requirements.txt uvicorn` and `uvicorn app:app`.
Website source is in `frontend/`: `npm install`, `npm run build`.
Tests need PostgreSQL: `DATABASE_URL=postgresql://... python -m pytest` (the test database is emptied).

## Limits to know

- Starting chances in `backend/planner.py` are guesses, not measurements. The app labels them so.
- Payments added by hand cannot be checked with Razorpay until a link exists.
- Customer replies are read by **Bujji**, our own model fine-tuned from Qwen3 ([Space](https://huggingface.co/spaces/Sanju1234567/neverlost-intent-8b)) and by word rules. If they disagree, a person decides. If Bujji is busy, the rules work alone.
- Bujji was trained on 1,200 synthetic replies and its accuracy has not been measured yet. In a first live check it misread one of three new replies.
- While the app is open it asks Razorpay for news every 15 seconds. New failures and recoveries appear by themselves, with or without a webhook.
- **New payment link** makes a normal Razorpay link for a sale. A failed payment on it comes back into the app.
- The planner starts from built-in guesses. They only pick the first plan; the app shows and records real results only.
- Tests use a stand-in built from Razorpay's documentation. Both test and live keys work, and their payments and records are kept apart. A new live key starts with automatic sending off.
