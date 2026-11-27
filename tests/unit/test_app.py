import errno
from pathlib import Path

import pytest

from controller_layout_swapper.app import (
    Connected,
    FlipMaster,
    FlipSpeed,
    FlipSwap,
    Quit,
    Reload,
    Saved,
    SaveProfile,
    Session,
    StepDeadzone,
    StepSpeed,
    Waiting,
)
from controller_layout_swapper.controls import Button, Stick, StickAxis
from controller_layout_swapper.device import Disconnected
from controller_layout_swapper.events import ButtonEvent, StickEvent
from controller_layout_swapper.profile import (
    DEFAULT_SPEED,
    ButtonSwap,
    Profile,
    SpeedSettings,
    StickSpeed,
    SwapEntry,
    TriggerThresholds,
)
from controller_layout_swapper.profile_edit import ProfileState

from .fakes import (
    FakeFinder,
    FakeOpener,
    FakePad,
    FakeReloader,
    FakeSaver,
    RecordingNotifier,
    RecordingSink,
)

PAD_PATH = "/dev/input/event26"


def make_profile(
    *swaps: SwapEntry,
    master: bool = True,
    speed: SpeedSettings = DEFAULT_SPEED,
    name: str = "One-hand",
) -> Profile:
    return Profile(
        name=name,
        enabled=master,
        hold_ms=1000,
        thresholds=TriggerThresholds(press=0.5, release=0.4),
        swaps=swaps,
        speed=speed,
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
        self.reloader = FakeReloader()
        self.saver = FakeSaver()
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
            self.reloader,
            self.saver,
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
    h.session = Session(
        make_profile(BUMPERS), h.sink, h.notifier, h.opener, h.finder, None, h.reloader, h.saver
    )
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


NEUTRAL = StickSpeed(1.0, 0.0)


def speed_settings(
    left: StickSpeed = NEUTRAL, right: StickSpeed = NEUTRAL, *, enabled: bool = True
) -> SpeedSettings:
    return SpeedSettings(enabled=enabled, left=left, right=right)


def speed_of(h: Harness) -> SpeedSettings:
    return h.session.screen.speed


def test_speed_key_flips_the_speed_toggle() -> None:
    h = Harness(make_profile(speed=speed_settings(enabled=False)))
    h.session.on_key(FlipSpeed(), 0)
    assert speed_of(h).enabled
    assert h.session.screen.message == "Speed: on"
    h.session.on_key(FlipSpeed(), 0)
    assert not speed_of(h).enabled
    assert h.session.screen.message == "Speed: off"
    assert h.notifier.calls == []


def test_speed_steps_move_the_factor_by_005_and_write_the_new_stick_output() -> None:
    h = Harness(make_profile(speed=speed_settings()))
    h.session.on_tick(0)
    h.pad.pending.append((StickEvent(StickAxis.LX, 20000),))
    h.session.on_readable(10)
    h.session.on_key(StepSpeed(Stick.LEFT, up=False), 20)
    assert h.session.screen.speed.left == StickSpeed(0.95, 0.0)
    assert h.session.screen.message == "Left stick speed: 0.95"
    assert h.sink.writes[-1] == (StickEvent(StickAxis.LX, 19000),)
    h.session.on_key(StepSpeed(Stick.RIGHT, up=True), 30)
    assert h.session.screen.speed.right == StickSpeed(1.05, 0.0)
    assert h.session.screen.message == "Right stick speed: 1.05"


def test_a_speed_step_down_reaches_the_lowest_factor() -> None:
    h = Harness(make_profile(speed=speed_settings(right=StickSpeed(0.15, 0.35))))
    h.session.on_key(StepSpeed(Stick.RIGHT, up=False), 0)
    assert speed_of(h).right == StickSpeed(0.1, 0.35)
    assert h.session.screen.message == "Right stick speed: 0.10"


@pytest.mark.parametrize(
    ("speed", "up", "message"),
    [
        (StickSpeed(2.0, 0.0), True, "Right stick speed: 2.00 (limit)"),
        (StickSpeed(0.1, 0.0), False, "Right stick speed: 0.10 (limit)"),
    ],
)
def test_a_speed_step_outside_the_range_does_nothing(
    speed: StickSpeed, up: bool, message: str
) -> None:
    h = Harness(make_profile(speed=speed_settings(right=speed)))
    h.session.on_key(StepSpeed(Stick.RIGHT, up=up), 0)
    assert h.session.screen.speed.right == speed
    assert h.session.screen.message == message


def test_speed_steps_keep_two_decimals_after_a_file_value() -> None:
    h = Harness(make_profile(speed=speed_settings(left=StickSpeed(0.62, 0.0))))
    for _ in range(3):
        h.session.on_key(StepSpeed(Stick.LEFT, up=True), 0)
    assert h.session.screen.speed.left == StickSpeed(0.77, 0.0)
    assert h.session.screen.message == "Left stick speed: 0.77"


def test_reload_replaces_the_profile_and_keeps_the_master_switch() -> None:
    h = Harness(make_profile(BUMPERS, master=True))
    new = make_profile(FACE, master=False, name="Two", speed=speed_settings(enabled=False))
    h.reloader.results.append(new)
    h.session.on_tick(0)
    h.pad.pending.append((press(Button.LB),))
    h.session.on_readable(10)
    h.session.on_key(Reload(), 20)
    assert h.sink.writes[-1] == (release(Button.RB),)
    assert h.session.screen.profile_name == "Two"
    assert h.session.screen.master
    assert h.session.screen.swaps == (("Face", False),)
    assert h.session.screen.speed == new.speed
    assert h.session.screen.message == "Profile reloaded: Two"
    h.session.on_key(FlipSwap(0), 30)
    assert h.session.screen.swaps == (("Face", True),)
    h.session.on_key(FlipMaster(), 40)
    assert h.notifier.calls == [(False, "Two")]


def test_a_failed_reload_keeps_the_profile_and_shows_the_error() -> None:
    h = Harness(make_profile(BUMPERS))
    h.reloader.results.append("/p/profile.toml: file not found")
    h.session.on_key(Reload(), 0)
    assert h.session.screen.profile_name == "One-hand"
    assert h.session.screen.swaps == (("Bumpers", True),)
    assert h.session.screen.message == "Reload failed: /p/profile.toml: file not found"
    assert h.reloader.calls == 1


def test_a_factor_step_may_go_below_the_dead_zone() -> None:
    h = Harness(make_profile(speed=speed_settings(right=StickSpeed(0.3, 0.35))))
    h.session.on_key(StepSpeed(Stick.RIGHT, up=False), 0)
    assert speed_of(h).right == StickSpeed(0.25, 0.35)
    assert h.session.screen.message == "Right stick speed: 0.25"


def test_dead_zone_steps_move_by_005_and_write_the_new_stick_output() -> None:
    h = Harness(make_profile(speed=speed_settings(left=StickSpeed(0.9, 0.0))))
    h.session.on_tick(0)
    h.pad.pending.append((StickEvent(StickAxis.LX, 20000),))
    h.session.on_readable(10)
    assert h.sink.writes[-1] == (StickEvent(StickAxis.LX, 18000),)
    h.session.on_key(StepDeadzone(Stick.LEFT, up=True), 20)
    assert speed_of(h).left == StickSpeed(0.9, 0.05)
    assert h.session.screen.message == "Left stick dead zone: 0.05"
    assert h.sink.writes[-1] == (StickEvent(StickAxis.LX, 18164),)
    h.session.on_key(StepDeadzone(Stick.LEFT, up=False), 30)
    assert speed_of(h).left == StickSpeed(0.9, 0.0)
    assert h.session.screen.message == "Left stick dead zone: 0.00"


@pytest.mark.parametrize(
    ("stick", "speed", "up", "message"),
    [
        (Stick.RIGHT, StickSpeed(1.0, 0.95), True, "Right stick dead zone: 0.95 (limit)"),
        (Stick.LEFT, StickSpeed(1.0, 0.0), False, "Left stick dead zone: 0.00 (limit)"),
    ],
)
def test_a_dead_zone_step_outside_the_range_does_nothing(
    stick: Stick, speed: StickSpeed, up: bool, message: str
) -> None:
    h = Harness(make_profile(speed=speed_settings(left=speed, right=speed)))
    h.session.on_key(StepDeadzone(stick, up=up), 0)
    assert speed_of(h) == speed_settings(left=speed, right=speed)
    assert h.session.screen.message == message


def test_save_key_passes_master_swaps_and_speed_to_the_saver() -> None:
    profile = make_profile(BUMPERS, FACE, speed=speed_settings(right=StickSpeed(0.3, 0.35)))
    h = Harness(profile)
    h.session.on_tick(0)
    h.session.on_key(StepSpeed(Stick.RIGHT, up=False), 0)
    h.session.on_key(FlipSpeed(), 0)
    h.session.on_key(FlipSwap(1), 0)
    h.session.on_key(FlipMaster(), 0)
    writes = len(h.sink.writes)
    h.saver.results.append(Saved(Path("/p/profile.toml")))
    h.session.on_key(SaveProfile(), 0)
    speed = speed_settings(right=StickSpeed(0.25, 0.35), enabled=False)
    assert h.saver.calls == [
        ProfileState(on_load=False, swaps=(("Bumpers", True), ("Face", True)), speed=speed)
    ]
    assert h.session.screen.message == "Profile saved: /p/profile.toml"
    assert h.session.screen.master is False
    assert h.session.screen.swaps == (("Bumpers", True), ("Face", True))
    assert speed_of(h) == speed
    assert len(h.sink.writes) == writes
    assert h.notifier.calls == [(False, "One-hand")]


def test_a_failed_save_shows_the_error_and_keeps_the_state() -> None:
    h = Harness(make_profile(BUMPERS, speed=speed_settings()))
    h.saver.results.append("/p/profile.toml: Permission denied")
    h.session.on_key(SaveProfile(), 0)
    assert h.saver.calls == [
        ProfileState(on_load=True, swaps=(("Bumpers", True),), speed=speed_settings())
    ]
    assert h.session.screen.message == "Save failed: /p/profile.toml: Permission denied"
    assert h.session.screen.swaps == (("Bumpers", True),)
    assert speed_of(h) == speed_settings()
