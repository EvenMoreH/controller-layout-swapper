"""Command line entry point."""

import argparse
import functools
import os
import signal
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import FrameType
from typing import assert_never

from evdev.uinput import UInputError

from controller_layout_swapper.app import Loaded, NoProfile, Session, StartProfile
from controller_layout_swapper.config import describe_load_error, describe_save_error, load_profile
from controller_layout_swapper.device import (
    PhysicalPad,
    describe_pad,
    find_pad,
    find_pads,
    matching_pads,
)
from controller_layout_swapper.launcher import (
    Added,
    LauncherFailed,
    LauncherOff,
    LauncherResult,
    NotPresent,
    Removed,
    Unchanged,
    Updated,
    applications_dir,
    ensure_launcher,
    remove_launcher,
)
from controller_layout_swapper.notify import APP_NAME, DesktopNotifier, Notifier, SilentNotifier
from controller_layout_swapper.profile import Profile
from controller_layout_swapper.profile_dir import (
    ConfigDir,
    FileProfileStore,
    SettingsInvalid,
    config_dir,
    describe_settings_error,
    prepare_profiles,
    read_default,
    trash_dir,
)
from controller_layout_swapper.tui import run
from controller_layout_swapper.update import TerminalIO, update_and_restart, update_version
from controller_layout_swapper.version import installed_version
from controller_layout_swapper.virtual_pad import UinputAccess, VirtualPad, uinput_access

EXIT_OK = 0
EXIT_VIRTUAL_PAD = 1
EXIT_USAGE = 2
NO_TERMINAL = "controller-layout-swapper: standard input and output must be a terminal"
NO_DEFAULT = "Default profile not set"
UINPUT_MISSING = "/dev/uinput is missing. This command loads the uinput kernel module:"
UINPUT_NO_ACCESS = "No write access to /dev/uinput. These commands add a udev rule that gives the logged-in user access:"
UINPUT_RULE = 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"'
UINPUT_RULE_COMMANDS = (
    f"  echo '{UINPUT_RULE}' | sudo tee /etc/udev/rules.d/60-uinput.rules",
    "  sudo udevadm control --reload-rules",
    "  sudo udevadm trigger --property-match=DEVNAME=/dev/uinput",
)
UINPUT_RETRY = "When the error stays after a new start, log out and log in again."


@dataclass(frozen=True, slots=True)
class Options:
    """Command line options."""

    profile: Path | None
    device: str | None
    name: str | None
    notify: bool
    list_devices: bool
    remove_launcher: bool = False


class _Terminated(Exception):
    """Raised by the SIGTERM handler to end the main loop."""


def parse_args(argv: Sequence[str]) -> Options:
    """Parse command line arguments. Exits with status 2 on invalid arguments."""
    parser = argparse.ArgumentParser(
        prog="controller-layout-swapper",
        description="Swap gamepad inputs through a virtual Xbox 360 pad.",
    )
    parser.add_argument("--profile", type=Path, help="profile file")
    pad = parser.add_mutually_exclusive_group()
    pad.add_argument(
        "--device", help="event node of the physical pad, for example /dev/input/event26"
    )
    pad.add_argument("--name", help="first pad whose name contains this text, ignoring case")
    parser.add_argument("--list-devices", action="store_true", help="print the pads and exit")
    parser.add_argument("--no-notify", action="store_true", help="no desktop notifications")
    parser.add_argument(
        "--remove-launcher",
        action="store_true",
        help="remove the menu entry, keep it from being added again, and exit",
    )
    parser.add_argument("--version", action="version", version=installed_version())
    values: dict[str, object] = vars(parser.parse_args(argv))
    profile = values["profile"]
    device = values["device"]
    name = values["name"]
    list_devices = values["list_devices"]
    no_notify = values["no_notify"]
    remove_launcher = values["remove_launcher"]
    if profile is not None and not isinstance(profile, Path):
        raise TypeError(profile)
    if device is not None and not isinstance(device, str):
        raise TypeError(device)
    if name is not None and not isinstance(name, str):
        raise TypeError(name)
    if not isinstance(list_devices, bool):
        raise TypeError(list_devices)
    if not isinstance(no_notify, bool):
        raise TypeError(no_notify)
    if not isinstance(remove_launcher, bool):
        raise TypeError(remove_launcher)
    if name == "":
        parser.error("--name must not be empty")
    if list_devices and device is not None:
        parser.error("--list-devices cannot be used with --device")
    if remove_launcher and list_devices:
        parser.error("--remove-launcher cannot be used with --list-devices")
    return Options(
        profile=profile,
        device=device,
        name=name,
        notify=not no_notify,
        list_devices=list_devices,
        remove_launcher=remove_launcher,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the tool and return the process exit status."""
    arguments = sys.argv[1:] if argv is None else list(argv)
    options = parse_args(arguments)
    if options.remove_launcher:
        return _remove_launcher(config_dir(os.environ), applications_dir(os.environ))
    if options.list_devices:
        return _list_devices(options.name)
    directory = config_dir(os.environ)
    start = start_profile(options.profile, directory)
    if isinstance(start, str):
        print(start, file=sys.stderr)
        return EXIT_USAGE
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print(NO_TERMINAL, file=sys.stderr)
        return EXIT_USAGE
    notifier: Notifier = DesktopNotifier() if options.notify else SilentNotifier()
    update_launcher(directory, os.environ, sys.executable, notifier)
    try:
        virtual_pad = VirtualPad()
    except (OSError, UInputError) as error:
        print(virtual_pad_error(str(error), uinput_access()), file=sys.stderr)
        notifier.close()
        return EXIT_VIRTUAL_PAD
    finder = functools.partial(find_pad, options.name)
    store = FileProfileStore(directory, trash_dir(os.environ), datetime.now)
    session = Session(
        start,
        virtual_pad,
        notifier,
        PhysicalPad.open,
        finder,
        options.device,
        store,
        update_version=update_version(Path(sys.prefix)),
    )
    previous = signal.signal(signal.SIGTERM, _raise_terminated)
    try:
        run(session)
    except (KeyboardInterrupt, _Terminated):
        pass
    finally:
        signal.signal(signal.SIGTERM, previous)
        session.shutdown()
        virtual_pad.close()
        notifier.close()
    if session.update_requested:
        return update_and_restart(os.environ, sys.executable, arguments, TerminalIO())
    return EXIT_OK


def update_launcher(
    directory: ConfigDir, env: Mapping[str, str], python: str, notifier: Notifier
) -> None:
    """Write the menu entry for ``python`` and show a notification when it is added or fails.

    Nothing is written when ``python`` is empty.
    """
    if not python:
        return
    notice = launcher_notice(ensure_launcher(directory, applications_dir(env), Path(python)))
    if notice is not None:
        notifier.show(notice)


def launcher_notice(result: LauncherResult) -> str | None:
    """Return the notification text for a menu entry result, or ``None`` when there is none."""
    match result:
        case Added():
            return f"Added to the application menu: {APP_NAME}"
        case LauncherFailed(path=path, reason=reason):
            return f"Menu entry not written: {path}: {reason}"
        case Updated() | Unchanged() | LauncherOff():
            return None
        case _:
            assert_never(result)


def virtual_pad_error(error: str, access: UinputAccess) -> str:
    """Return the message printed when the virtual pad cannot be created."""
    first = f"Cannot create the virtual pad: {error}"
    match access:
        case UinputAccess.OK:
            return first
        case UinputAccess.MISSING:
            return f"{first}\n{UINPUT_MISSING}\n  sudo modprobe uinput"
        case UinputAccess.NO_ACCESS:
            return "\n".join((first, UINPUT_NO_ACCESS, *UINPUT_RULE_COMMANDS, UINPUT_RETRY))
        case _:
            assert_never(access)


def start_profile(profile: Path | None, directory: ConfigDir) -> StartProfile | str:
    """Return the profile to start with, or the message of an error that ends the start.

    With ``profile`` the file at that path is loaded. Without it the profile directory is prepared and the
    default profile is loaded; when it cannot be loaded, the start is without a profile.
    """
    if profile is not None:
        loaded = load_profile(profile)
        if isinstance(loaded, Profile):
            return Loaded(profile, loaded)
        return describe_load_error(loaded)
    prepared = prepare_profiles(directory)
    if isinstance(prepared, SettingsInvalid):
        return NoProfile(describe_settings_error(prepared))
    if prepared is not None:
        return describe_save_error(prepared)
    default = read_default(directory)
    if default is None:
        return NoProfile(NO_DEFAULT)
    if isinstance(default, SettingsInvalid):
        return NoProfile(describe_settings_error(default))
    loaded = load_profile(default)
    if isinstance(loaded, Profile):
        return Loaded(default, loaded)
    return NoProfile(describe_load_error(loaded))


def _remove_launcher(directory: ConfigDir, applications: Path) -> int:
    result = remove_launcher(directory, applications)
    match result:
        case Removed(path=path):
            print(f"Menu entry removed: {path}")
        case NotPresent(path=path):
            print(f"No menu entry: {path}")
        case LauncherFailed(path=path, reason=reason):
            print(f"{path}: {reason}", file=sys.stderr)
            return EXIT_USAGE
        case _:
            assert_never(result)
    return EXIT_OK


def _list_devices(name: str | None) -> int:
    pads = matching_pads(find_pads(), name)
    if not pads:
        print("No controllers found")
    for pad in pads:
        print(describe_pad(pad))
    return EXIT_OK


def _raise_terminated(signum: int, frame: FrameType | None) -> None:
    raise _Terminated


if __name__ == "__main__":
    raise SystemExit(main())
