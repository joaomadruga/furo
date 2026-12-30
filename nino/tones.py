"""The light of a page comes from its picture. Same recipe as “Pela foto” in design.md, reduced to five colors that CSS can blend."""
from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

log = logging.getLogger(__name__)
SIZE, BLUR = 32, 0.17
POINTS = [(.2, .08), (.95, .05), (.5, .4), (.5, .7), (.5, .97)]  # top, top right corner, and down the page (x, y)
_RGB_LMS = np.array([[.4122214708, .5363325363, .0514459929], [.2119034982, .6806995451, .1073969566], [.0883024619, .2817188376, .6299787005]])
_LMS_LAB = np.array([[.2104542553, .7936177850, -.0040720468], [1.9779984951, -2.4285922050, .4505937099], [.0259040371, .4072426305, -.4328467890]])


def _to_lab(rgb: np.ndarray) -> np.ndarray:
    linear = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
    return np.cbrt(linear @ _RGB_LMS.T) @ _LMS_LAB.T


def _to_hex(lab: np.ndarray) -> str:
    linear = np.clip((lab @ np.linalg.inv(_LMS_LAB).T) ** 3 @ np.linalg.inv(_RGB_LMS).T, 0, 1)
    rgb = np.where(linear <= .0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - .055)
    return "#" + "".join(f"{round(float(c) * 255):02x}" for c in np.clip(rgb, 0, 1))


def of(im: Image.Image) -> list[str]:
    """Always light enough for ink text: only the hue and how strong it is come from the picture."""
    lab = _to_lab(np.asarray(im.convert("RGB").resize((SIZE, SIZE), Image.Resampling.BOX), dtype=float) / 255)
    at = (np.arange(SIZE) + .5) / SIZE
    out = []
    for x, y in POINTS:
        weight = np.exp(-(((at[None, :] - x) / BLUR) ** 2 + ((at[:, None] - y) / BLUR) ** 2) / 2)
        out.append((lab * weight[..., None]).sum((0, 1)) / weight.sum())
    c = np.array(out)
    chroma, light = np.hypot(c[:, 1], c[:, 2]), c[:, 0]
    gain = np.minimum(min(.105 / max(float(chroma.max()), 1e-4), 2.6), .125 / np.maximum(chroma, 1e-4))
    c[:, 1:] *= gain[:, None]
    c[:, 0] = .875 + .085 * (light - light.min()) / max(float(np.ptp(light)), 1e-4)
    return [_to_hex(x) for x in c]


@lru_cache(maxsize=512)
def _measured(path: Path) -> list[str]:
    """Pictures never change once saved, so each one is measured once. A failure is not kept."""
    with Image.open(path) as im:
        return of(im)


def of_file(path: Path) -> list[str] | None:
    try:
        return _measured(path)
    except OSError as ex:
        log.warning("no tones (%s): %s", type(ex).__name__, path.name)
        return None
