import { AnimatePresence, motion } from "motion/react";
import { useRef, useState } from "react";
import { api, rupees } from "./api";
import { Backdrop } from "./Scene";
import { useLoad, Wait } from "./ui";

const W: Record<string, Record<string, string>> = {
  en: { t: "Your payment did not go through", d: "Finish it when you are ready. If your bank took the money, do not pay again. Tell us below.", pay: "Pay now", done: "Paid. Thank you", none: "Nothing more to do.", q: "Need something else?", paid: "I already paid", time: "I need more time", wrong: "This charge is wrong", stop: "Do not message me", ph: "Or write to the shop", send: "Send", date: "Remind me on", nolink: "The shop will send you a payment link.", hold: "The shop is checking this. Please do not pay now.", test: "Test mode. No real money moves." },
  te: { t: "మీ చెల్లింపు పూర్తి కాలేదు", d: "మీకు వీలైనప్పుడు పూర్తి చేయండి. బ్యాంకు నుండి డబ్బు కట్ అయితే మళ్లీ చెల్లించకండి. కింద మాకు చెప్పండి.", pay: "ఇప్పుడు చెల్లించండి", done: "చెల్లింపు అందింది. ధన్యవాదాలు", none: "ఇంకేమీ చేయనవసరం లేదు.", q: "ఇంకేమైనా చెప్పాలా?", paid: "నేను ఇప్పటికే చెల్లించాను", time: "నాకు కొంత సమయం కావాలి", wrong: "ఈ బిల్లు తప్పు", stop: "నాకు మెసేజ్‌లు పంపవద్దు", ph: "లేదా షాపుకు రాయండి", send: "పంపండి", date: "ఈ తేదీన గుర్తు చేయండి", nolink: "షాపు మీకు పేమెంట్ లింక్ పంపుతుంది.", hold: "షాపు దీన్ని చూస్తోంది. ఇప్పుడు చెల్లించకండి.", test: "టెస్ట్ మోడ్. నిజమైన డబ్బు కదలదు." },
  hi: { t: "आपका भुगतान पूरा नहीं हुआ", d: "जब सुविधा हो तब पूरा करें। अगर बैंक से पैसे कट गए हैं तो दोबारा भुगतान न करें। नीचे हमें बताएं।", pay: "अभी भुगतान करें", done: "भुगतान मिल गया। धन्यवाद", none: "अब कुछ और करने की ज़रूरत नहीं।", q: "कुछ और कहना है?", paid: "मैं पहले ही भुगतान कर चुका हूँ", time: "मुझे थोड़ा समय चाहिए", wrong: "यह राशि गलत है", stop: "मुझे मैसेज न भेजें", ph: "या दुकान को लिखें", send: "भेजें", date: "इस तारीख को याद दिलाएं", nolink: "दुकान आपको भुगतान लिंक भेजेगी।", hold: "दुकान इसकी जांच कर रही है। अभी भुगतान न करें।", test: "टेस्ट मोड। असली पैसे नहीं लगेंगे।" } };
const SAID: [string, string, string][] = [
  ["Razorpay confirms", "ధన్యవాదాలు. మీ చెల్లింపు అందినట్లు Razorpay నిర్ధారించింది. మళ్లీ అడగము.", "धन्यवाद। Razorpay ने आपका भुगतान पक्का किया है। हम दोबारा नहीं पूछेंगे।"],
  ["while the shop checks", "చెప్పినందుకు ధన్యవాదాలు. షాపు చూసే వరకు రిమైండర్లు ఆపాము.", "बताने के लिए धन्यवाद। दुकान की जांच तक हमने याद दिलाना रोक दिया है।"],
  ["before then", "పర్వాలేదు. ఆ తేదీ వరకు గుర్తు చేయము.", "कोई बात नहीं। हम उससे पहले याद नहीं दिलाएंगे।"],
  ["net banking with the pay button", "పే బటన్‌తో UPI, కార్డ్ లేదా నెట్ బ్యాంకింగ్ ద్వారా చెల్లించవచ్చు.", "आप भुगतान बटन से UPI, कार्ड या नेट बैंकिंग से भुगतान कर सकते हैं।"],
  ["told the shop", "క్షమించండి. రిమైండర్లు ఆపి, షాపుకు తెలియజేశాము.", "माफ़ कीजिए। हमने याद दिलाना रोक दिया है और दुकान को बता दिया है।"],
  ["will not send you payment", "సరే. ఈ షాపు మీకు మళ్లీ పేమెంట్ మెసేజ్‌లు పంపదు.", "ठीक है। यह दुकान आपको दोबारा भुगतान के मैसेज नहीं भेजेगी।"],
  ["will read your message", "ధన్యవాదాలు. షాపు మీ మెసేజ్ చదువుతుంది.", "धन्यवाद। दुकान आपका संदेश पढ़ेगी।"]];
const say_ = (text: string, lang: string) => { const m = SAID.find((x) => text.includes(x[0])); return m && lang !== "en" ? m[lang === "te" ? 1 : 2] : text; };
const day = (n: number) => new Date(Date.now() + n * 864e5).toLocaleDateString("en-CA");

export default function Customer({ token }: { token: string }) {
  const mark = useRef<HTMLDivElement>(null);
  const [lang, setLang] = useState(navigator.language.startsWith("te") ? "te" : navigator.language.startsWith("hi") ? "hi" : "en"), t = W[lang];
  const { data, error, again } = useLoad(() => api<any>(`/public/${token}`), [token]), [text, setText] = useState(""), [date, setDate] = useState(""), [busy, setBusy] = useState(false), [bad, setBad] = useState("");
  if (!data) return <main className="cust"><Wait error={error} again={again} /></main>;
  const say = async (b: object) => { setBusy(true); setBad(""); try { await api(`/public/${token}/reply`, "POST", b); setText(""); setDate(""); await again(); } catch (e: any) { setBad(e.message); } setBusy(false); };
  const held = !data.paid && !data.pay_url && data.replies.length > 0;
  return <main className="cust" lang={lang}><header className="cust-top"><b>{data.shop}</b><div className="langs">{[["en", "English"], ["te", "తెలుగు"], ["hi", "हिन्दी"]].map(([k, n]) => <button key={k} aria-pressed={lang === k} onClick={() => setLang(k)}>{n}</button>)}</div></header>
    {data.test && <p className="synthetic">{t.test}</p>}
    <section className={"cust-card" + (data.paid ? " ok" : "")}><Backdrop mark={mark} kick={data.paid ? 1 : 0} /><div className="cust-art" ref={mark} /><h1>{data.paid ? t.done : t.t}</h1><p className="cust-sum num">{rupees(data.amount)}</p><p>{data.item}</p>{data.paid ? <p>{t.none}</p> : <><p>{held ? t.hold : t.d}</p>{data.pay_url ? <a className="btn big" href={data.pay_url}>{t.pay}</a> : !held && <p>{t.nolink}</p>}</>}</section>
    {!data.paid && <section className="cust-talk"><h2>{t.q}</h2><div className="talk free"><AnimatePresence initial={false}>{data.replies.map((r: any, i: number) => <motion.p key={i} className={r.who === "customer" ? "customer" : "us"} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>{r.who === "shop" ? say_(r.text, lang) : r.text}</motion.p>)}</AnimatePresence></div>
      <div className="choices"><button disabled={busy} onClick={() => say({ choice: "already_paid" })}>{t.paid}</button><button disabled={busy} aria-expanded={!!date} onClick={() => setDate(date ? "" : day(3))}>{t.time}</button><button disabled={busy} onClick={() => say({ choice: "dispute" })}>{t.wrong}</button><button disabled={busy} onClick={() => say({ choice: "stop_contact" })}>{t.stop}</button></div>
      {date && <form className="inline" onSubmit={(e) => { e.preventDefault(); say({ choice: "needs_time", date }); }}><label>{t.date}<input type="date" required min={day(1)} max={day(45)} value={date} onChange={(e) => setDate(e.target.value)} /></label><button className="btn" disabled={busy}>{t.send}</button></form>}
      <form className="inline" onSubmit={(e) => { e.preventDefault(); say({ text }); }}><input aria-label={t.ph} placeholder={t.ph} maxLength={500} value={text} onChange={(e) => setText(e.target.value)} /><button className="btn" disabled={busy || !text.trim()}>{t.send}</button></form>{bad && <p className="error" role="alert">{bad}</p>}</section>}
    <p className="muted small">NEVER LOST</p></main>;
}
