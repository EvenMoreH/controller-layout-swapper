import errno
import fcntl
import os
import pty
import struct
import subprocess
import sys
import termios
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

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
def running_tool(home: Path, source_path: str, profile: Path | None = None) -> Iterator[Tool]:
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
