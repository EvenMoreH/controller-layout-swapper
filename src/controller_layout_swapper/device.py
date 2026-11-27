"""Physical pad discovery, grab and reading."""

import errno
import os
import re
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Self

from evdev import AbsInfo, InputDevice, ecodes, list_devices

from controller_layout_swapper.evdev_codes import (
    BUTTON_CODES,
    VIRTUAL_RANGES,
    AxisRanges,
    to_pad_event,
)
from controller_layout_swapper.events import ButtonEvent, PadEvent
from controller_layout_swapper.normalize import AxisRange

REQUIRED_KEYS = frozenset({ecodes.BTN_A, ecodes.BTN_THUMBL, ecodes.BTN_THUMBR})
REQUIRED_AXES = frozenset(
    {ecodes.ABS_X, ecodes.ABS_Y, ecodes.ABS_RX, ecodes.ABS_RY, ecodes.ABS_Z, ecodes.ABS_RZ}
)
VIRTUAL_SYSFS_PREFIX = "/sys/devices/virtual/"
_EVENT_NUMBER = re.compile(r"event(\d+)$")

type RawEvent = tuple[int, int, int]
"""An evdev event as ``(type, code, value)``."""


def is_candidate(keys: Collection[int], axes: Collection[int], sysfs_path: str) -> bool:
    """Return whether a device with these key and axis codes at ``sysfs_path`` is a usable pad."""
    if sysfs_path.startswith(VIRTUAL_SYSFS_PREFIX):
        return False
    return REQUIRED_KEYS <= frozenset(keys) and REQUIRED_AXES <= frozenset(axes)


@dataclass(frozen=True, slots=True)
class Disconnected:
    """The physical pad was removed."""


@dataclass(frozen=True, slots=True)
class PadInfo:
    """A candidate pad: event node, name and USB IDs."""

    path: str
    name: str
    vendor: int
    product: int


@dataclass(frozen=True, slots=True)
class Batch:
    """Events of complete packets without ``SYN_REPORT``, and whether the device state must be read."""

    events: tuple[RawEvent, ...]
    resync: bool


class PacketFilter:
    """Passes events in complete packets and handles ``SYN_DROPPED``."""

    def __init__(self) -> None:
        self._packet: list[RawEvent] = []
        self._dropping = False

    def feed(self, events: Iterable[RawEvent]) -> Batch:
        """Return the events of packets completed by ``events``.

        After ``SYN_DROPPED`` the current packet and all events up to and including the next
        ``SYN_REPORT`` are discarded, and ``resync`` is set.
        """
        complete: list[RawEvent] = []
        resync = False
        for event in events:
            event_type, code, _ = event
            if event_type == ecodes.EV_SYN and code == ecodes.SYN_DROPPED:
                self._packet.clear()
                self._dropping = True
            elif event_type == ecodes.EV_SYN and code == ecodes.SYN_REPORT:
                if self._dropping:
                    self._dropping = False
                    resync = True
                else:
                    complete.extend(self._packet)
                self._packet.clear()
            elif not self._dropping:
                self._packet.append(event)
        return Batch(events=tuple(complete), resync=resync)


class PhysicalPad:
    """A grabbed physical pad."""

    def __init__(self, device: InputDevice[str], ranges: AxisRanges) -> None:
        self._device = device
        self._ranges = ranges
        self._keys = frozenset(device.capabilities(absinfo=False).get(ecodes.EV_KEY, []))
        self._packets = PacketFilter()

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
            batch = self._packets.feed((e.type, e.code, e.value) for e in self._device.read())
            current = self.state() if batch.resync else ()
        except BlockingIOError:
            return ()
        except OSError as error:
            if error.errno == errno.ENODEV:
                return Disconnected()
            raise
        events = (to_pad_event(*raw, self._ranges) for raw in batch.events)
        return (*(event for event in events if event is not None), *current)

    def state(self) -> tuple[PadEvent, ...]:
        """Return the current button and axis values as events. Raises ``OSError`` on failure."""
        active = self._device.active_keys()
        pressed = {code for code in active if isinstance(code, int)}
        events: list[PadEvent] = [
            ButtonEvent(button, pressed=code in pressed)
            for button, code in BUTTON_CODES.items()
            if code in self._keys
        ]
        for code in VIRTUAL_RANGES:
            if code not in self._ranges:
                continue
            info = self._device.absinfo(code)
            if not isinstance(info, AbsInfo):
                continue
            event = to_pad_event(ecodes.EV_ABS, code, info.value, self._ranges)
            if event is not None:
                events.append(event)
        return tuple(events)

    def close(self) -> None:
        """Close the device. Closing the file descriptor releases the grab."""
        self._device.close()


def find_pads() -> list[PadInfo]:
    """Return all candidate pads in event number order."""
    pads: list[PadInfo] = []
    for path in sorted(list_devices(), key=_event_number):
        try:
            device = InputDevice(path)
        except OSError:
            continue
        try:
            capabilities = device.capabilities(absinfo=False)
            info = PadInfo(path, device.name, device.info.vendor, device.info.product)
        finally:
            device.close()
        keys = capabilities.get(ecodes.EV_KEY, [])
        axes = capabilities.get(ecodes.EV_ABS, [])
        sysfs_path = os.path.realpath(f"/sys/class/input/{os.path.basename(path)}")
        if is_candidate(keys, axes, sysfs_path):
            pads.append(info)
    return pads


def matching_pads(pads: Sequence[PadInfo], name: str | None) -> list[PadInfo]:
    """Return the pads whose name contains ``name``, ignoring case, in order; all pads for ``None``."""
    if name is None:
        return list(pads)
    wanted = name.casefold()
    return [pad for pad in pads if wanted in pad.name.casefold()]


def find_pad(name: str | None = None) -> str | None:
    """Return the event node of the first candidate pad matching ``name``, if any."""
    pads = matching_pads(find_pads(), name)
    return pads[0].path if pads else None


def describe_pad(pad: PadInfo) -> str:
    """Return the ``--list-devices`` line of ``pad``."""
    return f"{pad.path}  {pad.vendor:04x}:{pad.product:04x}  {pad.name}"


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
