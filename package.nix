# Fenrir Voice as a Nix package:
#
#   pkgs.callPackage ./package.nix { }
{
  lib,
  stdenvNoCC,
  python3,
  gtk3,
  at-spi2-core,
  gobject-introspection,
  wrapGAppsHook3,
  desktop-file-utils,
  systemd,
  xvfb-run,
}:

let
  python = python3.withPackages (ps: [ ps.pygobject3 ]);
in
stdenvNoCC.mkDerivation {
  pname = "fenrir-voice";
  # the version is the program's own
  version = builtins.head (
    builtins.match ''.*VERSION = "([0-9.]+)".*'' (builtins.readFile ./fenrir_voice.py)
  );

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [
      ./LICENSE
      ./README.md
      ./fenrir-voice-helper
      ./fenrir-voice.desktop
      ./fenrir-voice.policy
      ./fenrir.py
      ./fenrir_voice.py
      ./names.py
      ./tests/test_fenrir.py
    ];
  };

  nativeBuildInputs = [
    gobject-introspection
    wrapGAppsHook3
  ];
  buildInputs = [
    gtk3
    at-spi2-core
  ];
  dontBuild = true;
  dontWrapGApps = true; # done below, for the window only: the helper runs as root and needs none of it

  installPhase = ''
    runHook preInstall
    share=$out/share/fenrir-voice
    install -D -m644 -t "$share" fenrir.py fenrir_voice.py names.py
    install -D -m755 -t "$share" fenrir-voice-helper
    substituteInPlace "$share/fenrir-voice-helper" \
      --replace-fail '#!/usr/bin/env -S python3 -I' '#!${python3.interpreter} -I' \
      --replace-fail '"/usr/bin:/bin"' '"${lib.getBin systemd}/bin:/usr/bin:/bin"'
    ${python.interpreter} -m compileall -q --invalidation-mode unchecked-hash "$share"
    install -D -m644 -t "$out/share/applications" fenrir-voice.desktop
    install -D -m644 fenrir-voice.policy "$out/share/polkit-1/actions/io.github.joshknnd1982.fenrir-voice.policy"
    substituteInPlace "$out"/share/polkit-1/actions/*.policy --replace-fail @helper@ "$share/fenrir-voice-helper"
    install -D -m644 -t "$out/share/doc/fenrir-voice" README.md LICENSE
    runHook postInstall
  '';

  preFixup = ''
    makeWrapper ${python.interpreter} "$out/bin/fenrir-voice" \
      "''${gappsWrapperArgs[@]}" \
      --add-flags "$out/share/fenrir-voice/fenrir_voice.py"
  '';

  doInstallCheck = true;
  nativeInstallCheckInputs = [
    desktop-file-utils
    xvfb-run
  ];
  installCheckPhase = ''
    runHook preInstallCheck
    desktop-file-validate "$out"/share/applications/*.desktop
    ${python.interpreter} -c 'import sys, xml.dom.minidom as x; x.parse(sys.argv[1])' "$out"/share/polkit-1/actions/*.policy
    PYTHONDONTWRITEBYTECODE=1 FENRIR_VOICE="$out/share/fenrir-voice" ${python.interpreter} tests/test_fenrir.py
    xvfb-run -a "$out/bin/fenrir-voice" --version
    runHook postInstallCheck
  '';

  meta = {
    description = "Small window that changes the voice of Fenrir, the console screen reader";
    homepage = "https://github.com/joshknnd1982/fenrir-voice";
    license = lib.licenses.mit;
    mainProgram = "fenrir-voice";
    platforms = lib.platforms.linux;
  };
}
