# Waycircle

Circle an image to save it, select its text or search for it with Google Lens or Yandex Images. Underline text to skip straight to character selection.

Waycircle freezes the focused Wayland output under a moving haze. Draw with the left mouse button and release anywhere. Open arcs, loops and irregular outlines all produce a rectangle spanning the full width and height of your stroke. The crop comes from the original frame, so the stroke, shading and controls stay out of the image.

![An open stroke around Saturn and the resulting rectangular crop, using a warm color scheme](docs/circle.png)

## Run with Nix

From the project directory, run `nix run .` in a Wayland session. To build once and launch directly, use

```sh
nix build
./result/bin/waycircle
```

The flake provides `packages.<system>.waycircle` and a default package on `x86_64-linux` and `aarch64-linux`. For an existing Nix configuration, use `pkgs.callPackage /path/to/waycircle/package.nix { }`. The package includes a desktop entry and icon.

Waycircle needs a compositor with **layer-shell** and an output capture protocol supported by **grim**. It queries Umbriel, Sway, Hyprland or niri for focus using the compositor's command-line tool. Otherwise it asks the compositor to place a one-pixel probe to identify the output. Use `--output eDP-1` to pick an output explicitly. Desktops that require portal-only capture, including stock GNOME, are unsupported.

### Launch with a shortcut

Each launch handles one selection and exits. Bind the executable in your compositor. For example, after installing Waycircle on your PATH, add this to Umbriel's configuration if the shortcut is free.

```toml
[keybinds."Mod+Shift+G"]
action = "spawn waycircle"
repeat = false
```

For Sway, use `bindsym $mod+Shift+g exec waycircle`. For niri, put `Mod+Shift+G { spawn "waycircle"; }` in the `binds` block. You can also use the absolute path to `result/bin/waycircle` after building locally.

## Select an image

| Gesture or key | Result |
| --- | --- |
| Draw an outline | Highlight the rectangle between the stroke's left, right, top and bottom edges |
| Shift + drag | Draw a precise rectangle without triggering OCR |
| Drag the crop, an edge or a corner | Move or resize the selection |
| S | Save a PNG in the Screenshots folder under your XDG Pictures directory |
| Ctrl+C | Copy the selected image |
| T | Find text inside the crop |
| G | Open the image search menu |
| Hold Space | Temporarily hide the toolbar |
| Right-click or Backspace | Step back |
| R · Esc | Draw again · Close |

## Search an image

Click **Search image** or press **G**. Opening the menu keeps the crop local.

![Search menu with direct Google Lens upload and separate copy-and-open buttons for Google and Yandex](docs/search.png)

| Next key | Action |
| --- | --- |
| Enter | **Send to Google Lens** submits the crop in your default browser |
| P | **Copy & open Google** puts the PNG on the clipboard and opens [Google Images](https://www.google.com/imghp) |
| Y | **Copy & open Yandex** puts the PNG on the clipboard and opens [Yandex Images](https://yandex.com/images/) |

For either **Copy & open** option, click the camera icon in the site's search box and press **Ctrl+V**. You choose when to submit the image. These options replace the current clipboard contents.

If Google says the image is not linked to your account, try **G, then P** and paste into the [Google Lens upload panel](https://support.google.com/websearch/answer/1325808?hl=en) in your preferred browser profile. You can also save the PNG with **S** and choose **Upload a file**. Google may ask for verification or restrict automated uploads. **G, then Y** offers an independent search.

## Select text

Draw a line under or through the words, or choose **Select text** on a crop. Waycircle outlines individual characters and previews your selection in the toolbar. The clipboard changes only when you choose Copy, press Ctrl+C or press Enter with text selected.

To mark several rows in one stroke, **zig-zag** across them. Draw a roughly horizontal pass along each row you want, linking the passes with diagonal or vertical movements. Each pass picks the nearest matching text row. The connecting strokes skip intervening rows. In this example Ctrl+A selects the first and third rows.

![Two horizontal strokes joined by a diagonal across the middle line. Only the first and third lines are highlighted](docs/zigzag.png)

For fine control, drag across the outlined characters. The preview shows what will be copied.

![Noncontiguous selections from an English line and a Chinese line, with a preview of the text to copy](docs/text.png)

- Click a character, double-click a word or drag in either direction across multiple lines.
- Shift-click to extend the range. Ctrl-drag to add or remove a separate range. Ctrl+A selects all outlined characters.
- For a missed line, press Backspace, adjust the crop and press T to read it again.

Tesseract runs locally with English and Simplified Chinese by default. Set `WAYCIRCLE_LANG` or pass `--lang` to choose other installed models. Use a tight crop for small text or complex page layouts. Check the preview for recognition errors, especially with mixed scripts and tightly spaced characters.

```sh
waycircle --lang eng+chi_tra+jpn
waycircle --output HDMI-A-1 --save-dir ~/Pictures/Clips --no-animation
nix develop -c tesseract --list-langs
```

The complete Tesseract language set is included in the default Nix package. To reduce the closure, pass a smaller Tesseract build to `callPackage`. Keep `eng` and `chi_sim` for the default recognition settings and tests.

```nix
pkgs.callPackage ./package.nix {
  tesseract = pkgs.tesseract.override { enableLanguages = [ "eng" "chi_sim" "jpn" ]; };
}
```

## Colors and motion

Waycircle reads `$XDG_CONFIG_HOME/waycircle/config.toml` (usually `~/.config/waycircle/config.toml`) at launch. Use the [example color scheme](data/example.toml) or set just the colors you want. All values use `#RRGGBB`.

```toml
[colors]
start = "#ffe49b"
middle = "#ff976a"
end = "#fb74aa"
accent = "#ffce98"
```

`start`, `middle` and `end` control the stroke, frame and fog. `shade` sets the dimming color. `surface`, `text`, `accent` and `on_accent` style the toolbar and its primary button. `selection` colors the OCR boxes.

Use `--config` to load another file. Repeat `--color` to override individual values for one launch.

```sh
nix run . -- --config data/example.toml
nix run . -- --color 'start=#98f2cc' --color 'accent=#ffd499'
```

The overlay fades in over 420 ms and out over 280 ms. Use `--no-animation` for a still overlay and immediate transitions. Waycircle also respects GTK's reduced motion setting.

## Privacy

The captured frame stays in memory. Saving and OCR work offline. Only the selected pixels are included in an image search. Waycircle never switches providers automatically.

**Send to Google Lens** opens a one-use page through `xdg-open`. Waycircle serves the page from memory on `127.0.0.1` at a random URL. It stops listening after the page is served or after 15 seconds. JavaScript in that page submits the PNG to Lens, so the upload and results use the same browser profile. Waycircle does not read browser cookies or write a temporary screenshot. This uses Google's web upload form, which may change. Neither search provider requires an API key in Waycircle.

## Develop

```sh
nix develop
python -m waycircle
python -m unittest discover -s tests -v
ruff check waycircle tests
ruff format --check waycircle tests
nix flake check
```

The shell supplies Python, PyGObject, GTK 4, gtk4-layer-shell, Cairo, Pillow, grim, Tesseract, wl-clipboard and xdg-utils. Run the Python module to exercise edits directly. The package build runs the Python tests, including real local OCR, the one-use browser form and clipboard routing. The flake also starts the installed app on a private two-output Sway compositor, verifies the overlay appears only on the focused output and closes it with Esc. These tests do not upload an image or touch your desktop clipboard.
