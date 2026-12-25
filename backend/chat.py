"""Chat answers. The model only finds the meaning; the words are fixed, so it can never promise something false."""
import re
from . import intent

TENGLISH = r"\b(nenu|naa|naaku|naku|meeru|emi|enti|enduku|ledu|ledhu|undi|undhi|cheya\w*|chesa\w*|chest\w*|ayindi|ayyindi|kad[ah]?tha|kadatanu|ivvandi|cheppandi|pampandi|pampakandi|repu|varam|jeetham|dabbulu|vastundi|malli|ayipoyindi|evaru|kaadu|vaddu|oddu)\b"
HINGLISH = r"\b(mai|main|maine|mera|mere|mujhe|hai|hain|nahi|nahin|kya|kyu|kar|karo|karna|dunga|doonga|karunga|paise|kal|gaya|gaye|raha|rahi|chahiye|abhi|dusra|bhej|bhai|aap|kaise|hafte|tak)\b"

def language(t):
    if re.search(r"[\u0c00-\u0c7f]", t): return "te"
    if re.search(r"[\u0900-\u097f]", t): return "hi"
    te, hi = len(re.findall(TENGLISH, t.lower())), len(re.findall(HINGLISH, t.lower()))
    return "en" if not te and not hi else "tel" if te >= hi else "hin"

SAY = {
 "greet": {"en": "Hello! Tell me what happened with your payment. You can write in Telugu, Hindi or English.", "te": "నమస్తే! మీ చెల్లింపు విషయంలో ఏమైందో చెప్పండి.", "hi": "नमस्ते! बताइए, आपके भुगतान में क्या हुआ?",
           "tel": "Namaste! Mee payment lo emi ayindo cheppandi.", "hin": "Namaste! Bataiye, aapke payment me kya hua?"},
 "thanks": {"en": "You're welcome. I'm here if you need anything else.", "te": "పర్వాలేదు. ఇంకేమైనా కావాలంటే అడగండి.", "hi": "कोई बात नहीं। कुछ और चाहिए तो बताइए।", "tel": "Parledu. Inkemaina kavalante adagandi.", "hin": "Koi baat nahi. Kuch aur chahiye to bataiye."},
 "already_paid": {"en": "Thanks for telling me. Please don't pay again. Reminders are stopped while the payment is checked.", "te": "చెప్పినందుకు ధన్యవాదాలు. దయచేసి మళ్లీ చెల్లించకండి. చెల్లింపు చెక్ చేసే వరకు రిమైండర్లు ఆపాము.",
           "hi": "बताने के लिए धन्यवाद। कृपया दोबारा भुगतान न करें। भुगतान की जांच होने तक याद दिलाना बंद है।", "tel": "Cheppinanduku thanks. Malli pay cheyyakandi. Payment check ayye varaku reminders aapesam.", "hin": "Batane ke liye thanks. Dobara pay mat kijiye. Payment check hone tak reminder band hain."},
 "needs_time": {"en": "No problem, take your time. I won't remind you before then.", "te": "పర్వాలేదు, మీ వీలు చూసుకోండి. అప్పటి వరకు గుర్తు చేయను.", "hi": "कोई बात नहीं, आराम से कीजिए। उससे पहले याद नहीं दिलाऊंगा।",
           "tel": "Parledu, mee time teesukondi. Appati varaku gurtu cheyyanu.", "hin": "Koi baat nahi, aaram se kijiye. Usse pehle yaad nahi dilaunga."},
 "change_method": {"en": "Sure. You can pay by UPI, card or net banking. The payment link has all three.", "te": "తప్పకుండా. UPI, కార్డ్ లేదా నెట్ బ్యాంకింగ్‌తో చెల్లించవచ్చు. పేమెంట్ లింక్‌లో మూడూ ఉంటాయి.", "hi": "ज़रूर। आप UPI, कार्ड या नेट बैंकिंग से भुगतान कर सकते हैं। लिंक में तीनों मिलेंगे।",
           "tel": "Tappakunda. UPI, card leka net banking tho pay cheyyochu. Payment link lo moodu untayi.", "hin": "Zaroor. UPI, card ya net banking se pay kar sakte hain. Link me teeno milenge."},
 "dispute": {"en": "Sorry about that. Please don't pay now. Reminders are stopped and a person at the shop will look into it.", "te": "క్షమించండి. ఇప్పుడు చెల్లించకండి. రిమైండర్లు ఆపాము, షాపు వారు దీన్ని చూస్తారు.", "hi": "माफ़ कीजिए। अभी भुगतान न करें। याद दिलाना बंद है और दुकान का व्यक्ति इसे देखेगा।",
           "tel": "Sorry andi. Ippudu pay cheyyakandi. Reminders aapesam, shop vaallu idi chustaru.", "hin": "Sorry. Abhi pay mat kijiye. Reminder band hain, dukaan ka koi vyakti ise dekhega."},
 "stop_contact": {"en": "Done. No more payment messages will be sent to you.", "te": "సరే. ఇకపై మీకు పేమెంట్ మెసేజ్‌లు రావు.", "hi": "ठीक है। अब आपको भुगतान के मैसेज नहीं आएंगे।", "tel": "Sare. Inka meeku payment messages raavu.", "hin": "Theek hai. Ab aapko payment ke message nahi aayenge."},
 "unclear": {"en": "I'm not sure I understood, and I don't want to guess about your money. Did you already pay, do you need time, or is something wrong with the bill?", "te": "నాకు సరిగ్గా అర్థం కాలేదు. మీరు ఇప్పటికే చెల్లించారా, సమయం కావాలా, లేక బిల్లులో తప్పు ఉందా?",
           "hi": "मैं ठीक से समझ नहीं पाया। क्या आपने भुगतान कर दिया है, समय चाहिए, या बिल में कुछ गलत है?", "tel": "Naaku sariga ardam kaaledu. Meeru already pay chesara, time kavala, leka bill lo tappu unda?", "hin": "Main theek se samajh nahi paya. Kya aapne pay kar diya, time chahiye, ya bill me kuch galat hai?"}}

def answer(text, quick=False):
    t, lang = text.strip().lower(), language(text)
    if re.fullmatch(r"(hi+|hello+|hey+|hai|namaste|namaskaram|నమస్తే|నమస్కారం|नमस्ते|హాయ్|హలో)[\s!.,]*(bro|andi|sir|madam|ji)?[\s!.]*", t): found = {"intent": "greet", "retry_after": None, "provider": "rules", "final": True}
    elif re.fullmatch(r"(ok(ay)?|sare|thanks?( you)?|thank u|dhanyavad(alu|aalu)?|shukriya|ధన్యవాదాలు|धन्यवाद|theek hai)[\s!.,]*(bro|andi|sir|ji)?[\s!.]*", t): found = {"intent": "thanks", "retry_after": None, "provider": "rules", "final": True}
    else: found = intent.quick(text) if quick else intent.classify(text)
    return found | {"reply": SAY[found["intent"]][lang]}
