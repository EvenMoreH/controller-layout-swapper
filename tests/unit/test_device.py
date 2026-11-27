import pytest
from evdev import ecodes

from controller_layout_swapper.device import REQUIRED_AXES, REQUIRED_KEYS, is_candidate

PROBED_KEYS = frozenset(
    {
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
    }
)
PROBED_AXES = frozenset(
    {
        ecodes.ABS_X,
        ecodes.ABS_Y,
        ecodes.ABS_Z,
        ecodes.ABS_RX,
        ecodes.ABS_RY,
        ecodes.ABS_RZ,
        ecodes.ABS_HAT0X,
        ecodes.ABS_HAT0Y,
    }
)
USB_PATH = "/sys/devices/pci0000:00/0000:00:01.3/usb1/1-9/1-9.3/1-9.3:1.0/input/input49/event26"


def test_accepts_the_probed_dongle_layout_on_a_usb_path() -> None:
    assert is_candidate(PROBED_KEYS, PROBED_AXES, USB_PATH) is True


@pytest.mark.parametrize("missing", sorted(REQUIRED_KEYS))
def test_rejects_a_device_missing_a_required_key(missing: int) -> None:
    assert is_candidate(PROBED_KEYS - {missing}, PROBED_AXES, USB_PATH) is False


@pytest.mark.parametrize("missing", sorted(REQUIRED_AXES))
def test_rejects_a_device_missing_a_required_axis(missing: int) -> None:
    assert is_candidate(PROBED_KEYS, PROBED_AXES - {missing}, USB_PATH) is False


def test_rejects_a_keyboard() -> None:
    assert is_candidate({ecodes.KEY_A, ecodes.KEY_B}, set(), USB_PATH) is False


def test_rejects_a_uinput_device() -> None:
    path = "/sys/devices/virtual/input/input60/event30"
    assert is_candidate(PROBED_KEYS, PROBED_AXES, path) is False
