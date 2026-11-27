from collections.abc import Iterator

import pytest
from evdev import UInput, ecodes

from controller_layout_swapper.normalize import AxisRange
from controller_layout_swapper.virtual_pad import AxisSpec, DeviceSpec, VirtualPad, create_uinput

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


@pytest.fixture
def source_pad() -> Iterator[UInput]:
    device = create_uinput(SOURCE_SPEC)
    yield device
    device.close()


@pytest.fixture
def virtual_pad() -> Iterator[VirtualPad]:
    with VirtualPad() as pad:
        yield pad
