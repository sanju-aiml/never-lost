"""Map gateway error reasons to a cause the merchant can act on."""
CAUSES = ["bank_downtime", "insufficient_funds", "card_expired", "auth_failed",
          "session_expired", "card_declined", "cancelled", "technical", "unknown"]

CODES = {
    "bank_technical_error": "bank_downtime", "issuer_down": "bank_downtime",
    "insufficient_funds": "insufficient_funds", "insufficient_balance": "insufficient_funds",
    "card_expired": "card_expired", "incorrect_card_expiry_date": "card_expired",
    "authentication_failed": "auth_failed", "incorrect_otp": "auth_failed", "incorrect_pin": "auth_failed",
    "payment_timed_out": "session_expired", "payment_session_expired": "session_expired",
    "payment_cancelled": "cancelled", "card_declined": "card_declined", "payment_declined": "card_declined",
    "gateway_technical_error": "technical", "server_error": "technical",
}

def diagnose(code):
    return CODES.get((code or "").strip().lower(), "unknown")
