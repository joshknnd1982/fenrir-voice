# SPDX-License-Identifier: MIT
"""Talks to Fenrir, the console screen reader, and to Speech Dispatcher, which has the voices.

Fenrir takes a new voice while it runs, through its own control socket ("setting set ..."), and keeps it in
its settings file when it is told "setting save". It lets root do that, and the person whose text console is
in front. From the desktop that is mostly nobody, so the window then runs fenrir-voice-helper as root, which
calls main() here. Nothing in this file needs a desktop.
"""
import json
import os
import re
import socket
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
from dataclasses import asdict, dataclass

SETTINGS = "/etc/fenrirscreenreader/settings/settings.toml"
SERVICE = "fenrir.service"
SOCKETS = "/tmp"


class FenrirError(Exception):
    """Something did not work, in words for the person."""


class NotPermitted(FenrirError):
    """Fenrir, or its settings file, wants root for this."""


class NoSocket(FenrirError):
    """Fenrir runs, but nothing can be asked of it."""


@dataclass(frozen=True)
class Choice:
    """A voice for Fenrir. The numbers go from -100 to 100, as in Fenrir's own menu."""
    module: str = ""
    language: str = ""
    voice: str = ""
    rate: int = 0
    pitch: int = 0
    volume: int = 100

    def check(self):
        for name in (self.module, self.language):
            if not re.fullmatch(r"[A-Za-z0-9._+-]*", name):
                raise FenrirError(f"Fenrir can't use a synthesizer or language with the name {name!r}.")
        # ";" and ", x=" would end the voice's name in Fenrir's own way of writing settings
        if any(ord(c) < 32 or ord(c) == 127 for c in self.voice) or ";" in self.voice or re.search(",.*=", self.voice):
            raise FenrirError(f"Fenrir can't use a voice with the name {self.voice!r}.")
        for number in (self.rate, self.pitch, self.volume):
            if not -100 <= number <= 100:
                raise FenrirError("Speed, pitch and volume go from -100 to 100.")


# ---------- Fenrir ----------

def service() -> dict:
    """What systemd knows about Fenrir: pid (0: not running), since (when it started), and module, the
    synthesizer that its start line forces on it every time ("" when it forces none)."""
    try:
        said = subprocess.run(["systemctl", "show", "--timestamp=unix", SERVICE, "-p",
                               "MainPID,ExecMainStartTimestamp,ExecStart"],
                              capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        raise FenrirError(f"systemd doesn't say whether Fenrir is running: {e}") from e
    values = dict(line.partition("=")[::2] for line in said.splitlines())
    if "MainPID" not in values:
        raise FenrirError("systemd doesn't say whether Fenrir is running.")
    pid, since = values.get("MainPID", ""), values.get("ExecMainStartTimestamp", "").lstrip("@")
    forced = re.search(r"\s--?speech-module[= ]([^\s;]+)", values.get("ExecStart", ""))
    return {"pid": int(pid) if pid.isdigit() else 0, "since": int(since) if since.isdigit() else 0, "module": forced.group(1) if forced else ""}


def read_settings() -> dict:
    try:
        with open(SETTINGS, "rb") as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def saved(settings: dict | None = None) -> Choice:
    """The voice in Fenrir's settings file."""
    speech = (read_settings() if settings is None else settings).get("presentation", {}).get("speech", {})
    plain = Choice()
    return Choice(**{name: speech[name] if type(speech.get(name)) is type(usual) else usual
                     for name, usual in asdict(plain).items()})


def current(running: dict) -> Choice:
    """The voice that Fenrir has now, as well as can be told from outside: the one in its settings file, unless
    Fenrir started later than that was written, with a start line that forces another synthesizer on it."""
    choice = saved()
    try:
        written = os.stat(SETTINGS).st_mtime
    except OSError:
        written = 0
    if running["module"] and running["module"] != choice.module and written <= running["since"]:
        return Choice(running["module"], "", "", choice.rate, choice.pitch, choice.volume)
    return choice


def ask(path: str, text: str) -> str:
    """One request to Fenrir's socket, and its answer. No words mean that it was done."""
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(5)
        try:
            s.connect(path)
            s.sendall((text + "\n").encode())
            answer = b""
            while data := s.recv(4096):
                answer += data
        except PermissionError as e:
            raise NotPermitted(str(e)) from e
        except OSError as e:
            raise NoSocket(f"Fenrir doesn't answer: {e}") from e
    return answer.decode("utf-8", "replace").strip()


def request(path: str, text: str, seconds: float = 30) -> None:
    """Ask until Fenrir has done it. It answers after one second in any case, also when a slow synthesizer is
    not ready yet; the same request again then says how it went."""
    until = time.monotonic() + seconds
    while True:
        answer = ask(path, text)
        if not answer:
            return
        if "not permitted" in answer:
            raise NotPermitted(answer)
        if "remote control is disabled" in answer:
            raise NoSocket(answer)
        if not re.search("timed out|are busy|queue is full", answer):
            raise FenrirError(explain(answer))
        if time.monotonic() > until:
            raise FenrirError("Fenrir did not finish the change in time. It said: " + answer)
        time.sleep(0.5)


def explain(answer: str) -> str:
    if "is unavailable" in answer:
        return ("Fenrir can't find this voice. Fenrir only has voices that are installed for the whole computer, "
                "not those that you installed for yourself alone. It said: " + answer)
    return "Fenrir said: " + answer


def level(number: int) -> str:
    """-100 to 100 as the 0.0 to 1.0 that Fenrir's socket takes. Fenrir cuts off what is behind the point, so
    a quarter of a step more keeps 29 from becoming 28."""
    if abs(number) == 100:
        return "0" if number < 0 else "1"
    return f"{(number + 100 + (0.25 if number >= 0 else -0.25)) / 200:.6f}"


def set_request(choice: Choice) -> str:
    return ("setting set " + ";".join([f"speech#module={choice.module}", f"speech#language={choice.language}",
                                       f"speech#voice={choice.voice}", f"speech#rate={level(choice.rate)}",
                                       f"speech#pitch={level(choice.pitch)}", f"speech#volume={level(choice.volume)}"]))


def socket_of(pid: int, settings: dict) -> str:
    """Fenrir's own socket. (The common one, fenrirscreenreader-daemon.sock, may belong to a Fenrir in a
    terminal window.)"""
    return settings.get("remote", {}).get("socket_file") or f"{SOCKETS}/fenrirscreenreader-{pid}.sock"


def apply(choice: Choice) -> str:
    """Give Fenrir this voice, now and in its settings. "now": it speaks with it already. "later": it will
    when it starts."""
    choice.check()
    running = service()
    if running["pid"]:
        path = socket_of(running["pid"], read_settings())
        try:
            request(path, set_request(choice))
            request(path, "setting save")
        except NoSocket:
            # Its remote control is switched off: the settings file, and a new start.
            write_settings(choice)
            subprocess.run(["systemctl", "try-restart", SERVICE], check=False, timeout=60)
            return "now"
        if saved() != choice:
            raise FenrirError("Fenrir took the voice, but its settings file doesn't have it, so Fenrir will "
                              "lose it when the computer restarts.")
        return "now"
    write_settings(choice)
    return "later"


def edit(text: str, values: dict) -> str:
    """The settings file with other values in [presentation.speech], and nothing else changed."""
    lines, rest, place = text.splitlines(), dict(values), None
    for i, line in enumerate(lines):
        if re.match(r"\s*\[", line):
            if place is not None:
                break
            if re.match(r"\s*\[\s*presentation\s*\.\s*speech\s*\]", line):
                place = i
        elif place is not None and (m := re.match(r"\s*([A-Za-z_]+)\s*=", line)) and m.group(1) in rest:
            lines[i] = f"{m.group(1)} = {json.dumps(rest.pop(m.group(1)), ensure_ascii=False)}"
    if place is None:
        lines += ["", "[presentation.speech]"]
        place = len(lines) - 1
    lines[place + 1:place + 1] = [f"{name} = {json.dumps(value, ensure_ascii=False)}" for name, value in rest.items()]
    new = "\n".join(lines) + "\n"
    wanted = tomllib.loads(text)
    wanted.setdefault("presentation", {}).setdefault("speech", {}).update(values)
    if tomllib.loads(new) != wanted:
        raise FenrirError(f"{SETTINGS} is written in a way that this program can't change safely.")
    return new


def write_settings(choice: Choice) -> None:
    """For a Fenrir that isn't running: into its settings file, which it reads when it starts."""
    try:
        if os.path.islink(SETTINGS):
            raise FenrirError(f"{SETTINGS} is made by this computer's configuration, so it can't be changed here.")
        with open(SETTINGS, encoding="utf-8") as f:
            text = f.read()
        if tomllib.loads(text).get("version") != 3:
            raise FenrirError("Fenrir's settings file is from an older Fenrir. Start Fenrir, then try again.")
        new = edit(text, asdict(choice))
        handle, path = tempfile.mkstemp(dir=os.path.dirname(SETTINGS), prefix=".settings-")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as f:
                f.write(new)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(path, stat.S_IMODE(os.stat(SETTINGS).st_mode))
            os.replace(path, SETTINGS)
        except BaseException:
            os.unlink(path)
            raise
    except FileNotFoundError as e:
        raise FenrirError("Fenrir's settings file is not on this computer: " + SETTINGS) from e
    except PermissionError as e:
        raise NotPermitted(str(e)) from e
    except tomllib.TOMLDecodeError as e:
        raise FenrirError(f"Fenrir's settings file has a mistake in it: {e}") from e


# ---------- Speech Dispatcher ----------

@dataclass(frozen=True)
class Voice:
    name: str
    language: str


class Speech:
    """A connection to the Speech Dispatcher of the person at the desktop, to list the voices and to try them."""

    def __init__(self):
        path = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}",
                            "speech-dispatcher", "speechd.sock")
        address = os.environ.get("SPEECHD_ADDRESS", "")
        if address.startswith("unix_socket:"):
            path = address.partition(":")[2]
        try:
            self.connect(path)
        except OSError:
            # It starts by itself on most computers. Where it doesn't:
            try:
                subprocess.run(["speech-dispatcher", "--spawn"], capture_output=True, timeout=20, check=False)
                self.connect(path)
            except (OSError, subprocess.TimeoutExpired) as e:
                raise FenrirError(f"Speech Dispatcher, which has the voices, doesn't answer: {e}") from e
        self.command("SET SELF CLIENT_NAME user:fenrir-voice:main")

    def connect(self, path):
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.settimeout(30)
        try:
            self.socket.connect(path)
        except OSError:
            self.socket.close()
            raise
        self.reader = self.socket.makefile("r", encoding="utf-8", errors="replace", newline="\n")

    def close(self):
        self.reader.close()
        self.socket.close()

    def command(self, text: str) -> list[str]:
        """One SSIP command, and the lines of data in its answer."""
        try:
            self.socket.sendall((text + "\r\n").encode())
            data = []
            while True:
                line = self.reader.readline().rstrip("\r\n")
                if not line:
                    raise FenrirError("Speech Dispatcher stopped answering.")
                if line[3:4] == "-":
                    data.append(line[4:])
                    continue
                if line[:1] != "2":
                    raise FenrirError("Speech Dispatcher said: " + line[4:].capitalize())
                return data
        except OSError as e:
            raise FenrirError(f"Speech Dispatcher doesn't answer: {e}") from e

    def modules(self) -> list[str]:
        return self.command("LIST OUTPUT_MODULES")

    def module(self) -> str:
        """The synthesizer that is used when nobody asks for another one."""
        return (self.command("GET OUTPUT_MODULE") or [""])[0]

    def voices(self, module: str) -> list[Voice]:
        """The voices of a synthesizer that Fenrir can choose: like Fenrir, each name only once."""
        self.command("SET SELF OUTPUT_MODULE " + module)
        found = {}
        for row in self.command("LIST SYNTHESIS_VOICES"):
            name, _, rest = row.partition("\t")
            language = rest.partition("\t")[0]
            if name and language:
                found.setdefault(name, Voice(name, language))
        return list(found.values())

    def say(self, choice: Choice, text: str) -> None:
        """Speak with this voice, and with nothing else that this connection was saying."""
        choice.check()
        self.command("CANCEL SELF")
        self.command("SET SELF PRIORITY important")
        self.command("SET SELF OUTPUT_MODULE " + choice.module)
        if choice.language:
            self.command("SET SELF LANGUAGE " + choice.language)
        if choice.voice:
            self.command("SET SELF SYNTHESIS_VOICE " + choice.voice)
        for name in ("rate", "pitch", "volume"):
            self.command(f"SET SELF {name.upper()} {getattr(choice, name)}")
        self.command("SPEAK")
        self.command("\r\n".join("." + line if line.startswith(".") else line for line in text.splitlines()) + "\r\n.")


# ---------- as root, for the window ----------

def main(arguments: list[str]) -> int:
    """fenrir-voice-helper: the choice as JSON in, "now" or "later" out. Exit 1 with the reason on a fault."""
    try:
        wanted = json.loads(arguments[0]) if len(arguments) == 1 else None
        usual = asdict(Choice())
        if (not isinstance(wanted, dict) or set(wanted) != set(usual)
                or any(type(wanted[name]) is not type(value) for name, value in usual.items())):
            print("fenrir-voice-helper is a part of Fenrir Voice. Open Fenrir Voice instead.", file=sys.stderr)
            return 2
        print(apply(Choice(**wanted)))
        return 0
    except json.JSONDecodeError:
        print("fenrir-voice-helper is a part of Fenrir Voice. Open Fenrir Voice instead.", file=sys.stderr)
        return 2
    except (FenrirError, OSError, subprocess.SubprocessError) as e:
        print(e, file=sys.stderr)
        return 1
