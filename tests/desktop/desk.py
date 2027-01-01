"""A small desktop for the tests: programs in folders of their own, real key presses, and a screen reader that writes down what it says.

It runs inside an X server with a window manager and a D-Bus session (tests/desktop/desktop.sh). Nothing here is ever heard."""
import ast
import atexit
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TITLE = "Fenrir Voice"
LINDA_CONFIG = """schemaVersion = 25
[general]
	language = en
	playStartAndExitSounds = False
	showWelcomeDialogAtStartup = False
[speech]
	synth = silence
[braille]
	display = noBraille
[keyboard]
	keyboardLayout = desktop
	NVDAModifierKeys = 6
[addonStore]
	automaticUpdates = disabled
	baseServerURL = http://127.0.0.1:1
"""


def run(*command, check=True, **more) -> str:
    return subprocess.run([str(c) for c in command], check=check, capture_output=True, text=True, timeout=30, **more).stdout.strip()


def read(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def wait(what, seconds: float = 10):
    """The first true answer of what(), or its last one when the time is over."""
    until = time.monotonic() + seconds
    while True:
        answer = what()
        if answer or time.monotonic() > until:
            return answer
        time.sleep(0.1)


def stop(process) -> None:
    """End a program this test started, with everything it started, if it still runs."""
    if process is not None and process.poll() is None:
        for how in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(process.pid, how)
                process.wait(8)
                return
            except (ProcessLookupError, subprocess.TimeoutExpired):
                pass


def fresh_folder(name: str) -> str:
    folder = os.path.join(os.environ.get("RUNNER_TEMP", "/tmp"), "fenrir-voice-" + name)
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    return folder


def key(*names: str) -> None:
    """Real key presses through the X server, as from a keyboard: the grabs of a screen reader get them first."""
    run("xdotool", "key", "--delay", "40", *names)


def write(text: str) -> None:
    run("xdotool", "type", "--delay", "40", "--", text)


def active_title() -> str:
    return run("xdotool", "getactivewindow", "getwindowname", check=False)


class Program:
    """A program in a home folder of its own."""

    def __init__(self, command, folder: str, **environment):
        self.home = os.path.join(folder, "home")
        os.makedirs(os.path.join(self.home, "Documents"), exist_ok=True)
        env = {n: v for n, v in os.environ.items() if not n.startswith(("XDG_CONFIG", "XDG_DATA_HOME", "XDG_STATE"))}
        env.update(HOME=self.home, **environment)
        self.out = os.path.join(folder, "printed.txt")
        command = [shutil.which(command[0]) or os.path.abspath(command[0]), *command[1:]]
        self.process = subprocess.Popen(command, env=env, stdout=open(self.out, "a"), stderr=subprocess.STDOUT, cwd=self.home, start_new_session=True)
        atexit.register(stop, self.process)

    def wait_for_window(self, title: str = TITLE, seconds: float = 40) -> bool:
        return bool(wait(lambda: active_title() == title or self.process.poll() is not None, seconds)) and self.process.poll() is None

    def printed(self) -> str:
        return read(self.out)[-3000:]


def many_voices() -> list[str]:
    """As many voices as the real eSpeak NG has: 110 languages, English in nine dialects, and each of them with a hundred variants."""
    codes = ("af sq am ar an hy as az ba be bn bs bg ca zh hr cs da nl en eo et fa fi fr gd ka de el kl gn gu ht he hi hu is id io ia ga it ja kn kk "
             "ko ku ky la lv lt lb mk ms ml mt mi mr ne nb or om pa pl pt qu ro ru sr tn sd si sk sl es sw sv ta tt te th tr tk uk ur ug uz vi cy "
             "yi zu xh so sn rw ps my mn lo km jv ig ha fy fo").split()
    voices = [(f"Language_{code}", code) for code in codes if code not in ("en", "de")] + [("German", "de")]
    voices += [("English_(Caribbean)", "en-029"), ("English_(Great_Britain)", "en-GB"), ("English_(Scotland)", "en-GB-SCOTLAND"),
               ("English_(Lancaster)", "en-GB-X-GBCLAN"), ("English_(West_Midlands)", "en-GB-X-GBCWMD"), ("English_(Received_Pronunciation)", "en-GB-X-RP"),
               ("English_(America)", "en-US"), ("English_(America,_New_York_City)", "en-US-NYC"), ("English_(Shavian)", "en-SHAW")]
    variants = ["Annie", "Whisper"] + [f"Person{n}" for n in range(98)]
    return [f"{name}{variant} {code} none" for name, code in voices for variant in ("", *("+" + v for v in variants))]


class Speech:
    """A Speech Dispatcher whose synthesizers write down what they are told to say: one for Orca, and some to choose from."""

    VOICES = {"writer": ["male1 en-US none"], "klattara": ["Steve en-US none", "Brittany en-US none"],
              "rhvoice": ["Alan en-GB none", "Evgeniy en-US none", "Anna ru none", "Hana cs none"],
              "espeak-ng": many_voices(),
              "zebra": []}      # one that doesn't say which voices it has

    def __init__(self, folder: str):
        self.runtime, config = os.path.join(folder, "run"), os.path.join(folder, "sdconf")
        os.makedirs(os.path.join(config, "modules"))
        os.makedirs(os.path.join(self.runtime, "speech-dispatcher"), mode=0o700)
        os.chmod(self.runtime, 0o700)
        self.record = os.path.join(folder, "said.jsonl")
        open(self.record, "a").close()
        lines = ""
        for name, voices in self.VOICES.items():
            with open(os.path.join(config, "modules", name + ".conf"), "w") as handle:
                handle.write(f"name {name}\nlog {self.record}\nms_per_char 5\n" + "".join(f"voice {v}\n" for v in voices))
            lines += f'AddModule "{name}" "{HERE}/sd_record.py" "{name}.conf"\n'
        with open(os.path.join(config, "speechd.conf"), "w") as handle:
            handle.write(f'LogLevel 3\nAudioOutputMethod "pulse"\nDefaultLanguage "en"\nDefaultRate 50\n{lines}DefaultModule writer\n')
        socket = os.path.join(self.runtime, "speech-dispatcher", "speechd.sock")
        server = subprocess.Popen(["speech-dispatcher", "-s", "-t", "0", "-C", config, "-L", folder, "-P", os.path.join(folder, "sd.pid"), "-c", "unix_socket", "-S", socket],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        atexit.register(stop, server)
        assert wait(lambda: os.path.exists(socket), 20), "speech-dispatcher did not start"

    def said(self, module: str) -> list[dict]:
        """Everything that this synthesizer was told to say."""
        lines = [json.loads(line) for line in read(self.record).splitlines() if line.endswith("}")]
        return [line for line in lines if line["event"] == "say" and line["module"] == module]


def slowly(speech: Speech, folder: str, seconds: float) -> str:
    """The address of the same Speech Dispatcher, when it takes its time to answer, as after the computer started."""
    path = os.path.join(folder, "slow.sock")
    server = socket.socket(socket.AF_UNIX)
    server.bind(path)
    server.listen()

    def carry(a, b):
        while data := a.recv(65536):
            b.sendall(data)
        b.close()

    def serve():
        while True:
            one = server.accept()[0]
            time.sleep(seconds)
            other = socket.socket(socket.AF_UNIX)
            other.connect(os.path.join(speech.runtime, "speech-dispatcher", "speechd.sock"))
            for pair in ((one, other), (other, one)):
                threading.Thread(target=carry, args=pair, daemon=True).start()
    threading.Thread(target=serve, daemon=True).start()
    return "unix_socket:" + path


class Reader:
    """Linda or Orca. Linda writes what she says in her own log; Orca speaks through the Speech Dispatcher above."""

    def __init__(self, which: str, command: list, folder: str, speech: Speech):
        self.which, self.log, self.seen = which, os.path.join(folder, which + ".log"), 0
        self.speech = speech
        home = os.path.join(folder, "reader-home")
        os.makedirs(home)
        self.printed = os.path.join(folder, "reader.txt")
        env = dict(os.environ, HOME=home, XDG_RUNTIME_DIR=speech.runtime)
        if which == "linda":
            config = os.path.join(folder, "linda")
            os.makedirs(config)
            with open(os.path.join(config, "nvda.ini"), "w") as handle:
                handle.write(LINDA_CONFIG)
            command = [*command, "-c", config, "-f", self.log, "-l", "12", "--disable-addons"]
        else:
            command = [*command, "--debug-file", self.log]
        self.process = subprocess.Popen(command, env=env, stdout=open(self.printed, "w"), stderr=subprocess.STDOUT, start_new_session=True)
        atexit.register(stop, self.process)

    def ready(self) -> bool:
        started = (lambda: re.search(r"(NVDA|Linda) initialized", read(self.log))) if self.which == "linda" else (lambda: len(read(self.log)) > 2000)
        ok = bool(wait(started, 90)) and self.process.poll() is None
        time.sleep(3)
        self.new()
        return ok

    def all(self) -> list[str]:
        if self.which == "orca":
            return [plain(line["text"]) for line in self.speech.said("writer")]
        out = []
        for found in re.findall(r"^Speaking (\[.*\])$", read(self.log), re.M):
            words = [ast.literal_eval(s) for s in re.findall(r"""'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*\"""", re.sub(r"\w+Command \([^)]*\)", "", found))]
            out.append(plain(" ".join(words)))
        return [s for s in out if s]

    def new(self) -> list[str]:
        """What it said since the last question."""
        said = self.all()
        fresh, self.seen = said[self.seen:], len(said)
        return fresh

    def after(self, act, seconds: float = 1.5) -> list[str]:
        """What it says because of this."""
        self.new()
        act()
        time.sleep(seconds)
        return self.new()


class Report:
    def __init__(self):
        self.bad = 0

    def check(self, what: str, ok, detail="") -> bool:
        print("%s %s%s" % ("ok     " if ok else "PROBLEM", what, "  (%s)" % (detail,) if detail != "" else ""), flush=True)
        self.bad += not ok
        return bool(ok)

    @staticmethod
    def note(what: str, detail="") -> None:
        print("note    %s%s" % (what, ": %s" % (detail,) if detail != "" else ""), flush=True)

    def end(self) -> None:
        print("%d problems" % self.bad if self.bad else "all passed", flush=True)
        sys.exit(1 if self.bad else 0)


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def accessible() -> None:
    """What a screen reader user's desktop has switched on."""
    run("gsettings", "set", "org.gnome.desktop.interface", "toolkit-accessibility", "true", check=False)
