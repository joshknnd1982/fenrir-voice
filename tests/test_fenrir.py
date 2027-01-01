# SPDX-License-Identifier: MIT
"""Tests of fenrir.py without a Fenrir: a stand-in answers on a socket as the real one does."""
import json
import os
import socket
import sys
import tempfile
import threading
import time
import tomllib
import unittest
from unittest import mock

sys.path.insert(0, os.environ.get("FENRIR_VOICE") or os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fenrir  # noqa: E402
from fenrir import Choice  # noqa: E402

FILE = """# a comment that stays
version = 3

[presentation.sound]
volume = 0.7

[presentation.speech]
driver = "speech-dispatcher"
enabled = true
rate = 15
module = ""
voice = ""
pitch = 0
volume = 100

[keyboard]
layout = "desktop"
"""


class Settings(unittest.TestCase):
    """Each test has a settings file of its own."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.file = os.path.join(self.folder, "settings.toml")
        self.write(FILE)
        for name, value in (("SETTINGS", self.file), ("SOCKETS", self.folder)):
            patch = mock.patch.object(fenrir, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, text):
        with open(self.file, "w", encoding="utf-8") as f:
            f.write(text)

    def read(self):
        with open(self.file, encoding="utf-8") as f:
            return f.read()

    def runs(self, pid=0, since=0, module=""):
        patch = mock.patch.object(fenrir, "service", lambda: {"pid": pid, "since": since, "module": module})
        patch.start()
        self.addCleanup(patch.stop)


class File(Settings):
    def test_only_the_voice_changes(self):
        choice = Choice("klattara", "en-US", 'Steve "the" Émile', -5, 7, 90)
        fenrir.write_settings(choice)
        before, after = tomllib.loads(FILE), tomllib.loads(self.read())
        self.assertEqual(fenrir.saved(), choice)
        for name in ("rate", "pitch", "volume", "module", "language", "voice"):
            before["presentation"]["speech"].pop(name, None)
            after["presentation"]["speech"].pop(name)
        self.assertEqual(before, after)
        self.assertIn("# a comment that stays", self.read())
        self.assertEqual(os.listdir(self.folder), ["settings.toml"])

    def test_a_file_without_a_speech_part(self):
        self.write("version = 3\n")
        fenrir.write_settings(Choice("rhvoice", "en", "Alan"))
        self.assertEqual(fenrir.saved().voice, "Alan")

    def test_what_it_refuses(self):
        for text in ("version = 2\n", "version = \n", "version = 3\npresentation = { speech = { rate = 1 } }\n"):
            self.write(text)
            with self.assertRaises(fenrir.FenrirError):
                fenrir.write_settings(Choice("rhvoice"))
            self.assertEqual(self.read(), text)

    def test_a_missing_file(self):
        os.unlink(self.file)
        self.assertEqual(fenrir.saved(), Choice())
        with self.assertRaises(fenrir.FenrirError):
            fenrir.write_settings(Choice("rhvoice"))

    def test_fenrir_is_not_running(self):
        self.runs()
        self.assertEqual(fenrir.apply(Choice("rhvoice", "en", "Alan")), "later")
        self.assertEqual(fenrir.saved().module, "rhvoice")

    def test_the_voice_it_has_now(self):
        fenrir.write_settings(Choice("klattara", "en-US", "Steve", 20))
        written = int(os.stat(self.file).st_mtime)
        for since, module, voice in ((written - 60, "openevv", "Steve"), (written + 60, "openevv", ""), (written + 60, "", "Steve"),
                                     (written + 60, "klattara", "Steve")):
            self.assertEqual(fenrir.current({"since": since, "module": module}).voice, voice, (since - written, module))


class Live(Settings):
    """With a stand-in for Fenrir's socket."""

    def fenrir(self, answers, save=True):
        """answers: what it says, one after the other, then nothing (done)."""
        self.asked, answers = [], list(answers)
        server = socket.socket(socket.AF_UNIX)
        server.bind(os.path.join(self.folder, "fenrirscreenreader-77.sock"))
        server.listen()
        self.addCleanup(server.close)

        def serve():
            while True:
                try:
                    connection, _ = server.accept()
                except OSError:
                    return
                with connection:
                    text = connection.recv(9000).decode().strip()
                    self.asked.append(text)
                    answer = answers.pop(0) if answers else ""
                    if text.startswith("setting set"):
                        self.values = dict(part.split("=", 1) for part in text[len("setting set "):].split(";"))
                    elif text == "setting save" and not answer and save:
                        v = self.values
                        numbers = [int(-100 + float(v[f"speech#{n}"]) * 200) for n in ("rate", "pitch", "volume")]
                        fenrir.write_settings(Choice(v["speech#module"], v["speech#language"], v["speech#voice"], *numbers))
                    connection.sendall(answer.encode() + b"\n" if answer else b"")
        threading.Thread(target=serve, daemon=True).start()
        self.runs(pid=77)

    def test_now(self):
        self.fenrir([])
        for choice in (Choice("klattara", "en-US", "Steve", 29, -13, 77), Choice("espeak-ng", "en-us", "English (America)+Annie", -100, 100, 100),
                       Choice("rhvoice", "", "Paul, deep")):
            self.assertEqual(fenrir.apply(choice), "now")
            self.assertEqual(fenrir.saved(), choice)
        self.assertEqual(self.asked[1], "setting save")

    def test_a_slow_synthesizer(self):
        self.fenrir(["Remote request timed out; completion is unknown", "Settings are busy; try again after the current operation"])
        self.assertEqual(fenrir.apply(Choice("reloq", "en-GB", "Reed")), "now")
        self.assertEqual(len(self.asked), 4)

    def test_never_ready(self):
        self.fenrir(["Settings are busy; try again after the current operation"] * 99)
        start = time.monotonic()
        with self.assertRaisesRegex(fenrir.FenrirError, "in time"):
            fenrir.request(fenrir.socket_of(77, {}), "setting save", seconds=1)
        self.assertLess(time.monotonic() - start, 5)

    def test_not_permitted(self):
        self.fenrir(["Remote control is not permitted for this session"])
        with self.assertRaises(fenrir.NotPermitted):
            fenrir.apply(Choice("rhvoice"))
        self.assertEqual(self.read(), FILE)

    def test_a_voice_it_does_not_have(self):
        self.fenrir(['speech module "mine" is unavailable'])
        with self.assertRaisesRegex(fenrir.FenrirError, "whole computer"):
            fenrir.apply(Choice("mine"))
        self.assertEqual(len(self.asked), 1)

    def test_it_was_not_saved(self):
        self.fenrir([], save=False)
        with self.assertRaisesRegex(fenrir.FenrirError, "lose it"):
            fenrir.apply(Choice("rhvoice"))

    def test_remote_control_is_switched_off(self):
        self.fenrir(["Settings remote control is disabled"])
        with mock.patch.object(fenrir.subprocess, "run") as run:
            self.assertEqual(fenrir.apply(Choice("rhvoice", "en", "Alan")), "now")
        self.assertEqual(run.call_args.args[0], ["systemctl", "try-restart", "fenrir.service"])
        self.assertEqual(fenrir.saved().voice, "Alan")


class Words(unittest.TestCase):
    def test_numbers_survive_the_way(self):
        for number in range(-100, 101):
            self.assertEqual(int(-100 + float(fenrir.level(number)) * 200), number)

    def test_names_that_would_say_something_else(self):
        for choice in (Choice("a b"), Choice("a;b"), Choice("a", "en\n"), Choice("a", "en", "x;speech#rate=1"), Choice("a", "en", "x, reading#mode=table"),
                       Choice("a", "en", "Paul, 1984 (=)"), Choice("a", "en", "x\ny"), Choice("a", rate=101), Choice("a", volume=-101)):
            with self.assertRaises(fenrir.FenrirError, msg=choice):
                choice.check()
        Choice("dectalk-generic", "en-US", "Perfect Paul (=), 1984").check()

    def test_the_start_line(self):
        for line, module in (("argv[]=/nix/store/x/bin/fenrir -f -speech-module openevv ; ignore_errors=no", "openevv"),
                             ("argv[]=/nix/store/x/bin/fenrir -f --speech-module=rhvoice ;", "rhvoice"), ("argv[]=/nix/store/x/bin/fenrir -f ;", "")):
            said = f"MainPID=12\nExecMainStartTimestamp=@1798700000\nExecStart={{ path=/nix/store/x/bin/fenrir ; {line} }}\n"
            with mock.patch.object(fenrir.subprocess, "run", return_value=mock.Mock(stdout=said)):
                self.assertEqual(fenrir.service(), {"pid": 12, "since": 1798700000, "module": module})

    def test_the_helper_takes_a_choice_and_nothing_else(self):
        good = {"module": "rhvoice", "language": "en", "voice": "Alan", "rate": 0, "pitch": 0, "volume": 100}
        with mock.patch.object(fenrir, "apply", return_value="now") as apply, mock.patch("sys.stdout"), mock.patch("sys.stderr"):
            self.assertEqual(fenrir.main([json.dumps(good)]), 0)
            apply.assert_called_once_with(Choice("rhvoice", "en", "Alan"))
            for bad in ([], ["x"], ["[]"], [json.dumps(good | {"rate": "0"})], [json.dumps(good | {"path": "/etc"})], [json.dumps(good), "x"]):
                self.assertEqual(fenrir.main(bad), 2, bad)
            self.assertEqual(apply.call_count, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
