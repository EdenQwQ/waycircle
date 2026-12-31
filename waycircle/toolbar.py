"""Native, keyboard-accessible floating controls over the selection canvas."""

from enum import Enum, auto
from math import pi
from string import Template

import cairo

from .colors import rgb
from .geometry import clamp
from .gtk import Gdk, Gtk, Pango


class Mode(Enum):
    DRAW = auto()
    REGION = auto()
    READING = auto()
    TEXT = auto()
    CONFIRM = auto()
    BUSY = auto()
    DONE = auto()


STYLE = Template("""
.waycircle {
  font-family: Inter, "Noto Sans", sans-serif;
  font-size: 14px;
  font-weight: 550;
  color: $text;
}
.waycircle .bar, .waycircle .badge, .waycircle .message {
  background: alpha($surface, 0.97);
  color: $text;
  border: 1px solid alpha($text, .24);
  border-radius: 28px;
  padding: 7px;
  box-shadow: 0 8px 24px alpha($shade, .35), 0 2px 4px alpha(black, .19);
}
.waycircle .bar button {
  min-height: 36px;
  min-width: 36px;
  margin: 0;
  padding: 0;
  color: $text;
  border: none;
  border-radius: 20px;
  background: transparent;
  box-shadow: none;
  text-shadow: none;
  transition: background-color 100ms ease;
}
.waycircle .bar button.wide { padding: 0 13px; }
.waycircle .bar button.paste { background-color: mix($surface, $text, .11); color: $text; }
.waycircle .bar button:hover { background-color: mix($surface, $text, .2); }
.waycircle .bar button:active { background-color: mix($surface, $text, .28); }
.waycircle .bar button:disabled { opacity: .44; }
.waycircle .bar button.primary { background: $accent; color: $on_accent; }
.waycircle .bar button.primary:hover { background-color: mix($accent, $text, .34); }
.waycircle .bar button.primary:active { background-color: mix($accent, $on_accent, .18); }
.waycircle .bar separator { background: mix($surface, $text, .21); min-width: 1px; margin: 8px 5px; }
.waycircle .bar .note { margin: 0 10px; }
.waycircle .bar .preview { color: $start; }
.waycircle .badge { font-size: 12px; border-radius: 14px; padding: 4px 10px; }
.waycircle .message { font-size: 14px; border-radius: 20px; padding: 10px 16px; }
""")


def draw_icon(area, ctx, width, height, options):
    """Stroked 24-unit icons stay consistent across desktop icon themes."""
    name, colors = options
    ctx.scale(width / 24, height / 24)
    color = area.get_color()
    ctx.set_source_rgba(color.red, color.green, color.blue, color.alpha)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    ctx.set_line_width(1.85)

    def line(*points):
        ctx.move_to(*points[0])
        for point in points[1:]:
            ctx.line_to(*point)
        ctx.stroke()

    if name == "circle":
        gradient = cairo.LinearGradient(3, 3, 21, 21)
        for stop, tint in zip((0, 0.5, 1), colors.gradient):
            gradient.add_color_stop_rgb(stop, *rgb(tint))
        ctx.set_source(gradient)
        ctx.set_line_width(2.1)
        ctx.move_to(17, 6)
        ctx.curve_to(12, 2, 0, 10, 4, 18)
        ctx.curve_to(8, 25, 22, 17, 21, 8)
        ctx.curve_to(20, 3, 14, 0, 7, 4)
        ctx.stroke()
    elif name == "underline":
        ctx.set_source_rgb(*rgb(colors.start))
        line((6, 7), (6, 4), (18, 4), (18, 7))
        line((12, 4), (12, 15))
        line((9, 15), (15, 15))
        line((3, 20), (21, 20))
    elif name == "save":
        line((12, 3), (12, 15))
        line((7, 10), (12, 15), (17, 10))
        line((4, 15), (4, 20), (20, 20), (20, 15))
    elif name == "text":
        line((4, 7), (4, 4), (20, 4), (20, 7))
        line((12, 4), (12, 20))
        line((8, 20), (16, 20))
    elif name == "search":
        ctx.arc(10, 10, 6.8, 0, pi * 2)
        ctx.stroke()
        line((15, 15), (21, 21))
    elif name == "copy":
        ctx.rectangle(8, 8, 12, 13)
        ctx.stroke()
        line((4, 15), (4, 3), (15, 3))
    elif name == "back":
        line((11, 5), (4, 12), (11, 19))
        line((5, 12), (20, 12))
    elif name == "close":
        line((6, 6), (18, 18))
        line((18, 6), (6, 18))
    elif name == "reset":
        ctx.arc(12, 12, 8, -pi * 0.8, pi * 0.88)
        ctx.stroke()
        line((4, 3), (4, 9), (10, 9))
    elif name == "done":
        ctx.set_source_rgb(*rgb(colors.start))
        line((4, 12), (10, 18), (20, 6))


def icon(name, colors, size=18):
    area = Gtk.DrawingArea(content_width=size, content_height=size, valign=Gtk.Align.CENTER)
    area.set_draw_func(draw_icon, (name, colors))
    return area


class Controls(Gtk.Overlay):
    def __init__(self, canvas, action, width):
        super().__init__(child=canvas)
        self.canvas = canvas
        self.action = action
        self.compact = width < 535
        self.short_search = width < 610
        self.add_css_class("waycircle")
        self.bar = Gtk.Box(spacing=3, css_classes=["bar"])
        self.badge = Gtk.Label(css_classes=["badge"], visible=False, can_target=False)
        self.message = Gtk.Label(
            css_classes=["message"],
            visible=False,
            can_target=False,
            ellipsize=Pango.EllipsizeMode.MIDDLE,
            max_width_chars=65,
        )
        for child in (self.badge, self.bar, self.message):
            self.add_overlay(child)
        self.connect("get-child-position", self._position)
        provider = Gtk.CssProvider()
        provider.load_from_data(STYLE.substitute(vars(canvas.colors)).encode())
        Gtk.StyleContext.add_provider_for_display(
            self.get_display(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self.show_mode(Mode.DRAW)

    def _position(self, overlay, child, allocation):
        w, h = self.get_width(), self.get_height()
        box = self.canvas.region
        _, width, *_ = child.measure(Gtk.Orientation.HORIZONTAL, -1)
        width = min(width, max(1, w - 16))
        _, height, *_ = child.measure(Gtk.Orientation.VERTICAL, width)
        x, y = (w - width) / 2, h - height - 36
        if child == self.message:
            y = 24 if not box or box.y > height + 60 else h - height - 24
        elif box and child == self.badge:
            x, y = box.x, box.y - height - 10
            if y < 6:
                y = box.bottom + 10
        elif box:
            x = box.center[0] - width / 2
            y = box.bottom + 18
            if y + height + 12 > h:
                y = box.y - height - 18
            if y < 12:
                # A nearly full-screen crop can leave no room on either side.
                y = h - height - 14
        allocation.x = int(clamp(x, 8, w - width - 8))
        allocation.y = int(clamp(y, 6, h - height - 6))
        allocation.width, allocation.height = width, height
        return True

    def _note(self, text, symbol=None):
        group = Gtk.Box(spacing=8, css_classes=["note"], valign=Gtk.Align.CENTER)
        if symbol:
            group.append(icon(symbol, self.canvas.colors, 23))
        label = Gtk.Label(
            label=text,
            ellipsize=Pango.EllipsizeMode.END,
            max_width_chars=18 if self.compact else 30,
        )
        group.append(label)
        self.bar.append(group)
        return label

    def _separator(self):
        self.bar.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))

    def _button(self, name, label, tip, *, primary=False):
        button = Gtk.Button(tooltip_text=tip, cursor=Gdk.Cursor.new_from_name("pointer"))
        button.update_property([Gtk.AccessibleProperty.LABEL], [label or tip])
        content = Gtk.Box(spacing=7, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        text_only = name in ("all", "google", "yandex")
        if not text_only:
            content.append(icon(name, self.canvas.colors))
        if label and (not self.compact or text_only or primary):
            button.add_css_class("wide")
            content.append(Gtk.Label(label=label))
        button.set_child(content)
        if primary:
            button.add_css_class("primary")
        elif name in ("google", "yandex"):
            button.add_css_class("paste")
        button.connect("clicked", lambda *_: self.action(name))
        self.bar.append(button)
        return button

    def show_mode(self, mode, status=""):
        while child := self.bar.get_first_child():
            self.bar.remove(child)
        if mode == Mode.DRAW:
            self._note("Circle an area", "circle")
            self._separator()
            self._note("Mark text lines", "underline")
        elif mode == Mode.REGION:
            self._button("reset", "", "Draw again   R")
            self._separator()
            self._button("save", "Save", "Save PNG   S")
            self._button("text", "Select text", "Select text   T")
            self._button("search", "Search image", "Search with Google or Yandex   G", primary=True)
        elif mode == Mode.TEXT:
            self._button("back", "", "Back to image   Backspace")
            self.preview = self._note("Drag across letters")
            self._button("all", "All", "Select all   Ctrl+A")
            self.copy = self._button("copy", "Copy", "Copy selection   Ctrl+C", primary=True)
            self.update_selection()
        elif mode == Mode.CONFIRM:
            self._button("back", "", "Back to image   Backspace")
            self._button(
                "search",
                "Send to Lens" if self.short_search else "Send to Google Lens",
                "Upload only this crop through your browser   Enter",
                primary=True,
            )
            self._separator()
            self._note("Paste in" if self.short_search else "Copy & open")
            self._button("google", "Google", "Open Google Images, click the camera and paste   P")
            self._button("yandex", "Yandex", "Open Yandex Images, click the camera and paste   Y")
        elif mode == Mode.DONE:
            self._note(status, "done")
        else:
            if mode == Mode.READING:
                self._button("back", "", "Cancel recognition   Backspace")
            self.bar.append(Gtk.Spinner(spinning=True))
            self._note(status)
        if mode != Mode.DONE:
            self._separator()
            self._button("close", "", "Close   Esc")
        self.bar.set_visible(True)
        self.queue_allocate()

    def update_selection(self):
        text = self.canvas.selection.text
        self.copy.set_sensitive(bool(text))
        self.preview.set_label(text.replace("\n", "  ↵  ") if text else "Drag across letters")
        self.preview.set_css_classes(["preview"] if text else [])
        self.queue_allocate()
