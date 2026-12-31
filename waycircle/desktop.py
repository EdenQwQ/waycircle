"""Wayland-facing helpers. The full frame never goes to disk or the network."""

import json
import os
import re
import subprocess
from datetime import datetime
from io import BytesIO
from pathlib import Path

from PIL import Image


def _query(*args: str) -> str:
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=1)


def focused_output() -> str | None:
    """Query the compositor *before* creating a layer surface."""
    desktop = os.getenv("XDG_CURRENT_DESKTOP", "").lower().split(":")
    try:
        if "umbriel" in desktop or os.getenv("UMBRIEL_SOCKET"):
            output = None
            for line in _query("umbriel", "outputs").splitlines():
                if line and not line[0].isspace():
                    output = line.split()[0]
                elif re.fullmatch(r"\s*Focused:\s*yes\s*", line):
                    return output
        elif os.getenv("SWAYSOCK") or "sway" in desktop:
            outputs = json.loads(_query("swaymsg", "-r", "-t", "get_outputs"))
            return next((o["name"] for o in outputs if o.get("focused")), None)
        elif os.getenv("HYPRLAND_INSTANCE_SIGNATURE") or "hyprland" in desktop:
            monitors = json.loads(_query("hyprctl", "-j", "monitors"))
            return next((m["name"] for m in monitors if m.get("focused")), None)
        elif os.getenv("NIRI_SOCKET") or "niri" in desktop:
            return json.loads(_query("niri", "msg", "-j", "focused-output"))["name"]
    except (subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError, AttributeError):
        # A compositor CLI may be absent or an older version. Let layer-shell decide.
        pass
    return None


def capture(output: str) -> Image.Image:
    result = subprocess.run(
        ["grim", "-o", output, "-t", "ppm", "-"],
        check=False,
        capture_output=True,
        timeout=8,
    )
    if result.returncode:
        message = result.stderr.decode(errors="replace").strip()
        raise RuntimeError(f"Could not capture {output} with grim: {message}")
    with Image.open(BytesIO(result.stdout)) as frame:
        frame.load()
        return frame


def screenshot_dir() -> Path:
    config = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "user-dirs.dirs"
    if config.is_file():
        match = re.search(r'^XDG_PICTURES_DIR="(.+)"', config.read_text(), re.MULTILINE)
        if match:
            pictures = Path(match[1].replace("$HOME", str(Path.home())))
            if pictures.is_absolute():
                return pictures / "Screenshots"
    return Path.home() / "Pictures" / "Screenshots"


def save_image(image: Image.Image, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / datetime.now().strftime("Waycircle-%Y%m%d-%H%M%S-%f.png")
    with path.open("xb") as f:
        try:
            image.save(f, format="PNG")
        except Exception:
            path.unlink(missing_ok=True)
            raise
    return path


def copy(data: bytes, mime: str):
    # wl-copy forks to own the clipboard after the overlay exits. Don't retain pipes.
    subprocess.run(
        ["wl-copy", "--type", mime], input=data, check=True, timeout=5, stdout=subprocess.DEVNULL
    )


def png(image: Image.Image) -> bytes:
    stream = BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()
