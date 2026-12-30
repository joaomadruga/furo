"""The light behind every picture, from the brand book: colors mixed in OKLab, brightest at the hole, with fine grain added last."""
from __future__ import annotations

import base64
import io
from functools import lru_cache

import numpy as np
from PIL import Image

_M1 = np.array([[.4122214708, .5363325363, .0514459929], [.2119034982, .6806995451, .1073969566], [.0883024619, .2817188376, .6299787005]])
_M2 = np.array([[.2104542553, .793617785, -.0040720468], [1.9779984951, -2.428592205, .4505937099], [.0259040371, .7827717662, -.808675766]])
_AIR = "#F8F9FC"
# base color, then sources: x, y, radius x, radius y (all in shares of the page), color, strength. The same table is in design.md.
LIGHTS = {
    "first-light": ("#A9D2FF", [(.5, 1.08, 1.1, .34, "#FF9277", 9), (.5, .8, 1.2, .19, "#FFBE7D", 6), (.5, .55, 1.2, .2, "#FFE394", 4.5),
                                (.35, .32, .9, .17, _AIR, 2.2), (.15, 0, .8, .34, "#A9D2FF", 5), (1, .05, .55, .34, "#CBBBFF", 4)]),
    "clear": ("#A9D2FF", [(.95, 1, .7, .42, "#FFE394", 7), (.05, .8, .7, .42, "#BFECD6", 6), (.15, .05, .8, .42, "#A9D2FF", 5), (.75, .42, .5, .3, _AIR, 4)]),
    "blossom": ("#FFB9CB", [(.05, .05, .8, .5, "#CBBBFF", 6), (.95, 1, .8, .45, "#FFBE7D", 6), (.05, .95, .6, .4, "#FFB9CB", 4), (.8, .3, .5, .3, _AIR, 3.5)]),
    "overcast": ("#EEF1F5", [(.2, .1, .8, .5, "#DCE3EC", 2), (.9, .9, .7, .5, _AIR, 2)]),
    "extra": ("#1B1730", [(.5, .32, .235, .125, "#FFC23A", 16), (.5, .32, .3, .152, "#FF5A36", 4), (.5, .31, .5, .2, "#4A2A5E", 1)]),
}
GRAIN = 5  # levels out of 255


def _lab(rgb: np.ndarray) -> np.ndarray:
    linear = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
    return np.cbrt(np.clip(linear @ _M1.T, 0, None)) @ _M2.T


def _rgb(lab: np.ndarray) -> np.ndarray:
    c = np.clip((lab @ np.linalg.inv(_M2).T) ** 3 @ np.linalg.inv(_M1).T, 0, 1)
    return np.where(c <= .0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - .055)


def _hex(h: str) -> np.ndarray:
    return _lab(np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]))


def _finish(lab: np.ndarray, w: int, h: int) -> str:
    """Full size, grain, and a data: address for the page."""
    big = np.stack([np.asarray(Image.fromarray(lab[..., i].astype("f4")).resize((w, h), Image.Resampling.BICUBIC)) for i in range(3)], -1)
    r = np.random.default_rng(7).normal(0, 1, (h, w)).astype("f4")
    noise = (r + np.roll(r, 1, 0) + np.roll(r, 1, 1) + np.roll(np.roll(r, 1, 0), 1, 1)) / 2  # a little coarse, to survive compression
    out = io.BytesIO()
    Image.fromarray(np.clip(_rgb(big) * 255 + (noise * GRAIN)[..., None], 0, 255).astype("u1")).save(out, "JPEG", quality=93, subsampling=0)
    return f"data:image/jpeg;base64,{base64.b64encode(out.getvalue()).decode()}"


def _blur(a: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian blur that repeats the edges."""
    reach = int(sigma * 2.5)
    k = np.exp(-(np.arange(-reach, reach + 1) / sigma) ** 2 / 2)
    k /= k.sum()
    for axis in (0, 1):
        n = a.shape[axis]
        m = np.zeros((n, n))
        for j, v in enumerate(k):
            m[np.arange(n), np.clip(np.arange(n) + j - reach, 0, n - 1)] += v
        a = np.moveaxis(np.tensordot(m, a, (1, axis)), 0, axis)
    return a


@lru_cache(maxsize=32)
def named(name: str, w: int, h: int, halo: tuple[float, float, float] | None = None) -> str:
    """One of the five lights. `halo` (x, y, radius) puts the brightest point behind Peek."""
    base, sources = LIGHTS[name]
    if halo:
        x, y, r = halo
        sources = [*sources, (x, y, r * h / w if w > h else r, r * w / h if h > w else r, _AIR, 26)]
    W, H = w // 4, h // 4
    yy, xx = np.mgrid[0:H, 0:W]
    xx, yy = xx / W, yy / H
    total = np.full((H, W, 1), .55)
    acc = total * _hex(base)
    for cx, cy, rx, ry, color, strength in sources:
        g = (strength * np.exp(-1.6 * (((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2)))[..., None]
        acc, total = acc + g * _hex(color), total + g
    return _finish(acc / total, w, h)


def from_photo(photo: Image.Image, w: int, h: int, box: tuple[float, float, float, float]) -> str:
    """The page takes its light from the photo: its colors spread outwards from the hole (`box`: x, y, width, height) and lift to pastel.
    A colorful photo gives colored light, a grey one gives grey light."""
    W, H = w // 8, h // 8
    x, y, bw, bh = (int(v / 8) for v in box)
    a = np.asarray(photo.convert("RGB").resize((bw, bh), Image.Resampling.BOX)) / 255
    x0, y0 = max(x, 0), max(y, 0)
    a = np.pad(a[y0 - y:, x0 - x:], ((y0, max(H - y - bh, 0)), (x0, max(W - x - bw, 0)), (0, 0)), mode="edge")[:H, :W]
    lab = _blur(_lab(a), W * .17)
    light = (lab[..., 0] - lab[..., 0].min()) / max(float(np.ptp(lab[..., 0])), 1e-4)
    chroma = np.hypot(lab[..., 1], lab[..., 2])
    gain = np.minimum(min(.105 / max(float(np.percentile(chroma, 90)), 1e-4), 2.6), .125 / np.maximum(chroma, 1e-4))
    yy, xx = np.mgrid[0:H, 0:W]
    glow = np.exp(-(np.hypot((xx - (x + bw / 2)) / W, (yy - (y + bh / 2)) / H * 1.1) / .38) ** 2)
    return _finish(np.stack([np.clip(.875 + .1 * (light * .55 + glow * .45), 0, .975), *(lab[..., i] * gain * (1 - .3 * glow) for i in (1, 2))], -1), w, h)
