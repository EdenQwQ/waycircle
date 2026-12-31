"""Gesture and crop geometry. Coordinates are logical, relative to one output."""

from dataclasses import dataclass
from itertools import pairwise
from math import ceil, dist, floor
from typing import Self

Point = tuple[float, float]
Size = tuple[int, int]
Pixels = tuple[int, int, int, int]


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(value, high))


@dataclass(frozen=True, slots=True)
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def center(self) -> Point:
        return self.x + self.w / 2, self.y + self.h / 2

    @classmethod
    def around(cls, points: list[Point]) -> Self:
        xs, ys = zip(*points)
        return cls(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))

    def contains(self, point: Point, pad: float = 0) -> bool:
        x, y = point
        return self.x - pad <= x <= self.right + pad and self.y - pad <= y <= self.bottom + pad

    def expanded(self, pad: float) -> Self:
        return type(self)(self.x - pad, self.y - pad, self.w + 2 * pad, self.h + 2 * pad)

    def clipped(self, size: Size) -> Self:
        w, h = size
        x, y = clamp(self.x, 0, w), clamp(self.y, 0, h)
        return type(self)(x, y, clamp(self.right, x, w) - x, clamp(self.bottom, y, h) - y)

    def hit(self, point: Point) -> str:
        """Return the edge(s) being adjusted, or 'move' for the interior."""
        if not self.contains(point, 8):
            return ""
        x, y = point
        vertical = "n" if abs(y - self.y) <= 8 else "s" if abs(y - self.bottom) <= 8 else ""
        horizontal = "w" if abs(x - self.x) <= 8 else "e" if abs(x - self.right) <= 8 else ""
        return vertical + horizontal or "move"

    def adjusted(self, handle: str, delta: Point, size: Size) -> Self:
        dx, dy = delta
        w, h = size
        if handle == "move":
            return type(self)(
                clamp(self.x + dx, 0, w - self.w), clamp(self.y + dy, 0, h - self.h), self.w, self.h
            )
        left = clamp(self.x + dx, 0, self.right - 12) if "w" in handle else self.x
        top = clamp(self.y + dy, 0, self.bottom - 12) if "n" in handle else self.y
        right = clamp(self.right + dx, self.x + 12, w) if "e" in handle else self.right
        bottom = clamp(self.bottom + dy, self.y + 12, h) if "s" in handle else self.bottom
        return type(self)(left, top, right - left, bottom - top)

    def pixels(self, screen: Size, image: Size) -> Pixels:
        """Map outward to native pixels, including fractional and rounded scales."""
        sx, sy = image[0] / screen[0], image[1] / screen[1]
        box = self.clipped(screen)
        x, y = floor(box.x * sx), floor(box.y * sy)
        r, b = min(image[0], ceil(box.right * sx)), min(image[1], ceil(box.bottom * sy))
        return x, y, r, b


@dataclass(frozen=True, slots=True)
class Pass:
    """One straight sweep of a text gesture, in either direction."""

    start: Point
    end: Point

    @property
    def width(self):
        return abs(self.end[0] - self.start[0])

    @property
    def rise(self):
        return abs(self.end[1] - self.start[1])

    def y_at(self, x: float) -> float:
        (x1, y1), (x2, y2) = self.start, self.end
        if x2 == x1:
            return (y1 + y2) / 2
        return y1 + (y2 - y1) * clamp((x - x1) / (x2 - x1), 0, 1)


@dataclass(frozen=True, slots=True)
class Gesture:
    region: Rect
    passes: tuple[Pass, ...] = ()

    def reading_area(self, size: Size) -> Rect:
        # OCR needs room above underlines and on both sides of strike-throughs.
        # This padding is separate from the actual path bounds.
        b = self.region
        return Rect(b.x - 12, b.y - 40, b.w + 24, b.h + 66).clipped(size)


def _simplified(points: list[Point], tolerance: float) -> list[Point]:
    """Iterative Ramer-Douglas-Peucker. Preserve corners and reversals, ignore jitter."""
    keep = [0]
    pending = [(0, len(points) - 1)]
    while pending:
        first, last = pending.pop()
        x, y = points[first]
        dx, dy = points[last][0] - x, points[last][1] - y
        length2 = dx * dx + dy * dy
        worst, pivot = tolerance**2, None
        for i in range(first + 1, last):
            u, v = points[i][0] - x, points[i][1] - y
            t = clamp((u * dx + v * dy) / length2, 0, 1) if length2 else 0
            error = (u - t * dx) ** 2 + (v - t * dy) ** 2
            if error > worst:
                worst, pivot = error, i
        if pivot is None:
            keep.append(last)
        else:
            pending.extend(((pivot, last), (first, pivot)))
            # A complicated outline is already a region, no need to simplify it further.
            if len(pending) + len(keep) > 96:
                return []
    return [points[i] for i in keep]


def _text_passes(points: list[Point], box: Rect) -> tuple[Pass, ...]:
    span = max(box.w, box.h)
    if span < 14:
        return ()
    simplified = _simplified(points, clamp(span * 0.035, 4.5, 8))
    if len(simplified) == 2:
        return (Pass(*simplified),)
    if not simplified or box.w < 22:
        return ()

    # A zig-zag has long, flat runs joined by short turns or diagonals. Test the
    # runs individually so a diagonal return across intervening text never counts.
    runs = []
    for a, b in pairwise(simplified):
        edge = Pass(a, b)
        if edge.width < max(18, box.w * 0.16) or edge.rise > max(4, min(12, edge.width * 0.14)):
            continue
        if runs and runs[-1].end == a and (a[0] - runs[-1].start[0]) * (b[0] - a[0]) > 0:
            runs[-1] = Pass(runs[-1].start, b)
        else:
            runs.append(edge)
    if len(runs) < 2:
        return ()
    # Reject the short tangents of curves and outlines returning to their origin.
    end_slack = max(10, min(24, box.w * 0.08))
    if (
        dist(points[0], runs[0].start) > end_slack
        or dist(points[-1], runs[-1].end) > end_slack
        or max(r.width for r in runs) < 0.52 * box.w
    ):
        return ()
    levels = [(r.start[1] + r.end[1]) / 2 for r in runs]
    if abs(levels[-1] - levels[0]) < 7:
        return ()
    direction = 1 if levels[-1] > levels[0] else -1
    if any((v - u) * direction < -4 for u, v in pairwise(levels)):
        return ()
    return tuple(runs)


def gesture(points: list[Point], size: Size) -> Gesture | None:
    """The full extent of any stroke is its crop, regardless of loop closure."""
    if len(points) < 2:
        return None
    box = Rect.around(points).clipped(size)
    if max(box.w, box.h) < 3:
        return None
    return Gesture(box, _text_passes(points, box))
