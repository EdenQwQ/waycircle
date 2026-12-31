"""Local Tesseract hOCR recognition and character-level selection."""

import os
import re
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from io import BytesIO
from itertools import groupby

from PIL import Image, ImageOps

from .geometry import Pass, Pixels, Point, Rect, Size, clamp


@dataclass(frozen=True, slots=True)
class Glyph:
    text: str
    box: Rect
    line: int
    word: int


def parse_hocr(data: bytes, origin: Point, scale: Point) -> list[Glyph]:
    """Map hOCR pixel boxes (top-left origin) back onto the logical output."""
    x0, y0 = origin
    sx, sy = scale
    glyphs = []
    word_id = 0
    lines = (
        elem
        for elem in ET.fromstring(data).iter()
        if elem.get("class") in ("ocr_line", "ocr_header", "ocr_caption", "ocr_textfloat")
    )
    for line_id, line in enumerate(lines):
        for word in line.iter():
            if word.get("class") != "ocrx_word":
                continue
            word_id += 1
            for char in word.iter():
                if char.get("class") != "ocrx_cinfo" or not char.text:
                    continue
                match = re.search(r"\bx_bboxes (\d+) (\d+) (\d+) (\d+)", char.get("title", ""))
                if not match:
                    continue
                lft, top, right, bottom = map(int, match.groups())
                box = Rect(x0 + lft * sx, y0 + top * sy, (right - lft) * sx, (bottom - top) * sy)
                if box.w > 0 and box.h > 0:
                    glyphs.append(Glyph(char.text, box, line_id, word_id))
    return _align_full_width(glyphs)


def _align_full_width(glyphs: list[Glyph]) -> list[Glyph]:
    """Correct uneven hOCR segmentation in runs of full-width CJK characters.

    A single ideograph can have its radicals assigned to the next box. Use
    equal cells only when the run as a whole has a square character pitch.
    """

    def key(g):
        return g.line, unicodedata.east_asian_width(g.text[0]) in "WF"

    aligned = []
    for (_, wide), group in groupby(glyphs, key):
        run = list(group)
        if wide and len(run) >= 2:
            left = min(g.box.x for g in run)
            top = min(g.box.y for g in run)
            height = max(g.box.bottom for g in run) - top
            pitch = (max(g.box.right for g in run) - left) / len(run)
            if 0.78 * height <= pitch <= 1.35 * height:
                for i, glyph in enumerate(run):
                    box = Rect(left + pitch * i, top, pitch, height).expanded(-min(0.8, pitch / 8))
                    aligned.append(replace(glyph, box=box))
                continue
        aligned.extend(run)
    return aligned


def recognize(image: Image.Image, crop: Pixels, screen: Size, languages: str) -> list[Glyph]:
    """Keep small text legible to Tesseract and add a blank margin for tight crops."""
    tile = image.crop(crop).convert("L")
    sx, sy = screen[0] / image.width, screen[1] / image.height
    # Upsample low-DPI text, but bound the working set on large monitors.
    factor = min(2 if sx > 0.66 else 1, 4096 / max(tile.size))
    if factor != 1:
        scaled = (max(1, round(tile.width * factor)), max(1, round(tile.height * factor)))
        sx, sy = sx * tile.width / scaled[0], sy * tile.height / scaled[1]
        tile = tile.resize(scaled, Image.Resampling.LANCZOS)
    if tile.resize((1, 1)).getpixel((0, 0)) < 128:
        tile = ImageOps.invert(tile)
    pad = 12
    tile = ImageOps.expand(ImageOps.autocontrast(tile), pad, fill=255)
    origin = (
        crop[0] * screen[0] / image.width - pad * sx,
        crop[1] * screen[1] / image.height - pad * sy,
    )
    buf = BytesIO()
    tile.save(buf, format="PPM")
    result = subprocess.run(
        [
            "tesseract",
            "stdin",
            "stdout",
            "-l",
            languages,
            "--psm",
            "6",
            "-c",
            "hocr_char_boxes=1",
            "-c",
            "tessedit_create_hocr=1",
        ],
        input=buf.getvalue(),
        check=False,
        capture_output=True,
        timeout=30,
        env={**os.environ, "OMP_THREAD_LIMIT": "2"},
    )
    if result.returncode or b"Failed loading language" in result.stderr:
        raise RuntimeError(f"Check OCR languages ({languages}) with tesseract --list-langs")
    return parse_hocr(result.stdout, origin, (sx, sy))


def _row_box(row: list[Glyph]) -> Rect:
    left = min(g.box.x for g in row)
    top = min(g.box.y for g in row)
    return Rect(
        left, top, max(g.box.right for g in row) - left, max(g.box.bottom for g in row) - top
    )


def rows_on_path(glyphs: list[Glyph], passes: tuple[Pass, ...]) -> list[Glyph]:
    """Match each sweep to at most one intersected or underlined OCR row."""
    rows = {line: _row_box(list(group)) for line, group in groupby(glyphs, key=lambda g: g.line)}
    hits = set()
    for sweep in passes:
        left, right = sorted((sweep.start[0], sweep.end[0]))
        matches = []
        for line, box in rows.items():
            lo, hi = max(left, box.x), min(right, box.right)
            if hi < lo:
                continue
            y = sweep.y_at((lo + hi) / 2)
            # A short gap under the baseline is common for an underline. Give
            # a smaller allowance above a row to avoid picking the next line.
            if box.y - min(3, box.h * 0.2) <= y <= box.bottom + clamp(box.h * 0.6, 5, 14):
                target = box.y + 0.72 * box.h
                matches.append((abs(y - target), -(hi - lo), line))
        if matches:
            hits.add(min(matches)[2])
    return [glyph for glyph in glyphs if glyph.line in hits]


def separator(prev: Glyph, current: Glyph) -> str:
    if prev.line != current.line:
        return "\n"
    if prev.word == current.word:
        return ""
    # Tesseract can report a separate word for every ideograph.
    a, b = prev.text[-1], current.text[0]
    if (
        unicodedata.east_asian_width(a) in "WF"
        and unicodedata.east_asian_width(b) in "WF"
        or b in "，。！：；？、）》」』,.!?:;"
        or a in "（《「『"
    ):
        return ""
    return " "


class Selection:
    """A selection in reading order. A Ctrl drag can add or remove separate runs."""

    def __init__(self, glyphs: list[Glyph]):
        self.glyphs = glyphs
        self._lines = []
        self.rows = []
        for _, group in groupby(range(len(glyphs)), key=lambda i: glyphs[i].line):
            indices = list(group)
            box = _row_box([glyphs[i] for i in indices])
            self.rows.append(box)
            self._lines.append((box.y, box.bottom, indices))
        self.chosen: set[int] = set()
        self.anchor: int | None = None
        self._base: set[int] = set()
        self._remove = False

    @property
    def text(self) -> str:
        parts = []
        prev = None
        for i in sorted(self.chosen):
            char = self.glyphs[i]
            if prev is not None:
                parts.append(separator(prev, char))
            parts.append(char.text)
            prev = char
        return "".join(parts)

    def nearest(self, point: Point) -> int:
        """Resolve the row first, so dragging past a short line selects its end."""
        x, y = point
        _, _, row = min(self._lines, key=lambda line: max(line[0] - y, y - line[1], 0))
        return min(row, key=lambda i: abs(self.glyphs[i].box.center[0] - x))

    def begin(self, index: int, *, toggle=False, extend=False, word=False):
        self._base = self.chosen.copy() if toggle else set()
        self._remove = index in self._base
        if self.anchor is None or not extend:
            self.anchor = index
        if word:
            self._apply({i for i, g in enumerate(self.glyphs) if g.word == self.glyphs[index].word})
        else:
            self.drag(index)

    def drag(self, index: int):
        if self.anchor is not None:
            start, end = sorted((self.anchor, index))
            self._apply(set(range(start, end + 1)))

    def _apply(self, run: set[int]):
        self.chosen = self._base - run if self._remove else self._base | run

    def all(self):
        self.chosen = set(range(len(self.glyphs)))
        self.anchor = 0
