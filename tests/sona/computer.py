# Fenrir Voice on a whole Sona computer, in a virtual machine, with the real
# Fenrir and the real Linda. Keys are typed as a person types them.
#
#   - Fenrir speaks with Sona's usual voice at first.
#   - In the window, another voice is tried and chosen, and the password given.
#   - Fenrir speaks with that voice at once, and was not started again for it.
#   - It still does after the computer was switched off and on.
#   - With the start line that Sona's Fenrir had before, it does not, and the
#     window says so.
#
# Which synthesizer spoke is told by the sound that its module handed over
# (/proc), and the sound card is recorded into the result.
import array
import contextlib
import os
import re
import shlex
import time
import wave

LOG = "/home/sona/.local/state/linda/nvda.log"
SETTINGS = "/etc/fenrirscreenreader/settings/settings.toml"
HEARD = 0.002
DESKTOP = ""     # the number of the console with the desktop


BAD = []


@contextlib.contextmanager
def part(name):
    """A part of the test. When it goes wrong, the others still run, and the test fails at the end."""
    print("=== " + name)
    try:
        yield
        print("PASS " + name)
    except Exception as e:
        BAD.append(name)
        print(f"FAIL {name}: {e!r}")
        machine.screenshot(f"fail-{len(BAD)}")
    finally:
        # Linda's log of this part, into the result
        machine.execute(f"cp {LOG} /tmp/linda-{name.split()[0]}.log")
        machine.copy_from_machine(f"/tmp/linda-{name.split()[0]}.log")


def person(command):
    return "sona-test-as " + shlex.quote(command)


def run(command, timeout=60):
    return machine.succeed(person(command), timeout=timeout)


def mark():
    return int(machine.succeed(f"stat -c %s {LOG} 2>/dev/null || echo 0").strip() or 0)


def key(*keys):
    since = mark()
    for k in keys:
        run(f"xdotool key --clearmodifiers {k}")
        time.sleep(0.5)
    return since


def spoken(since):
    said = []
    for line in machine.succeed(f"tail -c +{since + 1} {LOG} 2>/dev/null || true").splitlines():
        if line.startswith("Speaking ["):
            said += [a or b for a, b in re.findall(r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"", line)]
    return " | ".join(said)


def said(since, *words, timeout=20):
    """What Linda said since then, when all of these words are in it."""
    until = time.time() + timeout
    while True:
        text = spoken(since)
        if all(w.lower() in text.lower() for w in words) and text:
            time.sleep(1)
            text = spoken(since)
            print("Linda:", text)
            return text
        if time.time() > until:
            machine.screenshot("fail")
            raise AssertionError(f"Linda did not say {[w for w in words if w.lower() not in text.lower()]}; it said: {text or 'nothing'}")
        time.sleep(0.5)


def quickly(since, began, *words, limit=5):
    """Linda said this soon: a list with many rows once silenced her for 20 seconds and more, here and not on a faster computer."""
    while not all(w in spoken(since) for w in words) and time.time() - began < 90:
        time.sleep(0.2)
    took = time.time() - began
    print(f"said after {took:.1f} seconds: {spoken(since)}")
    assert took < limit, f"Linda said nothing for {took:.0f} seconds"


def sent(user, module):
    """Bytes that this synthesizer's module has handed over so far for this user."""
    return sum(map(int, machine.succeed(f"for p in $(pgrep -u {user} -f 'sd_{module}( |$)'); do awk '/^wchar/ {{ print $2 }}' /proc/$p/io; done").split()))


def fenrir_speaks(name):
    """Goes to a text console, types something, and says which synthesizer Fenrir spoke with."""
    machine.send_key("ctrl-alt-f2")
    machine.sleep(3)
    if machine.succeed("cat /sys/class/tty/tty0/active").strip() != "tty2":
        machine.succeed("chvt 2")
    machine.sleep(6)
    path = os.path.join(str(machine.out_dir), name + ".wav")
    before = {m: sent("root", m) for m in ("openevv", "espeak-ng", "rhvoice")}
    machine.send_monitor_command(f"wavcapture {path} nowhere 44100 16 2")
    machine.send_chars("hello\n")
    machine.sleep(6)
    machine.send_monitor_command("stopcapture 0")
    machine.sleep(1)
    spoke = {m: sent("root", m) - b for m, b in before.items()}
    with wave.open(path, "rb") as w:
        samples = array.array("h", w.readframes(w.getnframes()))
    loud = (sum(s * s for s in samples) / max(1, len(samples))) ** 0.5 / 32768
    print(f"{name}: loudness {loud:.5f}, bytes {spoke}")
    machine.succeed(f"chvt {DESKTOP}")
    machine.sleep(4)
    if loud <= HEARD or max(spoke.values()) <= 3000:
        print(machine.execute("journalctl -b -u fenrir.service --no-pager -o cat | tail -20; pgrep -a -u root 'sd_|speech-disp'")[1])
    assert loud > HEARD, f"{name}: nothing was heard on the text console"
    most = max(spoke, key=lambda m: spoke[m])
    assert spoke[most] > 3000, spoke
    return most


def desktop():
    global DESKTOP
    machine.wait_for_unit("multi-user.target")
    machine.wait_for_x()
    machine.wait_until_succeeds("pgrep -u sona -f 'bin/[.]?sona-session'", timeout=240)
    machine.wait_until_succeeds(person("linda -k"), timeout=240)
    machine.wait_for_unit("fenrir.service", timeout=120)
    machine.wait_for_file("/home/sona/.Xauthority")
    machine.succeed("xauth merge /home/sona/.Xauthority")
    time.sleep(25)
    DESKTOP = machine.succeed("fgconsole").strip()


def speech_of_settings():
    return machine.succeed(f"sed -n '/presentation.speech/,/^\\[key/p' {SETTINGS}")


def linda_writes_down():
    """Linda again, with a log of all she says. Only when she has started is anything else done."""
    machine.execute(f"rm -f {LOG}")
    machine.execute(person("linda --debug-logging") + " >/dev/null 2>&1 &")
    # (Not until she says something: with no focus on the desktop, as after a restart, she says nothing.)
    machine.wait_until_succeeds(f"grep -qE '(NVDA|Linda) initialized' {LOG}", timeout=120)
    time.sleep(8)


def open_window():
    since = mark()
    run("systemd-run --user --collect --setenv=DISPLAY=:0 $(command -v fenrir-voice)")
    machine.wait_for_window("^Fenrir Voice$", timeout=60)
    time.sleep(5)
    return since


def give_password(since):
    """The password window, when this Sona asks for the password."""
    until = time.time() + 30
    while time.time() < until and not re.search("Your password|Fenrir now speaks", spoken(since)):
        time.sleep(1)
    asked = "Your password" in spoken(since)
    print("a password is asked:", asked)
    if asked:
        machine.wait_for_window("^Administrator password needed$", timeout=20)
        time.sleep(2)
        words = said(since, "Fenrir Voice needs a password to change the voice of Fenrir")
        assert "/nix/store" not in words, "the password window reads out a command"
        machine.screenshot("password")
        run("xdotool type --delay 80 sona")
        key("Return")
    return asked


start_all()
desktop()
machine.execute(person("xdotool key Escape"))
time.sleep(3)
linda_writes_down()

with part("1 Fenrir has Sona's usual voice, and its start line forces none"):
    line = machine.succeed("systemctl show fenrir.service -p ExecStart")
    print(line)
    assert "-speech-module" not in line, line
    first = fenrir_speaks("1-usual-voice")
    assert first == "openevv", first

with part("2 The window opens from the menu entry's command, and Linda reads it"):
    since = open_window()
    machine.screenshot("window")
    said(since, "Fenrir Voice", "Synthesizer", "OpenEVV")
    entry = run("grep -h ^Exec= /run/current-system/sw/share/applications/fenrir-voice.desktop")
    assert entry.strip() == "Exec=fenrir-voice", entry

with part("3 Another synthesizer and voice are chosen and tried"):
    said(key("alt+s", "Home"), "eSpeak NG")
    began = time.time()
    quickly(key("alt+l"), began, "Language", "English")
    time.sleep(3)
    began = time.time()
    quickly(key("alt+v"), began, "Voice", "English (America)")
    began = time.time()
    quickly(key("alt+r"), began, "Variant", "No variant")
    before = sent("sona", "espeak-ng")
    key("alt+t")
    time.sleep(6)
    tried = sent("sona", "espeak-ng") - before
    print("tried:", tried, "bytes")
    assert tried > 3000, "the voice was not to be heard when it was tried"

with part("4 Fenrir takes it at once"):
    pid = machine.succeed("systemctl show fenrir.service -p MainPID --value").strip()
    since = key("alt+u")
    give_password(since)
    said(since, "Fenrir now speaks with eSpeak NG", timeout=40)
    machine.screenshot("done")
    assert "But this computer starts Fenrir" not in spoken(since), spoken(since)
    print(speech_of_settings())
    assert re.search(r"module = ['\"]espeak-ng['\"]", speech_of_settings())
    key("Return")
    key("Escape")
    machine.wait_until_fails("pgrep -u sona -f fenrir_voice.py", timeout=20)
    assert fenrir_speaks("2-new-voice") == "espeak-ng"
    assert machine.succeed("systemctl show fenrir.service -p MainPID --value").strip() == pid, "Fenrir was started again"

with part("5 It is still there after the computer was off"):
    machine.shutdown()
    machine.start()
    desktop()
    assert fenrir_speaks("3-after-a-restart") == "espeak-ng"
    journal = machine.succeed("journalctl -b -u fenrir.service --no-pager -o cat")
    assert "speech selection unavailable" not in journal, journal
    linda_writes_down()
    for _ in range(3):
        began = time.time()
        since = open_window()
        quickly(since, began, "Fenrir Voice", "Synthesizer", "eSpeak NG", limit=20)
        began = time.time()
        quickly(key("alt+l"), began, "Language", "English")
        key("Escape")
        machine.wait_until_fails("pgrep -u sona -f fenrir_voice.py", timeout=20)

with part("6 The start line of before loses the voice, and the window says so"):
    machine.succeed("mkdir -p /run/systemd/system/fenrir.service.d; "
                    "printf '[Service]\\nExecStart=\\nExecStart=%s\\n' \"$(cat /etc/fenrir-before)\" > /run/systemd/system/fenrir.service.d/before.conf; "
                    "systemctl daemon-reload; systemctl restart fenrir.service")
    machine.wait_for_unit("fenrir.service", timeout=60)
    machine.sleep(6)
    print(machine.succeed("journalctl -b -u fenrir.service --no-pager -o cat | tail -5"))
    assert fenrir_speaks("4-start-line-of-before") == "openevv"
    open_window()
    key("alt+s", "Home")
    time.sleep(3)
    since = key("alt+u")
    give_password(since)
    said(since, "Fenrir now speaks with eSpeak NG", "But this computer starts Fenrir with OpenEVV", timeout=40)
    machine.screenshot("start-line-of-before")
    key("Return")
    key("Escape")
    assert fenrir_speaks("5-until-the-next-start") == "espeak-ng"

print(f"{len(BAD)} parts failed: {BAD}" if BAD else "all parts passed")
assert not BAD, BAD
