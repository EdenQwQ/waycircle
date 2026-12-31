"""Color scheme shared by GTK controls, the Wayland canvas and Cairo icons."""

import os
import re
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path


@dataclass(frozen=True)
class Colors:
    start: str = "#75ffde"
    middle: str = "#8fc2ff"
    end: str = "#e8abff"
    shade: str = "#090d20"
    surface: str = "#131625"
    text: str = "#f3f5ff"
    accent: str = "#c1d4ff"
    on_accent: str = "#111937"
    selection: str = "#287fff"

    @property
    def gradient(self):
        return self.start, self.middle, self.end


def rgb(color: str) -> tuple[float, float, float]:
    r, g, b = bytes.fromhex(color[1:])
    return r / 255, g / 255, b / 255


def load_colors(path: Path | None, overrides: list[str]) -> Colors:
    required = path is not None
    if path is None:
        root = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
        path = root / "waycircle" / "config.toml"
    values = {}
    if required or path.exists():
        with path.expanduser().open("rb") as f:
            values = tomllib.load(f).get("colors", {})
        if not isinstance(values, dict):
            raise ValueError(f"Expected a [colors] table in {path}")
    for item in overrides:
        key, sep, value = item.partition("=")
        if not key or not sep:
            raise ValueError("Expected --color NAME=#RRGGBB")
        values[key] = value
    names = [f.name for f in fields(Colors)]
    for key, color in values.items():
        if key not in names:
            raise ValueError(f"Unknown color {key!r}. Choose from {', '.join(names)}")
        if not isinstance(color, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
            raise ValueError(f"Expected #RRGGBB for color {key!r}")
    return Colors(**values)
