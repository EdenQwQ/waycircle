# Exercise the installed wrapper, including its GTK paths, on a private compositor.
{
  runCommand,
  waycircle,
  sway-unwrapped,
  grim,
  wtype,
  makeFontsConf,
  dejavu_fonts,
}:

runCommand "waycircle-wayland-check"
  {
    nativeBuildInputs = [
      waycircle
      sway-unwrapped
      grim
      wtype
    ];
    FONTCONFIG_FILE = makeFontsConf { fontDirectories = [ dejavu_fonts ]; };
  }
  ''
    export HOME="$TMPDIR/home"
    mkdir -p "$HOME"
    export XDG_RUNTIME_DIR="$(mktemp -d)"
    export XDG_CURRENT_DESKTOP=sway GTK_A11Y=none GSK_RENDERER=cairo
    export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=2 WLR_RENDERER=pixman
    cat > sway.conf <<'CONF'
    xwayland disable
    output HEADLESS-1 mode 800x600
    output HEADLESS-2 mode 1200x900 scale 1.5
    seat seat0 fallback true
    CONF
    sway -c "$PWD/sway.conf" &
    compositor=$!
    trap 'kill "$compositor" 2>/dev/null || true' EXIT
    for try in $(seq 1 100); do
      sockets=("$XDG_RUNTIME_DIR"/sway-ipc.*.sock)
      displays=("$XDG_RUNTIME_DIR"/wayland-*)
      if [[ -S "''${sockets[0]}" && -S "''${displays[0]}" ]]; then break; fi
      sleep 0.05
    done
    export SWAYSOCK="''${sockets[0]}" WAYLAND_DISPLAY="$(basename "''${displays[0]}")"
    swaymsg -q focus output HEADLESS-2
    grim -o HEADLESS-1 -t ppm still-before.ppm
    grim -o HEADLESS-2 -t ppm active-before.ppm
    timeout 20 waycircle --no-animation &
    overlay=$!
    for try in $(seq 1 60); do
      grim -o HEADLESS-2 -t ppm active-after.ppm
      if ! cmp -s active-before.ppm active-after.ppm; then break; fi
      kill -0 "$overlay"
      sleep 0.08
    done
    if cmp -s active-before.ppm active-after.ppm; then
      echo "No overlay appeared on the focused output" >&2
      exit 1
    fi
    grim -o HEADLESS-1 -t ppm still-after.ppm
    cmp still-before.ppm still-after.ppm
    wtype -s 250 -k Escape -s 100
    wait "$overlay"
    touch "$out"
  ''
