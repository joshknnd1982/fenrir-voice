# SPDX-License-Identifier: MIT
"""The installed program beside a running screen reader, with real keys: window.py orca|linda PROGRAM READER

Every line shows what was pressed and what the screen reader said because of it. Fenrir's settings file must be there, owned by root, and
Fenrir must not run: the real one is in tests/sona."""
import re
import sys
import time
import tomllib

import desk

which, command, reader_command = sys.argv[1], sys.argv[2], sys.argv[3]
folder, r = desk.fresh_folder("window-" + which), desk.Report()
SETTINGS = "/etc/fenrirscreenreader/settings/settings.toml"
desk.accessible()
speech = desk.Speech(folder)
reader = desk.Reader(which, [reader_command], folder, speech)
r.check(f"{which} starts", reader.ready(), desk.read(reader.printed)[-1500:])


def start(address="", seconds=4):
    p = desk.Program([command], folder, LANG="en_US.UTF-8", SPEECHD_ADDRESS=address or f"unix_socket:{speech.runtime}/speech-dispatcher/speechd.sock")
    r.check("the window comes up", p.wait_for_window(), p.printed())
    time.sleep(seconds)
    return p


def press(*keys, seconds=1.5):
    said = " | ".join(reader.after(lambda: desk.key(*keys), seconds))
    print(f"        {' '.join(keys)}: {said}", flush=True)
    return said


def plain(text):
    return re.sub(r"[^a-z0-9+]+", " ", text.lower()).strip()


def hears(what, said, *words):
    missing = [w for w in words if plain(w) not in plain(said)]
    return r.check(what, not missing, f"missing {missing} in {said!r}" if missing else "")


def tried(module, **wanted):
    """The last thing that this synthesizer was told to say."""
    desk.wait(lambda: speech.said(module), 5)
    time.sleep(0.5)
    last = (speech.said(module) or [{}])[-1]
    return r.check(f"{module} speaks with {wanted}", "Fenrir will sound" in last.get("text", "") and all(last.get(n) == v for n, v in wanted.items()), last)


def file():
    with open(SETTINGS, "rb") as handle:
        return tomllib.load(handle)["presentation"]["speech"]


p = start()
start_words = " | ".join(reader.new())
print("        at the start:", start_words)
hears("the title, the list and the synthesizer in use", start_words, "Fenrir Voice", "Synthesizer", "writer")

print("--- Tab goes through everything")
for name in ("Language", "Voice", "Speed", "Pitch", "Volume", "Test this voice", "Use this voice for Fenrir", "Close", "Its voice now"):
    hears(f"Tab: {name}", press("Tab", seconds=1), name)

def quickly(keys, *words, limit=2.0):
    """The screen reader says this soon after the key. Silence is what long lists do to it."""
    reader.new()
    began, said = time.monotonic(), []
    desk.key(*keys.split())
    while time.monotonic() - began < 30 and not all(plain(w) in plain(" ".join(said)) for w in words):
        time.sleep(0.05)
        said += reader.new()
    took = time.monotonic() - began
    r.check(f"{keys}: {' | '.join(said)}, after {took:.1f} seconds", took < limit)


print("--- the lists, with as many voices as eSpeak NG has")
quickly("alt+s", "writer")
quickly("Home", "eSpeak NG")
time.sleep(0.8)         # the voices come now
quickly("alt+l", "Language", "English")
quickly("Down", "Esperanto")
time.sleep(0.5)
quickly("Up", "English")
time.sleep(0.5)
if which == "linda":    # she searches by letters in such lists, among the rows that are in sight
    for letters, language in (("esto", "Estonian"), ("engl", "English")):
        reader.new()
        desk.write(letters)
        time.sleep(1.5)
        said = " | ".join(reader.new())
        r.check(f"{letters} goes to {language}", said.endswith(language), said)
        time.sleep(1)
quickly("Tab", "Voice")
quickly("Tab", "Variant")
quickly("Tab", "Speed")
quickly("shift+Tab", "Variant")
quickly("shift+Tab", "Voice")
quickly("shift+Tab", "Language", "English")
quickly("alt+v", "Voice", "English_(America), en-US")
quickly("Up", "English_(Received_Pronunciation)")
quickly("Down", "English_(America), en-US")
quickly("alt+r", "Variant", "No variant")
quickly("Down", "Annie")
press("Return")
tried("espeak-ng", voice="English_(America)+Annie", rate=0, pitch=0, volume=100)
quickly("alt+s", "eSpeak NG")
quickly("Down", "klattara")
time.sleep(0.8)
quickly("alt+v", "Voice")
quickly("Tab", "Speed")     # no variants here
quickly("alt+s", "klattara")
hears("a synthesizer that has no list of voices: that is said", press("End", seconds=4), "zebra", "This synthesizer doesn't say which voices it has")
quickly("Home", "eSpeak NG")
time.sleep(0.8)
quickly("alt+r", "Variant", "Annie")
quickly("alt+v", "Voice", "English_(America), en-US")

print("--- speed")
hears("Alt+E: the speed and its value", press("alt+e"), "Speed", "0")
hears("Up", press("Up"), "1")
press("ctrl+a")
desk.write("-25")
press("alt+t")
tried("espeak-ng", voice="English_(America)+Annie", rate=-25)

print("--- the change, with root's settings file")
before = len(reader.all())
press("alt+u", seconds=5)
said = " | ".join(reader.all()[before:])
hears("what it is doing, and how it went", said, "Changing Fenrir's voice", "Saved. Fenrir is not running now", "eSpeak NG, English_(America)+Annie")
got = file()
r.check("the settings file", (got["module"], got["language"], got["voice"], got["rate"]) == ("espeak-ng", "en-US", "English_(America)+Annie", -25), got)
press("Return")
r.check("the message is closed", desk.wait(lambda: desk.active_title() == desk.TITLE, 5), desk.active_title())
press("Escape")
r.check("Escape closes the window", desk.wait(lambda: p.process.poll() is not None, 10))

print("--- opened again")
reader.new()
p = start()
start_words = " | ".join(reader.new())
print("        at the start:", start_words)
hears("it starts with the synthesizer that Fenrir has", start_words, "eSpeak NG")
hears("and with its voice", press("alt+v"), "English_(America)")
hears("and its variant", press("alt+r"), "Annie")
hears("and its speed", press("alt+e"), "25")
press("Escape")

print("--- the title is said at every start")
for _ in range(5):
    r.check("the window is closed", desk.wait(lambda: p.process.poll() is not None, 10))
    reader.new()
    p = start()
    start_words = " | ".join(reader.new())
    hears(f"start: {start_words}", start_words, "Fenrir Voice", "Synthesizer", "eSpeak NG")
    quickly("alt+l", "Language")
    press("Escape", seconds=1)

print("--- when the voices take long")
for delay in (1.2, 1.5, 1.8, 4):
    r.check("the window is closed", desk.wait(lambda: p.process.poll() is not None, 10))
    reader.new()
    slow = desk.fresh_folder(f"slow-{which}-{delay}")
    p = start(desk.slowly(speech, slow, delay), 4 + delay)
    start_words = " | ".join(reader.new())
    hears(f"{delay} seconds: {start_words}", start_words, "Fenrir Voice", "Synthesizer", "eSpeak NG")
    press("Escape", seconds=1)
print(p.printed())
r.check("no complaints of the program", not re.search("Traceback|CRITICAL", p.printed()))
r.end()
