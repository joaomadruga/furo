"""Turns our templates into a JPEG, with a photo or a drawing in them. The grain of the light makes a PNG five times heavier.

The texts and the drawings come from an LLM, so everything is treated as untrusted content:
  1. the HTML and the SVG go through an allowlist (no scripts, external images, forms or links);
  2. the CSS cannot load anything from outside;
  3. the page opens without JavaScript and without network;
  4. the result is measured. A drawing that fails goes back to the Writer with the problem.
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from html import escape
from pathlib import Path

import nh3
import tinycss2
from PIL import Image
from playwright.async_api import Browser, Playwright, async_playwright

from . import light
from .photo import Photo, data_uri

log = logging.getLogger(__name__)
ASSETS = Path(__file__).parent / "assets"
# WhatsApp crops a carousel picture by itself: to a wide 17:10 when the card has text, to a square when it has none.
# The exact ratio changes with the phone, so `wide` also keeps what matters inside a safe area: it survives from about 1.5:1 to 2:1.
SIZES = {"card": (1200, 628), "square": (1080, 1080), "wide": (1190, 700)}
SAFE = {"wide": (68, 54)}  # px from the sides, px from the top and the bottom
MIN_FONT_SIZE = 30
MIN_CONTRAST = 4.5
# The part of Peek's outline that a photo is seen through, in its own units. The circle is larger than the picture: it goes on past the top and the right
# edges, and the top right corner of the picture falls just inside it. The left side, the tail and the bottom are whole.
HOLE = (-40.98, -31, 32, 46.04)
MARKS = {"data-logo", "data-peek", "data-sign"}

_TAGS = {"div", "span", "p", "h1", "h2", "h3", "b", "strong", "i", "at", "small", "br", "ul", "ol", "li",
         "section", "header", "footer", "main", "article", "mark", "s", "u", "sup", "sub",
         "svg", "g", "path", "circle", "ellipse", "rect", "line", "polyline", "polygon"}
_SVG = {"viewBox", "d", "cx", "cy", "r", "rx", "ry", "x", "y", "x1", "x2", "y1", "y2", "width", "height", "points",
        "fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-dasharray", "opacity",
        "transform", "fill-rule", "preserveAspectRatio"}
_FORBIDDEN_CSS = re.compile(r"url\s*\(|image-set|@import|@font-face|expression\s*\(|javascript:|\\", re.I)

_CSS_WARNING = "The CSS cannot use url(), @import, @font-face, backslashes or tags. Use only colors, gradients and the kit."

SEAL_RIGHT, SEAL_BOTTOM = 880, 18  # px: in the answer to a "Manchete furada" the source ends at 590 and Peek starts at 890


class ArtworkRejected(Exception):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("; ".join(problems))


@dataclass
class Picture:
    jpg: bytes
    width: int
    height: int


@lru_cache
def svgs() -> dict[str, str]:
    return json.loads((ASSETS / "svg.json").read_text())


@lru_cache
def _css_base() -> str:
    sources = "".join(
        f"@font-face{{font-family:{n};font-weight:{p};src:url(data:font/woff2;base64,"
        f"{base64.b64encode((ASSETS / f'{n}.woff2').read_bytes()).decode()})}}"
        for n, p in (("Lit", "200 900"), ("Sch", "400 900"), ("GM", "100 900"))
    )
    return sources + (Path(__file__).parent / "kit.css").read_text()


def clean_html(html: str) -> str:
    return nh3.clean(
        html,
        tags=_TAGS,
        attributes={"*": {"class", "id", "style", "aria-hidden", *MARKS, *_SVG}},
        clean_content_tags={"script", "style", "title"},
        url_schemes=set(),
    )


def css_problems(css: str) -> list[str]:
    if _FORBIDDEN_CSS.search(css) or "</" in css:
        return [_CSS_WARNING]
    if any(v.strip(" '\"") not in ("", "none", "normal") for v in re.findall(r"(?<![\w-])content\s*:\s*([^;}]*)", css)):
        return ["No text or quotes in `content:`. Only `content: \"\"` is accepted; all text must be in the HTML."]
    errors = [r.message for r in tinycss2.parse_stylesheet(css, skip_comments=True, skip_whitespace=True) if r.type == "error"]
    return [f"Invalid CSS: {e}" for e in errors[:3]]


def _place_marks(html: str) -> tuple[str, list[str]]:
    """Swaps <div data-peek="hello"></div> for the official drawing."""
    missing: list[str] = []

    def swap(m: re.Match) -> str:
        kind, value = m["kind"], m["value"]
        key = {"logo": "logo-white" if value == "white" else "logo", "peek": f"peek-{value}", "sign": value}[kind]
        if key not in svgs():
            missing.append(f'data-{kind}="{value}" does not exist in the kit.')
            return m[0]
        svg = re.sub(r'(<svg[^>]*?) (?:height|width)="\d+"', r"\1", svgs()[key], count=1)
        return f'{m["opening"]}{svg}</{m["tag"]}>'

    html = re.sub(
        r'(?P<opening><(?P<tag>div|span)\b[^>]*?data-(?P<kind>logo|peek|sign)="(?P<value>[^"]*)"[^>]*>)\s*</(?P=tag)>',
        swap, html)
    return html, missing


def _numbers(css: str, name: str, how_many: int) -> tuple[float, ...] | None:
    m = re.search(rf"--{name}\s*:\s*([\d.\s-]+)", css)
    v = tuple(float(x) for x in m[1].split()) if m else ()
    return v if len(v) == how_many else None


def lights(css: str, W: int, H: int) -> str:
    """The real lights, with grain, over the plain gradients of kit.css. `--halo: x y radius` (shares of the page) lights Peek from behind."""
    halo = _numbers(css, "halo", 3)
    used = [n for n in light.LIGHTS if f"--{n}" in css] or ["first-light"]
    return ":root{" + "".join(f"--{n}:url({light.named(n, W, H, halo)}) 0 0/100% 100% no-repeat;" for n in used) + "}"


def place_photo(photo: Photo, css: str, W: int, H: int) -> tuple[str, str]:
    """The photo through the hole, and the page lit by it. It leaves through the top and the right edges, and the artwork says how much of it shows with `--photo: height`, in px.
    An artwork that does not say it has no room for a photo."""
    size = _numbers(css, "photo", 1)
    if not size:
        return "", ""
    h = size[0]
    path = re.search(r'<path d="([^"]+)"', svgs()["peek-hello"])[1]  # type: ignore[index]
    x0, y0, x1, y1 = HOLE
    w = h * (x1 - x0) / (y1 - y0)
    x, y = W - w, 0
    im = photo.crop(w / h)
    glow = "" if "--overcast" in css else f"filter:drop-shadow(0 0 {h * .05:.0f}px rgba(255,255,255,.85)) drop-shadow(0 0 {h * .16:.0f}px rgba(255,255,255,.68))"
    html = (f'<div data-photo style="position:absolute;left:{x:.2f}px;top:{y}px;width:{w:.2f}px;height:{h}px;{glow}"><svg viewBox="{x0} {y0} {x1 - x0} {y1 - y0}">'
            f'<clipPath id="hole"><path d="{path}"/></clipPath><image href="{data_uri(im)}" x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" '
            'preserveAspectRatio="xMidYMid slice" clip-path="url(#hole)"/></svg></div>')
    return html, ":root{--from-photo:url(" + light.from_photo(im, W, H, (x, y, w, h)) + ") 0 0/100% 100% no-repeat}"


_INK_AND_LIGHT = {f"var(--{c})" for c in ("ink", "milk", "air", "sky", "butter", "apricot", "coral", "blush", "lilac", "mint")} | {"none"}
_CANVAS = 900  # the drawing has 600 units. The rest shows what leaves it


_SHAPES = {"path", "circle", "ellipse", "rect", "polygon", "polyline", "line"}


def drawing_problems(svg: str) -> list[str]:
    tags = set(re.findall(r"<([a-z0-9]+)", svg))
    if tags - _SHAPES - {"g"} or re.sub(r"<[^>]*>", "", svg).strip():  # nothing the Checker did not see may be written in the picture
        return ["Only shapes: no words and no HTML."]
    if not tags & _SHAPES:
        return ["There is no shape in the drawing."]
    if _FORBIDDEN_CSS.search(svg):
        return [_CSS_WARNING]
    colors = {c.strip() for pair in re.findall(r'\b(?:fill|stroke)="([^"]*)"|\b(?:fill|stroke)\s*:\s*([^;"]+)', svg) for c in pair if c}
    if bad := sorted(colors - _INK_AND_LIGHT):
        return [f"Colors outside the kit: {', '.join(bad[:6])}. Use only var(--ink), var(--milk), var(--sky), var(--butter), var(--apricot), var(--coral), var(--blush), var(--lilac) and var(--mint)."]
    return []


def trim(png: bytes) -> bytes:
    """Cuts a drawing to what was painted, so it always fills its place. Raises when it does not work as a hero."""
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    box = im.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
    unit = im.width / _CANVAS
    w, h = ((box[2] - box[0]) / unit, (box[3] - box[1]) / unit) if box else (0, 0)
    problems = []
    if max(w, h) < 200:
        problems.append("The drawing is almost empty. Fill the canvas with the object.")
    elif not .5 <= w / h <= 2:
        problems.append(f"The drawing is {w:.0f} units wide and {h:.0f} tall. Choose an object or an angle closer to a square.")
    if box and (box[0] <= 1 or box[1] <= 1 or box[2] >= im.width - 1 or box[3] >= im.height - 1):
        problems.append("The drawing leaves the canvas. Keep the whole object between 0 and 600.")
    if problems:
        raise ArtworkRejected(problems)
    out = io.BytesIO()
    im.crop(box).save(out, "PNG")
    return out.getvalue()


def place_drawing(png: bytes, css: str) -> str:
    """The drawing as large as it fits in the place the artwork gives it with `--drawing: x y width height`, in px, and in the middle of it."""
    place = _numbers(css, "drawing", 4)
    if not place:
        return ""
    x, y, w, h = place
    return (f'<img data-drawing alt="" src="data:image/png;base64,{base64.b64encode(png).decode()}" '
            f'style="position:absolute;left:{x:g}px;top:{y:g}px;width:{w:g}px;height:{h:g}px;object-fit:contain">')


def words(text: str) -> list[str]:
    t = unicodedata.normalize("NFKC", text).casefold()
    return re.findall(r"\w+", t)


def check_text(visible: str, allowed: list[str], required: list[str]) -> list[str]:
    """The artwork may only say what the Checker approved, and must say everything that is required."""
    problems = []
    vis = " " + " ".join(words(visible)) + " "
    flat = re.sub(r"“\s+", "“", re.sub(r"\s+”", "”", " ".join(visible.split())))
    for t in required:
        if t.startswith("“") and " ".join(t.split()) not in flat:
            problems.append(f"The claim must appear in quotation marks, exactly like this: {t}. Without them it reads as nino's own statement.")
        elif f" {' '.join(words(t))} " not in vis:
            problems.append(f"Missing exact text: “{t}”.")
    allowed_words = set(words(" ".join([*allowed, *required, "nino"])))
    extras = [p for p in dict.fromkeys(words(visible)) if p not in allowed_words]
    if extras:
        problems.append("Unapproved text in the artwork: " + ", ".join(extras[:12]) + ". Remove it; use only the texts provided.")
    return problems


_MEASURABLE = "#stage, #stage *{pointer-events:auto!important}"
_ADD_CSS = "css => { const s = document.createElement('style'); s.textContent = css; document.head.append(s) }"
_HIDE_TEXT = ("#stage *{color:transparent!important;-webkit-text-fill-color:transparent!important;"
              "text-shadow:none!important;-webkit-text-stroke:0!important;text-decoration:none!important}")
_MEASURE = """() => {
  const W = innerWidth, H = innerHeight, out = [];
  const w = document.createTreeWalker(document.getElementById('stage'), NodeFilter.SHOW_TEXT);
  while (w.nextNode()) {
    const n = w.currentNode, t = n.textContent.trim();
    if (!t || n.parentElement.closest('svg')) continue;
    const e = n.parentElement, s = getComputedStyle(e), r = document.createRange();
    r.selectNodeContents(n);
    let op = 1; for (let p = e; p; p = p.parentElement) op *= +getComputedStyle(p).opacity;
    const rs = [...r.getClientRects()].filter(b => b.width > 1 && b.height > 1).map(b => [b.x, b.y, b.right, b.bottom]);
    let cut = false;
    for (let p = e; p && p.id !== 'stage'; p = p.parentElement) {
      const o = getComputedStyle(p), b = p.getBoundingClientRect();
      if (o.overflowX !== 'visible' || o.overflowY !== 'visible' || o.clipPath !== 'none')
        if (rs.some(q => q[0] < b.x - 4 || q[1] < b.y - 14 || q[2] > b.right + 4 || q[3] > b.bottom + 14)) cut = true;
    }
    // anything on top of the text? ask the browser what is topmost at several points
    let pts = 0, hidden = 0;
    for (const q of rs) for (const fx of [.04, .2, .35, .5, .65, .8, .96]) for (const fy of [.35, .65]) {
      const x = q[0] + (q[2] - q[0]) * fx, y = q[1] + (q[3] - q[1]) * fy;
      if (x < 0 || y < 0 || x >= W || y >= H) continue;
      pts++; const h = document.elementFromPoint(x, y); if (!h || !e.contains(h)) hidden++;
    }
    out.push({ t, rs, cut, covered: pts ? hidden / pts : 0, op, fs: parseFloat(s.fontSize), fw: +s.fontWeight || 400, color: s.color,
      gone: s.visibility !== 'visible' || !rs.length, fill: s.webkitTextFillColor });
  }
  const marks = [...document.querySelectorAll('[data-logo],[data-peek],[data-sign],[data-photo]')].map(e => {
    const s = e.querySelector('svg'), b = (s || e).getBoundingClientRect();
    return { kind: e.dataset.logo !== undefined ? 'logo' : e.dataset.peek !== undefined ? 'peek' : e.dataset.photo !== undefined ? 'photo' : 'sign', r: [b.x, b.y, b.right, b.bottom] };
  });
  // every shape drawn by the Writer, to know how much of the drawing the picture cuts
  const shapes = [...document.querySelectorAll('#stage svg *')].filter(e => e.getBBox && e.tagName !== 'g' && !e.closest('[data-logo],[data-peek],[data-sign],[data-photo]'))
    .map(e => e.getBoundingClientRect()).filter(b => b.width > 1 || b.height > 1).map(b => [b.x, b.y, b.right, b.bottom]);
  return { W, H, texts: out, marks, shapes };
}"""


def _lum(c) -> float:
    v = [(x / 255) / 12.92 if x / 255 <= 0.04045 else ((x / 255 + 0.055) / 1.055) ** 2.4 for x in c[:3]]
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]


def _contrast(a, b) -> float:
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _parse_color(css: str) -> tuple[float, ...]:
    n = [float(x) for x in re.findall(r"[\d.]+", css)]
    if css.startswith("color("):
        n = [x * 255 for x in n[-3:]] if len(n) < 4 else [x * 255 for x in n[-4:-1]] + n[-1:]
    return tuple(n) if len(n) >= 3 else (0, 0, 0)


def _overlap(a, b) -> float:
    x = min(a[2], b[2]) - max(a[0], b[0])
    y = min(a[3], b[3]) - max(a[1], b[1])
    if x <= 0 or y <= 0:
        return 0.0
    return x * y / max(1.0, min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])))


def _cut(shapes: list, W: int, H: int) -> float:
    """How much of the drawing, taken as one box, is outside the picture."""
    if not shapes:
        return 0.0
    x0, y0, x1, y1 = min(s[0] for s in shapes), min(s[1] for s in shapes), max(s[2] for s in shapes), max(s[3] for s in shapes)
    inside = max(0, min(x1, W) - max(x0, 0)) * max(0, min(y1, H) - max(y0, 0))
    return 1 - inside / max(1, (x1 - x0) * (y1 - y0))


def assess(m: dict, background: Image.Image, safe: tuple[int, int] | None = None) -> list[str]:
    W, H, p = m["W"], m["H"], []
    mx, my = safe or (24, 14)
    if safe and _cut(m["shapes"], W, H) > .12:
        p.append("The drawing is cut by the edge of the image. Make it smaller or move it, so the whole object shows.")
    # line boxes have vertical slack beyond the letters: shrink them before comparing
    def ink(r, fs):
        middle, alt = (r[1] + r[3]) / 2, min(r[3] - r[1], fs * 0.78) / 2
        return [r[0], middle - alt, r[2], middle + alt]

    items = []
    for i, t in enumerate(m["texts"]):
        name = f"“{t['t'][:40]}”"
        if t["gone"] or t["op"] < 0.55:
            p.append(f"{name} is invisible or too transparent.")
            continue
        rs = [ink(r, t["fs"]) for r in t["rs"]]
        if any(r[0] < mx or r[1] < my or r[2] > W - mx or r[3] > H - my for r in rs):
            p.append(f"{name} leaves the image or touches the edge. The area is {W}×{H}, with a margin of {mx} px on the sides and {my} px at the top and bottom.")
        if t["cut"]:
            p.append(f"{name} is cut by a container with overflow.")
        if t["covered"] > 0.03:
            p.append(f"{name} is covered by another element. Put the decoration behind (z-index) or away from the text.")
        if t["fs"] < MIN_FONT_SIZE:
            p.append(f"{name} is {t['fs']:.0f} px. The minimum is {MIN_FONT_SIZE} px.")
        color = _parse_color(t["fill"] or t["color"])
        worst = []
        for r in rs:
            box = [max(0, int(r[0])), max(0, int(r[1])), min(W, int(r[2]) + 1), min(H, int(r[3]) + 1)]
            if box[2] <= box[0] or box[3] <= box[1]:
                continue
            am = background.crop(box).resize((24, 6), Image.Resampling.BOX)
            cs = sorted(_contrast(color, px) for px in am.get_flattened_data()) if hasattr(am, "get_flattened_data") \
                else sorted(_contrast(color, px) for px in am.getdata())
            worst.append(cs[len(cs) // 20])
        limit = 3.0 if t["fs"] >= 60 else MIN_CONTRAST
        if worst and min(worst) < limit:
            p.append(f"{name} has a contrast of {min(worst):.1f}:1. The minimum is {limit}:1.")
        items.append((i, name, rs))
    for a in range(len(items)):
        for b in range(a + 1, len(items)):
            if any(_overlap(x, y) > 0.12 for x in items[a][2] for y in items[b][2]):
                p.append(f"{items[a][1]} and {items[b][1]} overlap.")
    for k in m["marks"]:
        r = k["r"]
        span = r[2] - r[0]
        if span < 40:
            p.append(f"The {k['kind']} has no size. Give it a width in px.")
        if k["kind"] == "photo":  # it goes to the edges on purpose
            pass
        elif k["kind"] != "peek" and (r[0] < 0 or r[1] < 0 or r[2] > W or r[3] > H):
            p.append(f"The {k['kind']} leaves the image.")
        elif safe and (r[0] < mx - 8 or r[1] < my - 8 or r[2] > W - mx + 8 or r[3] > H - my + 8):
            p.append(f"The {k['kind']} is in the margin that WhatsApp crops. Keep it {mx} px from the sides and {my} px from the top and bottom.")
        # the viewBox has slack around the drawing
        f = 0 if k["kind"] == "logo" else .06
        inner = [r[0] + span * f, r[1] + (r[3] - r[1]) * f, r[2] - span * f, r[3] - (r[3] - r[1]) * f]
        for _, name, rs in items:
            if any(_overlap(inner, x) > 0.03 for x in rs):
                p.append(f"The {k['kind']} is on top of {name}.")
    if not any(k["kind"] in ("logo", "photo") for k in m["marks"]):  # the hole around a photo is already the brand
        p.append('The logo is missing: <div data-logo="color" class="..."></div>.')
    return list(dict.fromkeys(p))


class Renderer:
    def __init__(self) -> None:
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._lock = asyncio.Lock()
        self._slots = asyncio.Semaphore(3)

    async def _get_browser(self) -> Browser:
        async with self._lock:
            if self._browser is None or not self._browser.is_connected():
                self._pw = self._pw or await async_playwright().start()
                self._browser = await self._pw.chromium.launch(args=["--disable-gpu"])
            return self._browser

    async def close(self) -> None:
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()
        self._browser = self._pw = None

    async def render(self, html: str, css: str, size: str, *, allowed: list[str], required: list[str],
                     strict: bool = True, photo: Photo | None = None, drawing: bytes | None = None) -> Picture:
        """Returns the picture or raises ArtworkRejected with everything that has to change.
        `strict=False` logs the problem and delivers: for the reader, a small defect is better than no picture."""
        W, H = SIZES[size]
        if len(html) + len(css) > 40_000:
            raise ArtworkRejected(["HTML and CSS exceed 40,000 characters. Simplify."])
        cleaned = clean_html(html)
        # after cleaning, every attribute is in double quotes
        inline = " ".join(re.findall(r'style="([^"]*)"', cleaned))
        bad = css_problems(css)
        if not bad and _FORBIDDEN_CSS.search(inline):
            bad = [_CSS_WARNING]
        if bad:
            raise ArtworkRejected(bad)
        body, missing = _place_marks(cleaned)
        if missing:
            raise ArtworkRejected(missing)
        lit = await asyncio.to_thread(lights, css + inline, W, H)
        if photo:
            hole, from_photo = await asyncio.to_thread(place_photo, photo, css, W, H)
            body, lit = hole + body, lit + from_photo
        elif drawing:
            body = place_drawing(drawing, css) + body
        page = (
            '<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; font-src data:; img-src data:">'
            f'<style>{_css_base()}{lit}</style><style>{css}</style>'
            f'<body><div id="stage">{body}</div></body></html>'
        )
        try:
            async with self._slots, asyncio.timeout(40):
                m, png, background = await self._shoot(page, W, H)
        except TimeoutError:
            raise ArtworkRejected(["The page took too long to open. Simplify the CSS."]) from None
        problems = check_text("\n".join(t["t"] for t in m["texts"]), allowed, required) + assess(m, background, SAFE.get(size))
        if problems and strict:
            raise ArtworkRejected(problems)
        if problems:
            log.warning("artwork has a defect: %s", "; ".join(problems))
        out = io.BytesIO()
        Image.open(io.BytesIO(png)).convert("RGB").save(out, "JPEG", quality=90, subsampling=0, optimize=True)
        return Picture(out.getvalue(), W, H)

    async def draw(self, svg: str) -> bytes:
        """The Writer's drawing alone, on nothing, as a PNG cut to its edges. Raises ArtworkRejected with what has to change."""
        if len(svg) > 40_000:
            raise ArtworkRejected(["The drawing exceeds 40,000 characters. Simplify."])
        cleaned = re.sub(r"</?svg\b[^>]*>", "", clean_html(f"<svg>{svg}</svg>"))  # only its shapes: the canvas is ours
        if problems := drawing_problems(cleaned):
            raise ArtworkRejected(problems)
        edge = (_CANVAS - 600) // 2
        page = ('<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">'
                f'<style>{(Path(__file__).parent / "kit.css").read_text()}html,body{{background:none!important}}'
                f'svg{{width:{_CANVAS}px;height:{_CANVAS}px;overflow:hidden!important;fill:var(--milk);stroke:var(--ink);stroke-width:12;stroke-linejoin:round;stroke-linecap:round}}</style>'
                f'<svg viewBox="{-edge} {-edge} {_CANVAS} {_CANVAS}">{cleaned}</svg>')
        try:
            async with self._slots, asyncio.timeout(40):
                ctx = await (await self._get_browser()).new_context(viewport={"width": _CANVAS, "height": _CANVAS}, device_scale_factor=2, java_script_enabled=False, offline=True)
                try:
                    pg = await ctx.new_page()
                    pg.set_default_timeout(15_000)
                    await pg.route("**/*", lambda r: r.abort())
                    await pg.set_content(page, wait_until="load")
                    png = await pg.screenshot(type="png", omit_background=True, animations="disabled")
                finally:
                    await ctx.close()
        except TimeoutError:
            raise ArtworkRejected(["The drawing took too long to open. Simplify it."]) from None
        return await asyncio.to_thread(trim, png)

    async def seal(self, jpg: bytes, big: str, small: str) -> bytes:
        """The picture with the seal of the streak: a flame and two short lines. It sits between the source and Peek, over the edge of the photo."""
        page = ('<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; font-src data:">'
                f'<style>{_css_base()}html,body{{background:none!important}}'
                '#seal{position:absolute;left:0;top:0;display:flex;align-items:center;gap:12px;padding:10px 26px 10px 16px;border-radius:32px;background:var(--ink);color:var(--milk);font:600 27px/1 var(--text);white-space:nowrap}'
                '#seal svg{width:60px;height:74px}#seal b{display:block;font-size:42px;font-weight:700;letter-spacing:-.02em;margin-bottom:5px}</style>'
                '<div id="seal"><svg viewBox="0 0 60 74"><path fill="#FF5A36" d="M33 2c3 13 23 22 23 43 0 16-11 27-26 27S4 61 4 46c0-11 6-18 11-24 1 6 3 9 7 11C21 21 25 9 33 2z"/>'
                '<path fill="#FFC23A" d="M32 32c1 8 12 13 12 24 0 9-6 14-14 14s-14-6-14-14c0-6 3-10 6-13 1 3 2 5 5 6-1-7 1-13 5-17z"/></svg>'
                f'<div><b>{escape(big)}</b>{escape(small)}</div></div>')
        async with self._slots, asyncio.timeout(20):
            ctx = await (await self._get_browser()).new_context(viewport={"width": 600, "height": 100}, java_script_enabled=False, offline=True)
            try:
                pg = await ctx.new_page()
                pg.set_default_timeout(10_000)
                await pg.set_content(page, wait_until="load")
                await pg.evaluate("document.fonts.ready.then(() => 1)")
                png = await pg.locator("#seal").screenshot(type="png", omit_background=True, animations="disabled")
            finally:
                await ctx.close()

        def put() -> bytes:
            im, mark, out = Image.open(io.BytesIO(jpg)).convert("RGB"), Image.open(io.BytesIO(png)).convert("RGBA"), io.BytesIO()
            im.paste(mark, (SEAL_RIGHT - mark.width, im.height - SEAL_BOTTOM - mark.height), mark)
            im.save(out, "JPEG", quality=92, subsampling=0, optimize=True)
            return out.getvalue()
        return await asyncio.to_thread(put)

    async def _shoot(self, page: str, W: int, H: int) -> tuple[dict, bytes, Image.Image]:
        browser = await self._get_browser()
        ctx = await browser.new_context(viewport={"width": W, "height": H}, java_script_enabled=False, offline=True)
        try:
            pg = await ctx.new_page()
            pg.set_default_timeout(15_000)
            await pg.route("**/*", lambda r: r.abort())
            await pg.set_content(page, wait_until="load")
            await pg.evaluate("document.fonts.ready.then(() => 1)")
            await pg.evaluate(_ADD_CSS, _MEASURABLE)
            m = await pg.evaluate(_MEASURE)
            png = await pg.screenshot(type="png", animations="disabled")
            # add_style_tag waits for an event that does not exist with JavaScript off
            await pg.evaluate(_ADD_CSS, _HIDE_TEXT)
            background = Image.open(io.BytesIO(await pg.screenshot(type="png", animations="disabled"))).convert("RGB")
        finally:
            await ctx.close()
        return m, png, background
