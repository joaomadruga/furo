"""A real news photo, seen through the hole. It is cropped to fit and never tinted, filtered or grained."""
from __future__ import annotations

import base64
import io
from dataclasses import dataclass

from PIL import Image, ImageOps

MIN_SIDES = (600, 300)  # smaller than this it looks soft in the hole. UOL shares 615 x 300
MAX_PIXELS = 60_000_000  # O Globo shares 8640 x 5760
ENOUGH = (2000, 2000)  # a larger JPEG is opened at half, a quarter or an eighth, never under this, so it does not fill the memory


def _open(content: bytes) -> Image.Image:
    im = Image.open(io.BytesIO(content))
    im.draft("RGB", ENOUGH)
    return ImageOps.exif_transpose(im).convert("RGB")  # a phone writes down how it was held


@dataclass(frozen=True)
class Photo:
    content: bytes
    credit: str                             # as it is printed in the picture, without the word “Photo”. Empty when it belongs to the outlet, whose name is already there
    focus: tuple[float, float] = (.5, .5)  # where the subject is, in shares of the photo

    def crop(self, ratio: float) -> Image.Image:
        """The largest cut with this width/height that keeps the subject as close to the middle as the photo allows."""
        im = _open(self.content)
        w, h = min(im.width, im.height * ratio), min(im.height, im.width / ratio)
        x = min(max(im.width * self.focus[0] - w / 2, 0), im.width - w)
        y = min(max(im.height * self.focus[1] - h / 2, 0), im.height - h)
        return im.crop((round(x), round(y), round(x + w), round(y + h)))


def usable(content: bytes) -> bool:
    """Opens, is big enough and is not a banner. Whether it shows the story is for the Writer to say."""
    try:
        im = Image.open(io.BytesIO(content))
        if im.width * im.height > MAX_PIXELS or im.width < MIN_SIDES[0] or im.height < MIN_SIDES[1] or not .5 <= im.width / im.height <= 2.4:
            return False
        im.draft("RGB", ENOUGH)
        im.load()
        return True
    except Exception:  # Pillow raises many types on a broken file
        return False


def data_uri(im: Image.Image) -> str:
    out = io.BytesIO()
    im.save(out, "JPEG", quality=93, subsampling=0)
    return f"data:image/jpeg;base64,{base64.b64encode(out.getvalue()).decode()}"


def thumbnail(content: bytes) -> str:
    im = Image.open(io.BytesIO(content))
    if im.mode == "RGBA":  # a drawing: on the page it stands on something light
        page = Image.new("RGBA", im.size, "#EAF1FC")
        page.alpha_composite(im)
        im = page.convert("RGB")
    else:
        im = _open(content)
    im.thumbnail((768, 768))
    return data_uri(im)
