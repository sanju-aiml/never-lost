"""Customer Intent Shield. Reads a reply, returns one label. It can never trigger a payment."""
import json, os, re
import httpx

INTENTS = ["already_paid", "needs_time", "change_method", "dispute", "stop_contact", "unclear"]
SYSTEM = ("You classify customer replies to a payment recovery message. The reply may be in Telugu, Hindi, English, "
          "Tenglish or Hinglish. Return only JSON with keys intent and retry_after. intent is one of: "
          + ", ".join(INTENTS) + ". retry_after is the time phrase copied from the reply when intent is needs_time, "
          "otherwise null.")

# Checked in this order: the safest reading wins.
RULES = [
    ("stop_contact", r"stop (messag|contact|call|send)|do ?n.?t (contact|message|call)|do not (contact|message|call)|unsubscribe|leave me alone|spam|"
                     r"no more reminder|remove my number|number (delete|teese|hata)|(messages?|calls?|contact) (pamp|chey|chei)\w*(akandi|oddu|avaddu|yoddu)|"
                     r"aapandi|visigincha|mat (karo|karna|bhej)|pareshan|పంపవద్దు|చేయవద్దు|ఆపండి|मत कर|मत भेज"),
    ("dispute", r"never ordered|did(n.?t| not) (order|authori|buy)|refund|wrong (item|amount|charge|product)|charge is wrong|damaged|cancel|charged? (me )?twice|"
                r"order chey+aledu|raledu|tappu|naa bill kaadu|galat|toota|nahi kiya|రీఫండ్|ఆర్డర్ చేయలేదు|తప్పు|रिफंड|गलत|नहीं किया"),
    ("needs_time", r"(will|can) (pay|clear)[^.]*(tomorrow|later|week|monday|salary|days|\d)|(few|couple of|some|more) (days|time)|remind me|not possible now|salary|jeetham|"
                   r"(repu|varam|rojula|ellundi|taruvata|tarvata|1st).*(chestha|istha|kad[ah]?tha|kattestha|kadatanu|pay)|time (iv|kav|do|chah)|dabbulu lev|"
                   r"paise nahi|month end|(kal|hafte|baad).*(dunga|karunga|kar dunga|doonga)|రేపు|వచ్చే వారం|గుర్తు చేయ|कल.*(दूंगा|करूंगा)|याद दिला|अगले हफ्ते"),
    ("already_paid", r"already (pay|paid|sent|done)|have paid|i paid|payment (is )?(done|success|complete|ayip|ayyi|ho gay|ho chuk|kar diya)|pay chesa(nu|sanu)?|kattesa|"
                     r"debit(ed)? (ay|from|ho)|cut ay|got debited|receipt|success(ful)? (chup|ani|dikha)|kat gay|kar diya|pay kiya|money sent|చెల్లించాను|కట్ అయ|कर दिया|कट (गए|चुके)"),
    ("change_method", r"\bupi\b|gpay|google pay|phonepe|paytm|qr|net ?banking|debit card|another (card|way|option|method)|different card|vere (payment|option|card)|"
                      r"dusra|card (pani|nahi|not|expired|is not)|my card|wallet|inkoti|యూపీఐ|క్యూఆర్|బ్యాంకింగ్|बैंकिंग"),
]
WHEN = (r"(day after tomorrow|tomorrow|tonight|next (?:week|month)|on monday|month end|after \d+ days|in \d+ days|couple of days|\d+(?:st|nd|rd|th)(?: ki)?|"
        r"repu|ellundi|vache (?:varam|nela)|\w+ rojula (?:tarvata|taruvata)|agle hafte|\bkal\b|రేపు|వచ్చే వారం|कल|अगले हफ्ते)")

def _rules(text):
    t = text.lower()
    for name, pattern in RULES:
        if re.search(pattern, t):
            when = re.search(WHEN, t) if name == "needs_time" else None
            return {"intent": name, "retry_after": when.group(1) if when else None}
    return {"intent": "unclear", "retry_after": None}

def parse(raw):
    """Anything that does not match the schema becomes 'unclear', which goes to a person."""
    try:
        if isinstance(raw, str):
            raw = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
        intent, when = raw["intent"], raw.get("retry_after")
        if intent in INTENTS and (when is None or isinstance(when, str)):
            return {"intent": intent, "retry_after": when[:60] if when and intent == "needs_time" else None}
    except Exception:
        pass
    return {"intent": "unclear", "retry_after": None}

def classify(text):
    provider = os.environ.get("INTENT_PROVIDER") or "rules"
    try:
        if provider == "neverlost_8b":
            r = httpx.post(os.environ["NEVERLOST_8B_URL"], json={"text": text}, timeout=15)
            return {**parse(r.raise_for_status().json()), "provider": provider}
        if provider == "llm_api":
            r = httpx.post(os.environ["LLM_API_URL"], timeout=15,
                           headers={"Authorization": "Bearer " + os.environ.get("LLM_API_KEY", "")},
                           json={"model": os.environ.get("LLM_MODEL", ""), "temperature": 0,
                                 "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]})
            return {**parse(r.raise_for_status().json()["choices"][0]["message"]["content"]), "provider": provider}
    except Exception:
        return {"intent": "unclear", "retry_after": None, "provider": provider, "error": True}
    return {**_rules(text), "provider": "rules"}
