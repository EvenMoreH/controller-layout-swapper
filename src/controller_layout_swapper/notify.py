"""Desktop notifications: master switch changes and the menu entry."""

import subprocess
from typing import Protocol

APP_NAME = "Controller Layout Swapper"
EXPIRE_MS = 2000
NOTIFY_PROGRAM = "notify-send"


class Notifier(Protocol):
    """Reports master switch changes and other events to the user."""

    def master_changed(self, enabled: bool, profile_name: str) -> str | None:
        """Report a change. Returns a message for the TUI when the report fails."""
        ...

    def show(self, text: str) -> str | None:
        """Show ``text``. Returns a message when the notification fails."""
        ...

    def close(self) -> None:
        """Wait for started notification processes."""
        ...


def notification_command(
    enabled: bool, profile_name: str, program: str = NOTIFY_PROGRAM
) -> list[str]:
    """Return the command line that shows the notification for a master switch change."""
    state = "ON" if enabled else "OFF"
    return [
        program,
        f"--app-name={APP_NAME}",
        f"--expire-time={EXPIRE_MS}",
        "--transient",
        f"Profile {state}: {profile_name}",
    ]


def message_command(text: str, program: str = NOTIFY_PROGRAM) -> list[str]:
    """Return the command line that shows ``text`` with the default expiry, kept in the history."""
    return [program, f"--app-name={APP_NAME}", text]


class DesktopNotifier:
    """Shows notifications with ``notify-send`` without waiting for it."""

    def __init__(self, program: str = NOTIFY_PROGRAM) -> None:
        self._program = program
        self._running: list[subprocess.Popen[bytes]] = []

    def master_changed(self, enabled: bool, profile_name: str) -> str | None:
        """Start ``notify-send``. Returns ``<program> not found`` when it is not installed."""
        return self._start(notification_command(enabled, profile_name, self._program))

    def show(self, text: str) -> str | None:
        """Start ``notify-send`` with ``text``. Returns ``<program> not found`` when it is not installed."""
        return self._start(message_command(text, self._program))

    def _start(self, command: list[str]) -> str | None:
        self._running = [process for process in self._running if process.poll() is None]
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except FileNotFoundError:
            return f"{self._program} not found"
        self._running.append(process)
        return None

    def close(self) -> None:
        """Wait for started notification processes."""
        for process in self._running:
            process.wait()
        self._running.clear()


class SilentNotifier:
    """Shows no notifications."""

    def master_changed(self, enabled: bool, profile_name: str) -> str | None:
        """Do nothing."""
        return None

    def show(self, text: str) -> str | None:
        """Do nothing."""
        return None

    def close(self) -> None:
        """Do nothing."""
