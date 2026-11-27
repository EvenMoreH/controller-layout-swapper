"""Command line entry point."""

import argparse
import os
import signal
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from types import FrameType

from evdev.uinput import UInputError

from controller_layout_swapper.app import Session
from controller_layout_swapper.config import default_profile_path, describe_load_error, load_profile
from controller_layout_swapper.device import PhysicalPad, find_pad
from controller_layout_swapper.notify import DesktopNotifier, Notifier, SilentNotifier
from controller_layout_swapper.profile import Profile
from controller_layout_swapper.tui import run
from controller_layout_swapper.virtual_pad import VirtualPad

EXIT_OK = 0
EXIT_VIRTUAL_PAD = 1
EXIT_USAGE = 2


@dataclass(frozen=True, slots=True)
class Options:
    """Command line options."""

    profile: Path | None
    device: str | None
    notify: bool


class _Terminated(Exception):
    """Raised by the SIGTERM handler to end the main loop."""


def parse_args(argv: Sequence[str]) -> Options:
    """Parse command line arguments. Exits with status 2 on invalid arguments."""
    parser = argparse.ArgumentParser(
        prog="controller-layout-swapper",
        description="Swap gamepad inputs through a virtual Xbox 360 pad.",
    )
    parser.add_argument("--profile", type=Path, help="profile file (default: %(default)s)")
    parser.add_argument(
        "--device", help="event node of the physical pad, for example /dev/input/event26"
    )
    parser.add_argument("--no-notify", action="store_true", help="no desktop notifications")
    values: dict[str, object] = vars(parser.parse_args(argv))
    profile = values["profile"]
    device = values["device"]
    no_notify = values["no_notify"]
    if profile is not None and not isinstance(profile, Path):
        raise TypeError(profile)
    if device is not None and not isinstance(device, str):
        raise TypeError(device)
    if not isinstance(no_notify, bool):
        raise TypeError(no_notify)
    return Options(profile=profile, device=device, notify=not no_notify)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the tool and return the process exit status."""
    options = parse_args(sys.argv[1:] if argv is None else argv)
    path = options.profile if options.profile is not None else default_profile_path(os.environ)
    profile = load_profile(path, create_default=options.profile is None)
    if not isinstance(profile, Profile):
        print(describe_load_error(profile), file=sys.stderr)
        return EXIT_USAGE
    try:
        virtual_pad = VirtualPad()
    except (OSError, UInputError) as error:
        print(f"Cannot create the virtual pad: {error}", file=sys.stderr)
        return EXIT_VIRTUAL_PAD
    notifier: Notifier = DesktopNotifier() if options.notify else SilentNotifier()
    session = Session(profile, virtual_pad, notifier, PhysicalPad.open, find_pad, options.device)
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


def _raise_terminated(signum: int, frame: FrameType | None) -> None:
    raise _Terminated


if __name__ == "__main__":
    raise SystemExit(main())
