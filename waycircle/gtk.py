"""Load layer-shell before GTK opens libwayland-client (required by GTK 4)."""

import ctypes
import os

import gi

ctypes.CDLL(os.getenv("WAYCIRCLE_LAYER_SHELL", "libgtk4-layer-shell.so.0"), mode=ctypes.RTLD_GLOBAL)
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
gi.require_version("Gtk4LayerShell", "1.0")
gi.require_foreign("cairo")
from gi.repository import (
    Gdk,
    GLib,
    Graphene,
    Gsk,
    Gtk,
    Pango,
)
from gi.repository import (
    Gtk4LayerShell as Layer,
)

__all__ = ["GLib", "Gdk", "Graphene", "Gsk", "Gtk", "Layer", "Pango"]
