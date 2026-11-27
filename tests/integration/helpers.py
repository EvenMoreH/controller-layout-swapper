import select
import time

from evdev import InputDevice

from controller_layout_swapper.device import Disconnected, PhysicalPad
from controller_layout_swapper.events import PadEvent

TIMEOUT_S = 2.0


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
