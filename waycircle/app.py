"""One keyboard-exclusive layer surface on the focused output."""

import subprocess
import sys
from threading import Thread

from . import desktop, ocr, search
from .canvas import Canvas
from .geometry import Pass, Rect, clamp, gesture
from .gtk import Gdk, GLib, Gtk, Layer
from .toolbar import Controls, Mode


def _layer_window(monitor=None):
    window = Gtk.Window(title="Waycircle", decorated=False)
    Layer.init_for_window(window)
    Layer.set_namespace(window, "waycircle")
    Layer.set_layer(window, Layer.Layer.OVERLAY)
    Layer.set_exclusive_zone(window, -1)
    if monitor:
        Layer.set_monitor(window, monitor)
        for edge in (Layer.Edge.TOP, Layer.Edge.LEFT, Layer.Edge.BOTTOM, Layer.Edge.RIGHT):
            Layer.set_anchor(window, edge, True)
        Layer.set_keyboard_mode(window, Layer.KeyboardMode.EXCLUSIVE)
    return window


def _default_monitor():
    """Ask layer-shell to place an invisible probe when there is no focus IPC."""
    loop = GLib.MainLoop()
    result = []

    def entered(surface, monitor):
        result.append(monitor)
        loop.quit()

    probe = _layer_window()
    probe.set_default_size(1, 1)
    # A completely transparent window gets culled by GTK before the compositor
    # receives a buffer and cannot get a wl_surface.enter event.
    probe.set_opacity(1 / 255)
    probe.realize()
    probe.get_surface().connect("enter-monitor", entered)
    probe.present()
    timeout = GLib.timeout_add(1200, loop.quit)
    if not result:
        loop.run()
    probe.destroy()
    probe.get_display().sync()
    if result:
        GLib.source_remove(timeout)
        return result[0]
    raise RuntimeError("No focused monitor found. Specify one using --output.")


def _monitor(display, requested):
    monitors = list(display.get_monitors())
    if not monitors:
        raise RuntimeError("No Wayland outputs found.")
    if len(monitors) == 1 and not requested:
        return monitors[0]
    name = requested or desktop.focused_output()
    for monitor in monitors:
        if name and monitor.get_connector() == name:
            return monitor
    if requested:
        names = ", ".join(m.get_connector() or "unnamed" for m in monitors)
        raise RuntimeError(f"Unknown output {requested!r}. Available outputs: {names}")
    return _default_monitor()


def run(args):
    display = Gdk.Display.get_default()
    if not display:
        raise RuntimeError("Unable to open a Wayland display.")
    if not Layer.is_supported():
        raise RuntimeError("This compositor does not support the Wayland layer-shell protocol.")
    monitor = _monitor(display, args.output)
    if not monitor.get_connector():
        raise RuntimeError("The compositor did not advertise an output connector name.")
    try:
        image = desktop.capture(monitor.get_connector())
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Timed out waiting for grim.") from exc
    overlay = Overlay(args, image, monitor)
    overlay.window.present()
    overlay.loop.run()
    overlay.window.destroy()


class Overlay:
    def __init__(self, args, image, monitor):
        self.loop = GLib.MainLoop()
        self.args = args
        self.image = image
        self.window = _layer_window(monitor)
        self.window.connect("close-request", self._close_requested)
        monitor.connect("invalidate", lambda *_: self.loop.quit())
        self.animate = not args.no_animation and Gtk.Settings.get_default().get_property(
            "gtk-enable-animations"
        )
        self.canvas = Canvas(image, self.animate, args.colors)
        self.ui = Controls(self.canvas, self.action, monitor.get_geometry().width)
        self.window.set_child(self.ui)
        self.mode = Mode.DRAW
        self.drag = None
        self.message_timeout = None
        self.generation = 0
        self.closing = False
        self.fade_id = None
        self.path_region = None
        if self.animate:
            self.window.set_opacity(0)
            self._fade(1.0, 420)

        clicks = Gtk.GestureClick(button=0)
        clicks.connect("pressed", self._press)
        clicks.connect("released", self._release)
        self.canvas.add_controller(clicks)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._move)
        self.canvas.add_controller(motion)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key)
        keys.connect("key-released", self._key_up)
        self.window.add_controller(keys)

    def _fade(self, target, milliseconds):
        if self.fade_id is not None:
            self.window.remove_tick_callback(self.fade_id)
        initial = self.window.get_opacity()
        start = None

        def tick(window, clock):
            nonlocal start
            now = clock.get_frame_time()
            if start is None:
                start = now
            t = clamp((now - start) / (milliseconds * 1000), 0, 1)
            eased = t * t * (3 - 2 * t)
            window.set_opacity(initial + (target - initial) * eased)
            if t < 1:
                return True
            self.fade_id = None
            if self.closing:
                self.loop.quit()
            return False

        self.fade_id = self.window.add_tick_callback(tick)

    def _close_requested(self, window):
        self._close()
        return True  # Delay destruction until the last frame of the fade.

    def _close(self):
        if self.closing:
            return
        self.closing = True
        self.generation += 1
        if self.animate and self.window.get_opacity() > 0:
            self._fade(0.0, 280)
            # A powered-off output may stop producing frame callbacks.
            GLib.timeout_add(500, self.loop.quit)
        else:
            self.loop.quit()

    def _mode(self, mode, status=""):
        self.generation += 1
        self.mode = mode
        self.drag = None
        self.canvas.stroke = []
        self.canvas.hover = None
        self.canvas.scanning = mode == Mode.READING
        if mode == Mode.DRAW:
            self.canvas.region = None
        if mode == Mode.REGION and self.path_region is not None:
            self.canvas.region = self.path_region
        if mode in (Mode.DRAW, Mode.REGION):
            self.path_region = None
            self.canvas.highlight_rows = False
        if mode != Mode.TEXT:
            self.canvas.selection = None
        self.canvas.set_cursor_from_name("text" if mode == Mode.TEXT else "crosshair")
        self.ui.message.set_visible(False)
        self.ui.show_mode(mode, status)
        self._refresh()

    def _refresh(self):
        self.canvas.queue_draw()
        rect = self.canvas.region
        # Keep the size badge out of the way when the bar flips above the crop.
        show = (
            rect
            and self.mode == Mode.REGION
            and rect.y > 40
            and (rect.bottom + 88 <= self.canvas.get_height() or self.drag is not None)
        )
        self.ui.badge.set_visible(bool(show))
        if show:
            x, y, r, b = self._pixels()
            self.ui.badge.set_label(f"{r - x} × {b - y}")
        self.ui.queue_allocate()

    def _message(self, text):
        if self.message_timeout:
            GLib.source_remove(self.message_timeout)
        self.ui.message.set_label(text)
        self.ui.message.set_visible(True)

        def hide():
            self.ui.message.set_visible(False)
            self.message_timeout = None

        self.message_timeout = GLib.timeout_add(3200, hide)

    def _pixels(self):
        return self.canvas.region.pixels(self.canvas.size, self.image.size)

    def _press(self, clicks, count, x, y):
        if self.closing:
            return
        button = clicks.get_current_button()
        if button == 3:
            self.action("back" if self.mode != Mode.DRAW else "close")
            return
        if button != 1 or self.mode not in (Mode.DRAW, Mode.REGION, Mode.TEXT):
            return
        point = x, y
        state = clicks.get_current_event_state()
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        self.start = point
        box = self.canvas.region
        if self.mode == Mode.TEXT and box.contains(point, 6):
            selection = self.canvas.selection
            selection.begin(
                selection.nearest(point),
                toggle=bool(state & Gdk.ModifierType.CONTROL_MASK),
                extend=shift,
                word=count == 2,
            )
            self.drag = "word" if count == 2 else "letters"
            self.ui.update_selection()
        elif self.mode == Mode.REGION and not shift and (handle := box.hit(point)):
            self.initial = box
            self.drag = handle
            self.ui.bar.set_visible(False)
        else:
            self._mode(Mode.DRAW)
            self.ui.bar.set_visible(False)
            self.drag = "rectangle" if shift else "ink"
            if not shift:
                self.canvas.stroke = [point]
        self.canvas.queue_draw()

    def _move(self, controller, x, y):
        w, h = self.canvas.size
        point = clamp(x, 0, w), clamp(y, 0, h)
        box = self.canvas.region
        selection = self.canvas.selection
        if self.drag == "letters":
            selection.drag(selection.nearest(point))
            self.ui.update_selection()
        elif self.drag == "word":
            return
        elif self.drag == "ink":
            if point == self.canvas.stroke[-1]:
                return
            self.canvas.stroke.append(point)
        elif self.drag == "rectangle":
            self.canvas.region = Rect.around([self.start, point])
        elif self.drag:
            delta = point[0] - self.start[0], point[1] - self.start[1]
            self.canvas.region = self.initial.adjusted(self.drag, delta, self.canvas.size)
            self._refresh()
        elif selection:
            inside = box.contains(point)
            self.canvas.hover = selection.nearest(point) if inside else None
            self.canvas.set_cursor_from_name("text" if inside else "crosshair")
        elif box and self.mode == Mode.REGION:
            handle = box.hit(point)
            cursor = "move" if handle == "move" else f"{handle}-resize" if handle else "crosshair"
            self.canvas.set_cursor_from_name(cursor)
            return
        else:
            return
        self.canvas.queue_draw()

    def _release(self, clicks, count, x, y):
        if self.closing or not self.drag or clicks.get_current_button() != 1:
            return
        self._move(None, x, y)
        drag, self.drag = self.drag, None
        if drag in ("letters", "word"):
            return
        if drag == "ink":
            result = gesture(self.canvas.stroke, self.canvas.size)
            if not result:
                self._mode(Mode.DRAW)
                return
            self.canvas.region = result.region
            if result.passes:
                # Restore the exact stroke bounds when backing out of OCR. A
                # one-dimensional underline needs a band to be a usable crop.
                if min(result.region.w, result.region.h) >= 3:
                    self.path_region = result.region
                self.canvas.region = result.reading_area(self.canvas.size)
                self._read(result.passes)
                return
            if min(result.region.w, result.region.h) == 0:
                self.canvas.region = result.region.expanded(1).clipped(self.canvas.size)
        elif drag == "rectangle" and min(self.canvas.region.w, self.canvas.region.h) < 12:
            self._mode(Mode.DRAW)
            return
        self._mode(Mode.REGION)

    def _key(self, controller, key, code, state):
        if self.closing:
            return True
        key = Gdk.keyval_to_lower(key)
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        if key == Gdk.KEY_Escape:
            self._close()
        elif key == Gdk.KEY_BackSpace:
            self.action("back")
        elif key == Gdk.KEY_r:
            self.action("reset")
        elif self.mode == Mode.REGION and key in (Gdk.KEY_s, Gdk.KEY_t, Gdk.KEY_g):
            self.action({Gdk.KEY_s: "save", Gdk.KEY_t: "text", Gdk.KEY_g: "search"}[key])
        elif self.mode == Mode.TEXT and ctrl and key == Gdk.KEY_a:
            self.action("all")
        elif ctrl and key == Gdk.KEY_c:
            self.action("copy")
        elif self.mode == Mode.CONFIRM and key in (Gdk.KEY_p, Gdk.KEY_y):
            self.action("google" if key == Gdk.KEY_p else "yandex")
        elif key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and self.mode == Mode.CONFIRM:
            focus = self.window.get_focus()
            if isinstance(focus, Gtk.Button) and focus.has_visible_focus():
                return False
            self.action("search")
        elif key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and self.mode == Mode.TEXT:
            self.action("copy")
        elif key == Gdk.KEY_space and self.mode in (Mode.DRAW, Mode.REGION, Mode.TEXT):
            self.ui.bar.set_visible(False)
        else:
            return False
        return True

    def _key_up(self, controller, key, code, state):
        if key == Gdk.KEY_space and self.drag in (None, "letters", "word"):
            self.ui.bar.set_visible(True)

    def action(self, name):
        if self.closing:
            return
        if name == "close":
            self._close()
            return
        if self.mode in (Mode.BUSY, Mode.DONE):
            return
        if name == "reset" or (name == "back" and self.mode == Mode.REGION):
            self._mode(Mode.DRAW)
        elif name == "back" and self.canvas.region:
            self._mode(Mode.REGION)
        elif self.drag:
            return
        elif self.mode == Mode.REGION and name == "text":
            self._read()
        elif self.mode == Mode.REGION and name == "search":
            self._mode(Mode.CONFIRM)
        elif self.mode == Mode.CONFIRM and name == "search":
            pixels = self._pixels()
            self._task(
                "Opening Google Lens…",
                lambda: search.open_lens(desktop.png(self.image.crop(pixels))),
                "Opened in browser",
            )
        elif self.mode == Mode.CONFIRM and name in search.PASTE_PAGES:
            pixels = self._pixels()
            self._task(
                "Copying image…",
                lambda: search.copy_and_open(desktop.png(self.image.crop(pixels)), name),
                "Click the camera, then Ctrl+V",
            )
        elif self.mode == Mode.REGION and name == "save":
            pixels = self._pixels()
            directory = self.args.save_dir.expanduser()
            self._task(
                "Saving…",
                lambda: desktop.save_image(self.image.crop(pixels), directory),
                f"Saved to {directory.name or directory}",
            )
        elif self.mode == Mode.REGION and name == "copy":
            pixels = self._pixels()
            self._task(
                "Copying…",
                lambda: desktop.copy(desktop.png(self.image.crop(pixels)), "image/png"),
                "Image copied",
            )
        elif self.mode == Mode.TEXT and name == "all":
            self.canvas.selection.all()
            self.ui.update_selection()
            self.canvas.queue_draw()
        elif self.mode == Mode.TEXT and name == "copy":
            text = self.canvas.selection.text
            if text:
                self._task(
                    "Copying…",
                    lambda: desktop.copy(text.encode(), "text/plain;charset=utf-8"),
                    "Text copied",
                )

    def _read(self, passes: tuple[Pass, ...] = ()):
        pixels, size = self._pixels(), self.canvas.size
        self.canvas.highlight_rows = bool(passes)

        def recognize():
            glyphs = ocr.recognize(self.image, pixels, size, self.args.lang)
            return ocr.rows_on_path(glyphs, passes) if passes else glyphs

        self._task("Reading text…", recognize)

    def _task(self, status, operation, success=None):
        """Offload blocking work. Ignore stale OCR after Back, redraw or cancellation."""
        reading = success is None
        previous, selection = self.mode, self.canvas.selection
        self._mode(Mode.READING if reading else Mode.BUSY, status)
        generation = self.generation

        def finished(result, error):
            if generation != self.generation:
                return
            if error or (reading and not result):
                self.canvas.selection = selection
                self._mode(previous if previous in (Mode.TEXT, Mode.CONFIRM) else Mode.REGION)
                self._message(error or "No text found. Adjust the area and try again.")
            elif reading:
                self.canvas.selection = ocr.Selection(result)
                self._mode(Mode.TEXT)
            else:
                if result:
                    print(result, flush=True)
                self._mode(Mode.DONE, success)
                GLib.timeout_add(750, self._close)

        def work():
            try:
                GLib.idle_add(finished, operation(), None)
            except Exception as exc:  # noqa: BLE001 - restore the UI after any worker failure
                print(f"waycircle: {exc}", file=sys.stderr)
                GLib.idle_add(finished, None, str(exc) or "Action failed. Please try again.")

        Thread(target=work, daemon=True).start()
