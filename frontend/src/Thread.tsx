import { useEffect, useRef } from "react";

const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

function useCanvas(draw: (c: CanvasRenderingContext2D, w: number, h: number, t: number) => void) {
  const ref = useRef<HTMLCanvasElement>(null);
  const fn = useRef(draw);
  fn.current = draw;
  useEffect(() => {
    const cv = ref.current!, c = cv.getContext("2d")!;
    let raf = 0, seen = true;
    const size = () => {
      const d = Math.min(devicePixelRatio || 1, 2);
      cv.width = cv.clientWidth * d; cv.height = cv.clientHeight * d;
      c.setTransform(d, 0, 0, d, 0, 0);
    };
    const frame = (t: number) => {
      if (seen) { c.clearRect(0, 0, cv.clientWidth, cv.clientHeight); fn.current(c, cv.clientWidth, cv.clientHeight, still() ? 0 : t / 1000); }
      raf = requestAnimationFrame(frame);
    };
    const ro = new ResizeObserver(size); ro.observe(cv);
    const io = new IntersectionObserver(([e]) => (seen = e.isIntersecting)); io.observe(cv);
    size(); raf = requestAnimationFrame(frame);
    return () => { cancelAnimationFrame(raf); ro.disconnect(); io.disconnect(); };
  }, []);
  return ref;
}

/** Banknote rosette whose threads snap where you tap, then tie themselves back. */
export function Rosette() {
  const cut = useRef({ angle: -0.7, at: -1 });
  const ref = useCanvas((c, w, h, t) => {
    const s = cut.current;
    if (s.at < 0) s.at = t;
    let age = t - s.at;
    if (age > 9) { s.at = t; s.angle += 2.1; age = 0; }
    const open = still() ? 0 : age < 0.35 ? age / 0.35 : age < 2 ? 1 : Math.max(0, 1 - (age - 2) / 2.4);
    const gap = open * open * (3 - 2 * open);
    const cx = w / 2, cy = h / 2, R = Math.min(w, h) * 0.36;
    const colors = ["#f2b705", "#7fc4c4", "#e2719f"];
    for (let k = 0; k < 21; k++) {
      const layer = k % 3, ph = (k / 21) * Math.PI * 2;
      c.beginPath();
      let pen = false;
      for (let i = 0; i <= 420; i++) {
        const a = (i / 420) * Math.PI * 2;
        let d = Math.atan2(Math.sin(a - s.angle), Math.cos(a - s.angle));
        const width = gap * (0.2 + 0.13 * Math.sin(k * 5.3));
        if (Math.abs(d) < width) { pen = false; continue; }
        const near = gap * Math.exp(-Math.pow((Math.abs(d) - width) / 0.16, 2));
        const r = R * (0.72 + 0.2 * Math.sin([6, 8, 10][layer] * a + ph + t * 0.12 * (layer - 1)) + 0.13 * Math.sin(2 * a + ph))
          + near * (Math.sin(k * 2.4 + t * 5) * 24 + (k - 10) * 3.4);
        const x = cx + Math.cos(a) * r, y = cy + Math.sin(a) * r;
        pen ? c.lineTo(x, y) : c.moveTo(x, y); pen = true;
      }
      c.strokeStyle = colors[layer]; c.globalAlpha = 0.72; c.lineWidth = 1.1; c.stroke();
    }
    const tie = age > 4.3 && age < 5.6 && !still() ? 1 - (age - 4.3) / 1.3 : 0;
    if (tie) {
      c.globalAlpha = tie; c.strokeStyle = "#f2b705"; c.lineWidth = 2.5; c.beginPath();
      c.arc(cx + Math.cos(s.angle) * R * 0.75, cy + Math.sin(s.angle) * R * 0.75, 12 + (1 - tie) * 60, 0, 7); c.stroke();
    }
    c.globalAlpha = 1;
  });
  return <canvas ref={ref} className="rosette" aria-hidden="true" onPointerDown={(e) => {
    const b = e.currentTarget.getBoundingClientRect();
    cut.current = { angle: Math.atan2(e.clientY - b.top - b.height / 2, e.clientX - b.left - b.width / 2), at: -1 };
  }} />;
}

export type Flow = { stage: number; result: "none" | "good" | "bad" | "soft" };
/** Five-stage thread. A coin runs along it and the thread snaps wherever the payment is stopped. */
export function Band({ flow }: { flow: Flow }) {
  const pos = useRef(0.1), hurt = useRef(0), glow = useRef(0);
  const ref = useCanvas((c, w, h) => {
    const t = still() ? 0 : performance.now() / 1000;
    const stop = (i: number) => (i + 0.5) / 5;
    const target = flow.stage < 0 ? stop(0) : stop(flow.stage);
    if (flow.stage <= 0) pos.current = target;
    pos.current += (target - pos.current) * (still() ? 1 : 0.11);
    const bad = flow.result === "bad", good = flow.result === "good";
    hurt.current += ((bad ? 1 : 0) - hurt.current) * 0.12;
    glow.current += ((good ? 1 : 0) - glow.current) * 0.09;
    const cy = h / 2, amp = h * 0.27, cutX = (stop(3) + 0.1) * w, px = pos.current * w;
    for (let k = 0; k < 13; k++) {
      const ph = (k / 13) * Math.PI * 2, half = hurt.current * (26 + 9 * Math.sin(k * 4.1));
      for (const lit of [false, true]) {
        c.beginPath(); let pen = false;
        for (let x = 0; x <= w; x += 4) {
          const d = Math.abs(x - cutX);
          if (d < half || (lit && x > px)) { pen = false; continue; }
          const pinch = 0.32 + 0.68 * Math.pow(Math.sin((x / w) * Math.PI * 5), 2);
          const y = cy + Math.sin(x * 0.021 + ph + t * 0.5) * amp * pinch * (0.55 + 0.45 * Math.cos(ph * 2))
            + hurt.current * Math.exp(-Math.pow((d - half) / 26, 2)) * (Math.sin(k * 3 + t * 6) * 12 + (k - 6) * 3);
          pen ? c.lineTo(x, y) : c.moveTo(x, y); pen = true;
        }
        c.lineWidth = 1.1; c.globalAlpha = lit ? 0.85 : 0.3;
        c.strokeStyle = !lit ? "#9cc7c9" : bad ? "#f08bb3" : k % 2 ? "#f2b705" : "#ffe08a";
        if (!lit || flow.stage >= 0) c.stroke();
      }
    }
    c.globalAlpha = 1;
    if (flow.stage >= 0) {
      const r = 15 + glow.current * 5;
      if (glow.current > 0.05) { c.globalAlpha = 0.25 * glow.current; c.fillStyle = "#f2b705"; c.beginPath(); c.arc(px, cy, r + 13 + 3 * Math.sin(t * 5), 0, 7); c.fill(); c.globalAlpha = 1; }
      c.fillStyle = bad ? "#c2256a" : "#f2b705"; c.beginPath(); c.arc(px, cy, r, 0, 7); c.fill();
      c.fillStyle = bad ? "#fff" : "#0d3b45"; c.font = `700 ${r * 1.15}px "Anek Latin Variable", sans-serif`; c.textAlign = "center"; c.textBaseline = "middle";
      c.fillText("₹", px, cy + 1);
    }
  });
  return <canvas ref={ref} className="band" aria-hidden="true" />;
}
