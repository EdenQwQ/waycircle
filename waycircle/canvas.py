"""The frozen output and animated selection. GTK composites the textures on the GPU."""

from math import cos, pi, sin
from time import monotonic

import cairo
from PIL import Image, ImageFilter

from .colors import Colors, rgb
from .geometry import Point, Rect
from .gtk import Gdk, GLib, Graphene, Gsk, Gtk
from .ocr import Selection


def _texture(image):
    pixels = GLib.Bytes.new(image.tobytes())
    return Gdk.MemoryTexture.new(
        image.width, image.height, Gdk.MemoryFormat.R8G8B8, pixels, image.width * 3
    )


def _bounds(box):
    return Graphene.Rect().init(box.x, box.y, box.w, box.h)


def _color(hex_value, alpha=1):
    color = Gdk.RGBA()
    color.parse(hex_value)
    color.alpha = alpha
    return color


def _stop(offset, color, alpha):
    stop = Gsk.ColorStop()
    stop.offset = offset
    stop.color = _color(color, alpha)
    return stop


def _spectrum(box, colors):
    gradient = cairo.LinearGradient(box.x, box.y, box.right, box.bottom)
    for stop, color in zip((0, 0.55, 1), colors.gradient):
        gradient.add_color_stop_rgb(stop, *rgb(color))
    return gradient


class Canvas(Gtk.Widget):
    def __init__(self, image: Image.Image, animate: bool, colors: Colors):
        super().__init__(hexpand=True, vexpand=True)
        self.colors = colors
        self.original = _texture(image)
        # A small blurred texture can be composited repeatedly without filtering the
        # full-resolution screenshot each frame. Only the original is ever cropped.
        soft = image.copy()
        soft.thumbnail((520, 520), Image.Resampling.BILINEAR)
        self.haze = _texture(soft.filter(ImageFilter.GaussianBlur(3)))
        self.region: Rect | None = None
        self.stroke: list[Point] = []
        self.selection: Selection | None = None
        self.hover: int | None = None
        self.highlight_rows = False
        self.scanning = False
        self.started = monotonic()
        self.time = 0.0 if animate else 1.0
        self.set_cursor_from_name("crosshair")
        if animate:
            self.add_tick_callback(self._tick)

    @property
    def size(self):
        return self.get_width(), self.get_height()

    def _tick(self, widget, clock):
        elapsed = monotonic() - self.started
        if elapsed - self.time >= 1 / 30 and (not self.region or self.scanning or self.time < 0.4):
            self.time = elapsed
            self.queue_draw()
        return True

    def do_snapshot(self, snapshot):
        w, h = self.size
        screen = _bounds(Rect(0, 0, w, h))
        snapshot.append_texture(self.original, screen)
        snapshot.push_opacity(0.29 if not self.region else 0.46)
        snapshot.append_texture(self.haze, screen)
        snapshot.pop()
        snapshot.append_color(_color(self.colors.shade, 0.35 if not self.region else 0.55), screen)
        self._fog(snapshot, screen, w, h)
        if self.selection and self.highlight_rows:
            for row in self.selection.rows:
                snapshot.push_clip(_bounds(row.expanded(3).clipped(self.size)))
                snapshot.append_texture(self.original, screen)
                snapshot.pop()
            self._letters(snapshot.append_cairo(_bounds(self.region.expanded(10))))
        elif self.region and self.region.w > 0 and self.region.h > 0:
            box = self.region
            bounds = _bounds(box)
            # init_from_rect returns a borrowed pointer. Keep the owner alive
            # until GTK has copied the outline into the render node.
            outline = Gsk.RoundedRect()
            outline.init_from_rect(bounds, 1)
            snapshot.append_outset_shadow(outline, _color(self.colors.shade, 0.44), 0, 6, 3, 26)
            snapshot.push_clip(bounds)
            snapshot.append_texture(self.original, screen)
            snapshot.pop()
            ctx = snapshot.append_cairo(_bounds(box.expanded(10)))
            if self.selection:
                self._letters(ctx)
            if self.scanning:
                self._scan(ctx, box)
            self._frame(ctx, box)
        if self.stroke:
            self._ink(snapshot)

    def _fog(self, snapshot, screen, w, h):
        # Broad translucent pools breathe independently along the perimeter.
        t = self.time * 0.66
        lights = [
            (0.18 + 0.17 * sin(t), -0.09, 0.66, 0.53, self.colors.start),
            (1.06, 0.28 + 0.18 * cos(t * 0.8), 0.45, 0.83, self.colors.middle),
            (0.65 + 0.22 * sin(t + 2), 1.08, 0.64, 0.54, self.colors.end),
            (-0.06, 0.7 + 0.12 * cos(t + 1), 0.41, 0.72, self.colors.middle),
        ]
        intensity = 0.32 if not self.region else 0.14
        for x, y, rx, ry, color in lights:
            stops = [
                _stop(0, color, intensity),
                _stop(0.5, color, intensity * 0.32),
                _stop(1, color, 0),
            ]
            snapshot.append_radial_gradient(
                screen, Graphene.Point().init(w * x, h * y), w * rx, h * ry, 0, 1, stops
            )
        if not self.region:
            # Feathered inner glow at the four screen edges.
            for x, y, dx, dy, hue in [
                (0, 0, 0, 44, self.colors.start),
                (0, 0, 44, 0, self.colors.middle),
                (w, h, 0, -44, self.colors.end),
                (w, h, -44, 0, self.colors.middle),
            ]:
                stops = [
                    _stop(0, hue, 0.67),
                    _stop(0.046, hue, 0.22),
                    _stop(0.3, hue, 0.08),
                    _stop(1, hue, 0),
                ]
                snapshot.append_linear_gradient(
                    screen,
                    Graphene.Point().init(x, y),
                    Graphene.Point().init(x + dx, y + dy),
                    stops,
                )

    def _ink(self, snapshot):
        box = Rect.around(self.stroke).expanded(14)
        ctx = snapshot.append_cairo(_bounds(box))
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.move_to(*self.stroke[0])
        for (x, y), (u, v) in zip(self.stroke, self.stroke[1:]):
            ctx.curve_to(x, y, x, y, (x + u) / 2, (y + v) / 2)
        ctx.line_to(*self.stroke[-1])
        for width, opacity in ((18, 0.1), (10, 0.21)):
            ctx.set_source_rgba(*rgb(self.colors.middle), opacity)
            ctx.set_line_width(width)
            ctx.stroke_preserve()
        ctx.set_source(_spectrum(box, self.colors))
        ctx.set_line_width(4)
        ctx.stroke()
        ctx.arc(*self.stroke[-1], 4.3, 0, 2 * pi)
        ctx.set_source_rgb(*rgb(self.colors.text))
        ctx.fill()

    def _frame(self, ctx, box):
        ctx.rectangle(box.x - 1, box.y - 1, box.w + 2, box.h + 2)
        ctx.set_source_rgba(*rgb(self.colors.shade), 0.45)
        ctx.set_line_width(4)
        ctx.stroke_preserve()
        ctx.set_source(_spectrum(box, self.colors))
        ctx.set_line_width(2)
        ctx.stroke()
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        leg = min(15, box.w / 4, box.h / 4)
        for x, dx in ((box.x - 1, leg), (box.right + 1, -leg)):
            for y, dy in ((box.y - 1, leg), (box.bottom + 1, -leg)):
                ctx.move_to(x + dx, y)
                ctx.line_to(x, y)
                ctx.line_to(x, y + dy)
        ctx.set_source_rgb(*rgb(self.colors.text))
        ctx.set_line_width(3.5)
        ctx.stroke()

    def _scan(self, ctx, box):
        y = box.y + box.h * (0.5 - 0.5 * cos(self.time * 4))
        gradient = cairo.LinearGradient(0, y - 26, 0, y + 26)
        for stop, opacity in ((0, 0), (0.5, 0.64), (1, 0)):
            gradient.add_color_stop_rgba(stop, *rgb(self.colors.start), opacity)
        ctx.rectangle(box.x, box.y, box.w, box.h)
        ctx.set_source(gradient)
        ctx.fill()

    def _letters(self, ctx):
        for i, glyph in enumerate(self.selection.glyphs):
            selected = i in self.selection.chosen
            b = glyph.box.expanded(0.8)
            ctx.rectangle(b.x, b.y, b.w, b.h)
            if selected:
                ctx.set_source_rgba(*rgb(self.colors.selection), 0.48)
            else:
                ctx.set_source_rgba(*rgb(self.colors.middle), 0.32 if i == self.hover else 0.09)
            ctx.fill_preserve()
            ctx.set_source_rgba(*rgb(self.colors.selection), 0.96 if selected else 0.60)
            ctx.set_line_width(1.7 if i == self.hover else 0.9)
            ctx.stroke()
