"""Command line entry point."""

import argparse
import functools
import os
import signal
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from types import FrameType

from evdev.uinput import UInputError

from controller_layout_swapper.app import Saved, Session
from controller_layout_swapper.config import (
    default_profile_path,
    describe_load_error,
    describe_save_error,
    load_profile,
    save_state,
)
from controller_layout_swapper.device import (
    PhysicalPad,
    describe_pad,
    find_pad,
    find_pads,
    matching_pads,
)
from controller_layout_swapper.notify import DesktopNotifier, Notifier, SilentNotifier
from controller_layout_swapper.profile import Profile
from controller_layout_swapper.profile_edit import ProfileState
from controller_layout_swapper.tui import run
from controller_layout_swapper.virtual_pad import VirtualPad

EXIT_OK = 0
EXIT_VIRTUAL_PAD = 1
EXIT_USAGE = 2
NO_TERMINAL = "controller-layout-swapper: standard input and output must be a terminal"


@dataclass(frozen=True, slots=True)
class Options:
    """Command line options."""

    profile: Path | None
    device: str | None
    name: str | None
    notify: bool
    list_devices: bool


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
    values: dict[str, object] = vars(parser.parse_args(argv))
    profile = values["profile"]
    device = values["device"]
    name = values["name"]
    list_devices = values["list_devices"]
    no_notify = values["no_notify"]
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
    if name == "":
        parser.error("--name must not be empty")
    if list_devices and device is not None:
        parser.error("--list-devices cannot be used with --device")
    return Options(
        profile=profile,
        device=device,
        name=name,
        notify=not no_notify,
        list_devices=list_devices,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the tool and return the process exit status."""
    options = parse_args(sys.argv[1:] if argv is None else argv)
    if options.list_devices:
        return _list_devices(options.name)
    path = options.profile if options.profile is not None else default_profile_path(os.environ)
    profile = load_profile(path, create_default=options.profile is None)
    if not isinstance(profile, Profile):
        print(describe_load_error(profile), file=sys.stderr)
        return EXIT_USAGE
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print(NO_TERMINAL, file=sys.stderr)
        return EXIT_USAGE
    try:
        virtual_pad = VirtualPad()
    except (OSError, UInputError) as error:
        print(f"Cannot create the virtual pad: {error}", file=sys.stderr)
        return EXIT_VIRTUAL_PAD
    notifier: Notifier = DesktopNotifier() if options.notify else SilentNotifier()
    finder = functools.partial(find_pad, options.name)
    reloader = functools.partial(_reload, path)
    saver = functools.partial(_save, path)
    session = Session(
        profile, virtual_pad, notifier, PhysicalPad.open, finder, options.device, reloader, saver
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
    return EXIT_OK


def _reload(path: Path) -> Profile | str:
    result = load_profile(path, create_default=False)
    return result if isinstance(result, Profile) else describe_load_error(result)


def _save(path: Path, state: ProfileState) -> Saved | str:
    error = save_state(path, state)
    return Saved(path) if error is None else describe_save_error(error)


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
