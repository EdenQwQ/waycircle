import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from waycircle.colors import Colors, load_colors, rgb


class ColorTests(unittest.TestCase):
    def test_default_and_overrides(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.dict(os.environ, {"XDG_CONFIG_HOME": root}),
        ):
            self.assertEqual(load_colors(None, []), Colors())
            folder = Path(root, "waycircle")
            folder.mkdir()
            path = folder / "config.toml"
            path.write_text('[colors]\nstart = "#ffee99"\ntext = "#ffffff"')
            colors = load_colors(None, ["start=#ffddee", "accent=#9000f0"])
            self.assertEqual(colors.start, "#ffddee")
            self.assertEqual(colors.text, "#ffffff")
            self.assertEqual(colors.accent, "#9000f0")
            self.assertEqual(colors.end, Colors().end)
            self.assertEqual(rgb("#00FF00"), (0, 1, 0))

    def test_invalid_or_missing(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root, "test.toml")
            with self.assertRaises(FileNotFoundError):
                load_colors(path, [])
            for text in ('[colors]\nfoo = "#ffffff"', "[colors]\ntext = 123", 'colors = "bad"'):
                path.write_text(text)
                with self.assertRaises(ValueError):
                    load_colors(path, [])
            path.write_text("")
            for value in ("red", "text=bad", "accent=#000000; background: red"):
                with self.assertRaises(ValueError):
                    load_colors(path, [value])
