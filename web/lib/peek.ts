/** The black shape. One outline that goes from the o of the logo to Peek, with a hole that opens and closes. Units: 100 = its width. */
export const LETTER = "M-39.51 40.96C-39.74 42.23 -38.78 43.46 -37.49 43.54C-36.29 43.63 -31.76 42.29 -30.56 41.94C-28.39 41.30 -26.24 40.61 -24.04 40.06C-18.63 38.71 -18.47 39.80 -13.45 41.30C-10.67 42.12 -7.81 42.66 -4.92 42.95C15.64 45.08 34.31 36.99 41.42 16.58C42.97 12.12 43.76 7.51 44.17 2.83C44.36 0.53 44.42 -1.82 44.33 -4.13C43.94 -15.08 41.19 -25.35 33.20 -33.27C23.68 -42.72 10.30 -44.86 -2.58 -43.68C-7.50 -43.22 -12.55 -42.00 -17.02 -39.90C-19.93 -38.54 -22.69 -36.95 -25.20 -34.95C-37.54 -25.14 -41.18 -8.94 -40.06 6.14C-39.84 9.12 -39.39 12.10 -38.64 15.01C-37.74 18.47 -36.58 20.72 -36.56 24.45C-36.53 28.44 -37.34 32.34 -38.30 36.19C-38.70 37.77 -39.22 39.36 -39.51 40.96Z";
const HOLE = "M3.76 30.62C-15.06 30.60 -20.18 14.17 -20.44 -1.83C-20.66 -15.66 -17.71 -30.12 -1.41 -31.49C2.15 -31.79 5.82 -31.49 9.21 -30.33C21.71 -26.03 24.31 -11.62 24.45 -0.02C24.54 8.13 23.79 18.86 17.98 25.20C14.34 29.18 9.00 30.62 3.76 30.62Z";
/** The o as the server draws it, before the animation takes over. */
export const LETTER_O = LETTER + HOLE;
const PEEK = "M-37.31 17.87C-36.80 19.37 -36.47 20.92 -36.21 22.48C-35.47 26.98 -35.66 31.44 -36.79 35.86C-37.29 37.81 -38.18 39.87 -38.29 41.88C-38.35 42.98 -38.09 44.11 -37.32 44.92C-36.54 45.73 -35.42 46.05 -34.32 46.04C-32.76 46.03 -31.20 45.52 -29.70 45.13C-28.41 44.80 -27.12 44.47 -25.82 44.16C-22.49 43.37 -19.13 42.71 -15.75 42.20C-11.38 41.55 -6.97 41.14 -2.55 41.02C1.77 40.89 5.86 41.06 10.18 40.45C28.77 37.80 42.05 24.65 44.52 5.99C45.82 -3.77 44.71 -14.45 40.07 -23.22C34.54 -33.67 24.63 -40.55 13.14 -42.93C9.13 -43.76 5.04 -44.03 0.95 -43.97C-6.73 -43.86 -14.39 -42.28 -21.14 -38.50C-34.63 -30.94 -40.78 -17.46 -40.98 -2.40C-41.02 1.26 -40.79 4.94 -40.11 8.55C-39.74 10.51 -39.23 12.45 -38.59 14.35C-38.19 15.53 -37.72 16.69 -37.31 17.87Z";

type Points = Float32Array;
const N = 144, HALF = N / 2;

/** Points along the outline. The tail and the top always fall on the same indexes, so one outline turns into the other without twisting. */
function sample(d: string): Points {
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", d);
  const length = path.getTotalLength(), fine = Array.from({ length: 720 }, (_, i) => path.getPointAtLength((length * i) / 720));
  const area = fine.reduce((sum, p, i) => { const q = fine[(i + 1) % 720]; return sum + p.x * q.y - q.x * p.y; }, 0);
  if (area < 0) fine.reverse();
  const best = (score: (p: DOMPoint) => number) => fine.reduce((b, p, i) => (score(p) > score(fine[b]) ? i : b), 0);
  const tail = best((p) => p.y - p.x), top = best((p) => -p.y), up = (top - tail + 720) % 720;
  const out = new Float32Array(N * 2);
  for (let i = 0; i < N; i++) {
    const p = fine[Math.round(tail + (i < HALF ? (up * i) / HALF : up + ((720 - up) * (i - HALF)) / HALF)) % 720];
    out[i * 2] = p.x; out[i * 2 + 1] = p.y;
  }
  return out;
}

const r = (n: number) => Math.round(n * 100) / 100;
function draw(p: Points): string {
  let d = `M${r((p[N * 2 - 2] + p[0]) / 2)} ${r((p[N * 2 - 1] + p[1]) / 2)}`;
  for (let i = 0; i < N; i++) { const j = ((i + 1) % N) * 2; d += `Q${r(p[i * 2])} ${r(p[i * 2 + 1])} ${r((p[i * 2] + p[j]) / 2)} ${r((p[i * 2 + 1] + p[j + 1]) / 2)}`; }
  return d + "Z";
}

export type Shape = {
  /** 0 is the o of the logo, 1 is Peek. */ peek: number;
  /** 0 closed, 1 open. */ hole: number;
  /** The hole goes from an oval, 0, to the whole outline, 1, where a photo fits. */ window: number;
  /** 1 is the dot of someone typing. */ dot: number;
};

export function outlines() {
  const letter = sample(LETTER), oval = sample(HOLE), peek = sample(PEEK), body = new Float32Array(N * 2), hole = new Float32Array(N * 2);
  const circle = Float32Array.from({ length: N * 2 }, (_, k) => { const p = Math.floor(k / 2), a = Math.atan2(peek[p * 2 + 1], peek[p * 2]); return 11 * (k % 2 ? Math.sin(a) : Math.cos(a)); });
  return (s: Shape) => {
    const open = Math.max(0, (s.hole - .06) / .94); // the last speck would show between the eyes
    for (let k = 0; k < N * 2; k++) {
      const outer = letter[k] + (peek[k] - letter[k]) * s.peek, centre = k % 2 ? -0.4 : 1.9;
      body[k] = outer + (circle[k] - outer) * s.dot;
      hole[k] = centre + (oval[k] + (outer - oval[k]) * s.window - centre) * open;
    }
    const cut = open > .01 ? draw(hole) : "";
    return { body: draw(body) + cut, hole: cut };
  };
}

/** Four points of a curve and its thickness. Only length and curve do the acting. */
export const LOOKS = {
  open: [0, -6.75, 0, -2.25, 0, 2.25, 0, 6.75, 10.5],
  wide: [0, -10.2, 0, -3.4, 0, 3.4, 0, 10.2, 10.5],
  happy: [-6.8, 3.4, -4, -5.5, 4, -5.5, 6.8, 3.4, 8],
  calm: [-7, -.5, -2.7, 2.2, 2.7, 2.2, 7, -.5, 8.2],
  tight: [2.4, -6.75, -2.6, -2.25, -2.6, 2.25, 2.4, 6.75, 8.6],
} as const;
export type Look = keyof typeof LOOKS;
