export const calm = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Throws small pieces out of an element: paper from the punch, or thumbs. They leave the page when they land. */
export function burst(from: Element, pieces: number, make: (i: number) => Element, { up = 90, spread = 120, fall = 160 } = {}) {
  if (calm()) return;
  const box = from.getBoundingClientRect();
  for (let i = 0; i < pieces; i++) {
    const el = make(i) as HTMLElement;
    el.setAttribute("aria-hidden", "true");
    el.classList.add("piece");
    el.style.left = `${box.left + box.width / 2}px`;
    el.style.top = `${box.top + box.height / 2}px`;
    document.body.append(el);
    const x = (Math.random() - 0.5) * 2 * spread;
    const y = -up * (0.5 + Math.random() * 0.7);
    const turn = (Math.random() - 0.5) * 540;
    el.animate(
      [
        { transform: "translate(-50%,-50%) scale(.4)", opacity: 1 },
        { transform: `translate(calc(-50% + ${x * 0.7}px), calc(-50% + ${y}px)) rotate(${turn * 0.5}deg) scale(1)`, opacity: 1, offset: 0.38, easing: "cubic-bezier(.4,0,.9,.6)" },
        { transform: `translate(calc(-50% + ${x}px), calc(-50% + ${y + fall}px)) rotate(${turn}deg) scale(.9)`, opacity: 0 },
      ],
      { duration: 900 + Math.random() * 500, easing: "cubic-bezier(.1,.7,.3,1)", fill: "forwards" },
    ).finished.finally(() => el.remove());
  }
}

const PAPER = ["#ffe394", "#ffbe7d", "#ff9277", "#ffb9cb", "#cbbbff", "#a9d2ff"];
export const paper = (i: number) => {
  const el = document.createElement("span");
  const size = 7 + Math.random() * 7;
  el.style.cssText = `width:${size}px;height:${size}px;border-radius:50%;background:${PAPER[i % PAPER.length]}`;
  return el;
};
export const buzz = (pattern: number | number[]) => navigator.vibrate?.(pattern);
