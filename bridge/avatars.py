"""Profile and team pictures.

Accepts PNG, JPEG or WebP up to 512 KiB. The image is center-cropped to a square,
scaled so the long edge is at most 512 px, and saved as a new PNG. Pillow does not
copy EXIF into that PNG, so camera GPS and other metadata are dropped. If there is
no uploaded picture, the UI uses an identicon drawn from the public key.
"""
from __future__ import annotations

import hashlib
import io

MAX_BYTES = 512 * 1024
MAX_PX = 512

try:
    from PIL import Image, ImageOps, UnidentifiedImageError
    Image.MAX_IMAGE_PIXELS = 24_000_000
    PIL_OK = True
except Exception:  # pragma: no cover
    Image = ImageOps = UnidentifiedImageError = None
    PIL_OK = False


class AvatarError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def reencode(data):
    """Return PNG bytes: square, <= 512 px, no EXIF."""
    if not PIL_OK:
        raise AvatarError("Bilder brauchen Pillow. Bitte ./bridge.sh setup ausführen.")
    if not data or len(data) > MAX_BYTES:
        raise AvatarError("Das Bild darf höchstens 512 KiB groß sein.")
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception:
        raise AvatarError("Bitte ein PNG-, JPEG- oder WebP-Bild hochladen.")
    fmt = (im.format or "").upper()
    if fmt not in ("PNG", "JPEG", "WEBP", "MPO"):
        raise AvatarError("Bitte ein PNG-, JPEG- oder WebP-Bild hochladen.")
    try:
        im = ImageOps.exif_transpose(im)
    except Exception:
        pass
    if getattr(im, "is_animated", False):
        im.seek(0)
    im = im.convert("RGB")
    w, h = im.size
    if w < 1 or h < 1:
        raise AvatarError("Das Bild ist leer.")
    side = min(w, h)
    left = (w - side) // 2
    top = (h - side) // 2
    im = im.crop((left, top, left + side, top + side))
    if side > MAX_PX:
        resample = Image.Resampling.LANCZOS if hasattr(Image, "Resampling") else Image.LANCZOS
        im = im.resize((MAX_PX, MAX_PX), resample)
    out = io.BytesIO()
    im.save(out, format="PNG", optimize=True)
    return out.getvalue()


def identicon_svg(seed, label=""):
    """5×5 symmetric identicon. `seed` is the public key or the participant id."""
    digest = hashlib.sha256((seed or "bridge").encode("utf-8")).digest()
    hue = digest[0] * 360 // 256
    cells = []
    for y in range(5):
        for x in range(3):
            bit = digest[1 + y * 3 + x] & 1
            if not bit:
                continue
            for xx in (x, 4 - x):
                cells.append((xx, y))
    rects = "".join(
        '<rect x="%d" y="%d" width="1" height="1"/>' % (x, y) for x, y in cells)
    title = "<title>%s</title>" % _xml(label) if label else ""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 5 5" shape-rendering="crispEdges" '
        'role="img" aria-label="%s">%s<rect width="5" height="5" fill="hsl(%d,38%%,46%%)"/>'
        '<g fill="hsl(%d,45%%,92%%)">%s</g></svg>'
        % (_xml(label or "Profilbild"), title, hue, hue, rects)
    )


def _xml(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
