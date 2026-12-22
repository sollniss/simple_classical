{
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    systems.url = "github:nix-systems/default";

    # Keep completions and type information aligned with the Picard API this
    # plugin targets. Update this input when moving to a newer Picard release.
    picard = {
      url = "github:metabrainz/picard/release-3.0.6";
      flake = false;
    };

    # Picard's development branch, only for tools newer than the release
    # above: `picard-cli plugins translations` (Picard 3.1).  Update with
    # `nix flake update picard-dev`.
    picard-dev = {
      url = "github:metabrainz/picard";
      flake = false;
    };
  };

  outputs =
    {
      nixpkgs,
      systems,
      picard,
      picard-dev,
      ...
    }:
    let
      forEachSystem = nixpkgs.lib.genAttrs (import systems);
    in
    {
      devShells = forEachSystem (
        system:
        let
          pkgs = nixpkgs.legacyPackages.${system};

          # Expose the pinned Picard package as a normal site-package without
          # building the entire desktop application.
          picardSource = pkgs.python313.pkgs.toPythonModule (
            pkgs.runCommand "picard-3.0.6-source" { } ''
              mkdir -p "$out/${pkgs.python313.sitePackages}"
              ln -s "${picard}/picard" "$out/${pkgs.python313.sitePackages}/picard"
            ''
          );

          # nixpkgs' PyQt6 build does not include the upstream type stubs.
          # Supply them separately so Pyright can understand QtCore, QtWidgets,
          # signals, slots, and widget methods.
          pyqt6Stubs = pkgs.python313.pkgs.buildPythonPackage rec {
            pname = "PyQt6-stubs";
            version = "20250824";
            format = "wheel";
            src = pkgs.fetchPypi {
              pname = "pyqt6_stubs";
              inherit version format;
              dist = "py3";
              python = "py3";
              hash = "sha256-S3fcQPXat8pLqJn/9MHbjenMc3me6Y9WyuYzSfGKblI=";
            };
            doCheck = false;
          };

          python = pkgs.python313.withPackages (
            pythonPackages: with pythonPackages; [
              charset-normalizer
              discid
              markdown
              mutagen
              pygit2
              pyjwt
              pyqt6
              pyqt6Stubs
              pyyaml
              tomli
              tomlkit
              picardSource
              pytest
            ]
          );

          # picard-cli from the development branch, ahead of the pinned
          # Picard on the path.
          picardDevCli = pkgs.writeText "picard-cli-dev.py" ''
            import sys

            sys.path.insert(0, "${picard-dev}")
            sys.argv[0] = "picard-cli"
            from picard.cli import main

            sys.exit(main())
          '';

          # `translations extract .` / `translations sync .`, the same as
          # `picard-cli plugins translations` in Picard 3.1.  picard-cli sets
          # up a Picard configuration when it starts; a scratch one keeps the
          # user's own untouched.
          translations = pkgs.writeShellApplication {
            name = "translations";
            runtimeInputs = [ python ];
            text = ''
              scratch=$(mktemp -d)
              trap 'rm -rf "$scratch"' EXIT
              XDG_CONFIG_HOME="$scratch/config" \
                XDG_DATA_HOME="$scratch/data" \
                XDG_CACHE_HOME="$scratch/cache" \
                python -I ${picardDevCli} plugins translations "$@"
            '';
          };

          check = pkgs.writeShellApplication {
            name = "check";
            runtimeInputs = [
              python
              pkgs.pyright
              pkgs.ruff
            ];
            text = ''
              ruff check .
              ruff format --check .
              pyright
              python -m pytest -q tests
            '';
          };
        in
        {
          default = pkgs.mkShellNoCC {
            name = "simple-classical";
            packages = [
              python
              pkgs.pyright
              pkgs.ruff
              check
              translations
            ];
          };
        }
      );
    };
}
