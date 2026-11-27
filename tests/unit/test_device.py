import pytest
from evdev import ecodes

from controller_layout_swapper.device import (
    REQUIRED_AXES,
    REQUIRED_KEYS,
    Batch,
    PacketFilter,
    PadInfo,
    describe_pad,
    is_candidate,
    matching_pads,
)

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


BIGBIG = PadInfo("/dev/input/event26", "Black Shark Green Ghost Gamepad", 0x413D, 0x2104)
EIGHTBITDO = PadInfo("/dev/input/event28", "8BitDo Ultimate 2C Wireless Controller", 0x2DC8, 0x310A)
SECOND_BIGBIG = PadInfo("/dev/input/event30", "Black Shark Green Ghost Gamepad", 0x413D, 0x2104)
PADS = [BIGBIG, EIGHTBITDO, SECOND_BIGBIG]


class TestMatchingPads:
    def test_matches_a_substring_ignoring_case_in_order(self) -> None:
        assert matching_pads(PADS, "green GHOST") == [BIGBIG, SECOND_BIGBIG]

    def test_none_keeps_all_pads(self) -> None:
        assert matching_pads(PADS, None) == PADS

    def test_no_match_is_empty(self) -> None:
        assert matching_pads(PADS, "dualsense") == []

    def test_matches_the_middle_of_a_name(self) -> None:
        assert matching_pads(PADS, "bitdo") == [EIGHTBITDO]


def test_describe_pad_shows_path_ids_and_name() -> None:
    assert describe_pad(EIGHTBITDO) == (
        "/dev/input/event28  2dc8:310a  8BitDo Ultimate 2C Wireless Controller"
    )


REPORT = (ecodes.EV_SYN, ecodes.SYN_REPORT, 0)
DROPPED = (ecodes.EV_SYN, ecodes.SYN_DROPPED, 0)
A_DOWN = (ecodes.EV_KEY, ecodes.BTN_A, 1)
A_UP = (ecodes.EV_KEY, ecodes.BTN_A, 0)
X_LEFT = (ecodes.EV_ABS, ecodes.ABS_X, -1000)
X_RIGHT = (ecodes.EV_ABS, ecodes.ABS_X, 2000)


class TestPacketFilter:
    def test_passes_complete_packets_without_syn_report(self) -> None:
        packets = PacketFilter()
        assert packets.feed([A_DOWN, X_LEFT, REPORT, A_UP, REPORT]) == Batch(
            events=(A_DOWN, X_LEFT, A_UP), resync=False
        )

    def test_keeps_an_incomplete_packet_until_its_syn_report(self) -> None:
        packets = PacketFilter()
        assert packets.feed([A_DOWN, REPORT, X_LEFT]) == Batch(events=(A_DOWN,), resync=False)
        assert packets.feed([X_RIGHT, REPORT]) == Batch(events=(X_LEFT, X_RIGHT), resync=False)

    def test_an_empty_feed_returns_nothing(self) -> None:
        assert PacketFilter().feed([]) == Batch(events=(), resync=False)

    def test_syn_dropped_discards_the_packet_and_events_up_to_the_next_report(self) -> None:
        packets = PacketFilter()
        assert packets.feed([A_DOWN, REPORT, X_LEFT, DROPPED, A_UP, REPORT, X_RIGHT, REPORT]) == (
            Batch(events=(A_DOWN, X_RIGHT), resync=True)
        )

    def test_syn_dropped_across_feeds_resyncs_when_the_report_arrives(self) -> None:
        packets = PacketFilter()
        assert packets.feed([DROPPED, A_UP]) == Batch(events=(), resync=False)
        assert packets.feed([X_RIGHT]) == Batch(events=(), resync=False)
        assert packets.feed([REPORT, A_DOWN, REPORT]) == Batch(events=(A_DOWN,), resync=True)
        assert packets.feed([A_UP, REPORT]) == Batch(events=(A_UP,), resync=False)
