/** The light of the page: soft colours mixed in OKLab, as in the brand's src/light.py, with fine grain on top.
 *  It always comes out of a hole. `reveal` is how far it has got from there, and a voice travels through it as waves. */
type Source = [x: number, y: number, rx: number, ry: number, colour: string, strength: number];
export type LightName = "first" | "clear" | "blossom" | "overcast" | "reef" | "moon" | "dunes";

const SKY = "#A9D2FF", AIR = "#F8F9FC", BUTTER = "#FFE394", APRICOT = "#FFBE7D", CORAL = "#FF9277", BLUSH = "#FFB9CB", LILAC = "#CBBBFF", MINT = "#BFECD6", MIST = "#DCE3EC", FOG = "#EEF1F5";
const NONE: Source = [0.5, 0.5, 1, 1, AIR, 0];
/** Six sources each. The last three lights take their colours from the photos of the edition. */
const LIGHTS: Record<LightName, [base: string, sources: Source[]]> = {
  first: [SKY, [[.5, 1.08, 1.1, .34, CORAL, 9], [.5, .8, 1.2, .19, APRICOT, 6], [.5, .55, 1.2, .2, BUTTER, 4.5], [.35, .32, .9, .17, AIR, 2.2], [.15, 0, .8, .34, SKY, 5], [1, .05, .55, .34, LILAC, 4]]],
  clear: [SKY, [[.95, 1, .7, .42, BUTTER, 7], [.05, .8, .7, .42, MINT, 6], [.15, .05, .8, .42, SKY, 5], [.75, .42, .5, .3, AIR, 4], NONE, NONE]],
  blossom: [BLUSH, [[.05, .05, .8, .5, LILAC, 6], [.95, 1, .8, .45, APRICOT, 6], [.05, .95, .6, .4, BLUSH, 4], [.8, .3, .5, .3, AIR, 3.5], NONE, NONE]],
  overcast: [FOG, [[.2, .1, .8, .5, MIST, 2], [.9, .9, .7, .5, AIR, 2], NONE, NONE, NONE, NONE]],
  reef: ["#D9F3F7", [[.9, .05, .8, .5, "#A5E6F4", 5], [.05, .1, .7, .45, "#E3F8F6", 4], [.1, .95, .8, .5, "#FFC7A8", 5], [.95, .95, .7, .5, "#FFE3C2", 5], NONE, NONE]],
  moon: ["#E3E8F1", [[.9, .1, .8, .5, "#BDD5F7", 5], [.1, .05, .7, .5, "#EEF1F7", 4], [.1, .95, .8, .5, "#D9D3D1", 5], [.9, .95, .7, .5, "#CFCBE0", 4], NONE, NONE]],
  dunes: ["#F6EEDF", [[.5, 0, 1.1, .4, "#A9DAFA", 6], [.1, .55, .8, .4, "#FBF3E4", 4], [.1, 1, .8, .45, "#F6DDB6", 5], [.95, .9, .7, .5, "#B4E0D3", 5], NONE, NONE]],
};

const linear = (c: number) => (c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4);
function lab(hex: string): [number, number, number] {
  const [r, g, b] = [1, 3, 5].map((i) => linear(parseInt(hex.slice(i, i + 2), 16) / 255));
  const l = Math.cbrt(.4122214708 * r + .5363325363 * g + .0514459929 * b), m = Math.cbrt(.2119034982 * r + .6806995451 * g + .1073969566 * b), s = Math.cbrt(.0883024619 * r + .2817188376 * g + .6299787005 * b);
  return [.2104542553 * l + .793617785 * m - .0040720468 * s, 1.9779984951 * l - 2.428592205 * m + .4505937099 * s, .0259040371 * l + .7827717662 * m - .808675766 * s];
}
/** One flat list per light, so that two lights blend number by number: base (3), then place (4), colour (3) and strength (1) of each source. */
const flat = (name: LightName) => { const [base, sources] = LIGHTS[name]; return Float32Array.from([...lab(base), ...sources.flatMap(([x, y, rx, ry, c, k]) => [x, y, rx, ry, ...lab(c), k])]); };

export const WAVES = 32;
const VERTEX = `#version 300 es
void main(){ vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); gl_Position = vec4(p * 2. - 1., 0, 1); }`;
const FRAGMENT = `#version 300 es
precision highp float;
uniform vec2 size, hole; uniform float time, radius, reveal, sun, glow; uniform vec3 base; uniform vec4 place[6], colour[6]; uniform float waves[${WAVES}];
out vec4 o;
float wave(float d){ float i = clamp(d, 0., 1.) * ${WAVES - 1}.; int a = int(i); return mix(waves[a], waves[min(a + 1, ${WAVES - 1})], fract(i)); }
float noise(vec2 p){ vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
void main(){
  vec2 p = vec2(gl_FragCoord.x, size.y - gl_FragCoord.y), uv = p / size, away = p - hole;
  float far = length(away), near = far / min(size.x, size.y), w = wave(near / 1.3) * exp(-near * 1.1);
  uv += .025 * vec2(sin(time * .23 + uv.y * 3.), cos(time * .19 + uv.x * 2.5)) - normalize(away + .001) * smoothstep(0., .22, near) * w * vec2(.05, .13);
  uv.y -= (1. - sun) * .3;
  vec3 mixed = base * .55; float total = .55;
  for (int i = 0; i < 6; i++) { vec2 d = (uv - place[i].xy) / place[i].zw; float g = colour[i].w * exp(-dot(d, d) * 1.6); mixed += g * colour[i].xyz; total += g; }
  vec3 air = vec3(.9822, -.0007, -.0042);
  float halo = 7. * glow * exp(-pow(far / (radius * 1.75), 2.)); mixed += halo * air; total += halo;
  float warm = w * 9.; mixed += warm * vec3(.88, .045, .1); total += warm;
  vec3 c = mix(air, mixed / total, 1. - smoothstep(reveal * .8, reveal + 1., far));
  vec3 q = vec3(c.x + .3963377774 * c.y + .2158037573 * c.z, c.x - .1055613458 * c.y - .0638541728 * c.z, c.x - .0894841775 * c.y - 1.291485548 * c.z); q = q * q * q;
  vec3 rgb = clamp(vec3(4.0767416621 * q.x - 3.3077115913 * q.y + .2309699292 * q.z, -1.2684380046 * q.x + 2.6097574011 * q.y - .3413193965 * q.z, -.0041960863 * q.x - .7034186147 * q.y + 1.707614701 * q.z), 0., 1.);
  rgb = mix(rgb * 12.92, 1.055 * pow(rgb, vec3(1. / 2.4)) - .055, step(.0031308, rgb));
  o = vec4(rgb + (noise(gl_FragCoord.xy) + noise(gl_FragCoord.xy + 71.7) - 1.) * .035, 1);
}`;

export type Beam = { x: number; y: number; radius: number; reveal: number; sun: number; glow: number; waves: Float32Array };

/** Returns the function that draws one frame, or null without WebGL2: the CSS gradient behind the canvas stays. */
export function createLight(canvas: HTMLCanvasElement) {
  const gl = canvas.getContext("webgl2", { antialias: false, alpha: false, powerPreference: "low-power" });
  if (!gl) return null;
  const program = gl.createProgram()!;
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]] as const) {
    const shader = gl.createShader(type)!;
    gl.shaderSource(shader, source); gl.compileShader(shader); gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);
  const at = Object.fromEntries(["size", "hole", "time", "radius", "reveal", "sun", "glow", "base", "place", "colour", "waves"].map((n) => [n, gl.getUniformLocation(program, n)]));
  const now = flat("first"), lights = new Map<LightName, Float32Array>(), place = new Float32Array(24), colour = new Float32Array(24);

  return (name: LightName, beam: Beam, seconds: number, dt: number) => {
    const w = innerWidth, h = innerHeight;
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; gl.viewport(0, 0, w, h); }
    if (!lights.has(name)) lights.set(name, flat(name));
    const target = lights.get(name)!, k = 1 - Math.exp(-dt * 4);
    for (let i = 0; i < now.length; i++) now[i] += (target[i] - now[i]) * k;
    for (let i = 0; i < 6; i++) for (let j = 0; j < 4; j++) { place[i * 4 + j] = now[3 + i * 8 + j]; colour[i * 4 + j] = now[7 + i * 8 + j]; }
    gl.uniform2f(at.size, w, h); gl.uniform2f(at.hole, beam.x, beam.y); gl.uniform1f(at.time, seconds); gl.uniform1f(at.radius, beam.radius);
    gl.uniform1f(at.reveal, beam.reveal); gl.uniform1f(at.sun, beam.sun); gl.uniform1f(at.glow, beam.glow); gl.uniform3f(at.base, now[0], now[1], now[2]);
    gl.uniform4fv(at.place, place); gl.uniform4fv(at.colour, colour); gl.uniform1fv(at.waves, beam.waves);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
}
