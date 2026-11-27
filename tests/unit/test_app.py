import errno

from controller_layout_swapper.app import (
    Connected,
    FlipMaster,
    FlipSwap,
    Quit,
    Session,
    Waiting,
)
from controller_layout_swapper.controls import Button
from controller_layout_swapper.device import Disconnected
from controller_layout_swapper.events import ButtonEvent
from controller_layout_swapper.profile import (
    ButtonSwap,
    Profile,
    SwapEntry,
    TriggerThresholds,
)

from .fakes import FakeFinder, FakeOpener, FakePad, RecordingNotifier, RecordingSink

PAD_PATH = "/dev/input/event26"


def make_profile(*swaps: SwapEntry, master: bool = True) -> Profile:
    return Profile(
        name="One-hand",
        enabled=master,
        hold_ms=1000,
        thresholds=TriggerThresholds(press=0.5, release=0.4),
        swaps=swaps,
    )


BUMPERS = SwapEntry("Bumpers", ButtonSwap(Button.LB, Button.RB), enabled=True)
FACE = SwapEntry("Face", ButtonSwap(Button.A, Button.B), enabled=False)


class Harness:
    def __init__(
        self,
        profile: Profile | None = None,
        *,
        found: str | None = PAD_PATH,
        opens: list[FakePad | OSError] | None = None,
        device_path: str | None = None,
        notify_result: str | None = None,
    ) -> None:
        self.pad = FakePad(name="Pad", path=device_path or PAD_PATH)
        self.sink = RecordingSink()
        self.notifier = RecordingNotifier(notify_result)
        self.finder = FakeFinder(found)
        self.opener = FakeOpener(
            {device_path or PAD_PATH: opens if opens is not None else [self.pad]}
        )
        self.session = Session(
            profile or make_profile(BUMPERS),
            self.sink,
            self.notifier,
            self.opener,
            self.finder,
            device_path,
        )


def device_of(h: Harness) -> Connected | Waiting:
    return h.session.screen.device


def master_of(h: Harness) -> bool:
    return h.session.screen.master


def press(button: Button) -> ButtonEvent:
    return ButtonEvent(button, pressed=True)


def release(button: Button) -> ButtonEvent:
    return ButtonEvent(button, pressed=False)


def test_first_tick_opens_the_found_pad_and_shows_the_connected_message() -> None:
    h = Harness()
    assert device_of(h) == Waiting()
    assert h.session.fileno() is None
    h.session.on_tick(0)
    assert device_of(h) == Connected("Pad", PAD_PATH)
    assert h.session.screen.message == "Controller connected: Pad"
    assert h.session.fileno() == 99


def test_outputs_of_one_input_batch_are_written_in_one_write() -> None:
    h = Harness()
    h.session.on_tick(0)
    h.pad.pending.append((press(Button.LB), press(Button.A)))
    h.session.on_readable(10)
    assert h.sink.writes == [(press(Button.RB), press(Button.A))]


def test_a_batch_without_outputs_writes_nothing() -> None:
    h = Harness()
    h.session.on_tick(0)
    h.pad.pending.append(())
    h.session.on_readable(10)
    assert h.sink.writes == []


def test_chord_held_through_ticks_flips_the_master_switch_and_notifies_once() -> None:
    h = Harness()
    h.session.on_tick(0)
    h.pad.pending.append((press(Button.L3), press(Button.R3)))
    h.session.on_readable(0)
    h.session.on_tick(999)
    assert h.notifier.calls == []
    h.session.on_tick(1000)
    h.session.on_tick(1050)
    assert h.notifier.calls == [(False, "One-hand")]
    assert master_of(h) is False
    assert h.session.screen.message == "Profile OFF"


def test_master_key_flips_the_master_switch_and_notifies() -> None:
    h = Harness()
    h.session.on_key(FlipMaster(), 0)
    assert master_of(h) is False
    assert h.session.screen.message == "Profile OFF"
    h.session.on_key(FlipMaster(), 10)
    assert master_of(h) is True
    assert h.session.screen.message == "Profile ON"
    assert h.notifier.calls == [(False, "One-hand"), (True, "One-hand")]


def test_a_failed_notification_is_shown_on_the_message_line() -> None:
    h = Harness(notify_result="notify-send not found")
    h.session.on_key(FlipMaster(), 0)
    assert h.session.screen.message == "Profile OFF; notify-send not found"


def test_master_change_writes_the_release_of_held_outputs() -> None:
    h = Harness()
    h.session.on_tick(0)
    h.pad.pending.append((press(Button.LB),))
    h.session.on_readable(0)
    h.session.on_key(FlipMaster(), 10)
    assert h.sink.writes == [(press(Button.RB),), (release(Button.RB),)]


def test_disconnected_releases_outputs_closes_the_pad_and_waits() -> None:
    h = Harness()
    h.session.on_tick(0)
    h.pad.pending.extend([(press(Button.A),), Disconnected()])
    h.session.on_readable(0)
    h.session.on_readable(10)
    assert h.sink.writes == [(press(Button.A),), (release(Button.A),)]
    assert h.pad.closed is True
    assert device_of(h) == Waiting()
    assert h.session.screen.message == "Controller disconnected"
    assert h.session.fileno() is None


def test_an_os_error_from_read_is_handled_as_a_disconnect() -> None:
    h = Harness()
    h.session.on_tick(0)
    h.pad.pending.append(OSError(errno.EIO, "Input/output error"))
    h.session.on_readable(0)
    assert h.pad.closed is True
    assert device_of(h) == Waiting()
    assert h.session.screen.message == "Controller disconnected: Input/output error"


def test_reconnect_attempts_run_every_1000_ms() -> None:
    h = Harness(found=None)
    for now_ms, expected_calls in [(0, 1), (500, 1), (999, 1), (1000, 2), (1999, 2), (2000, 3)]:
        h.session.on_tick(now_ms)
        assert h.finder.calls == expected_calls


def test_after_a_disconnect_the_next_attempt_is_1000_ms_later() -> None:
    second = FakePad(name="Pad", path=PAD_PATH)
    h = Harness()
    h.opener = FakeOpener({PAD_PATH: [h.pad, second]})
    h.session = Session(make_profile(BUMPERS), h.sink, h.notifier, h.opener, h.finder, None)
    h.session.on_tick(0)
    h.pad.pending.append(Disconnected())
    h.session.on_readable(5000)
    h.session.on_tick(5999)
    assert device_of(h) == Waiting()
    h.session.on_tick(6000)
    assert device_of(h) == Connected("Pad", PAD_PATH)


def test_a_failed_open_shows_the_error_and_is_retried() -> None:
    pad = FakePad(name="Pad", path=PAD_PATH)
    h = Harness(opens=[OSError(errno.EBUSY, "Device or resource busy"), pad])
    h.session.on_tick(0)
    assert h.session.screen.message == f"Cannot open {PAD_PATH}: Device or resource busy"
    assert device_of(h) == Waiting()
    h.session.on_tick(1000)
    assert device_of(h) == Connected("Pad", PAD_PATH)


def test_a_device_path_is_opened_without_the_finder() -> None:
    h = Harness(device_path="/dev/input/event40")
    h.session.on_tick(0)
    assert h.finder.calls == 0
    assert h.opener.opened == ["/dev/input/event40"]
    assert device_of(h) == Connected("Pad", "/dev/input/event40")


def test_number_keys_flip_existing_swaps_and_ignore_others() -> None:
    h = Harness(make_profile(BUMPERS, FACE))
    h.session.on_key(FlipSwap(1), 0)
    assert h.session.screen.swaps == (("Bumpers", True), ("Face", True))
    assert h.session.screen.message == "Swap 2 Face: on"
    h.session.on_key(FlipSwap(0), 0)
    assert h.session.screen.swaps == (("Bumpers", False), ("Face", True))
    assert h.session.screen.message == "Swap 1 Bumpers: off"
    h.session.on_key(FlipSwap(2), 0)
    assert h.session.screen.swaps == (("Bumpers", False), ("Face", True))
    assert h.session.screen.message == "Swap 1 Bumpers: off"


def test_quit_key_requests_quit() -> None:
    h = Harness()
    assert h.session.quit_requested is False
    h.session.on_key(Quit(), 0)
    assert h.session.quit_requested is True


def test_shutdown_releases_outputs_and_closes_the_pad() -> None:
    h = Harness()
    h.session.on_tick(0)
    h.pad.pending.append((press(Button.A),))
    h.session.on_readable(0)
    h.session.shutdown()
    assert h.sink.writes[-1] == (release(Button.A),)
    assert h.pad.closed is True


def test_screen_shows_profile_name_and_hold_time() -> None:
    h = Harness()
    assert (h.session.screen.profile_name, h.session.screen.hold_ms) == ("One-hand", 1000)


def test_on_open_the_pad_state_goes_through_the_engine_in_one_write() -> None:
    pad = FakePad(
        name="Pad", path=PAD_PATH, initial=(press(Button.LB), release(Button.A), press(Button.X))
    )
    h = Harness(opens=[pad])
    h.session.on_tick(0)
    assert h.sink.writes == [(press(Button.RB), press(Button.X))]
    assert device_of(h) == Connected("Pad", PAD_PATH)


def test_an_os_error_from_the_pad_state_is_a_failed_open() -> None:
    broken = FakePad(name="Pad", path=PAD_PATH, initial=OSError(errno.EIO, "Input/output error"))
    pad = FakePad(name="Pad", path=PAD_PATH)
    h = Harness(opens=[broken, pad])
    h.session.on_tick(0)
    assert broken.closed
    assert device_of(h) == Waiting()
    assert h.session.screen.message == f"Cannot open {PAD_PATH}: Input/output error"
    h.session.on_tick(1000)
    assert device_of(h) == Connected("Pad", PAD_PATH)
