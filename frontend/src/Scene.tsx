import { useEffect, useRef, useState, type RefObject } from "react";

/* The 3D mark: three braided threads on an endless loop, with rupee coins circling it, over a moving engraved background.
   Plain WebGL2 and no library, so it adds a few kilobytes. */
const HEAD = "#version 300 es\nprecision highp float;";
const BG_V = `${HEAD}
in vec2 p; out vec2 v; void main(){ v=p; gl_Position=vec4(p,.9999,1.); }`;
const BG_F = `${HEAD}
in vec2 v; out vec4 o; uniform float t; uniform vec2 size; uniform vec2 glow; uniform float calm;
float ink(float h){ float w=max(fwidth(h),.0001), d=abs(fract(h)-.5); return smoothstep(1.3*w,.1*w,.5-d)*clamp(.42/w-.3,0.,1.); }
void main(){
  vec2 q=v*size/max(min(size.x,size.y),1.);
  float a=t*.12;
  float f=q.y*.9+.34*sin(q.x*1.5+a*2.1)+.2*sin(q.x*2.9-a*1.7+q.y*1.3);
  float g=q.y*.9-.34*sin(q.x*1.5-a*1.6+.8)+.17*sin(q.x*3.3+a*2.3-q.y);
  float fold=.5+.5*sin(f*3.1+g*2.2-a*2.);
  vec3 c=mix(vec3(.030,.150,.180),vec3(.050,.290,.325),fold*.75);
  float r=length((v-glow)*size/max(min(size.x,size.y),1.));
  c+=vec3(.05,.20,.21)*exp(-r*r*2.6)*calm+vec3(.20,.11,.01)*exp(-r*r*6.)*calm;
  float s=pow(.5+.5*sin(q.x*1.1+q.y*.7-a*4.),5.);
  c+=calm*ink(f*7.)*mix(vec3(.05,.17,.18),vec3(.50,.36,.05),s);
  c+=calm*ink(g*7.)*mix(vec3(.03,.12,.14),vec3(.34,.09,.20),s)*.8;
  c*=1.-.28*dot(v,v)*.5;
  o=vec4(c,1.);
}`;
const V = `${HEAD}
in vec3 p; in vec3 n; in vec4 k; out vec3 N; out vec3 P; out vec4 K;
uniform mat3 R; uniform mat3 S; uniform vec3 at; uniform vec2 f;
void main(){ N=R*S*n; P=R*(S*p+at); K=k; float w=9.-P.z; gl_Position=vec4(P.x*f.x,P.y*f.y,(w*17.-32.)/15.,w); }`;
const F = `${HEAD}
in vec3 N; in vec3 P; in vec4 K; out vec4 o; uniform sampler2D face; uniform mat3 R; uniform mat3 S; uniform float coin; uniform float t;
vec3 sky(vec3 r){
  vec3 c=mix(vec3(.02,.10,.13),vec3(.20,.42,.45),smoothstep(-.7,.8,r.y));
  c+=vec3(1.5,1.35,1.1)*smoothstep(.55,.95,dot(r,normalize(vec3(-.45,.8,.45))));
  c+=vec3(.55,.75,.8)*smoothstep(.75,.98,dot(r,normalize(vec3(.9,.15,.4))));
  c+=vec3(.5,.25,.05)*smoothstep(.7,1.,dot(r,normalize(vec3(-.3,-.9,.3))));
  return c;
}
void main(){
  vec3 n=normalize(N), e=normalize(vec3(0.,0.,9.)-P), base; float ao=1., gloss;
  if(coin>.5){
    base=vec3(1.,.74,.16); gloss=1.;
    if(K.w>.5){ vec2 u=K.xy*.5+.5; float d=1./128.;
      vec2 h=vec2(texture(face,u+vec2(d,0.)).r-texture(face,u-vec2(d,0.)).r, texture(face,u+vec2(0.,d)).r-texture(face,u-vec2(0.,d)).r);
      n=normalize(n-R*S*vec3(h*1.5,0.)*1.0); ao=.70+.42*texture(face,u).r; }
    else ao=.65+.35*sin(K.x*300.);
  } else {
    int id=int(K.z+.5);
    base=id==0?vec3(.97,.66,.05):id==1?vec3(.16,.66,.67):vec3(.86,.16,.46); gloss=.42;
    float ply=sin(6.28318*(K.x*67.+K.y*2.)); ao=mix(.30,1.,smoothstep(-.75,.55,K.w))*(.80+.20*ply);
  }
  vec3 l=normalize(vec3(-.45,.8,.65)); float dif=max(dot(n,l),0.), fr=pow(1.-max(dot(n,e),0.),4.);
  vec3 ref=sky(reflect(-e,n));
  vec3 c=base*(.24+.80*dif+.18*max(-n.y,0.))+ref*mix(base,vec3(1.),fr)*gloss;
  c+=vec3(1.,.95,.85)*pow(max(dot(n,normalize(l+e)),0.),coin>.5?70.:38.)*.55+vec3(.25,.55,.6)*fr*.45;
  if(coin>.5) c=c*1.25+base*.16; c*=ao; c=c/(1.+c*.22); o=vec4(pow(c,vec3(.92)),1.);
}`;

type Mesh = { p: number[]; n: number[]; k: number[]; i: number[] };
type V3 = [number, number, number];
const add = (a: V3, b: V3, s = 1): V3 => [a[0] + b[0] * s, a[1] + b[1] * s, a[2] + b[2] * s];
const cross = (a: V3, b: V3): V3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = (a: V3): V3 => { const l = Math.hypot(...a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
const loop = (t: number): V3 => [2.15 * Math.sin(t), 1.12 * Math.sin(2 * t), 0.52 * Math.cos(t)];
const strand = (t: number, s: number): [V3, V3] => {
  const c = loop(t), T = unit(add(loop(t + 1e-3), loop(t - 1e-3), -1)), d = T[2], A = unit(add([0, 0, 1], T, -d)), B = cross(T, A), w = 9 * t + (s * 2 * Math.PI) / 3;
  const out: V3 = [0, 1, 2].map((i) => A[i] * Math.cos(w) + B[i] * Math.sin(w)) as V3;
  return [add(c, out, 0.2), out];
};
function rope(steps: number, sides: number): Mesh {
  const m: Mesh = { p: [], n: [], k: [], i: [] };
  for (let s = 0; s < 3; s++) {
    const from = m.p.length / 3;
    for (let a = 0; a <= steps; a++) {
      const t = (a / steps) * 2 * Math.PI, [c, out] = strand(t, s), T = unit(add(strand(t + 1e-3, s)[0], strand(t - 1e-3, s)[0], -1)), B = unit(cross(T, out)), A = cross(B, T);
      for (let b = 0; b <= sides; b++) {
        const w = (b / sides) * 2 * Math.PI, n: V3 = [0, 1, 2].map((i) => A[i] * Math.cos(w) + B[i] * Math.sin(w)) as V3;
        m.p.push(...add(c, n, 0.185)); m.n.push(...n); m.k.push(a / steps, b / sides, s, Math.cos(w));
        if (a < steps && b < sides) { const q = from + a * (sides + 1) + b, r = q + sides + 1; m.i.push(q, r, q + 1, q + 1, r, r + 1); }
      }
    }
  }
  return m;
}
function coin(sides: number): Mesh {
  const m: Mesh = { p: [], n: [], k: [], i: [] }, R = 0.4, H = 0.05;
  for (const z of [1, -1]) {
    const c = m.p.length / 3; m.p.push(0, 0, z * H); m.n.push(0, 0, z); m.k.push(0, 0, 0, 1);
    for (let a = 0; a <= sides; a++) { const w = (a / sides) * 2 * Math.PI, x = Math.cos(w), y = Math.sin(w); m.p.push(x * R, y * R, z * H); m.n.push(0, 0, z); m.k.push(x * z, y, 0, 1); if (a < sides) m.i.push(c, c + 1 + a, c + 2 + a); }
  }
  const e = m.p.length / 3;
  for (let a = 0; a <= sides; a++) { const w = (a / sides) * 2 * Math.PI, x = Math.cos(w), y = Math.sin(w); for (const z of [1, -1]) { m.p.push(x * R, y * R, z * H); m.n.push(x, y, 0); m.k.push(a / sides, 0, 0, 0); } if (a < sides) { const q = e + a * 2; m.i.push(q, q + 1, q + 2, q + 1, q + 3, q + 2); } }
  return m;
}
function rupee() {
  const c = document.createElement("canvas"); c.width = c.height = 256; const x = c.getContext("2d")!;
  x.fillStyle = "#555"; x.fillRect(0, 0, 256, 256); x.filter = "blur(1.5px)"; x.strokeStyle = "#fff"; x.lineWidth = 15; x.lineCap = "round"; x.lineJoin = "round";
  x.beginPath(); x.arc(128, 128, 117, 0, 7); x.stroke();
  x.beginPath(); x.moveTo(88, 72); x.lineTo(170, 72); x.moveTo(88, 103); x.lineTo(170, 103); x.moveTo(88, 72); x.lineTo(112, 72); x.bezierCurveTo(158, 72, 158, 134, 112, 134); x.lineTo(90, 134); x.lineTo(148, 192); x.stroke();
  for (let a = 0; a < 40; a++) { const w = (a / 40) * 2 * Math.PI; x.beginPath(); x.arc(128 + 97 * Math.cos(w), 128 + 97 * Math.sin(w), 2.6, 0, 7); x.fillStyle = "#fff"; x.fill(); }
  return c;
}
const turn = (y: number, x: number, z = 0) => {
  const [a, b, c, d, e, f] = [Math.cos(y), Math.sin(y), Math.cos(x), Math.sin(x), Math.cos(z), Math.sin(z)];
  return new Float32Array([a * e + b * d * f, c * f, -b * e + a * d * f, -a * f + b * d * e, c * e, b * f + a * d * e, b * c, -d, a * c]);
};

type Opts = { back: boolean; mark?: HTMLElement | null; small: boolean; still: boolean };
type Live = { stop: () => void; kick: () => void };
function start(cv: HTMLCanvasElement, o: Opts): Live | null {
  const gl = cv.getContext("webgl2", { alpha: !o.back, antialias: true, powerPreference: "low-power" }); if (!gl) return null;
  const prog = (v: string, f: string, names: string[]) => {
    const p = gl.createProgram()!;
    for (const [type, src] of [[gl.VERTEX_SHADER, v], [gl.FRAGMENT_SHADER, f]] as [number, string][]) { const s = gl.createShader(type)!; gl.shaderSource(s, src); gl.compileShader(s); gl.attachShader(p, s); }
    names.forEach((n, i) => gl.bindAttribLocation(p, i, n)); gl.linkProgram(p);
    return gl.getProgramParameter(p, gl.LINK_STATUS) ? { p, u: (n: string) => gl.getUniformLocation(p, n) } : null;
  };
  const buffers = (sets: [number[], number][], index?: number[]) => {
    const va = gl.createVertexArray(); gl.bindVertexArray(va);
    sets.forEach(([d, n], i) => { gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(d), gl.STATIC_DRAW); gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, n, gl.FLOAT, false, 0, 0); });
    if (index) { gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint32Array(index), gl.STATIC_DRAW); }
    gl.bindVertexArray(null); return { va, count: index?.length ?? 0 };
  };
  const solid = (m: Mesh) => buffers([[m.p, 3], [m.n, 3], [m.k, 4]], m.i);
  const bg = o.back ? prog(BG_V, BG_F, ["p"]) : null, ob = o.mark ? prog(V, F, ["p", "n", "k"]) : null;
  if ((o.back && !bg) || (o.mark && !ob)) return null;
  const sheet = bg && buffers([[[-1, -1, 3, -1, -1, 3], 2]]), knot = ob && solid(o.small ? rope(220, 8) : rope(420, 14)), gold = ob && !o.small && solid(coin(56));
  if (gold) { gl.bindTexture(gl.TEXTURE_2D, gl.createTexture()); gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, rupee()); gl.generateMipmap(gl.TEXTURE_2D); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR); }
  let sharp = Math.min(devicePixelRatio || 1, o.back ? 1.6 : 2.5), raf = 0, last = 0, t = 4, seen = true, slow = 0, frames = 0, yaw = 0, pitch = 0, spin = 0, held = false, px = 0, py = 0, lean = 0;
  const draw = () => {
    const box = cv.getBoundingClientRect(), W = Math.max(1, Math.round(box.width * sharp)), H = Math.max(1, Math.round(box.height * sharp));
    if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
    const m = o.mark?.getBoundingClientRect(); gl.viewport(0, 0, W, H); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    if (bg && sheet) {
      gl.disable(gl.DEPTH_TEST); gl.useProgram(bg.p); gl.uniform1f(bg.u("t"), t); gl.uniform2f(bg.u("size"), W, H); gl.uniform1f(bg.u("calm"), o.mark ? 0.85 : 0.3);
      gl.uniform2f(bg.u("glow"), m ? ((m.left + m.width / 2 - box.left) / box.width) * 2 - 1 : 0.4, m ? 1 - ((m.top + m.height / 2 - box.top) / box.height) * 2 : 0.2);
      gl.bindVertexArray(sheet.va); gl.drawArrays(gl.TRIANGLES, 0, 3);
    }
    if (ob && knot && m && m.width > 2 && m.height > 2) {
      const f = 9 * Math.min(m.width / m.height / (gold ? 3.05 : 2.75), 1 / (gold ? 2.0 : 1.6));
      gl.viewport(Math.round((m.left - box.left) * sharp), Math.round((box.bottom - m.bottom) * sharp), Math.round(m.width * sharp), Math.round(m.height * sharp));
      gl.enable(gl.DEPTH_TEST); gl.useProgram(ob.p); gl.uniform1f(ob.u("t"), t); gl.uniform2f(ob.u("f"), (f * m.height) / m.width, f);
      gl.uniformMatrix3fv(ob.u("R"), false, turn(yaw + Math.sin(t * 0.55) * 0.55, pitch + 0.16 + Math.sin(t * 0.4) * 0.14, Math.sin(t * 0.33) * 0.05));
      gl.uniformMatrix3fv(ob.u("S"), false, turn(0, 0)); gl.uniform3f(ob.u("at"), 0, 0, 0); gl.uniform1f(ob.u("coin"), 0);
      gl.bindVertexArray(knot.va); gl.drawElements(gl.TRIANGLES, knot.count, gl.UNSIGNED_INT, 0);
      if (gold) { gl.uniform1f(ob.u("coin"), 1); gl.bindVertexArray(gold.va);
        for (let i = 0; i < 3; i++) { const w = t * 0.42 + (i * 2 * Math.PI) / 3; gl.uniform3f(ob.u("at"), 2.35 * Math.cos(w), 1.05 * Math.sin(w * 2 + 1.57) * 0.95, 1.35 * Math.sin(w + 0.6)); gl.uniformMatrix3fv(ob.u("S"), false, turn(Math.sin(t * 0.9 + i * 2) * 0.9, 0.2 * Math.sin(t + i), 0.25 * Math.sin(t * 0.7 + i))); gl.drawElements(gl.TRIANGLES, gold.count, gl.UNSIGNED_INT, 0); } }
    }
    gl.bindVertexArray(null);
  };
  const tick = (now: number) => {
    raf = 0; const dt = last ? Math.min(now - last, 60) : 16; last = now; t += dt / 1000;
    if (!held) { yaw += spin * (dt / 1000); spin *= Math.exp(-dt / 700); const home = Math.round(yaw / (2 * Math.PI)) * 2 * Math.PI + lean; if (Math.abs(spin) < 1.5) yaw += (home - yaw) * (1 - Math.exp(-dt / 500)); pitch *= Math.exp(-dt / 600); }
    draw();
    // A phone that cannot keep up gets a softer picture, never a slow page.
    if (++frames > 8) slow += dt; if (frames === 40) { if (slow / 32 > 26 && sharp > 0.6) sharp = Math.max(0.6, sharp * 0.7); frames = 8; slow = 0; }
    wake();
  };
  const wake = () => { if (!raf && seen && !document.hidden && !o.still) raf = requestAnimationFrame(tick); };
  const rest = () => { cancelAnimationFrame(raf); raf = 0; last = 0; if (!document.hidden) wake(); };
  const io = new IntersectionObserver(([e]) => { seen = e.isIntersecting; rest(); if (!seen) { cancelAnimationFrame(raf); raf = 0; } }); io.observe(cv);
  const ro = new ResizeObserver(() => { if (o.still) draw(); }); ro.observe(cv); if (o.mark) ro.observe(o.mark);
  const down = (e: PointerEvent) => { held = true; px = e.clientX; py = e.clientY; spin = 0; };
  const move = (e: PointerEvent) => { if (held) { const d = (e.clientX - px) * 0.012; yaw += d; spin = d * 45; pitch = Math.max(-1.1, Math.min(1.1, pitch + (e.clientY - py) * 0.01)); px = e.clientX; py = e.clientY; if (o.still) draw(); } else if (e.pointerType === "mouse") lean = (e.clientX / innerWidth - 0.5) * 0.7; };
  const up = () => { held = false; };
  document.addEventListener("visibilitychange", rest); if (!o.small && o.mark) { o.mark.addEventListener("pointerdown", down); addEventListener("pointermove", move); addEventListener("pointerup", up); addEventListener("pointercancel", up); }
  const lost = (e: Event) => { e.preventDefault(); cancelAnimationFrame(raf); raf = 0; o.still = true; cv.dispatchEvent(new Event("gone")); }; cv.addEventListener("webglcontextlost", lost);
  draw(); wake();
  return { kick: () => { spin += 9; }, stop: () => { cv.removeEventListener("webglcontextlost", lost); cancelAnimationFrame(raf); seen = false; io.disconnect(); ro.disconnect(); document.removeEventListener("visibilitychange", rest); o.mark?.removeEventListener("pointerdown", down); removeEventListener("pointermove", move); removeEventListener("pointerup", up); removeEventListener("pointercancel", up); gl.getExtension("WEBGL_lose_context")?.loseContext(); } };
}

const Flat = () => <svg className="flatmark" viewBox="-4 -4 128 68" aria-hidden="true"><path d="M0 30C20 0 40 0 60 30S100 60 120 30" /><path d="M0 30C20 60 40 60 60 30S100 0 120 30" /></svg>;
/* Phones drop 3D pictures when you switch to another app. Come back with a new canvas, and use the flat logo only if that keeps failing. */
function useScene(opts: () => Omit<Opts, "still"> | null) {
  const cv = useRef<HTMLCanvasElement>(null), live = useRef<Live | null>(null), [turnNo, setTurn] = useState(0), [flat, setFlat] = useState(false), quick = useRef(0);
  useEffect(() => {
    const c = cv.current, o = opts(); if (!c || !o) return;
    const born = Date.now(); let wait = 0;
    const again = () => { if (document.hidden) return; document.removeEventListener("visibilitychange", again); wait = window.setTimeout(() => setTurn((n) => n + 1), 250); };
    const gone = () => { if (Date.now() - born < 3000 && ++quick.current > 3) { setFlat(true); return; } document.addEventListener("visibilitychange", again); again(); };
    c.addEventListener("gone", gone);
    live.current = start(c, { ...o, still: matchMedia("(prefers-reduced-motion: reduce)").matches }); if (!live.current) setFlat(true);
    return () => { clearTimeout(wait); document.removeEventListener("visibilitychange", again); c.removeEventListener("gone", gone); live.current?.stop(); live.current = null; };
  }, [turnNo]);
  return { cv, live, flat, turnNo };
}
/** Moving background. Give it `mark` (an element placed over it) and the 3D logo is drawn there. `kick` spins the logo each time it changes. */
export function Backdrop({ mark, kick = 0 }: { mark?: RefObject<HTMLElement | null>; kick?: number }) {
  const { cv, live, flat, turnNo } = useScene(() => ({ back: true, mark: mark?.current, small: false }));
  useEffect(() => { if (kick) live.current?.kick(); }, [kick]);
  return flat ? (mark ? <div className="flatwrap"><Flat /></div> : null) : <canvas key={turnNo} ref={cv} className="backdrop" aria-hidden="true" />;
}
/** The small 3D logo beside the name. */
export function Mark() {
  const { cv, flat, turnNo } = useScene(() => ({ back: false, mark: cv.current, small: true }));
  return <span className="mark" aria-hidden="true">{flat ? <Flat /> : <canvas key={turnNo} ref={cv} />}</span>;
}
