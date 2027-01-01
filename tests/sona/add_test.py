# SPDX-License-Identifier: MIT
"""Puts computer.py into a copy of Sona as the test .#fenrir-voice-test: add_test.py SONA-FOLDER

The machine is the one of Sona's own tests: a whole Sona, with the person "sona", whose password is "sona"."""
import pathlib
import shutil
import sys

sona = pathlib.Path(sys.argv[1])
shutil.copy(pathlib.Path(__file__).with_name("computer.py"), sona / "checks/fenrir-voice-computer.py")
flake = sona / "flake.nix"
text, place = flake.read_text(), '          sona-fan-laptop-test = sonaFanTest "laptop";\n'
assert text.count(place) == 1
flake.write_text(text.replace(place, place + '''          fenrir-voice-test = nixpkgs.lib.nixos.runTest {
            name = "fenrir-voice";
            hostPkgs = nixpkgs.legacyPackages.x86_64-linux;
            node.specialArgs = sonaArgs;
            nodes.machine = { pkgs, ... }: {
              imports = sonaModules { dir = ./.; users = [ "sona" ]; modules = [ testMachine ]; };
              sona.programChoice = { base = "full"; removed = [ ]; added = [ "fenrir-voice" ]; };
              users.users.sona.password = "sona";
              virtualisation.memorySize = 4096;
              virtualisation.cores = 4;
              virtualisation.diskSize = 8192;
              virtualisation.qemu.options = [
                "-audiodev none,id=nowhere"
                "-device intel-hda"
                "-device hda-output,audiodev=nowhere"
              ];
              # Fenrir's start line from before this change, for the last part of the test
              environment.etc."fenrir-before".text = "${pkgs.callPackage ./fenrir.nix { }}/bin/fenrir -f -speech-module openevv";
              environment.systemPackages = [
                (pkgs.writeShellScriptBin "sona-test-as" \'\'
                  uid=$(id -u sona)
                  file=$(${pkgs.coreutils}/bin/mktemp /tmp/sona-test-as.XXXXXX)
                  {
                    echo "export DISPLAY=:0 XDG_RUNTIME_DIR=/run/user/$uid"
                    echo "export DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus"
                    echo "rm -f $file"
                    printf '%s\\n' "$1"
                  } > "$file"
                  ${pkgs.coreutils}/bin/chown sona "$file"
                  exec su - sona -c ". $file"
                \'\')
                pkgs.xdotool
              ];
            };
            testScript = builtins.readFile ./checks/fenrir-voice-computer.py;
          };
'''))
