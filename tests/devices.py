"""Test source pad specification and event reading with deadlines, shared by integration and e2e tests."""

import select
import time

from evdev import InputDevice, ecodes

from controller_layout_swapper.device import Disconnected, PhysicalPad
from controller_layout_swapper.events import PadEvent
from controller_layout_swapper.normalize import AxisRange
from controller_layout_swapper.virtual_pad import AxisSpec, DeviceSpec

TIMEOUT_S = 2.0

STICK = AxisSpec(AxisRange(-32768, 32767), fuzz=16, flat=128)

SOURCE_SPEC = DeviceSpec(
    name="controller-layout-swapper test source pad",
    vendor=0x2DC8,
    product=0x310A,
    version=0x0114,
    phys="controller-layout-swapper/test-source",
    keys=(
        ecodes.BTN_A,
        ecodes.BTN_B,
        ecodes.BTN_X,
        ecodes.BTN_Y,
        ecodes.BTN_TL,
        ecodes.BTN_TR,
        ecodes.BTN_SELECT,
        ecodes.BTN_START,
        ecodes.BTN_MODE,
        ecodes.BTN_THUMBL,
        ecodes.BTN_THUMBR,
    ),
    axes={
        ecodes.ABS_X: STICK,
        ecodes.ABS_Y: STICK,
        ecodes.ABS_RX: STICK,
        ecodes.ABS_RY: STICK,
        ecodes.ABS_Z: AxisSpec(AxisRange(0, 1023)),
        ecodes.ABS_RZ: AxisSpec(AxisRange(0, 1023)),
        ecodes.ABS_HAT0X: AxisSpec(AxisRange(-1, 1)),
        ecodes.ABS_HAT0Y: AxisSpec(AxisRange(-1, 1)),
    },
)
"""Layout of the probed dongles, with a 0 to 1023 trigger range to exercise normalization."""


def read_raw(
    device: InputDevice[str], count: int, timeout_s: float = TIMEOUT_S
) -> list[tuple[int, int, int]]:
    """Read up to ``count`` raw events from ``device``, waiting until ``timeout_s`` has passed."""
    events: list[tuple[int, int, int]] = []
    deadline = time.monotonic() + timeout_s
    while len(events) < count:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        readable, _, _ = select.select([device.fd], [], [], remaining)
        if not readable:
            break
        try:
            events.extend((event.type, event.code, event.value) for event in device.read())
        except BlockingIOError:
            continue
    return events


def read_pad(
    pad: PhysicalPad, count: int, timeout_s: float = TIMEOUT_S
) -> list[PadEvent] | Disconnected:
    """Read up to ``count`` pad events, or ``Disconnected``, waiting until ``timeout_s`` has passed."""
    events: list[PadEvent] = []
    deadline = time.monotonic() + timeout_s
    while len(events) < count:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        readable, _, _ = select.select([pad.fileno()], [], [], remaining)
        if not readable:
            break
        result = pad.read()
        if isinstance(result, Disconnected):
            return result
        events.extend(result)
    return events
