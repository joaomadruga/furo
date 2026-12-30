"use client";

import { useEffect, useRef } from "react";
import styles from "@/app/landing.module.css";
import { createLight, WAVES, type LightName } from "@/lib/light";
import { LETTER, LOOKS, outlines, type Look, type Shape } from "@/lib/peek";
import { feel, stage } from "@/lib/stage";

const clamp = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const smooth = (a: number, b: number, x: number) => { const t = clamp((x - a) / (b - a)); return t * t * (3 - 2 * t); };
type Spring = { x: number; v: number };
const spring = (x = 0): Spring => ({ x, v: 0 });
/** `bounce` 0 settles without passing the target. Steps of 1/120 s keep it stable on slow frames. */
function follow(s: Spring, target: number, speed: number, dt: number, bounce = 0) {
  const n = Math.max(1, Math.ceil(dt * 120)), h = dt / n;
  for (let i = 0; i < n; i++) { s.v += (speed * speed * (target - s.x) - 2 * speed * (1 - bounce) * s.v) * h; s.x += s.v * h; }
  return s.x;
}

const BURST = 750; // ms until the light leaves the hole
const EYE = { x: 2, y: -3, gap: 12.5 };

/** The light and the black shape, the same from the first second to the footer. Each section says where the shape sits
 *  (`data-anchor`); between two places it travels on a spring, and inside one it scrolls exactly with the page. */
export function Stage({ photos }: { photos: string[] }) {
  const canvas = useRef<HTMLCanvasElement>(null), svg = useRef<SVGSVGElement>(null);

  useEffect(() => {
    const root = document.querySelector<HTMLElement>("[data-stage]")!, q = <T extends Element>(s: string) => svg.current!.querySelector<T>(s)!;
    const actor = q<SVGGElement>("#actor"), ink = q<SVGPathElement>("#ink"), cut = q<SVGPathElement>("#cut path"), view = q<SVGGElement>("#view");
    const eyes = [...svg.current!.querySelectorAll<SVGPathElement>(".eye")], dots = [...svg.current!.querySelectorAll("circle")], images = [...svg.current!.querySelectorAll("image")];
    const scenes = [...root.querySelectorAll<HTMLElement>("[data-scene]")].map((el) => ({ el, name: el.dataset.scene!, anchor: el.querySelector<HTMLElement>("[data-anchor]")! }));
    const intro = root.querySelector<HTMLElement>("[data-intro] [data-anchor]")!;
    const outline = outlines(), light = createLight(canvas.current!), calm = matchMedia("(prefers-reduced-motion: reduce)");
    if (light) canvas.current!.dataset.on = "";
    root.dataset.live = "";

    const shape = { peek: spring(0), hole: spring(1), window: spring(0), dot: spring(0) }, off = { x: spring(), y: spring(), s: spring() };
    const gaze = { x: spring(), y: spring() }, squash = spring(), look: number[] = [...LOOKS.open], waves = new Float32Array(WAVES);
    const pointer = { x: 0, y: 0, at: -1e9 }, wander = { x: 0, y: 0, next: 0 };
    let start = 0, last = 0, key = "", px = 0, py = 0, ps = 1, blink = -1, nextBlink = 0, shake = 1, pulse = 0, sun = 1, frame = 0, story = -1, check = "", woke = false;
    let skip = calm.matches || scrollY > 50;
    const moved = (e: PointerEvent) => { if (e.pointerType === "mouse") { pointer.x = e.clientX; pointer.y = e.clientY; pointer.at = performance.now(); } };
    addEventListener("pointermove", moved, { passive: true });

    function tick(t: number) {
      frame = requestAnimationFrame(tick);
      if (!start) { start = last = t; nextBlink = t + 2600; }
      const dt = Math.min(.05, (t - last) / 1000), still = calm.matches, vh = innerHeight; last = t;
      const age = skip ? 1e6 : t - start;

      // ── where we are ──
      const current = scenes.findLast((s) => s.el.getBoundingClientRect().top < vh * .5) ?? scenes[0], box = current.el.getBoundingClientRect();
      const p = clamp(-box.top / Math.max(1, box.height - vh)), waiting = age < BURST + 260;
      const scene = waiting ? "intro" : current.name;
      const place = (waiting ? intro : current.anchor).getBoundingClientRect();
      const ax = place.left + place.width / 2, ay = place.top + place.height / 2, as = place.width / 100;

      // ── what the shape does there ──
      const want: Shape = { peek: 1, hole: 0, window: 0, dot: 0 };
      let mood: Look = "open", glow: LightName = "first", rising = 1;
      if (scene === "intro") { want.peek = 0; want.hole = age < BURST ? 1 : 0; }
      else if (scene === "hero") {
        const step = stage.step;
        if (step === "phone") rising = .3 + .7 * stage.sun;
        if (step === "recording") { want.hole = .34 + .62 * stage.level; want.window = .5 * stage.level; }
        if (step === "thinking") want.dot = 1;
        if (step === "review" || step === "write" || step === "done") glow = "clear";
        if (step === "done") mood = "happy";
      } else if (scene === "news") {
        const at = p * photos.length, i = Math.min(photos.length - 1, Math.floor(at)), f = at - i;
        const open = smooth(0, .2, f) * (i === photos.length - 1 ? 1 : 1 - smooth(.84, 1, f));
        want.hole = open; want.window = smooth(0, .6, open);
        glow = (["reef", "moon", "dunes"] as const)[i];
        if (i !== story) { story = i; root.dataset.story = String(i); images.forEach((el, k) => el.setAttribute("opacity", k === i ? "1" : "0")); }
      } else if (scene === "check") {
        const phase = p < .3 ? "message" : p < .58 ? "thinking" : "verdict";
        glow = "overcast"; want.dot = phase === "thinking" ? 1 : 0;
        if (phase !== check) {
          if (phase === "thinking" && check === "message") squash.v += 3;
          if (phase === "verdict") { shake = 0; feel("tight", 800); }
          check = phase; root.dataset.check = phase;
        }
        if (phase === "verdict") mood = "calm";
      } else if (scene === "end") {
        const beat = (t % 6400) / 1000, awake = !still && beat > 1.9 && beat < 4.6;
        want.peek = 0; want.hole = awake ? 0 : 1;
      }
      if (root.dataset.at !== scene) root.dataset.at = scene;
      if (stage.mood && t < stage.mood.until) mood = stage.mood.look;

      // ── travel: the distance to the new place shrinks to zero, so scrolling never lags ──
      const now = `${scene}/${scene === "hero" ? stage.step : ""}`;
      if (now !== key) { if (key && !still) { off.x.x = px - ax; off.y.x = py - ay; off.s.x = Math.log(ps / as); } key = now; }
      const far = Math.hypot(off.x.x, off.y.x) > vh * .4 ? 7 : 9;
      px = ax + follow(off.x, 0, far, dt, .12); py = ay + follow(off.y, 0, far, dt, .12); ps = as * Math.exp(follow(off.s, 0, 9, dt, .18));
      stage.x = px; stage.y = py;

      const s: Shape = { peek: 0, hole: 0, window: 0, dot: 0 };
      for (const k of ["peek", "hole", "window", "dot"] as const) {
        const speed = k === "hole" ? (scene === "end" || scene === "intro" ? 26 : 16) : k === "dot" ? 13 : k === "peek" ? 11 : 15;
        s[k] = clamp(still ? (shape[k].x = want[k]) : follow(shape[k], want[k], speed, dt), 0, k === "hole" ? 1.02 : 1);
      }
      const d = outline(s), open = s.hole > .985 && s.window > .985;
      ink.setAttribute("d", d.body); ink.setAttribute("opacity", open ? "0" : "1"); cut.setAttribute("d", d.hole || "M0 0");
      view.setAttribute("display", scene === "news" && d.hole ? "inline" : "none");

      // ── body language ──
      if (stage.push) { squash.v += stage.push * 3.4; pulse = Math.max(pulse, stage.push * .55); stage.push = 0; }
      if (stage.shake) { stage.shake = 0; shake = 0; }
      shake = Math.min(1, shake + dt / .5); pulse *= Math.exp(-dt * 7);
      const wobble = still ? 0 : Math.sin(shake * Math.PI * 5) * (1 - shake) * 7, q0 = still ? 0 : follow(squash, 0, 17, dt, .62);
      const breath = still ? 0 : Math.sin(t / 900) * .008, loud = still ? 0 : stage.level * .07, bob = (i: number) => (still ? 0 : -Math.max(0, Math.sin(t / 150 - i * .9)) * 9 * s.dot);
      actor.setAttribute("transform", `translate(${px + wobble * ps} ${py + bob(1) * ps}) scale(${ps * (1 + q0 * .5 + loud - breath)} ${ps * (1 - q0 * .5 + loud + breath)})`);
      dots.forEach((el, i) => { const side = i ? 1 : -1; el.setAttribute("transform", `translate(${side * 30 * s.dot} ${bob(i * 2) - bob(1)}) scale(${smooth(.35, 1, s.dot)})`); });

      // ── eyes ──
      let gx = 0, gy = 0;
      const target = stage.watching?.isConnected && scene === "hero" ? stage.watching.getBoundingClientRect() : null;
      if (target) { gx = target.left + target.width * (.15 + .6 * stage.sun) - px; gy = target.top + target.height / 2 - py; }
      else if (t - pointer.at < 3000) { gx = pointer.x - px; gy = pointer.y - py; }
      else {
        if (t > wander.next) { const rest = Math.random() < .45; wander.x = rest ? 0 : (Math.random() - .5) * 420; wander.y = rest ? 0 : (Math.random() - .5) * 260; wander.next = t + 1200 + Math.random() * 1900; }
        gx = still ? 0 : wander.x; gy = still ? 0 : wander.y;
      }
      const reach = Math.hypot(gx, gy) + 160, lx = follow(gaze.x, (gx / reach) * 10, 12, dt), ly = follow(gaze.y, (gy / reach) * 9, 12, dt);
      if (t > nextBlink) { blink = 0; nextBlink = t + (Math.random() < .2 ? 320 : 2200 + Math.random() * 3200); }
      if (blink >= 0) { blink += dt / .24; if (blink > 1) blink = -1; }
      const lid = (blink < 0 || still ? 1 : Math.abs(blink * 2 - 1) ** 1.6 * .92 + .08) * smooth(.12, 0, s.hole) * smooth(.3, .05, s.dot);
      LOOKS[mood].forEach((v, i) => { look[i] += (v - look[i]) * (1 - Math.exp(-dt * 16)); });
      eyes.forEach((el, i) => {
        const side = i ? 1 : -1, narrow = 1 - Math.max(0, side * lx) * .022, flip = side;
        const [a, b, c, e, f, g, h, k, w] = look;
        el.setAttribute("d", `M${a} ${b}C${c} ${e} ${f} ${g} ${h} ${k}`); el.setAttribute("stroke-width", String(w));
        el.setAttribute("transform", `translate(${EYE.x + side * EYE.gap * (1 - Math.abs(lx) * .008) + lx} ${EYE.y + ly}) scale(${narrow * flip} ${lid})`);
        el.setAttribute("display", lid < .03 ? "none" : "inline");
      });

      // ── light ──
      const target0 = Math.min(1, Math.max(stage.level * 1.15, pulse));
      for (let i = WAVES - 1; i > 0; i--) waves[i] += (waves[i - 1] - waves[i]) * Math.min(1, dt * 34);
      waves[0] = still ? 0 : target0;
      sun += (rising - sun) * (1 - Math.exp(-dt * 3.2));
      const full = Math.hypot(innerWidth, vh) * 1.5, seed = 40 * ps, b = clamp((age - BURST) / 1000), ease = 1 - (1 - b) ** 2.2;
      if (!woke && b > .75) { woke = true; if (!skip) squash.v += 1.6; }
      light?.(glow, { x: px, y: py, radius: 45 * ps, reveal: b >= 1 ? 1e5 : seed * (full / seed) ** ease, sun, glow: smooth(.2, 1, b) * smooth(1, .2, s.hole * (scene === "end" ? 1 : 0)), waves }, t / 1000, dt);
    }
    frame = requestAnimationFrame(tick);
    return () => { cancelAnimationFrame(frame); removeEventListener("pointermove", moved); };
  }, [photos.length]);

  return (
    <>
      <canvas ref={canvas} className={styles.light} aria-hidden="true" />
      <svg ref={svg} className={styles.actor} aria-hidden="true">
        <defs><clipPath id="cut"><path /></clipPath></defs>
        <g id="actor">
          <g id="view" clipPath="url(#cut)" display="none">
            {photos.map((src, i) => <image key={src} href={src} x={-48} y={-50} width={100} height={106} preserveAspectRatio="xMidYMid slice" opacity={i ? 0 : 1} />)}
          </g>
          <path id="ink" d={LETTER} fillRule="evenodd" opacity={0} />
          <circle r={11} transform="scale(0)" /><circle r={11} transform="scale(0)" />
          <path className="eye" /><path className="eye" />
        </g>
      </svg>
    </>
  );
}
