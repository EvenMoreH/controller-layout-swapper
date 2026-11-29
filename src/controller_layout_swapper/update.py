"""Update from the TUI: find uv, run ``uv tool upgrade``, start the tool again (design.md section 14c)."""

import os
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from controller_layout_swapper.version import DIST_NAME, installed_label

RECEIPT_FILE = "uv-receipt.toml"
MODULE = "controller_layout_swapper"
UPDATING = f"Updating with uv tool upgrade {DIST_NAME}"
UV_NOT_FOUND = "uv not found in PATH, $XDG_BIN_HOME, ~/.local/bin or ~/.cargo/bin"
PRESS_ENTER = "Press Enter to start the tool again."
INTERRUPTED = 130
NOT_STARTED = 127
INTERRUPT_WAIT_S = 10


class UpdateIO(Protocol):
    """The terminal and the processes of an update."""

    def run(self, command: Sequence[str]) -> int:
        """Run ``command`` in the terminal and return its exit status; 130 after Ctrl+C."""
        ...

    def say(self, line: str) -> None:
        """Print ``line``."""
        ...

    def wait(self) -> bool:
        """Wait for Enter: ``True`` after Enter or the end of input, ``False`` after Ctrl+C."""
        ...

    def replace(self, command: Sequence[str]) -> OSError:
        """Replace the process with ``command``; returns only the error when that fails."""
        ...


def is_uv_tool(prefix: Path) -> bool:
    """Whether the environment at ``prefix`` was made by ``uv tool install``."""
    return (prefix / RECEIPT_FILE).is_file()


@dataclass(frozen=True, slots=True)
class UvTool:
    """An environment made by ``uv tool install``; ``version`` is the installed version label."""

    version: str


@dataclass(frozen=True, slots=True)
class OtherInstall:
    """An environment not made by ``uv tool install``; ``prefix`` is its path, the home directory as ``~``."""

    prefix: str


type Installation = UvTool | OtherInstall


def home_relative(path: Path, home: Path) -> str:
    """``path`` with ``home`` shown as ``~``; unchanged when it is outside ``home``."""
    if not path.is_relative_to(home):
        return str(path)
    rest = path.relative_to(home)
    return "~" if rest == Path() else f"~/{rest}"


def installation(prefix: Path, home: Path) -> Installation:
    """The kind of the environment at ``prefix``, for the update key."""
    if is_uv_tool(prefix):
        return UvTool(installed_label())
    return OtherInstall(home_relative(prefix, home))


def find_uv(env: Mapping[str, str]) -> Path | None:
    """The first executable ``uv``: on ``PATH``, in ``$XDG_BIN_HOME``, ``~/.local/bin``, ``~/.cargo/bin``."""
    home = Path(env.get("HOME") or Path.home())
    directories = [Path(entry) for entry in env.get("PATH", "").split(os.pathsep) if entry]
    xdg_bin_home = env.get("XDG_BIN_HOME")
    if xdg_bin_home:
        directories.append(Path(xdg_bin_home))
    directories += [home / ".local" / "bin", home / ".cargo" / "bin"]
    for directory in directories:
        candidate = directory / "uv"
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


def upgrade_command(uv: Path) -> list[str]:
    """The command that updates the tool."""
    return [str(uv), "tool", "upgrade", DIST_NAME]


def restart_command(python: str, argv: Sequence[str]) -> list[str]:
    """The command that starts the tool again with the arguments ``argv``."""
    return [python, "-m", MODULE, *argv]


def update_and_restart(
    env: Mapping[str, str], python: str, argv: Sequence[str], io: UpdateIO
) -> int:
    """Run ``uv tool upgrade``, wait for Enter and start the tool again; return the exit status otherwise."""
    io.say(UPDATING)
    uv = find_uv(env)
    if uv is None:
        io.say(UV_NOT_FOUND)
    else:
        status = io.run(upgrade_command(uv))
        if status != 0:
            io.say(f"uv tool upgrade ended with status {status}")
    io.say(PRESS_ENTER)
    if not io.wait():
        return 0
    error = io.replace(restart_command(python, argv))
    io.say(f"Cannot start the tool again: {error.strerror or error}")
    return 1


class TerminalIO:
    """``UpdateIO`` on the terminal of the process."""

    def run(self, command: Sequence[str]) -> int:
        """Run ``command`` with the terminal; 127 when it cannot start, 130 after Ctrl+C.

        Ctrl+C in the terminal reaches ``command`` too; it gets ``INTERRUPT_WAIT_S`` to end, then it is killed.
        """
        try:
            process = subprocess.Popen(command)
        except OSError:
            return NOT_STARTED
        try:
            return process.wait()
        except KeyboardInterrupt:
            try:
                process.wait(timeout=INTERRUPT_WAIT_S)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            return INTERRUPTED

    def say(self, line: str) -> None:
        """Print ``line`` at once."""
        print(line, flush=True)

    def wait(self) -> bool:
        """Read a line: ``True`` after Enter or the end of input, ``False`` after Ctrl+C."""
        try:
            input()
        except EOFError:
            return True
        except KeyboardInterrupt:
            print(flush=True)
            return False
        return True

    def replace(self, command: Sequence[str]) -> OSError:
        """``os.execv`` of ``command``; returns the error when it fails."""
        try:
            os.execv(command[0], list(command))
        except OSError as error:
            return error
