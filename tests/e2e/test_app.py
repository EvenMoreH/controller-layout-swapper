import errno
import fcntl
import os
import pty
import shutil
import signal
import struct
import subprocess
import sys
import termios
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path

import pyte
import pytest
from evdev import InputDevice, UInput, ecodes, list_devices

from controller_layout_swapper.controls import Button, Trigger
from controller_layout_swapper.launcher import LAUNCHER_FILE, desktop_entry
from controller_layout_swapper.profile import (
    NEUTRAL_SPEED,
    ButtonSwap,
    Profile,
    SpeedSettings,
    StickSpeed,
    TriggerAsButton,
    TriggerButtonSwap,
    parse_profile,
)
from controller_layout_swapper.update import RECEIPT_FILE
from controller_layout_swapper.version import DIST_NAME
from controller_layout_swapper.virtual_pad import VIRTUAL_NAME, VIRTUAL_PHYS, create_uinput
from controller_layout_swapper.windows import CELL_QUERY
from tests.devices import SOURCE_SPEC, read_raw
from tests.unit.test_view import (
    BIG_ON,
    COMPACT_KEYS,
    CONTROLS,
    EDITOR_KEYS,
    LIST_KEYS,
    bottom,
    boxed,
    entry_row,
    left,
    swap_row,
    top,
    upper,
)

STARTUP_S = 5.0
CHORD_HOLD_MS = 200
SYN = (ecodes.EV_SYN, ecodes.SYN_REPORT, 0)

PROFILE = f"""
name = "E2E"
enabled = true

[chord]
hold_ms = {CHORD_HOLD_MS}

[[swaps]]
label = "Bumpers"
pair = ["lb", "rb"]
enabled = true
"""

PROFILE_WITH_COMMENT = PROFILE.replace('name = "E2E"', 'name = "E2E"   # kept comment')

PROFILE_WITHOUT_SWAPS = """
name = "E2E reloaded"
enabled = true
swaps = []
"""


class ScreenReader:
    """The screen of a terminal, read by the pyte terminal emulator from the output so far."""

    def __init__(
        self, terminal: "Terminal", columns: int = 80, lines: int = 24, start: int = 0
    ) -> None:
        """``start`` is the offset in the output where reading begins."""
        self._terminal = terminal
        self.screen = pyte.Screen(columns, lines)
        self._stream = pyte.ByteStream(self.screen)
        self._fed = start

    def update(self) -> list[str]:
        output = bytes(self._terminal.output)
        self._stream.feed(output[self._fed :])
        self._fed = len(output)
        return list(self.screen.display)

    def wait_for(self, ready: Callable[[list[str]], bool], deadline: float) -> list[str]:
        while time.monotonic() < deadline:
            lines = self.update()
            if ready(lines):
                return lines
            time.sleep(0.05)
        pytest.fail("the screen did not show the expected content:\n" + "\n".join(self.update()))

    def resize(self, columns: int, lines: int) -> None:
        self.update()
        self.screen.resize(lines, columns)


class Terminal:
    """A pseudo-terminal of 80x24 whose output is drained in the background.

    The first ``CSI 16 t`` queries in the output get ``cell_answers`` as input, one each, in order.
    """

    def __init__(self, cell_answers: Sequence[bytes] = ()) -> None:
        self.master, self.slave = pty.openpty()
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
        self.output = bytearray()
        self._answers = list(cell_answers)
        self._answered = 0
        self._reader = threading.Thread(target=self._drain, daemon=True)
        self._reader.start()

    def _drain(self) -> None:
        while True:
            try:
                chunk = os.read(self.master, 4096)
            except OSError:
                return
            if not chunk:
                return
            self.output.extend(chunk)
            queries = bytes(self.output).count(CELL_QUERY)
            while self._answered < queries and self._answers:
                os.write(self.master, self._answers.pop(0))
                self._answered += 1

    def type(self, text: str) -> None:
        os.write(self.master, text.encode())

    def resize(self, columns: int, lines: int) -> None:
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", lines, columns, 0, 0))

    def close(self) -> None:
        os.close(self.slave)
        os.close(self.master)
        self._reader.join(timeout=2)

    def wait_for_output(self, text: str, deadline: float, start: int = 0) -> None:
        """Wait until the output after ``start`` contains ``text``."""
        while time.monotonic() < deadline:
            if text.encode() in bytes(self.output[start:]):
                return
            time.sleep(0.05)
        pytest.fail(f"the output did not show {text!r}:\n{bytes(self.output[start:])!r}")


def virtual_pad_paths() -> list[str]:
    paths: list[str] = []
    for path in list_devices():
        try:
            device = InputDevice(path)
        except OSError:
            continue
        try:
            if device.name == VIRTUAL_NAME and device.phys == VIRTUAL_PHYS:
                paths.append(path)
        finally:
            device.close()
    return paths


def find_virtual_pad(deadline: float, existing: frozenset[str]) -> str:
    """Return the first virtual pad that is not in ``existing`` (pads of tool instances already running)."""
    while time.monotonic() < deadline:
        paths = [path for path in virtual_pad_paths() if path not in existing]
        if paths:
            return paths[0]
        time.sleep(0.05)
    pytest.fail("virtual pad did not appear")


def wait_for_change(path: Path, old: str, deadline: float) -> str:
    while time.monotonic() < deadline:
        text = path.read_text(encoding="utf-8")
        if text != old:
            return text
        time.sleep(0.05)
    pytest.fail("the profile file did not change")


def wait_until_grabbed(path: str, deadline: float) -> None:
    probe = InputDevice(path)
    try:
        while time.monotonic() < deadline:
            try:
                probe.grab()
            except OSError as error:
                if error.errno == errno.EBUSY:
                    return
                raise
            probe.ungrab()
            time.sleep(0.05)
    finally:
        probe.close()
    pytest.fail("the tool did not grab the source pad")


def key(source: UInput, code: int, value: int) -> None:
    source.write(ecodes.EV_KEY, code, value)
    source.syn()


@pytest.fixture
def source_pad() -> Iterator[UInput]:
    device = create_uinput(SOURCE_SPEC)
    yield device
    device.close()


type Tool = tuple[subprocess.Popen[bytes], Terminal, str, frozenset[str]]


@contextmanager
def running_tool(
    home: Path,
    source_path: str,
    profile: Path | None = None,
    extra_env: Mapping[str, str] | None = None,
    python: str = sys.executable,
    arguments: Sequence[str] = (),
    cell_answers: Sequence[bytes] = (),
) -> Iterator[Tool]:
    """Run the tool in a pseudo-terminal until it has created the virtual pad and grabbed the source.

    ``home`` holds the configuration (``config``) and data (``data``) directories. ``PATH`` is an empty
    directory unless ``extra_env`` sets it, so the menu entry does not depend on an installed Konsole. Yields
    the process, the terminal, the tool's virtual pad and the virtual pads that existed before.
    """
    existing = frozenset(virtual_pad_paths())
    terminal = Terminal(cell_answers)
    env = {
        **os.environ,
        "TERM": "xterm-256color",
        "XDG_CONFIG_HOME": str(home / "config"),
        "XDG_DATA_HOME": str(home / "data"),
        "PATH": str(home / "empty-path"),
        **(extra_env or {}),
    }
    command = [python, "-m", "controller_layout_swapper"]
    if profile is not None:
        command += ["--profile", str(profile)]
    process = subprocess.Popen(
        [*command, "--device", source_path, "--no-notify", *arguments],
        stdin=terminal.slave,
        stdout=terminal.slave,
        stderr=terminal.slave,
        env=env,
        start_new_session=True,
    )
    try:
        deadline = time.monotonic() + STARTUP_S
        virtual_path = find_virtual_pad(deadline, existing)
        wait_until_grabbed(source_path, deadline)
        yield process, terminal, virtual_path, existing
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=STARTUP_S)
        terminal.close()


def test_tool_maps_input_and_flips_with_space_and_chord(tmp_path: Path, source_pad: UInput) -> None:
    profile = tmp_path / "profile.toml"
    profile.write_text(PROFILE, encoding="utf-8")
    source_path = os.fsdecode(source_pad.device.path)
    with running_tool(tmp_path, source_path, profile) as (process, terminal, virtual_path, _):
        reader = InputDevice(virtual_path)
        try:
            key(source_pad, ecodes.BTN_TL, 1)
            assert read_raw(reader, 2) == [(ecodes.EV_KEY, ecodes.BTN_TR, 1), SYN]

            terminal.type(" ")
            assert read_raw(reader, 2) == [(ecodes.EV_KEY, ecodes.BTN_TR, 0), SYN]
            key(source_pad, ecodes.BTN_TL, 0)
            key(source_pad, ecodes.BTN_TL, 1)
            assert read_raw(reader, 2) == [(ecodes.EV_KEY, ecodes.BTN_TL, 1), SYN]
            key(source_pad, ecodes.BTN_TL, 0)
            assert read_raw(reader, 2) == [(ecodes.EV_KEY, ecodes.BTN_TL, 0), SYN]

            key(source_pad, ecodes.BTN_THUMBL, 1)
            assert read_raw(reader, 2) == [(ecodes.EV_KEY, ecodes.BTN_THUMBL, 1), SYN]
            key(source_pad, ecodes.BTN_THUMBR, 1)
            assert read_raw(reader, 2) == [(ecodes.EV_KEY, ecodes.BTN_THUMBL, 0), SYN]
            assert read_raw(reader, 1, timeout_s=2 * CHORD_HOLD_MS / 1000) == []
            key(source_pad, ecodes.BTN_THUMBL, 0)
            key(source_pad, ecodes.BTN_THUMBR, 0)
            key(source_pad, ecodes.BTN_TL, 1)
            assert read_raw(reader, 2) == [(ecodes.EV_KEY, ecodes.BTN_TR, 1), SYN]
            key(source_pad, ecodes.BTN_TL, 0)
            assert read_raw(reader, 2) == [(ecodes.EV_KEY, ecodes.BTN_TR, 0), SYN]
        finally:
            reader.close()

        terminal.type("Q")
        assert process.wait(timeout=STARTUP_S) == 0
        assert virtual_path not in virtual_pad_paths()


def test_reload_key_applies_the_edited_profile_while_the_virtual_pad_stays(
    tmp_path: Path, source_pad: UInput
) -> None:
    profile = tmp_path / "profile.toml"
    profile.write_text(PROFILE, encoding="utf-8")
    source_path = os.fsdecode(source_pad.device.path)
    with running_tool(tmp_path, source_path, profile) as (
        process,
        terminal,
        virtual_path,
        existing,
    ):
        reader = InputDevice(virtual_path)
        try:
            key(source_pad, ecodes.BTN_TL, 1)
            assert read_raw(reader, 2) == [(ecodes.EV_KEY, ecodes.BTN_TR, 1), SYN]
            profile.write_text(PROFILE_WITHOUT_SWAPS, encoding="utf-8")
            terminal.type("r")
            assert read_raw(reader, 2) == [(ecodes.EV_KEY, ecodes.BTN_TR, 0), SYN]
            key(source_pad, ecodes.BTN_TL, 0)
            key(source_pad, ecodes.BTN_TL, 1)
            assert read_raw(reader, 2) == [(ecodes.EV_KEY, ecodes.BTN_TL, 1), SYN]
            key(source_pad, ecodes.BTN_TL, 0)
            assert read_raw(reader, 2) == [(ecodes.EV_KEY, ecodes.BTN_TL, 0), SYN]
        finally:
            reader.close()
        assert [path for path in virtual_pad_paths() if path not in existing] == [virtual_path]

        terminal.type("Q")
        assert process.wait(timeout=STARTUP_S) == 0


def test_save_key_writes_the_on_load_flag_swaps_and_speed_into_the_profile_file(
    tmp_path: Path, source_pad: UInput
) -> None:
    profile = tmp_path / "profile.toml"
    profile.write_text(PROFILE_WITH_COMMENT, encoding="utf-8")
    source_path = os.fsdecode(source_pad.device.path)
    with running_tool(tmp_path, source_path, profile) as (process, terminal, _, _):
        terminal.type("o")
        terminal.type("1")
        terminal.type("c")
        terminal.type("w")
        saved = wait_for_change(profile, PROFILE_WITH_COMMENT, time.monotonic() + STARTUP_S)
        result = parse_profile(saved)
        assert isinstance(result, Profile)
        assert result.enabled is False
        assert [(entry.label, entry.enabled) for entry in result.swaps] == [("Bumpers", False)]
        assert result.speed == SpeedSettings(
            enabled=False, left=NEUTRAL_SPEED, right=StickSpeed(0.95, 0.0)
        )
        assert 'name = "E2E"   # kept comment\n' in saved
        terminal.type("Q")
        assert process.wait(timeout=STARTUP_S) == 0


PROFILE_BOOSTED = PROFILE + "\n[booster]\nenabled = true\n\n[booster.rt]\nfull_at = 0.5\n"
RT_64 = 257  # 257 of 0 to 1023 is 64 of 0 to 255


def test_the_booster_raises_rt_on_the_virtual_pad_and_t_turns_it_off(
    tmp_path: Path, source_pad: UInput
) -> None:
    profile = tmp_path / "profile.toml"
    profile.write_text(PROFILE_BOOSTED, encoding="utf-8")
    source_path = os.fsdecode(source_pad.device.path)
    with running_tool(tmp_path, source_path, profile) as (process, terminal, virtual_path, _):
        reader = InputDevice(virtual_path)
        try:
            source_pad.write(ecodes.EV_ABS, ecodes.ABS_RZ, RT_64)
            source_pad.syn()
            assert read_raw(reader, 2) == [(ecodes.EV_ABS, ecodes.ABS_RZ, 128), SYN]
            terminal.type("t")
            assert read_raw(reader, 2) == [(ecodes.EV_ABS, ecodes.ABS_RZ, 64), SYN]
            terminal.type("t")
            assert read_raw(reader, 2) == [(ecodes.EV_ABS, ecodes.ABS_RZ, 128), SYN]
        finally:
            reader.close()
        terminal.type("Q")
        assert process.wait(timeout=STARTUP_S) == 0


def test_the_default_profile_is_loaded_at_start_and_the_list_switches_and_sets_the_default(
    tmp_path: Path, source_pad: UInput
) -> None:
    root = tmp_path / "config" / "controller-layout-swapper"
    (root / "profiles").mkdir(parents=True)
    (root / "profiles" / "a.toml").write_text(PROFILE.replace('"E2E"', '"A"'), encoding="utf-8")
    (root / "profiles" / "b.toml").write_text(PROFILE_WITHOUT_SWAPS, encoding="utf-8")
    settings = root / "settings.toml"
    settings.write_text('default_profile = "a.toml"\n', encoding="utf-8")
    source_path = os.fsdecode(source_pad.device.path)
    with running_tool(tmp_path, source_path) as (process, terminal, virtual_path, _):
        reader = InputDevice(virtual_path)
        try:
            key(source_pad, ecodes.BTN_TL, 1)
            assert read_raw(reader, 2) == [(ecodes.EV_KEY, ecodes.BTN_TR, 1), SYN]
            terminal.type("p")
            # curses turns on keypad transmit mode; the xterm-256color down key (kcud1) is then ESC O B.
            terminal.type("\x1bOB")
            terminal.type("\n")
            assert read_raw(reader, 2) == [(ecodes.EV_KEY, ecodes.BTN_TR, 0), SYN]
            key(source_pad, ecodes.BTN_TL, 0)
            key(source_pad, ecodes.BTN_TL, 1)
            assert read_raw(reader, 2) == [(ecodes.EV_KEY, ecodes.BTN_TL, 1), SYN]
            key(source_pad, ecodes.BTN_TL, 0)
        finally:
            reader.close()
        terminal.type("p")
        terminal.type("d")
        written = wait_for_change(
            settings, 'default_profile = "a.toml"\n', time.monotonic() + STARTUP_S
        )
        assert written == 'default_profile = "b.toml"\n'
        terminal.type("\x1b")
        terminal.type("Q")
        assert process.wait(timeout=STARTUP_S) == 0


# curses turns on keypad transmit mode; the xterm-256color down key (kcud1) is then ESC O B.
DOWN = "\x1bOB"
ADDED_TABLE = '[[swaps]]\nlabel = "LB / RT"\npair = ["lb", "rt"]\nenabled = true\n'


def test_the_swap_editor_adds_a_swap_that_the_pad_uses_and_w_writes_it(
    tmp_path: Path, source_pad: UInput
) -> None:
    profile = tmp_path / "profile.toml"
    profile.write_text(PROFILE_WITH_COMMENT, encoding="utf-8")
    source_path = os.fsdecode(source_pad.device.path)
    with running_tool(tmp_path, source_path, profile) as (process, terminal, virtual_path, _):
        screen = ScreenReader(terminal)
        reader = InputDevice(virtual_path)
        try:
            terminal.type("e")
            terminal.type("n")
            terminal.type(DOWN * 4 + "\n")
            terminal.type(DOWN * 10 + "\n")
            lines = screen.wait_for(
                lambda lines: "Swap added: LB / RT" in lines[23], time.monotonic() + STARTUP_S
            )
            assert [line[10:70] for line in lines[9:15]] == [
                top("Swaps", 60),
                swap_row(" ", 1, "□", "Bumpers", "LB ↔ RB"),
                swap_row("▶", 2, "■", "LB / RT", "LB ↔ RT"),
                "├" + "─" * 58 + "┤",
                boxed(EDITOR_KEYS, 56),
                bottom(60),
            ]
            key(source_pad, ecodes.BTN_TL, 1)
            assert read_raw(reader, 2) == [(ecodes.EV_ABS, ecodes.ABS_RZ, 255), SYN]
            key(source_pad, ecodes.BTN_TL, 0)
            assert read_raw(reader, 2) == [(ecodes.EV_ABS, ecodes.ABS_RZ, 0), SYN]
        finally:
            reader.close()
        terminal.type("\x1b")
        terminal.type("w")
        saved = wait_for_change(profile, PROFILE_WITH_COMMENT, time.monotonic() + STARTUP_S)
        result = parse_profile(saved)
        assert isinstance(result, Profile)
        assert [(entry.label, entry.swap, entry.enabled) for entry in result.swaps] == [
            ("Bumpers", ButtonSwap(Button.LB, Button.RB), False),
            ("LB / RT", TriggerButtonSwap(Trigger.RT, Button.LB), True),
        ]
        assert 'name = "E2E"   # kept comment\n' in saved
        assert "enabled = false\n\n" + ADDED_TABLE + "\n[speed]\n" in saved
        terminal.type("Q")
        assert process.wait(timeout=STARTUP_S) == 0


RT_30 = 120  # 120 of 0 to 1023 is 30 of 0 to 255
RT_10 = 40
ENTRY_TABLE = '[[swaps]]\nlabel = "RT button"\nas_button = "rt"\nthreshold = 0.1\nenabled = true\n'


def test_the_swap_editor_adds_rt_as_button_that_the_pad_uses_and_w_writes_it(
    tmp_path: Path, source_pad: UInput
) -> None:
    profile = tmp_path / "profile.toml"
    profile.write_text(PROFILE, encoding="utf-8")
    source_path = os.fsdecode(source_pad.device.path)
    with running_tool(tmp_path, source_path, profile) as (process, terminal, virtual_path, _):
        screen = ScreenReader(terminal)
        reader = InputDevice(virtual_path)
        try:
            terminal.type("e")
            terminal.type("n")
            terminal.type(DOWN * 12 + "\n")
            terminal.type(DOWN * 12 + "\n")
            lines = screen.wait_for(
                lambda lines: "Swap added: RT button" in lines[23], time.monotonic() + STARTUP_S
            )
            assert [line[10:70] for line in lines[10:12]] == [
                swap_row(" ", 1, "■", "Bumpers", "LB ↔ RB"),
                swap_row("▶", 2, "■", "RT button", "RT as button, 10%"),
            ]
            source_pad.write(ecodes.EV_ABS, ecodes.ABS_RZ, RT_30)
            source_pad.syn()
            assert read_raw(reader, 2) == [(ecodes.EV_ABS, ecodes.ABS_RZ, 255), SYN]
            source_pad.write(ecodes.EV_ABS, ecodes.ABS_RZ, RT_10)
            source_pad.syn()
            assert read_raw(reader, 2) == [(ecodes.EV_ABS, ecodes.ABS_RZ, 0), SYN]
        finally:
            reader.close()
        terminal.type("\x1b")
        terminal.type("w")
        saved = wait_for_change(profile, PROFILE, time.monotonic() + STARTUP_S)
        result = parse_profile(saved)
        assert isinstance(result, Profile)
        assert [(entry.label, entry.swap, entry.enabled) for entry in result.swaps] == [
            ("Bumpers", ButtonSwap(Button.LB, Button.RB), True),
            ("RT button", TriggerAsButton(Trigger.RT, 0.1), True),
        ]
        assert ENTRY_TABLE in saved
        terminal.type("Q")
        assert process.wait(timeout=STARTUP_S) == 0


PROFILE_A = PROFILE.replace('"E2E"', '"A"')
CONTROLS_A = (
    [top("Controls", 32)]
    + [boxed(line.replace("1.0 s", "0.2 s"), 28) for line in CONTROLS]
    + [bottom(32)]
)
SCREEN_LEFT = [
    *upper(["A" + " " * 16 + "★ default", "a.toml", "On at load   ON"], BIG_ON),
    top("Stick speed", 48, "OFF"),
    left("Left   1.00  " + "█" * 5 + "░" * 5 + "  dead zone 0.00"),
    left("Right  1.00  " + "█" * 5 + "░" * 5 + "  dead zone 0.00"),
    bottom(48),
    top("Trigger booster", 48, "OFF"),
    left("LT  full at 100%      RT  full at 100%"),
    bottom(48),
    top("Swaps", 48),
    left("1 ■ Bumpers"),
    bottom(48),
    " " * 48,
    " " * 48,
    " " * 48,
    " " * 48,
    " " * 48,
]
SCREEN_PANELS = [left_row + right for left_row, right in zip(SCREEN_LEFT, CONTROLS_A, strict=True)]


def profile_home(home: Path) -> None:
    root = home / "config" / "controller-layout-swapper"
    (root / "profiles").mkdir(parents=True)
    (root / "profiles" / "a.toml").write_text(PROFILE_A, encoding="utf-8")
    (root / "profiles" / "b.toml").write_text(PROFILE_WITHOUT_SWAPS, encoding="utf-8")
    (root / "settings.toml").write_text('default_profile = "a.toml"\n', encoding="utf-8")


def connected(lines: list[str]) -> bool:
    return "Controller connected" in lines[23]


def test_the_screen_shows_the_panels_in_colors_and_the_profile_list_box(
    tmp_path: Path, source_pad: UInput
) -> None:
    profile_home(tmp_path)
    source_path = os.fsdecode(source_pad.device.path)
    with running_tool(tmp_path, source_path) as (process, terminal, _, _):
        reader = ScreenReader(terminal)
        lines = reader.wait_for(connected, time.monotonic() + STARTUP_S)
        assert lines[0].startswith(" Controller Layout Swapper ")
        assert "● controller-layout-swapper" in lines[0]
        assert lines[0].endswith(f"  {source_path} ")
        assert lines[1:21] == SCREEN_PANELS
        assert lines[21:23] == [" " * 80] * 2
        assert lines[23].startswith(" ✔ Controller connected: controller-layout-swapper")
        title = reader.screen.buffer[0][1]
        assert (title.data, title.fg, title.bold) == ("C", "cyan", True)
        letter = reader.screen.buffer[3][34]
        assert (letter.data, letter.fg, letter.bg, letter.bold) == ("█", "green", "default", True)
        line, section = reader.screen.buffer[13][50], reader.screen.buffer[13][53]
        assert (line.data, line.fg, line.bold) == ("─", "default", False)
        assert (section.data, section.fg, section.bold) == ("w", "cyan", True)

        terminal.type("p")
        lines = reader.wait_for(lambda lines: "Profiles" in lines[9], time.monotonic() + STARTUP_S)
        assert [line[4:76] for line in lines[9:15]] == [
            "╭─ Profiles " + "─" * 59 + "╮",
            entry_row("▶", "A", "a.toml", "active ★ default"),
            entry_row(" ", "E2E reloaded", "b.toml"),
            "├" + "─" * 70 + "┤",
            boxed(LIST_KEYS, 68),
            "╰" + "─" * 70 + "╯",
        ]
        selected = reader.screen.buffer[10][6]
        assert (selected.data, selected.fg, selected.bg) == ("▶", "black", "cyan")
        terminal.type("\x1b")
        reader.wait_for(lambda lines: lines[9] == SCREEN_PANELS[8], time.monotonic() + STARTUP_S)

        terminal.type("?")
        lines = reader.wait_for(lambda lines: "Keys" in lines[1], time.monotonic() + STARTUP_S)
        assert [line[24:56] for line in lines[1:23]] == [
            top("Keys", 32),
            *CONTROLS_A[1:19],
            "├" + "─" * 30 + "┤",
            boxed("Esc close", 28),
            bottom(32),
        ]
        terminal.type("?")
        reader.wait_for(lambda lines: lines[2] == SCREEN_PANELS[1], time.monotonic() + STARTUP_S)
        terminal.type("Q")
        assert process.wait(timeout=STARTUP_S) == 0


def test_no_color_draws_with_attributes_only(tmp_path: Path, source_pad: UInput) -> None:
    profile_home(tmp_path)
    source_path = os.fsdecode(source_pad.device.path)
    with running_tool(tmp_path, source_path, extra_env={"NO_COLOR": "1"}) as (
        process,
        terminal,
        _,
        _,
    ):
        reader = ScreenReader(terminal)
        lines = reader.wait_for(connected, time.monotonic() + STARTUP_S)
        assert lines[1:21] == SCREEN_PANELS
        letter = reader.screen.buffer[3][34]
        assert (letter.data, letter.fg, letter.bold, letter.reverse) == (
            "█",
            "default",
            True,
            False,
        )
        assert reader.screen.buffer[0][1].fg == "default"
        terminal.type("Q")
        assert process.wait(timeout=STARTUP_S) == 0


def test_a_resize_redraws_the_screen_at_the_new_size(tmp_path: Path, source_pad: UInput) -> None:
    profile_home(tmp_path)
    source_path = os.fsdecode(source_pad.device.path)
    with running_tool(tmp_path, source_path) as (process, terminal, _, _):
        reader = ScreenReader(terminal)
        reader.wait_for(connected, time.monotonic() + STARTUP_S)
        terminal.resize(100, 30)
        reader.resize(100, 30)
        process.send_signal(signal.SIGWINCH)
        lines = reader.wait_for(
            lambda lines: lines[1] == top("Profile", 50) + top("Switch", 18) + top("Controls", 32),
            time.monotonic() + STARTUP_S,
        )
        assert lines[0].endswith(f"  {source_path} ")
        assert lines[29].startswith(" ✔ Controller connected: controller-layout-swapper")
        terminal.resize(60, 22)
        reader.resize(60, 22)
        process.send_signal(signal.SIGWINCH)
        lines = reader.wait_for(
            lambda lines: lines[21] == COMPACT_KEYS.ljust(60), time.monotonic() + STARTUP_S
        )
        assert lines[1] == top("Profile", 42) + top("Switch", 18)
        assert lines[20].startswith(" ✔ Controller connected: controller-layout-swapper")
        terminal.resize(46, 22)
        reader.resize(46, 22)
        process.send_signal(signal.SIGWINCH)
        lines = reader.wait_for(
            lambda lines: "Terminal too small" in lines[11], time.monotonic() + STARTUP_S
        )
        assert lines[11] == (
            "  Terminal too small: 46 \N{MULTIPLICATION SIGN} 22, needs 48 \N{MULTIPLICATION SIGN} 22  "
        )
        terminal.resize(48, 21)
        reader.resize(48, 21)
        process.send_signal(signal.SIGWINCH)
        lines = reader.wait_for(
            lambda lines: "48 \N{MULTIPLICATION SIGN} 21" in lines[10], time.monotonic() + STARTUP_S
        )
        assert (
            lines[10]
            == "   Terminal too small: 48 \N{MULTIPLICATION SIGN} 21, needs 48 \N{MULTIPLICATION SIGN} 22   "
        )
        terminal.type("Q")
        assert process.wait(timeout=STARTUP_S) == 0


def test_the_menu_entry_is_written_at_start(tmp_path: Path, source_pad: UInput) -> None:
    profile_home(tmp_path)
    source_path = os.fsdecode(source_pad.device.path)
    entry = tmp_path / "data" / "applications" / LAUNCHER_FILE
    with running_tool(tmp_path, source_path) as (process, terminal, _, _):
        assert entry.read_text(encoding="utf-8") == desktop_entry(Path(sys.executable))
        terminal.type("Q")
        assert process.wait(timeout=STARTUP_S) == 0


def fake_konsole(home: Path) -> str:
    """A directory for ``PATH`` with a ``konsole`` that does nothing."""
    directory = home / "fake-konsole"
    directory.mkdir()
    (directory / "konsole").write_text("#!/bin/sh\n", encoding="utf-8")
    (directory / "konsole").chmod(0o755)
    return str(directory)


def test_with_konsole_the_menu_entry_opens_the_window_presets(
    tmp_path: Path, source_pad: UInput
) -> None:
    profile_home(tmp_path)
    source_path = os.fsdecode(source_pad.device.path)
    entry = tmp_path / "data" / "applications" / LAUNCHER_FILE
    with running_tool(tmp_path, source_path, extra_env={"PATH": fake_konsole(tmp_path)}) as (
        process,
        terminal,
        _,
        _,
    ):
        assert entry.read_text(encoding="utf-8") == desktop_entry(Path(sys.executable), ())
        terminal.type("Q")
        assert process.wait(timeout=STARTUP_S) == 0


SIDE_SETTINGS = (
    'default_profile = "a.toml"\n'
    "\n"
    '[windows."Side screen"]\n'
    'font = "Hack"\n'
    "font_size = 13\n"
    "columns = 93\n"
    "rows = 27\n"
)
SAVED_SETTINGS = (
    'default_profile = "a.toml"\n'
    'default_window = "Desk"\n'
    "\n"
    '[windows."Side screen"]\n'
    'font = "Hack"\n'
    "font_size = 13\n"
    "columns = 93\n"
    "rows = 27\n"
    "\n"
    "[windows.Desk]\n"
    'font = "Hack"\n'
    "font_size = 15\n"
    "columns = 80\n"
    "rows = 24\n"
)


def test_w_and_enter_save_the_window_with_the_estimated_font_size(
    tmp_path: Path, source_pad: UInput
) -> None:
    profile_home(tmp_path)
    settings = tmp_path / "config" / "controller-layout-swapper" / "settings.toml"
    settings.write_text(SIDE_SETTINGS, encoding="utf-8")
    source_path = os.fsdecode(source_pad.device.path)
    with running_tool(
        tmp_path,
        source_path,
        extra_env={"PATH": fake_konsole(tmp_path)},
        arguments=["--window", "Side screen", "--window-font", "Hack,13"],
        cell_answers=[b"\x1b[6;23;10t", b"\x1b[6;27;12t"],
    ) as (process, terminal, _, _):
        reader = ScreenReader(terminal)
        reader.wait_for(connected, time.monotonic() + STARTUP_S)
        terminal.type("W")
        lines = reader.wait_for(
            lambda lines: "Save window" in lines[8], time.monotonic() + STARTUP_S
        )
        assert [line[12:68] for line in lines[8:16]] == [
            top("Save window", 56),
            boxed("Name: Side screen█", 52),
            boxed(f"{'Font: Hack 15':<50}↑↓", 52),
            boxed("Size: 80 \N{MULTIPLICATION SIGN} 24", 52),
            boxed(f"{'Default: yes':<49}Tab", 52),
            "├" + "─" * 54 + "┤",
            boxed("Enter save  Esc back", 52),
            bottom(56),
        ]
        terminal.type("\x7f" * 11 + "Desk\n")
        assert (
            wait_for_change(settings, SIDE_SETTINGS, time.monotonic() + STARTUP_S) == SAVED_SETTINGS
        )
        reader.wait_for(
            lambda lines: lines[23] == " ✔ Window saved: Desk".ljust(80),
            time.monotonic() + STARTUP_S,
        )
        entry = tmp_path / "data" / "applications" / LAUNCHER_FILE
        assert entry.read_text(encoding="utf-8") == desktop_entry(
            Path(sys.executable), ("Side screen", "Desk")
        )
        terminal.type("Q")
        assert process.wait(timeout=STARTUP_S) == 0


NOT_UV_TOOL = "Not a uv tool install"
FAKE_UV = """#!/bin/sh
echo "fake uv: $*"
"""


def test_the_update_key_outside_a_uv_tool_install_shows_the_message_with_its_path(
    tmp_path: Path, source_pad: UInput
) -> None:
    profile_home(tmp_path)
    source_path = os.fsdecode(source_pad.device.path)
    prefix = Path(sys.prefix)
    message = f"✖ {NOT_UV_TOOL}: ~/{prefix.name}"
    env = {"HOME": str(prefix.parent)}
    with running_tool(tmp_path, source_path, extra_env=env) as (process, terminal, _, _):
        reader = ScreenReader(terminal)
        reader.wait_for(connected, time.monotonic() + STARTUP_S)
        terminal.type("U")
        lines = reader.wait_for(
            lambda lines: lines[23].strip() == message, time.monotonic() + STARTUP_S
        )
        assert "Update" not in "".join(lines[:23])
        terminal.type("Q")
        assert process.wait(timeout=STARTUP_S) == 0


def install_copy(home: Path) -> str:
    """Install the repository with ``uv tool install`` into ``home``; return the Python of the copy."""
    uv = os.environ.get("UV") or shutil.which("uv")
    if uv is None:
        pytest.fail("uv is needed to install a copy of the tool")
    env = {**os.environ, "UV_TOOL_DIR": str(home / "tools"), "UV_TOOL_BIN_DIR": str(home / "bin")}
    subprocess.run(
        [uv, "tool", "install", "--offline", "--quiet", "--reinstall-package", DIST_NAME, "."],
        cwd=Path(__file__).parents[2],
        env=env,
        check=True,
        capture_output=True,
    )
    environment = home / "tools" / DIST_NAME
    assert (environment / RECEIPT_FILE).is_file()
    return str(environment / "bin" / "python")


def test_the_update_key_runs_uv_and_starts_the_installed_copy_again(
    tmp_path: Path, source_pad: UInput
) -> None:
    profile_home(tmp_path)
    python = install_copy(tmp_path)
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    (fake_bin / "uv").write_text(FAKE_UV, encoding="utf-8")
    (fake_bin / "uv").chmod(0o755)
    source_path = os.fsdecode(source_pad.device.path)
    path = f"{fake_bin}{os.pathsep}{os.environ.get('PATH', '')}"
    with running_tool(tmp_path, source_path, extra_env={"PATH": path}, python=python) as (
        process,
        terminal,
        virtual_path,
        existing,
    ):
        reader = ScreenReader(terminal)
        reader.wait_for(connected, time.monotonic() + STARTUP_S)
        terminal.type("U")
        lines = reader.wait_for(lambda lines: "Update" in lines[8], time.monotonic() + STARTUP_S)
        assert lines[9][20:60] == boxed(f"Installed: {version(DIST_NAME)}", 36)
        terminal.type("y")
        deadline = time.monotonic() + STARTUP_S
        for text in (
            "Updating with uv tool upgrade controller-layout-swapper",
            f"fake uv: tool upgrade {DIST_NAME}",
            "Press Enter to start the tool again.",
        ):
            terminal.wait_for_output(text, deadline)
        while virtual_path in virtual_pad_paths():
            if time.monotonic() > deadline:
                pytest.fail("the virtual pad stayed during the update")
            time.sleep(0.05)
        restart = len(terminal.output)
        terminal.type("\n")
        deadline = time.monotonic() + STARTUP_S
        find_virtual_pad(deadline, existing)
        wait_until_grabbed(source_path, deadline)
        ScreenReader(terminal, start=restart).wait_for(connected, deadline)
        assert process.poll() is None
        terminal.type("Q")
        assert process.wait(timeout=STARTUP_S) == 0
