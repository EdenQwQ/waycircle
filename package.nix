{
  lib,
  python3Packages,
  gtk4,
  gtk4-layer-shell,
  gobject-introspection,
  wrapGAppsHook4,
  grim,
  tesseract,
  wl-clipboard,
  xdg-utils,
}:

let
  runtimeTools = [
    grim
    tesseract
    wl-clipboard
    xdg-utils
  ];
in
python3Packages.buildPythonApplication {
  pname = "waycircle";
  version = (lib.importTOML ./pyproject.toml).project.version;
  pyproject = true;
  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [
      ./pyproject.toml
      (lib.fileset.fileFilter (file: file.hasExt "py") ./waycircle)
      (lib.fileset.fileFilter (file: file.hasExt "py") ./tests)
      ./data
    ];
  };

  build-system = [ python3Packages.setuptools ];
  dependencies = with python3Packages; [
    pillow
    pycairo
    pygobject3
  ];
  buildInputs = [
    gtk4
    gtk4-layer-shell
  ];
  nativeBuildInputs = [
    gobject-introspection
    wrapGAppsHook4
  ];
  dontWrapGApps = true;
  preFixup = ''
    makeWrapperArgs+=(
      "''${gappsWrapperArgs[@]}"
      --prefix PATH : "${lib.makeBinPath runtimeTools}"
      --set WAYCIRCLE_LAYER_SHELL "${gtk4-layer-shell}/lib/libgtk4-layer-shell.so.0"
    )
  '';

  postInstall = ''
    install -Dm644 data/waycircle.desktop $out/share/applications/waycircle.desktop
    install -Dm644 data/waycircle.svg $out/share/icons/hicolor/scalable/apps/waycircle.svg
    install -Dm644 data/example.toml $out/share/doc/waycircle/example.toml
  '';

  nativeCheckInputs = [ tesseract ];
  checkPhase = ''
    runHook preCheck
    python -m unittest discover -s tests -v
    runHook postCheck
  '';
  pythonImportsCheck = [ "waycircle" ];
  passthru = { inherit runtimeTools; };

  meta = {
    description = "Circle an area on Wayland to save, read or search it";
    mainProgram = "waycircle";
    platforms = lib.platforms.linux;
  };
}
