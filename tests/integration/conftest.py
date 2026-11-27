from collections.abc import Iterator

import pytest
from evdev import UInput

from controller_layout_swapper.virtual_pad import VirtualPad, create_uinput
from tests.devices import SOURCE_SPEC


@pytest.fixture
def source_pad() -> Iterator[UInput]:
    device = create_uinput(SOURCE_SPEC)
    yield device
    device.close()


@pytest.fixture
def virtual_pad() -> Iterator[VirtualPad]:
    with VirtualPad() as pad:
        yield pad
