# What the test of the window needs (.github/workflows/nix.yml): a small desktop
# without a screen, with an accessibility bus, Speech Dispatcher and Orca.
{ pkgs ? import <nixpkgs> { } }:

let
  schemas = p: "${p}/share/gsettings-schemas/${p.name}";
in
pkgs.mkShellNoCC {
  packages = [
    (pkgs.python3.withPackages (ps: [ ps.pygobject3 ])) # reads the window from outside
    pkgs.speechd
    pkgs.xvfb-run
    pkgs.xorg-server
    pkgs.xdotool
    pkgs.xprop
    pkgs.dbus
    pkgs.marco # the window manager of Sona's desktop
    pkgs.orca
    pkgs.at-spi2-core
    pkgs.glib
  ];
  shellHook = ''
    export XDG_DATA_DIRS=${schemas pkgs.marco}:${schemas pkgs.gtk3}:${schemas pkgs.gsettings-desktop-schemas}:''${XDG_DATA_DIRS:-/usr/share}
    export GI_TYPELIB_PATH=${
      pkgs.lib.makeSearchPath "lib/girepository-1.0" [
        pkgs.at-spi2-core
        pkgs.glib.out
        pkgs.gobject-introspection-unwrapped
      ]
    }
    export DBUS_SESSION_CONF=${pkgs.dbus}/share/dbus-1/session.conf
  '';
}
