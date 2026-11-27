import errno
import fcntl
import os
import pty
import signal
import struct
import subprocess
import sys
import termios
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

import pyte
import pytest
from evdev import InputDevice, UInput, ecodes, list_devices

from controller_layout_swapper.profile import (
    NEUTRAL_SPEED,
    Profile,
    SpeedSettings,
    StickSpeed,
    parse_profile,
)
from controller_layout_swapper.virtual_pad import VIRTUAL_NAME, VIRTUAL_PHYS, create_uinput
from tests.devices import SOURCE_SPEC, read_raw
from tests.unit.test_view import KEYS_1, KEYS_2, LIST_KEYS, boxed, entry_row, panels, wide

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

    def __init__(self, terminal: "Terminal", columns: int = 80, lines: int = 24) -> None:
        self._terminal = terminal
        self.screen = pyte.Screen(columns, lines)
        self._stream = pyte.ByteStream(self.screen)
        self._fed = 0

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
    """A pseudo-terminal of 80x24 whose output is drained in the background."""

    def __init__(self) -> None:
        self.master, self.slave = pty.openpty()
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
        self.output = bytearray()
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

    def type(self, text: str) -> None:
        os.write(self.master, text.encode())

    def resize(self, columns: int, lines: int) -> None:
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", lines, columns, 0, 0))

    def close(self) -> None:
        os.close(self.slave)
        os.close(self.master)
        self._reader.join(timeout=2)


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
) -> Iterator[Tool]:
    """Run the tool in a pseudo-terminal until it has created the virtual pad and grabbed the source.

    ``home`` holds the configuration (``config``) and data (``data``) directories. Yields the process, the
    terminal, the tool's virtual pad and the virtual pads that existed before.
    """
    existing = frozenset(virtual_pad_paths())
    terminal = Terminal()
    env = {
        **os.environ,
        "TERM": "xterm-256color",
        "XDG_CONFIG_HOME": str(home / "config"),
        "XDG_DATA_HOME": str(home / "data"),
        **(extra_env or {}),
    }
    command = [sys.executable, "-m", "controller_layout_swapper"]
    if profile is not None:
        command += ["--profile", str(profile)]
    process = subprocess.Popen(
        [*command, "--device", source_path, "--no-notify"],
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

        terminal.type("q")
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

        terminal.type("q")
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
        terminal.type("q")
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
        terminal.type("q")
        assert process.wait(timeout=STARTUP_S) == 0


PROFILE_A = PROFILE.replace('"E2E"', '"A"')
SCREEN_PANELS = [
    "╭─ Profile " + "─" * 28 + "╮" + "╭─ Stick speed " + "─" * 18 + " OFF ─╮",
    panels("A" + " " * 26 + "★ default", "Left    1.00  " + "█" * 5 + "░" * 5),
    panels("a.toml", " " * 8 + "dead zone 0.00"),
    panels(
        "Switch" + " " * 7 + " ON " + "  hold L3+R3 0.2 s", "Right   1.00  " + "█" * 5 + "░" * 5
    ),
    panels("On at load   ON", " " * 8 + "dead zone 0.00"),
    "╰" + "─" * 38 + "╯" + "╰" + "─" * 38 + "╯",
    "╭─ Swaps " + "─" * 70 + "╮",
    wide("1 ■ Bumpers"),
    "╰" + "─" * 78 + "╯",
]


def profile_home(home: Path) -> None:
    root = home / "config" / "controller-layout-swapper"
    (root / "profiles").mkdir(parents=True)
    (root / "profiles" / "a.toml").write_text(PROFILE_A, encoding="utf-8")
    (root / "profiles" / "b.toml").write_text(PROFILE_WITHOUT_SWAPS, encoding="utf-8")
    (root / "settings.toml").write_text('default_profile = "a.toml"\n', encoding="utf-8")


def connected(lines: list[str]) -> bool:
    return "Controller connected" in lines[21]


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
        assert lines[1:10] == SCREEN_PANELS
        assert lines[10:21] == [" " * 80] * 11
        assert lines[21].startswith(" ✔ Controller connected: controller-layout-swapper")
        assert lines[22:] == [KEYS_1.ljust(80), KEYS_2.ljust(80)]
        title = reader.screen.buffer[0][1]
        assert (title.data, title.fg, title.bold) == ("C", "cyan", True)
        badge = reader.screen.buffer[4][16]
        assert (badge.data, badge.fg, badge.bg, badge.bold) == ("O", "black", "green", True)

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
        terminal.type("q")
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
        assert lines[1:10] == SCREEN_PANELS
        badge = reader.screen.buffer[4][16]
        assert (badge.data, badge.bg, badge.bold, badge.reverse) == ("O", "default", True, True)
        assert reader.screen.buffer[0][1].fg == "default"
        terminal.type("q")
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
            lambda lines: lines[28] == KEYS_1.ljust(100), time.monotonic() + STARTUP_S
        )
        assert lines[1] == (
            "╭─ Profile " + "─" * 38 + "╮" + "╭─ Stick speed " + "─" * 28 + " OFF ─╮"
        )
        assert lines[0].endswith(f"  {source_path} ")
        assert lines[29] == KEYS_2.ljust(100)
        terminal.resize(70, 20)
        reader.resize(70, 20)
        process.send_signal(signal.SIGWINCH)
        lines = reader.wait_for(
            lambda lines: "Terminal too small" in lines[10], time.monotonic() + STARTUP_S
        )
        assert (
            lines[10]
            == " " * 14
            + "Terminal too small: 70 \N{MULTIPLICATION SIGN} 20, needs 80 \N{MULTIPLICATION SIGN} 20"
            + " " * 14
        )
        terminal.type("q")
        assert process.wait(timeout=STARTUP_S) == 0
