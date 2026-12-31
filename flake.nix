{
  description = "Waycircle — circle to search on Wayland";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      eachSystem = nixpkgs.lib.genAttrs [
        "x86_64-linux"
        "aarch64-linux"
      ];
      pkgsFor = system: nixpkgs.legacyPackages.${system};
    in
    {
      packages = eachSystem (system: rec {
        waycircle = (pkgsFor system).callPackage ./package.nix { };
        default = waycircle;
      });

      checks = eachSystem (system: {
        inherit (self.packages.${system}) waycircle;
        overlay = (pkgsFor system).callPackage ./tests/wayland.nix {
          inherit (self.packages.${system}) waycircle;
        };
      });

      devShells = eachSystem (
        system:
        let
          pkgs = pkgsFor system;
          app = self.packages.${system}.waycircle;
        in
        {
          default = pkgs.mkShell {
            packages = [
              (pkgs.python3.withPackages (_: app.dependencies))
              pkgs.gobject-introspection
              pkgs.gtk4
              pkgs.gtk4-layer-shell
              pkgs.ruff
            ]
            ++ app.runtimeTools;
            WAYCIRCLE_LAYER_SHELL = "${pkgs.gtk4-layer-shell}/lib/libgtk4-layer-shell.so.0";
          };
        }
      );
    };
}
