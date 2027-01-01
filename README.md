# Fenrir Voice

A small window that changes the voice of Fenrir, the screen reader of the Linux text consoles. It is made for [Sona Linux](https://www.sonalinux.com), where Fenrir reads the consoles on Control+Alt+F2 to F6, and it works by keyboard with Linda and Orca.

Without it, you change Fenrir's voice in Fenrir's own menu on a text console, or in its settings file.

## How to use it

1. Open Fenrir Voice from the menu, or type `fenrir-voice` in a terminal.
2. The focus is in the list of synthesizers. Choose one with the arrow keys.
3. Press Tab for the language, and Tab again for the voice. Press Enter on a voice to hear it. Voices of eSpeak NG have variants too, one Tab further.
4. If you like, change the speed, pitch and volume. They go from minus 100 to 100, as in Fenrir's own menu.
5. Press Alt+U, "Use this voice for Fenrir". Sona may ask for your password.

Fenrir speaks with the new voice at once, without starting again, and keeps it. A message says how it went.

## Keys

- Alt+S: synthesizers
- Alt+L: languages
- Alt+V: voices
- Alt+R: variants of the voice, where it has some
- Alt+E: speed
- Alt+P: pitch
- Alt+O: volume
- Alt+T, or Enter on a voice or variant: test the voice
- Alt+U: use the voice for Fenrir
- Alt+C or Escape: close

## Which voices there are

All voices of Speech Dispatcher: on Sona that is OpenEVV, RHVoice and eSpeak NG, and those you add in Sona Manager. Fenrir is for the whole computer, so a voice that you installed for yourself alone is in the list and can be tested, but Fenrir can't use it. The program then tells you so.

## If the voice is gone after a restart

Until January 1, 2027, Sona started Fenrir with the option `-speech-module openevv`, which puts another synthesizer back at every start, whatever was chosen. The speed, pitch and volume stay, and so does a voice of OpenEVV. Fenrir Voice looks for this option and tells you when it is there. An update of Sona takes the option out.

## Installing it

On Sona, with an update from after January 1, 2027: Sona Manager, Get Software, then search for Fenrir Voice. Or in a terminal: `sona add fenrir-voice`

On Sona or NixOS, from this page's [releases](https://github.com/joshknnd1982/fenrir-voice/releases), on a 64-bit Intel or AMD computer: download the two files, and in a terminal, in the folder with both files, run these two commands:

```sh
xz -dc fenrir-voice-1.0.0-x86_64-linux.nix-closure.xz | sudo nix-store --import
nix profile add $(cat fenrir-voice-1.0.0-x86_64-linux.store-path.txt)
```

To remove it: `nix profile remove fenrir-voice`. Fenrir keeps the voice you chose.

As a package for your own configuration: `pkgs.callPackage ./package.nix { }`

## How it works

It asks Speech Dispatcher for the voices, and gives the chosen one to Fenrir through Fenrir's control socket (`setting set`, then `setting save`). From the desktop, Fenrir takes settings only from root, so a small helper, `fenrir-voice-helper`, does that one step with `sudo` or the password window. If Fenrir is not running, the helper writes the choice into `/etc/fenrirscreenreader/settings/settings.toml`, and changes nothing else there.

## Tests

- `tests/test_fenrir.py`: the talk with Fenrir and its settings file. It runs while the package is built.
- `tests/desktop`: the window with real keys, beside Orca and beside Linda.
- `tests/sona`: a whole Sona computer in a virtual machine, with the real Fenrir, its sound, and a restart.

## License

MIT, by Josh Kennedy. Fenrir is a program of its own and not a part of this one: it was created by Chrys, is maintained by Storm Dragon, and is under the GNU GPL, version 3 or later.
