# SPDX-License-Identifier: MIT
"""Fenrir Voice: a small window that changes the voice of Fenrir, the console screen reader."""
import json
import os
import subprocess
import sys
import threading
from dataclasses import asdict

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Atk", "1.0")
from gi.repository import Atk, Gdk, Gio, GLib, GObject, Gtk  # noqa: E402

import fenrir  # noqa: E402
from names import language_name, synthesizer_name  # noqa: E402

VERSION = "1.0.1"
APP_ID = "io.github.joshknnd1982.FenrirVoice"
HELPER = os.path.join(os.path.dirname(os.path.realpath(__file__)), "fenrir-voice-helper")
SAMPLE = "This is how Fenrir will sound on the text consoles. One, two, three."


def described(choice: fenrir.Choice) -> str:
    return f"{synthesizer_name(choice.module) if choice.module else 'its usual synthesizer'}, {choice.voice or 'its usual voice'}"


def as_root(choice: fenrir.Choice, tell) -> str:
    """Run the helper as root: without a question where this computer allows that, or with its password window."""
    free = subprocess.run(["sudo", "-n", "true"], capture_output=True, check=False).returncode == 0
    if not free:
        tell("Type your password in the window that opens now.")
    done = subprocess.run([*(["sudo", "-n"] if free else ["pkexec"]), HELPER, json.dumps(asdict(choice))],
                          capture_output=True, text=True, check=False)
    if done.returncode == 0:
        return done.stdout.strip()
    if not free and done.returncode in (126, 127):
        raise fenrir.FenrirError("The password was not given or not accepted, so nothing changed.")
    raise fenrir.FenrirError(done.stderr.strip() or "It didn't work, and no reason was given.")


class Choices(Gtk.ListBox):
    """A list that Tab stops at once: the arrow keys choose in it. Each row stands for a value."""

    def __init__(self, name: str, hint: str, chosen):
        super().__init__(selection_mode=Gtk.SelectionMode.BROWSE)
        self.chosen, self.filling = chosen, False
        self.get_accessible().set_name(name)
        self.get_accessible().set_description(hint)
        self.connect("row-selected", lambda *_: self.filling or self.chosen())
        self.connect("mnemonic-activate", lambda *_: self.focus_row() or True)

    def fill(self, rows: list, value=None) -> None:
        """rows: (words, value). The row with this value is chosen, or the first one."""
        if [(row.words, row.value) for row in self.get_children()] == rows:
            # The same again, such as the variants of another voice: only the choice
            self.filling = True
            self.select_row(next((row for row in self.get_children() if row.value == value), self.get_row_at_index(0)))
            self.filling = False
            return
        had_focus = self.get_focus_child() is not None or self.is_focus()
        self.filling = True
        for row in self.get_children():
            self.remove(row)
        made = []
        for words, row_value in rows:
            row = Gtk.ListBoxRow()
            row.add(Gtk.Label(label=words, xalign=0, margin=4))
            # The name is for Linda's search by letters. It is set without telling anyone: else it is an event to the screen reader
            # for every row, and Linda said nothing for 20 seconds after a thousand of them.
            row.get_accessible().freeze_notify()
            row.get_accessible().set_name(words)
            row.words, row.value = words, row_value
            self.add(row)
            made.append(row)
        pick = next((row for row in made if row.value == value), made[0] if made else None)
        self.show_all()
        if pick:
            self.select_row(pick)
        self.filling = False
        if had_focus:
            self.focus_row()

    def do_focus(self, direction) -> bool:
        """GTK's own list goes from row to row with Tab too."""
        if self.get_focus_child() is not None and direction in (Gtk.DirectionType.TAB_FORWARD, Gtk.DirectionType.TAB_BACKWARD):
            return False
        if self.get_focus_child() is None and self.get_selected_row():
            self.focus_row()
            return True
        return Gtk.ListBox.do_focus(self, direction)

    def focus_row(self) -> None:
        (self.get_selected_row() or self).grab_focus()

    @property
    def value(self):
        row = self.get_selected_row()
        return row.value if row else None


class Window(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Fenrir Voice", default_width=640, default_height=620, border_width=12)
        self.voices = {}        # synthesizer: its voices
        self.varied = {}
        self.asked = 0          # number of the newest question for voices; answers to older ones are late
        self.timer = 0
        self.busy = self.loading = self.came = False
        self.speech = None
        self.speech_lock = threading.Lock()
        self.now = fenrir.Choice()

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.add(page)
        self.about = Gtk.Label(xalign=0, wrap=True, selectable=True)
        page.pack_start(self.about, False, False, 0)

        self.synthesizers = Choices("Synthesizer", "", self.synthesizer_chosen)
        self.languages = Choices("Language", "", self.language_chosen)
        self.names = Choices("Voice", "Enter tries the voice", self.voice_chosen)
        self.variants = Choices("Variant", "Enter tries the variant", lambda: None)
        for tried in (self.names, self.variants):
            tried.connect("row-activated", lambda *_: self.test())
        lists = Gtk.Box(spacing=8)
        page.pack_start(lists, True, True, 0)
        for words, child in (("_Synthesizer", self.synthesizers), ("_Language", self.languages), ("_Voice", self.names), ("Va_riant", self.variants)):
            part = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            part.pack_start(Gtk.Label(label=words, use_underline=True, xalign=0, mnemonic_widget=child), False, False, 0)
            around = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, can_focus=False, shadow_type=Gtk.ShadowType.IN)
            around.add(child)
            part.pack_start(around, True, True, 0)
            lists.pack_start(part, True, True, 0)
            part.show_all()
        part.set_no_show_all(True)      # the variants: only for a synthesizer that has some
        part.hide()
        self.variant_part = part

        numbers = Gtk.Box(spacing=8)
        page.pack_start(numbers, False, False, 0)
        self.numbers = {}
        for name, words in (("rate", "Sp_eed"), ("pitch", "_Pitch"), ("volume", "V_olume")):
            number = Gtk.SpinButton.new_with_range(-100, 100, 1)
            number.set_increments(1, 10)
            number.set_numeric(True)
            number.get_accessible().set_name(words.replace("_", ""))
            number.get_accessible().set_description("From minus 100 to 100. " + ("100 is the loudest." if name == "volume" else "0 is normal."))
            numbers.pack_start(Gtk.Label(label=words, use_underline=True, mnemonic_widget=number), False, False, 0)
            numbers.pack_start(number, False, False, 0)
            self.numbers[name] = number

        buttons = Gtk.Box(spacing=8)
        page.pack_start(buttons, False, False, 0)
        for words, act in (("_Test this voice", self.test), ("_Use this voice for Fenrir", self.use), ("_Close", self.close)):
            button = Gtk.Button(label=words, use_underline=True)
            button.connect("clicked", lambda _button, act=act: act())
            buttons.pack_start(button, False, False, 0)
        self.status = Gtk.Label(xalign=0, wrap=True)
        page.pack_start(self.status, False, False, 0)

        self.connect("key-press-event", lambda _w, event: event.keyval == Gdk.KEY_Escape and (self.close() or True))
        page.show_all()
        self.look()
        self.start()
        # The window comes when the synthesizers are known: when the focus moves right after a window came up, a screen reader
        # breaks off the title. But it doesn't wait long for them.
        GLib.timeout_add(1500, self.appear)

    def appear(self) -> bool:
        if not self.came:       # only once: not again after it was closed
            self.came = True
            self.present()
            # What it is doing, once the screen reader has said the title
            GLib.timeout_add(1500, self.still, self.status.get_text())
        return False

    def still(self, text: str) -> bool:
        """Says what the window shows, when that is still so."""
        if text and self.status.get_text() == text:
            self.tell(text)
        return False

    # ----- what is said -----

    def tell(self, text: str) -> None:
        """A short message that needs no answer: shown, and said by the screen reader."""
        self.status.set_text(text)
        if "announcement" in GObject.signal_list_names(Atk.Object):
            self.get_accessible().emit("announcement", text)

    def message(self, text: str, error: bool = False) -> None:
        """A message in a window of its own, which every screen reader reads."""
        self.appear()
        self.status.set_text(text)
        box = Gtk.MessageDialog(transient_for=self, modal=True, title="Fenrir Voice", text=text, buttons=Gtk.ButtonsType.OK,
                                message_type=Gtk.MessageType.ERROR if error else Gtk.MessageType.INFO)
        box.run()
        box.destroy()

    def work(self, act, done) -> None:
        """act() beside the window, so that it never stands still; then done(result, error) in it."""
        def run():
            try:
                result, error = act(), None
            except (fenrir.FenrirError, OSError, subprocess.SubprocessError) as e:
                result, error = None, str(e)
            GLib.idle_add(lambda: done(result, error) and False)
        threading.Thread(target=run, daemon=True).start()

    # ----- the lists -----

    def look(self) -> None:
        """What Fenrir has now."""
        try:
            self.running = fenrir.service()
        except fenrir.FenrirError:
            self.running = {"pid": 0, "since": 0, "module": ""}
        self.now = fenrir.current(self.running)
        self.about.set_text("Fenrir is the screen reader of the text consoles, Control+Alt+F2 to F6. "
                            f"Its voice now: {described(self.now)}.")

    def ask_speech(self, question):
        """question(speech) with the one connection to Speech Dispatcher, made anew when the old one is gone."""
        with self.speech_lock:
            for last in (False, True):
                if self.speech is None:
                    self.speech = fenrir.Speech()
                try:
                    return question(self.speech)
                except fenrir.FenrirError:
                    self.speech.close()
                    self.speech = None
                    if last:
                        raise

    def start(self) -> None:
        for name, number in self.numbers.items():
            number.set_value(getattr(self.now, name))
        self.loading = True
        self.status.set_text("Looking for voices.")
        self.work(lambda: self.ask_speech(lambda s: (s.modules(), s.module())), self.show_synthesizers)

    def show_synthesizers(self, found, error) -> None:
        if error:
            self.loading = False
            self.message(error, error=True)
            return
        modules, usual = found
        self.synthesizers.fill(sorted(((synthesizer_name(m), m) for m in modules), key=lambda row: row[0].casefold()),
                               self.now.module or usual)
        self.synthesizers.focus_row()
        self.appear()
        self.load()

    def synthesizer_chosen(self) -> None:
        # A short wait, so that going down a list of many synthesizers doesn't ask each one
        self.loading = True
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(250, self.load)

    def load(self) -> bool:
        self.timer = 0
        module = self.synthesizers.value
        self.asked += 1
        mine = self.asked
        if module is None:
            return False

        def show(voices, error):
            if mine != self.asked:
                return
            if error is None:
                self.voices[module] = voices
            self.loading = False
            self.show_languages(voices or [], error)
        if module in self.voices:
            show(self.voices[module], None)
        else:
            self.loading = True
            self.work(lambda: self.ask_speech(lambda s: s.voices(module)), show)
        return False

    def show_languages(self, voices: list, error: str | None) -> None:
        wanted = next((v.language for v in voices if v.name == self.now.voice and self.now.module == self.synthesizers.value),
                      self.languages.value or (GLib.get_language_names()[0]))
        rows = sorted({language_name(v.language): base(v.language) for v in voices}.items(), key=lambda row: row[0].casefold())
        values = [value for _words, value in rows]
        self.languages.fill(rows, next((v for v in (base(wanted), "en") if v in values), None))
        if not voices:
            self.tell(f"This synthesizer doesn't say which voices it has. {error or ''}".strip())
        else:
            self.status.set_text("")
        self.language_chosen()

    def language_chosen(self) -> None:
        voices = [v for v in self.voices.get(self.synthesizers.value) or [] if base(v.language) == self.languages.value]
        # eSpeak has each of its voices a hundred times more, as "voice+variant": they get a list of their own.
        names = {v.name for v in voices}
        self.varied = {}        # voice: {variant: the voice with it}
        for v in voices:
            voice, plus, variant = v.name.partition("+")
            if plus and voice in names:
                self.varied.setdefault(voice, {})[variant] = v
        voices = [v for v in voices if "+" not in v.name or v.name.partition("+")[0] not in names]
        dialects = len({v.language.lower() for v in voices}) > 1
        rows = [(f"{v.name}, {v.language}" if dialects and v.language.lower() not in v.name.lower() else v.name, v) for v in voices]
        desktop = GLib.get_language_names()[0].partition(".")[0].replace("_", "-").lower()
        now = next((v for v in voices if v.name in (self.now.voice, self.now.voice.partition("+")[0])),
                   next((v for v in voices if v.language.lower() == desktop), None))      # American English before the others, for en_US
        self.names.fill(rows or [("The synthesizer's usual voice", fenrir.Voice("", ""))], now)
        self.voice_chosen(self.now.voice.partition("+")[2])

    def voice_chosen(self, variant: str | None = None) -> None:
        """The variants of this voice, with the same one chosen as before, or at first with this one."""
        if self.variants.value is not None:
            variant = self.variants.value
        variants = sorted(self.varied.get(self.names.value.name if self.names.value else "", ()), key=str.casefold)
        if variants:
            self.variants.fill([("No variant", "")] + [(name, name) for name in variants], variant or "")
        self.variant_part.set_visible(bool(variants))

    # ----- the buttons -----

    def choice(self) -> fenrir.Choice | None:
        """What is chosen in the window."""
        voice = self.names.value
        if self.loading or self.synthesizers.value is None or voice is None:
            self.tell("Still looking for voices. Try again in a moment.")
            return None
        voice = self.varied.get(voice.name, {}).get(self.variants.value, voice)
        for number in self.numbers.values():
            number.update()         # a number that was typed and not left yet
        return fenrir.Choice(self.synthesizers.value, voice.language, voice.name,
                             **{name: number.get_value_as_int() for name, number in self.numbers.items()})

    def test(self) -> None:
        if choice := self.choice():
            self.work(lambda: self.ask_speech(lambda s: s.say(choice, SAMPLE)),
                      lambda _done, error: error and self.message(error, error=True))

    def use(self) -> None:
        if self.busy:
            self.tell("Still changing the voice.")
            return
        choice = self.choice()
        if not choice:
            return
        self.busy = True
        self.tell("Changing Fenrir's voice.")

        def act():
            try:
                return fenrir.apply(choice)
            except fenrir.NotPermitted:
                return as_root(choice, lambda text: GLib.idle_add(lambda: self.tell(text)))

        def done(when, error):
            self.busy = False
            self.look()
            if error:
                self.message(error, error=True)
                return
            text = (f"Fenrir now speaks with {described(choice)}." if when == "now" else
                    f"Saved. Fenrir is not running now. When it starts, it speaks with {described(choice)}.")
            forced = self.running["module"]
            if forced and forced != choice.module:
                text += (f"\n\nBut this computer starts Fenrir with {synthesizer_name(forced)} every time, so this voice "
                         "is gone when the computer restarts. Then choose it here again.")
            self.message(text)
        self.work(act, done)


def base(language: str) -> str:
    """en for en-US, en_GB and en-gb-scotland"""
    return language.replace("_", "-").partition("-")[0].partition(".")[0].lower()


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)

    def do_activate(self):
        windows = self.get_windows()
        if windows:
            windows[0].present()
        else:
            Window(self)


if __name__ == "__main__":
    if "--version" in sys.argv:
        print("Fenrir Voice", VERSION)
        sys.exit(0)
    GLib.set_prgname("fenrir-voice")
    GLib.set_application_name("Fenrir Voice")
    sys.exit(App().run())
