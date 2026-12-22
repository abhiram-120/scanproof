"""Clean up the page and read the words with their positions."""
from dataclasses import dataclass

import cv2
import numpy as np
import pytesseract

LANGS = "eng+ita+deu+fra"
WIDTH = 1800
MAX_PAGES = 3


@dataclass
class Word:
    text: str
    conf: float
    x: int
    y: int
    w: int
    h: int

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2


def load(data: bytes) -> np.ndarray:
    """Image or PDF to one tall BGR image. Raises ValueError with a message a person can act on."""
    if data[:5] == b"%PDF-":
        import pypdfium2 as pdfium
        try:
            pdf = pdfium.PdfDocument(data)
        except Exception as e:
            raise ValueError("This PDF could not be opened. It may be damaged or password protected.") from e
        if len(pdf) > MAX_PAGES:
            raise ValueError(f"This PDF has {len(pdf)} pages. Upload one invoice of up to {MAX_PAGES} pages.")
        pages = [cv2.cvtColor(np.array(p.render(scale=2.5).to_pil().convert("RGB")), cv2.COLOR_RGB2BGR) for p in pdf]
        w = max(p.shape[1] for p in pages)
        return np.vstack([cv2.copyMakeBorder(p, 0, 0, 0, w - p.shape[1], cv2.BORDER_CONSTANT, value=(255,) * 3) for p in pages])
    from io import BytesIO
    from PIL import Image, ImageOps
    try:
        im = Image.open(BytesIO(data))
        if im.width * im.height > 40_000_000:
            raise ValueError("This image is too large. Scan at 300 dpi or less.")
        im = ImageOps.exif_transpose(im).convert("RGB")  # phone photos carry their rotation here
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("This file is not a readable PDF, JPG or PNG.") from e
    if min(im.size) < 300:
        raise ValueError("This image is too small to read. Scan at 150 dpi or more.")
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)


def flatten(gray):
    """Remove shadows: divide by the paper colour around each pixel."""
    small = cv2.resize(gray, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    paper = cv2.medianBlur(cv2.dilate(small, np.ones((5, 5), np.uint8)), 31)
    paper = cv2.resize(paper, (gray.shape[1], gray.shape[0]), interpolation=cv2.INTER_LINEAR)
    return cv2.divide(gray, np.maximum(paper, 1), scale=255)


def tilt(flat):
    """Angle that makes rows of text sharpest in a horizontal projection."""
    s = cv2.resize(flat, (900, int(900 * flat.shape[0] / flat.shape[1])), interpolation=cv2.INTER_AREA)
    s = cv2.medianBlur(s, 3)
    ink = np.where(s < 165, 255, 0).astype(np.uint8)
    my, mx = int(ink.shape[0] * 0.05), int(ink.shape[1] * 0.06)  # ignore the scanner's dark edges
    ink[:my], ink[-my:], ink[:, :mx], ink[:, -mx:] = 0, 0, 0, 0
    h, w = ink.shape

    def score(a):
        r = cv2.warpAffine(ink, cv2.getRotationMatrix2D((w / 2, h / 2), a, 1), (w, h), flags=cv2.INTER_LINEAR)
        return float(np.sum(np.diff(r.sum(axis=1, dtype=np.float64)) ** 2))

    best = max(np.arange(-6, 6.1, 0.4), key=score)
    return float(max(np.arange(best - 0.4, best + 0.41, 0.1), key=score))


def straighten(bgr):
    """Returns the page to show and the grey page to read, both upright and the same size."""
    f = WIDTH / bgr.shape[1]
    bgr = cv2.resize(bgr, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC if f > 1 else cv2.INTER_AREA)
    a = tilt(flatten(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)))
    if abs(a) >= 0.1:
        h, w = bgr.shape[:2]
        bgr = cv2.warpAffine(bgr, cv2.getRotationMatrix2D((w / 2, h / 2), a, 1), (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    # a coloured stamp is lighter in one channel than black ink is, so the brightest channel fades it
    bright = flatten(bgr.max(axis=2))
    return bgr, without_rules(cv2.GaussianBlur(bright, (0, 0), 0.8)), a


def _pass(gray, psm):
    d = pytesseract.image_to_data(gray, lang=LANGS, config=f"--oem 1 --psm {psm}", output_type=pytesseract.Output.DICT)
    out = []
    for i, t in enumerate(d["text"]):
        t = t.strip()
        if t and float(d["conf"][i]) > 0 and any(c.isalnum() or c in "€£$" for c in t):
            out.append(Word(t, float(d["conf"][i]), d["left"][i], d["top"][i], d["width"][i], d["height"][i]))
    return out


def without_rules(gray):
    """Erase table lines. Boxed text is the most common reason OCR drops a value."""
    ink = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 41, 10)
    out = gray.copy()
    for flat in (True, False):
        size = lambda n: (n, 1) if flat else (1, n)
        lines = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, size(80)))
        lines = cv2.morphologyEx(lines, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, size(41)))
        n, lab, st, _ = cv2.connectedComponentsWithStats(lines)
        for i in range(1, n):
            x, y, w, h, _ = st[i]
            length, thick = (w, h) if flat else (h, w)
            if length > 90 and thick <= max(7, length / 60):  # long and thin
                near = [ink[max(0, y - 6):max(0, y - 3), x:x + w], ink[y + h + 3:y + h + 6, x:x + w]] if flat else [ink[y:y + h, max(0, x - 6):max(0, x - 3)], ink[y:y + h, x + w + 3:x + w + 6]]
                if max((b.mean() / 255 for b in near if b.size), default=0) > 0.22:
                    continue  # ink on both sides means this is a row of letters, not a rule
                y0, x0 = max(0, y - 2), max(0, x - 2)
                m = cv2.dilate((lab[y0:y + h + 2, x0:x + w + 2] == i).astype(np.uint8), np.ones((3, 3), np.uint8))
                out[y0:y + h + 2, x0:x + w + 2][m > 0] = 255
    return out


def words(gray):
    """Two page-level passes. One finds scattered text, the other follows lines; each misses words the other sees."""
    keep = _pass(gray, 11)
    for w in _pass(gray, 4):
        over = [k for k in keep if min(k.x + k.w, w.x + w.w) - max(k.x, w.x) > 0.3 * min(k.w, w.w) and min(k.y + k.h, w.y + w.h) - max(k.y, w.y) > 0.4 * min(k.h, w.h)]
        if not over:
            keep.append(w)
        elif len(over) == 1 and w.conf > over[0].conf + 5:
            keep[keep.index(over[0])] = w
    return keep


def reread(gray, box, kind):
    """Separate looks at one value: cropped, enlarged, different OCR settings. Yields text until the caller is satisfied."""
    x, y, w, h = box
    py, px = max(5, h // 4), max(4, h // 6)
    crop = gray[max(0, y - py):y + h + py, max(0, x - px):x + w + px]
    if crop.size == 0:
        return
    allow = ' -c tessedit_char_whitelist="0123456789.,€£$ "' if kind == "money" else ""
    lang = LANGS if kind in ("name", "date") else "eng"
    for size, hard in ((44, False), (64, True)):
        f = size / max(h, 1)
        c = cv2.resize(crop, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
        if hard:
            c = cv2.threshold(c, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
        c = cv2.copyMakeBorder(c, 24, 24, 24, 24, cv2.BORDER_CONSTANT, value=255)
        yield pytesseract.image_to_string(c, lang=lang, config="--oem 1 --psm 7" + allow).strip()
