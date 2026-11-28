"""Virtual Xbox 360 pad created through uinput."""

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path
from types import TracebackType
from typing import Self

from evdev import AbsInfo, UInput, ecodes

from controller_layout_swapper.evdev_codes import (
    BUTTON_CODES,
    STICK_CODES,
    VIRTUAL_RANGES,
    to_evdev,
)
from controller_layout_swapper.events import PadEvent
from controller_layout_swapper.normalize import AxisRange

VIRTUAL_NAME = "Microsoft X-Box 360 pad"
VIRTUAL_VENDOR = 0x045E
VIRTUAL_PRODUCT = 0x028E
VIRTUAL_VERSION = 0x0114
VIRTUAL_PHYS = "controller-layout-swapper/virtual"
STICK_FUZZ = 16
STICK_FLAT = 128
UINPUT_PATH = Path("/dev/uinput")


class UinputAccess(Enum):
    """Whether the uinput device node opens for reading and writing."""

    OK = auto()
    MISSING = auto()
    NO_ACCESS = auto()


def uinput_access(path: Path = UINPUT_PATH) -> UinputAccess:
    """Open ``path`` for reading and writing and close it.

    ``MISSING`` when it does not exist, ``NO_ACCESS`` on a permission error, ``OK`` otherwise.
    """
    try:
        descriptor = os.open(path, os.O_RDWR | os.O_NONBLOCK)
    except FileNotFoundError:
        return UinputAccess.MISSING
    except PermissionError:
        return UinputAccess.NO_ACCESS
    except OSError:
        return UinputAccess.OK
    os.close(descriptor)
    return UinputAccess.OK


@dataclass(frozen=True, slots=True)
class AxisSpec:
    """Range and noise settings of one uinput axis."""

    range: AxisRange
    fuzz: int = 0
    flat: int = 0


@dataclass(frozen=True, slots=True)
class DeviceSpec:
    """Identity and capabilities of a uinput device."""

    name: str
    vendor: int
    product: int
    version: int
    phys: str
    keys: tuple[int, ...]
    axes: Mapping[int, AxisSpec]


VIRTUAL_PAD_SPEC = DeviceSpec(
    name=VIRTUAL_NAME,
    vendor=VIRTUAL_VENDOR,
    product=VIRTUAL_PRODUCT,
    version=VIRTUAL_VERSION,
    phys=VIRTUAL_PHYS,
    keys=tuple(BUTTON_CODES.values()),
    axes={
        code: AxisSpec(axis_range, fuzz=STICK_FUZZ, flat=STICK_FLAT)
        if code in STICK_CODES.values()
        else AxisSpec(axis_range)
        for code, axis_range in VIRTUAL_RANGES.items()
    },
)


def create_uinput(spec: DeviceSpec) -> UInput:
    """Create a USB uinput device with the keys and axes of ``spec``."""
    axes = [
        (
            code,
            AbsInfo(
                value=0,
                min=axis.range.minimum,
                max=axis.range.maximum,
                fuzz=axis.fuzz,
                flat=axis.flat,
                resolution=0,
            ),
        )
        for code, axis in spec.axes.items()
    ]
    events = {ecodes.EV_KEY: list(spec.keys), ecodes.EV_ABS: axes}
    # evdev 2.0.0 annotates `events` as dict[int, Sequence[int]]. At runtime UInput also accepts
    # (code, AbsInfo) pairs for EV_ABS, which set the axis ranges.
    return UInput(
        events,  # type: ignore[arg-type]
        name=spec.name,
        vendor=spec.vendor,
        product=spec.product,
        version=spec.version,
        bustype=ecodes.BUS_USB,
        phys=spec.phys,
    )


class VirtualPad:
    """The virtual pad that games read."""

    def __init__(self) -> None:
        self._uinput = create_uinput(VIRTUAL_PAD_SPEC)

    @property
    def path(self) -> str:
        """Event node of the virtual pad, for example ``/dev/input/event30``."""
        return os.fsdecode(self._uinput.device.path)

    def write(self, events: Sequence[PadEvent]) -> None:
        """Write ``events`` followed by ``SYN_REPORT``. An empty sequence writes nothing."""
        if not events:
            return
        for event in events:
            self._uinput.write(*to_evdev(event))
        self._uinput.syn()

    def close(self) -> None:
        """Remove the virtual pad."""
        self._uinput.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
