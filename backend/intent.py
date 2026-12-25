"""Customer Intent Shield. Reads a reply, returns one label. It can never trigger a payment."""
import json, os, re, time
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
                r"order chey+aledu|raledu|tappu|na+ bill kadu|naa bill kaadu|(nenu|memu) (order|konal|theesuk)\w* ?(cheyal|ledu|le)|bill (ekkuva|jyada|zyada|too (high|much))|galat|toota|nahi kiya|రీఫండ్|ఆర్డర్ చేయలేదు|తప్పు|रिफंड|गलत|नहीं किया"),
    ("needs_time", r"(will|can) (pay|clear)[^.]*(tomorrow|later|week|monday|salary|days|\d)|(few|couple of|some|more) (days|time)|remind me|not possible now|salary|jeetham|"
                   r"(repu|varam|rojula|ellundi|taruvata|tarvata|1st).*(chestha|istha|kad[ah]?tha|kattestha|kadatanu|pay)|time (iv|kav|do|chah)|dabbulu lev|padd?a+ka (ist|pay|kad)|konchem (time|agan|aagan)|"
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
    # Telugu and Hindi in English letters have many spellings: thappu or tappu, undhi or undi.
    plain = re.sub(r"aa+", "a", re.sub(r"([td])h", r"\1", t))
    for name, pattern in RULES:
        if re.search(pattern, t) or re.search(pattern, plain):
            when = re.search(WHEN, t) if name == "needs_time" else None
            return {"intent": name, "retry_after": when.group(1) if when else None}
    return {"intent": "unclear", "retry_after": None}

# "Already paid" stops the reminders, so the words must really say that money was paid.
PAID = r"\bpaid\b|\bpay(ment)? ?(ch|ay|ho|kar|kiy|done|succ|comp|was|is)|katt?e?s|katt?an|chellinch|debit|deduct|\bcut\b|kat ga|receipt|success|sent|transfer|done|ayip|చెల్లించ|కట్ట|కట్ అ|పే చే|భుగ|दिया|दी|चुका|चुके|कट|भुगतान|payment"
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

def _space(text):
    """Ask the fine-tuned model on its Hugging Face Space. Two steps: submit, then read the event stream."""
    host = os.environ.get("NEVERLOST_SPACE_URL") or "https://" + re.sub(r"[^a-z0-9]+", "-", os.environ["NEVERLOST_SPACE"].lower()) + ".hf.space"
    head = {"X-HF-Authorization": "Bearer " + os.environ["HF_TOKEN"]} if os.environ.get("HF_TOKEN") else {}
    end = time.monotonic() + 12
    with httpx.Client(headers=head, timeout=6) as c:
        event = c.post(host + "/gradio_api/call/classify", json={"data": [text]}).raise_for_status().json()["event_id"]
        with c.stream("GET", f"{host}/gradio_api/call/classify/{event}", timeout=12) as r:
            r.raise_for_status()
            kind = ""
            for line in r.iter_lines():
                if time.monotonic() > end: raise TimeoutError()
                if line.startswith("event:"): kind = line[6:].strip()
                elif line.startswith("data:") and kind == "complete": return json.loads(line[5:])[0]
                elif line.startswith("data:") and kind == "error": raise RuntimeError("space error")
    raise RuntimeError("no answer")

def quick(text):
    """The word rules alone, at once. `final` means the model could not change the answer."""
    found = _rules(text)
    return {**found, "provider": "rules", "final": found["intent"] == "stop_contact" or (os.environ.get("INTENT_PROVIDER") or "rules") == "rules"}

def classify(text):
    provider = os.environ.get("INTENT_PROVIDER") or "rules"
    if provider == "neverlost_space":
        plain = _rules(text)
        if plain["intent"] == "stop_contact":        # a clear stop is obeyed whatever the model thinks
            return {**plain, "provider": "rules"}
        try:
            found = parse(_space(text))
            if plain["intent"] not in ("unclear", found["intent"]) or (found["intent"] == "already_paid" and not re.search(PAID, text.lower())):
                # Two readers see different things. Money is involved, so ask a person instead of guessing.
                return {"intent": "unclear", "retry_after": None, "provider": "disagree"}
            return {**found, "provider": "bujji"}
        except Exception as e:
            print("model unavailable, using rules:", type(e).__name__)
            return {**plain, "provider": "rules"}
    try:
        if provider == "bujji":
            r = httpx.post(os.environ["BUJJI_URL"], json={"text": text}, timeout=15)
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
