import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from waycircle import desktop


class DesktopTests(unittest.TestCase):
    @patch("waycircle.desktop._query")
    def test_output_ipc(self, query):
        for desktop_name, response in (
            ("umbriel", 'DP-2 "HDMI"\n  Focused: no\neDP-1 "Panel"\n  Focused: yes\n'),
            ("niri", '{"name":"eDP-1"}'),
            ("Hyprland", '[{"name":"DP-2","focused":false},{"name":"eDP-1","focused":true}]'),
            ("sway", '[{"focused":true,"name":"eDP-1"}]'),
        ):
            query.return_value = response
            with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": desktop_name}, clear=True):
                self.assertEqual(desktop.focused_output(), "eDP-1")
        query.side_effect = FileNotFoundError
        self.assertIsNone(desktop.focused_output())

    def test_image_and_user_dir(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / "My Photos"
            config = Path(root) / "user-dirs.dirs"
            config.write_text('XDG_PICTURES_DIR="$HOME/My Photos"\n')
            with patch.dict(os.environ, {"HOME": root, "XDG_CONFIG_HOME": root}):
                self.assertEqual(desktop.screenshot_dir(), directory / "Screenshots")
            tile = Image.new("RGB", (82, 70), "orange")
            saved = desktop.save_image(tile, directory)
            with Image.open(saved) as reopened:
                self.assertEqual(reopened.tobytes(), tile.tobytes())

    @patch("waycircle.desktop.subprocess.run")
    def test_text_clipboard(self, execute):
        desktop.copy("天气".encode(), "text/plain;charset=utf-8")
        self.assertEqual(execute.call_args.kwargs["input"].decode(), "天气")
        self.assertEqual(
            execute.call_args.args[0], ["wl-copy", "--type", "text/plain;charset=utf-8"]
        )
