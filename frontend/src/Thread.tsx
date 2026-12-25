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
