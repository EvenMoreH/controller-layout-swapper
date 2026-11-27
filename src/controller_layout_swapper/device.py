"""Physical pad discovery, grab and reading."""

import errno
import os
import re
from collections.abc import Collection
from dataclasses import dataclass
from typing import Self

from evdev import AbsInfo, InputDevice, ecodes, list_devices

from controller_layout_swapper.evdev_codes import VIRTUAL_RANGES, AxisRanges, to_pad_event
from controller_layout_swapper.events import PadEvent
from controller_layout_swapper.normalize import AxisRange

REQUIRED_KEYS = frozenset({ecodes.BTN_A, ecodes.BTN_THUMBL, ecodes.BTN_THUMBR})
REQUIRED_AXES = frozenset(
    {ecodes.ABS_X, ecodes.ABS_Y, ecodes.ABS_RX, ecodes.ABS_RY, ecodes.ABS_Z, ecodes.ABS_RZ}
)
VIRTUAL_SYSFS_PREFIX = "/sys/devices/virtual/"
_EVENT_NUMBER = re.compile(r"event(\d+)$")


def is_candidate(keys: Collection[int], axes: Collection[int], sysfs_path: str) -> bool:
    """Return whether a device with these key and axis codes at ``sysfs_path`` is a usable pad."""
    if sysfs_path.startswith(VIRTUAL_SYSFS_PREFIX):
        return False
    return REQUIRED_KEYS <= frozenset(keys) and REQUIRED_AXES <= frozenset(axes)


@dataclass(frozen=True, slots=True)
class Disconnected:
    """The physical pad was removed."""


class PhysicalPad:
    """A grabbed physical pad."""

    def __init__(self, device: InputDevice[str], ranges: AxisRanges) -> None:
        self._device = device
        self._ranges = ranges

    @classmethod
    def open(cls, path: str) -> Self:
        """Open and grab the pad at ``path``. Raises ``OSError`` when that fails."""
        device = InputDevice(path)
        try:
            device.grab()
            ranges = _axis_ranges(device)
        except OSError:
            device.close()
            raise
        return cls(device, ranges)

    @property
    def name(self) -> str:
        """Device name reported by the driver."""
        return self._device.name

    @property
    def path(self) -> str:
        """Event node of the pad."""
        return os.fsdecode(self._device.path)

    def fileno(self) -> int:
        """File descriptor to wait on for input."""
        return self._device.fd

    def read(self) -> tuple[PadEvent, ...] | Disconnected:
        """Return all pending events without blocking, or ``Disconnected`` after removal."""
        try:
            raw = list(self._device.read())
        except BlockingIOError:
            return ()
        except OSError as error:
            if error.errno == errno.ENODEV:
                return Disconnected()
            raise
        events = (to_pad_event(e.type, e.code, e.value, self._ranges) for e in raw)
        return tuple(event for event in events if event is not None)

    def close(self) -> None:
        """Close the device. Closing the file descriptor releases the grab."""
        self._device.close()


def find_pads() -> list[str]:
    """Return the event nodes of all candidate pads in event number order."""
    pads: list[str] = []
    for path in sorted(list_devices(), key=_event_number):
        try:
            device = InputDevice(path)
        except OSError:
            continue
        try:
            capabilities = device.capabilities(absinfo=False)
        finally:
            device.close()
        keys = capabilities.get(ecodes.EV_KEY, [])
        axes = capabilities.get(ecodes.EV_ABS, [])
        sysfs_path = os.path.realpath(f"/sys/class/input/{os.path.basename(path)}")
        if is_candidate(keys, axes, sysfs_path):
            pads.append(path)
    return pads


def find_pad() -> str | None:
    """Return the event node of the first candidate pad in event number order, if any."""
    pads = find_pads()
    return pads[0] if pads else None


def _event_number(path: str) -> int:
    match = _EVENT_NUMBER.search(path)
    return int(match.group(1)) if match is not None else -1


def _axis_ranges(device: InputDevice[str]) -> AxisRanges:
    """Read the physical range of every axis the device reports that the virtual pad has."""
    axes = device.capabilities(absinfo=False).get(ecodes.EV_ABS, [])
    ranges: dict[int, AxisRange] = {}
    for code in axes:
        if code not in VIRTUAL_RANGES:
            continue
        info = device.absinfo(code)
        if isinstance(info, AbsInfo) and info.max > info.min:
            ranges[code] = AxisRange(info.min, info.max)
    return ranges
