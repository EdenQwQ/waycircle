"""Run one transient Waycircle session, typically from a compositor key binding."""

import argparse
import os
import sys
from pathlib import Path

from .colors import load_colors
from .desktop import screenshot_dir


def main() -> int:
    parser = argparse.ArgumentParser(prog="waycircle", description="Circle to search on Wayland")
    parser.add_argument("-o", "--output", help="Wayland connector name (default: focused output)")
    parser.add_argument(
        "-l",
        "--lang",
        default=os.getenv("WAYCIRCLE_LANG", "eng+chi_sim"),
        help="Tesseract languages separated by + (default: %(default)s)",
    )
    parser.add_argument(
        "--save-dir",
        type=Path,
        default=screenshot_dir(),
        help="PNG screenshot directory (default: %(default)s)",
    )

    parser.add_argument(
        "--config", type=Path, help="TOML file (default: $XDG_CONFIG_HOME/waycircle/config.toml)"
    )
    parser.add_argument(
        "--color",
        metavar="NAME=#RRGGBB",
        action="append",
        default=[],
        help="Override a [colors] entry, repeat for multiple colors",
    )
    parser.add_argument(
        "--no-animation", action="store_true", help="Disable the fades and moving fog"
    )
    args = parser.parse_args()

    try:
        args.colors = load_colors(args.config, args.color)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))

    if not os.environ.get("WAYLAND_DISPLAY") and not os.environ.get("WAYLAND_SOCKET"):
        parser.error("Start Waycircle inside a Wayland session.")
    os.environ["GDK_BACKEND"] = "wayland"
    try:
        from .app import run

        run(args)
    except (ImportError, OSError, ValueError, RuntimeError, TimeoutError) as exc:
        print(f"waycircle: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
