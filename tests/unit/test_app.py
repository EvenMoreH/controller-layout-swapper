import errno
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from controller_layout_swapper.app import (
    NAME_LIMIT,
    CloseOverlay,
    ConfirmDelete,
    ConfirmName,
    ConfirmUpdate,
    Connected,
    DeletePrompt,
    DeleteSelected,
    DeleteText,
    DiscardAndSwitch,
    FlipMaster,
    FlipOnLoad,
    FlipSpeed,
    FlipSwap,
    KeyAction,
    KeysHelp,
    ListEntry,
    Loaded,
    LoadSelected,
    MoveSelection,
    NameEntry,
    NewProfile,
    NoProfile,
    OpenProfiles,
    Overlay,
    ProfileList,
    Quit,
    Reload,
    RenameSelected,
    RequestUpdate,
    SaveAndSwitch,
    SaveProfile,
    Session,
    SetDefaultSelected,
    ShowKeys,
    StartProfile,
    StepDeadzone,
    StepSpeed,
    Tone,
    TypeText,
    UnsavedPrompt,
    UpdatePrompt,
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
    FakeStore,
    RecordingNotifier,
    RecordingSink,
)

PAD_PATH = "/dev/input/event26"
PROFILE_PATH = Path("/p/one-hand.toml")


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
        others: dict[Path, Profile | str] | None = None,
        start: StartProfile | None = None,
        default: Path | None = None,
        update_version: str | None = None,
    ) -> None:
        self.profile = profile or make_profile(BUMPERS)
        self.store = FakeStore({PROFILE_PATH: self.profile} if start is None else {})
        self.store.profiles.update(others or {})
        self.store.default_path = default
        self.pad = FakePad(name="Pad", path=device_path or PAD_PATH)
        self.sink = RecordingSink()
        self.notifier = RecordingNotifier(notify_result)
        self.finder = FakeFinder(found)
        self.opener = FakeOpener(
            {device_path or PAD_PATH: opens if opens is not None else [self.pad]}
        )
        self.session = Session(
            start or Loaded(PROFILE_PATH, self.profile),
            self.sink,
            self.notifier,
            self.opener,
            self.finder,
            device_path,
            self.store,
            update_version=update_version,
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
        Loaded(PROFILE_PATH, h.profile), h.sink, h.notifier, h.opener, h.finder, None, h.store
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
    h.store.profiles[PROFILE_PATH] = new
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
    h.store.profiles[PROFILE_PATH] = "/p/one-hand.toml: file not found"
    h.session.on_key(Reload(), 0)
    assert h.session.screen.profile_name == "One-hand"
    assert h.session.screen.swaps == (("Bumpers", True),)
    assert h.session.screen.message == "Reload failed: /p/one-hand.toml: file not found"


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


def test_save_key_writes_the_on_load_flag_swaps_and_speed_through_the_store() -> None:
    profile = make_profile(BUMPERS, FACE, speed=speed_settings(right=StickSpeed(0.3, 0.35)))
    h = Harness(profile)
    h.session.on_tick(0)
    h.session.on_key(StepSpeed(Stick.RIGHT, up=False), 0)
    h.session.on_key(FlipSpeed(), 0)
    h.session.on_key(FlipSwap(1), 0)
    h.session.on_key(FlipMaster(), 0)
    writes = len(h.sink.writes)
    h.session.on_key(SaveProfile(), 0)
    speed = speed_settings(right=StickSpeed(0.25, 0.35), enabled=False)
    assert h.store.saves == [
        (
            PROFILE_PATH,
            ProfileState(on_load=True, swaps=(("Bumpers", True), ("Face", True)), speed=speed),
        )
    ]
    assert h.session.screen.message == "Profile saved: /p/one-hand.toml"
    assert h.session.screen.master is False
    assert h.session.screen.swaps == (("Bumpers", True), ("Face", True))
    assert speed_of(h) == speed
    assert len(h.sink.writes) == writes
    assert h.notifier.calls == [(False, "One-hand")]


def test_a_failed_save_shows_the_error_and_keeps_the_state() -> None:
    h = Harness(make_profile(BUMPERS, speed=speed_settings()))
    h.store.save_errors.append("/p/one-hand.toml: Permission denied")
    h.session.on_key(SaveProfile(), 0)
    assert h.store.saves == [
        (
            PROFILE_PATH,
            ProfileState(on_load=True, swaps=(("Bumpers", True),), speed=speed_settings()),
        )
    ]
    assert h.session.screen.message == "Save failed: /p/one-hand.toml: Permission denied"
    assert h.session.screen.swaps == (("Bumpers", True),)
    assert speed_of(h) == speed_settings()


B_PATH = Path("/p/b.toml")
BROKEN_PATH = Path("/p/broken.toml")
B = make_profile(FACE, master=False, name="B", speed=speed_settings(right=StickSpeed(0.5, 0.0)))


def overlay_of(h: Harness) -> Overlay | None:
    return h.session.screen.overlay


def unsaved_of(h: Harness) -> bool:
    return h.session.screen.unsaved


def entry(file: str, label: str, *, active: bool = False, default: bool = False) -> ListEntry:
    return ListEntry(file=file, label=label, active=active, default=default, loadable=True)


def with_b(**kwargs: Profile | None) -> Harness:
    return Harness(kwargs.get("profile"), others={B_PATH: B})


def open_list_at_b(h: Harness) -> None:
    h.session.on_key(OpenProfiles(), 0)
    h.session.on_key(MoveSelection(-1), 0)


class TestStart:
    def test_a_loaded_start_takes_the_master_switch_from_the_on_load_flag(self) -> None:
        h = Harness(make_profile(BUMPERS, master=False), default=PROFILE_PATH)
        screen = h.session.screen
        assert (screen.master, screen.on_load, screen.default) == (False, False, True)
        assert (screen.profile_name, screen.profile_file) == ("One-hand", "one-hand.toml")
        assert (screen.unsaved, screen.overlay) == (False, None)

    def test_a_start_without_a_profile_passes_input_and_opens_the_list(self) -> None:
        h = Harness(start=NoProfile("Default profile not set"), others={B_PATH: B})
        screen = h.session.screen
        assert (screen.profile_name, screen.profile_file, screen.master) == (
            "No profile",
            None,
            False,
        )
        assert screen.message == "Default profile not set"
        assert screen.overlay == ProfileList(entries=(entry("b.toml", "B"),), selected=0)
        h.session.on_key(CloseOverlay(), 0)
        h.session.on_tick(0)
        h.pad.pending.append((press(Button.LB),))
        h.session.on_readable(10)
        assert h.sink.writes[-1] == (press(Button.LB),)

    @pytest.mark.parametrize("action", [SaveProfile(), Reload(), FlipOnLoad()])
    def test_save_reload_and_on_load_need_a_profile(self, action: KeyAction) -> None:
        h = Harness(start=NoProfile(""))
        h.session.on_key(CloseOverlay(), 0)
        h.session.on_key(action, 0)
        assert h.session.screen.message == "No profile loaded"
        assert h.store.saves == []


class TestUnsaved:
    def test_on_load_key_flips_the_flag_and_not_the_master_switch(self) -> None:
        h = Harness(make_profile(BUMPERS, master=True))
        h.session.on_key(FlipOnLoad(), 0)
        screen = h.session.screen
        assert (screen.on_load, screen.master, screen.unsaved) == (False, True, True)
        assert screen.message == "On at load: off"
        h.session.on_key(FlipOnLoad(), 0)
        assert h.session.screen.message == "On at load: on"
        assert unsaved_of(h) is False
        assert h.notifier.calls == []

    def test_swap_and_speed_changes_are_unsaved_and_the_master_switch_is_not(self) -> None:
        h = Harness(make_profile(BUMPERS))
        h.session.on_key(FlipMaster(), 0)
        assert unsaved_of(h) is False
        h.session.on_key(FlipSwap(0), 0)
        assert unsaved_of(h) is True
        h.session.on_key(FlipSwap(0), 0)
        assert unsaved_of(h) is False
        h.session.on_key(StepSpeed(Stick.LEFT, up=False), 0)
        assert unsaved_of(h) is True

    def test_saving_writes_the_on_load_flag_and_clears_unsaved(self) -> None:
        h = Harness(make_profile(BUMPERS))
        h.session.on_key(FlipOnLoad(), 0)
        h.session.on_key(FlipSwap(0), 0)
        h.session.on_key(SaveProfile(), 0)
        assert h.store.saves == [
            (
                PROFILE_PATH,
                ProfileState(on_load=False, swaps=(("Bumpers", False),), speed=DEFAULT_SPEED),
            )
        ]
        assert unsaved_of(h) is False
        h.session.on_key(FlipSwap(0), 0)
        assert unsaved_of(h) is True

    def test_a_failed_save_keeps_the_changes_unsaved(self) -> None:
        h = Harness(make_profile(BUMPERS))
        h.session.on_key(FlipSwap(0), 0)
        h.store.save_errors.append("no")
        h.session.on_key(SaveProfile(), 0)
        assert unsaved_of(h) is True


class TestProfileList:
    def test_opens_with_the_entries_and_the_active_profile_selected(self) -> None:
        h = Harness(others={B_PATH: B, BROKEN_PATH: "/p/broken.toml: invalid TOML"}, default=B_PATH)
        h.session.on_key(OpenProfiles(), 0)
        assert overlay_of(h) == ProfileList(
            entries=(
                entry("b.toml", "B", default=True),
                ListEntry("broken.toml", "/p/broken.toml: invalid TOML", False, False, False),
                entry("one-hand.toml", "One-hand", active=True),
            ),
            selected=2,
        )

    def test_selection_moves_within_the_list(self) -> None:
        h = with_b()
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(MoveSelection(1), 0)
        assert overlay_of(h) == ProfileList(
            (entry("b.toml", "B"), entry("one-hand.toml", "One-hand", active=True)), 1
        )
        h.session.on_key(MoveSelection(-1), 0)
        h.session.on_key(MoveSelection(-1), 0)
        overlay = overlay_of(h)
        assert isinstance(overlay, ProfileList)
        assert overlay.selected == 0

    def test_main_keys_do_nothing_while_the_list_is_open_and_pad_input_works(self) -> None:
        h = with_b()
        h.session.on_tick(0)
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(FlipSwap(0), 0)
        h.session.on_key(FlipMaster(), 0)
        h.session.on_key(Quit(), 0)
        assert h.session.screen.swaps == (("Bumpers", True),)
        assert h.session.screen.master is True
        assert h.session.quit_requested is False
        h.pad.pending.append((press(Button.LB),))
        h.session.on_readable(10)
        assert h.sink.writes[-1] == (press(Button.RB),)

    def test_close_closes_the_list(self) -> None:
        h = with_b()
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(CloseOverlay(), 0)
        assert overlay_of(h) is None

    def test_loading_another_profile_is_a_state_change_with_its_on_load_flag(self) -> None:
        h = with_b()
        h.session.on_tick(0)
        h.pad.pending.append((press(Button.LB),))
        h.session.on_readable(10)
        open_list_at_b(h)
        h.session.on_key(LoadSelected(), 20)
        screen = h.session.screen
        assert (screen.profile_name, screen.profile_file, screen.master) == ("B", "b.toml", False)
        assert screen.swaps == (("Face", False),)
        assert screen.speed == B.speed
        assert screen.overlay is None
        assert screen.message == "Profile loaded: B"
        assert h.sink.writes[-1] == (release(Button.RB),)
        assert h.notifier.calls == [(False, "B")]

    def test_loading_the_active_profile_closes_the_list(self) -> None:
        h = with_b()
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(LoadSelected(), 0)
        assert overlay_of(h) is None
        assert h.session.screen.profile_file == "one-hand.toml"

    def test_a_broken_entry_shows_its_error(self) -> None:
        h = Harness(others={BROKEN_PATH: "/p/broken.toml: invalid TOML"})
        open_list_at_b(h)
        h.session.on_key(LoadSelected(), 0)
        assert h.session.screen.message == "Load failed: /p/broken.toml: invalid TOML"
        assert isinstance(overlay_of(h), ProfileList)

    def test_a_load_error_keeps_the_profile(self) -> None:
        h = with_b()
        h.store.load_failures[B_PATH] = "/p/b.toml: Permission denied"
        open_list_at_b(h)
        h.session.on_key(LoadSelected(), 0)
        assert h.session.screen.message == "Load failed: /p/b.toml: Permission denied"
        assert h.session.screen.profile_file == "one-hand.toml"
        assert isinstance(overlay_of(h), ProfileList)

    def test_an_empty_list_does_nothing(self) -> None:
        h = Harness(start=NoProfile(""))
        h.session.on_key(MoveSelection(1), 0)
        h.session.on_key(LoadSelected(), 0)
        assert overlay_of(h) == ProfileList(entries=(), selected=0)


class TestUnsavedPrompt:
    def changed(self) -> Harness:
        h = with_b()
        h.session.on_key(FlipSwap(0), 0)
        open_list_at_b(h)
        h.session.on_key(LoadSelected(), 0)
        return h

    def test_loading_with_unsaved_changes_asks_first(self) -> None:
        h = self.changed()
        assert overlay_of(h) == UnsavedPrompt(profile_name="One-hand", target_name="B")
        assert h.session.screen.profile_file == "one-hand.toml"

    def test_save_and_switch(self) -> None:
        h = self.changed()
        h.session.on_key(SaveAndSwitch(), 0)
        assert h.store.saves == [
            (
                PROFILE_PATH,
                ProfileState(on_load=True, swaps=(("Bumpers", False),), speed=DEFAULT_SPEED),
            )
        ]
        assert h.session.screen.profile_file == "b.toml"
        assert overlay_of(h) is None

    def test_a_failed_save_stays_in_the_active_profile(self) -> None:
        h = self.changed()
        h.store.save_errors.append("/p/one-hand.toml: Permission denied")
        h.session.on_key(SaveAndSwitch(), 0)
        assert h.session.screen.profile_file == "one-hand.toml"
        assert h.session.screen.message == "Save failed: /p/one-hand.toml: Permission denied"
        assert isinstance(overlay_of(h), ProfileList)

    def test_discard_and_switch(self) -> None:
        h = self.changed()
        h.session.on_key(DiscardAndSwitch(), 0)
        assert h.store.saves == []
        assert h.session.screen.profile_file == "b.toml"
        assert unsaved_of(h) is False

    def test_close_returns_to_the_list(self) -> None:
        h = self.changed()
        h.session.on_key(CloseOverlay(), 0)
        assert isinstance(overlay_of(h), ProfileList)
        assert unsaved_of(h) is True


class TestDefault:
    def test_sets_the_selected_profile_as_the_default(self) -> None:
        h = with_b()
        open_list_at_b(h)
        h.session.on_key(SetDefaultSelected(), 0)
        assert h.store.default_path == B_PATH
        assert h.session.screen.message == "Default profile: B"
        assert h.session.screen.default is False
        overlay = overlay_of(h)
        assert isinstance(overlay, ProfileList)
        assert overlay.entries[0] == entry("b.toml", "B", default=True)
        h.session.on_key(MoveSelection(1), 0)
        h.session.on_key(SetDefaultSelected(), 0)
        assert h.session.screen.default is True

    def test_an_error_is_shown(self) -> None:
        h = with_b()
        h.store.default_errors.append("/c/settings.toml: Permission denied")
        open_list_at_b(h)
        h.session.on_key(SetDefaultSelected(), 0)
        assert h.session.screen.message == "Default failed: /c/settings.toml: Permission denied"
        assert h.store.default_path is None

    def test_a_broken_entry_cannot_be_the_default(self) -> None:
        h = Harness(others={BROKEN_PATH: "/p/broken.toml: invalid TOML"})
        open_list_at_b(h)
        h.session.on_key(SetDefaultSelected(), 0)
        assert h.session.screen.message == "Load failed: /p/broken.toml: invalid TOML"
        assert h.store.default_path is None


class TestNewProfile:
    def test_typing_and_deleting_edit_the_name(self) -> None:
        h = with_b()
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(NewProfile(), 0)
        assert overlay_of(h) == NameEntry(text="", renaming=None, file="")
        for text in ("Snow", "Runner"):
            h.session.on_key(TypeText(text), 0)
        h.session.on_key(DeleteText(), 0)
        assert overlay_of(h) == NameEntry(text="SnowRunne", renaming=None, file="snowrunne.toml")

    def test_the_name_has_a_length_limit(self) -> None:
        h = with_b()
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(NewProfile(), 0)
        h.session.on_key(TypeText("x" * (NAME_LIMIT + 5)), 0)
        assert overlay_of(h) == NameEntry(
            text="x" * NAME_LIMIT, renaming=None, file="x" * NAME_LIMIT + ".toml"
        )

    def test_creating_makes_the_copy_active_and_keeps_the_master_switch(self) -> None:
        h = with_b()
        h.session.on_key(FlipSwap(0), 0)
        h.session.on_key(FlipMaster(), 0)
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(NewProfile(), 0)
        h.session.on_key(TypeText("  Snow  "), 0)
        new = Path("/p/snow.toml")
        h.store.create_results.append(new)
        h.store.profiles[new] = make_profile(replace(BUMPERS, enabled=False), name="Snow")
        h.session.on_key(ConfirmName(), 0)
        assert h.store.creates == [
            (
                "Snow",
                PROFILE_PATH,
                ProfileState(on_load=True, swaps=(("Bumpers", False),), speed=DEFAULT_SPEED),
            )
        ]
        screen = h.session.screen
        assert (screen.profile_name, screen.profile_file) == ("Snow", "snow.toml")
        assert (screen.master, screen.unsaved, screen.overlay) == (False, False, None)
        assert screen.message == "Profile created: snow.toml"

    def test_without_a_profile_the_copy_has_no_source(self) -> None:
        h = Harness(start=NoProfile(""))
        h.session.on_key(NewProfile(), 0)
        h.session.on_key(TypeText("Fresh"), 0)
        new = Path("/p/fresh.toml")
        h.store.create_results.append(new)
        h.store.profiles[new] = make_profile(name="Fresh")
        h.session.on_key(ConfirmName(), 0)
        assert h.store.creates == [("Fresh", None, None)]
        assert h.session.screen.profile_file == "fresh.toml"

    def test_an_empty_name_stays_in_the_entry(self) -> None:
        h = with_b()
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(NewProfile(), 0)
        h.session.on_key(TypeText("   "), 0)
        h.session.on_key(ConfirmName(), 0)
        assert h.session.screen.message == "Name is empty"
        assert overlay_of(h) == NameEntry(text="   ", renaming=None, file="")
        assert h.store.creates == []

    def test_a_create_error_returns_to_the_list(self) -> None:
        h = with_b()
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(NewProfile(), 0)
        h.session.on_key(TypeText("X"), 0)
        h.store.create_results.append("/p/x.toml: Permission denied")
        h.session.on_key(ConfirmName(), 0)
        assert h.session.screen.message == "Create failed: /p/x.toml: Permission denied"
        assert isinstance(overlay_of(h), ProfileList)

    def test_close_returns_to_the_list(self) -> None:
        h = with_b()
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(NewProfile(), 0)
        h.session.on_key(CloseOverlay(), 0)
        assert isinstance(overlay_of(h), ProfileList)


class TestRename:
    def test_renaming_another_profile_refreshes_the_list(self) -> None:
        h = with_b()
        open_list_at_b(h)
        h.session.on_key(RenameSelected(), 0)
        assert overlay_of(h) == NameEntry(text="B", renaming="b.toml", file="b.toml")
        h.session.on_key(TypeText("ee"), 0)
        h.store.rename_results.append(Path("/p/bee.toml"))
        h.session.on_key(ConfirmName(), 0)
        assert h.store.renames == [(B_PATH, "Bee")]
        assert h.session.screen.message == "Profile renamed: bee.toml"
        assert overlay_of(h) == ProfileList(
            (entry("bee.toml", "Bee"), entry("one-hand.toml", "One-hand", active=True)), 0
        )

    def test_renaming_the_active_default_profile_follows_the_file(self) -> None:
        h = Harness(others={B_PATH: B}, default=PROFILE_PATH)
        h.session.on_key(FlipSwap(0), 0)
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(RenameSelected(), 0)
        h.session.on_key(DeleteText(), 0)
        h.store.rename_results.append(Path("/p/one-hand-2.toml"))
        h.session.on_key(ConfirmName(), 0)
        screen = h.session.screen
        assert (screen.profile_name, screen.profile_file) == ("One-han", "one-hand-2.toml")
        assert (screen.default, screen.unsaved) == (True, True)

    def test_a_rename_error_returns_to_the_list(self) -> None:
        h = with_b()
        open_list_at_b(h)
        h.session.on_key(RenameSelected(), 0)
        h.store.rename_results.append("/p/b.toml: Permission denied")
        h.session.on_key(ConfirmName(), 0)
        assert h.session.screen.message == "Rename failed: /p/b.toml: Permission denied"
        assert isinstance(overlay_of(h), ProfileList)

    def test_a_broken_entry_cannot_be_renamed(self) -> None:
        h = Harness(others={BROKEN_PATH: "/p/broken.toml: invalid TOML"})
        open_list_at_b(h)
        h.session.on_key(RenameSelected(), 0)
        assert h.session.screen.message == "Load failed: /p/broken.toml: invalid TOML"
        assert isinstance(overlay_of(h), ProfileList)


class TestDelete:
    def test_the_active_profile_cannot_be_deleted(self) -> None:
        h = with_b()
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(DeleteSelected(), 0)
        assert h.session.screen.message == "The active profile cannot be deleted"
        assert isinstance(overlay_of(h), ProfileList)

    def test_deleting_asks_and_refreshes_the_list(self) -> None:
        h = with_b()
        open_list_at_b(h)
        h.session.on_key(DeleteSelected(), 0)
        assert overlay_of(h) == DeletePrompt(file="b.toml", name="B")
        h.session.on_key(ConfirmDelete(), 0)
        assert h.store.deletes == [B_PATH]
        assert h.session.screen.message == "Moved to trash: b.toml"
        assert overlay_of(h) == ProfileList((entry("one-hand.toml", "One-hand", active=True),), 0)

    def test_a_broken_entry_can_be_deleted(self) -> None:
        h = Harness(others={BROKEN_PATH: "/p/broken.toml: invalid TOML"})
        open_list_at_b(h)
        h.session.on_key(DeleteSelected(), 0)
        assert overlay_of(h) == DeletePrompt(file="broken.toml", name="broken.toml")

    def test_a_delete_error_returns_to_the_list(self) -> None:
        h = with_b()
        h.store.delete_errors.append("/p/b.toml: Permission denied")
        open_list_at_b(h)
        h.session.on_key(DeleteSelected(), 0)
        h.session.on_key(ConfirmDelete(), 0)
        assert h.session.screen.message == "Delete failed: /p/b.toml: Permission denied"
        assert isinstance(overlay_of(h), ProfileList)

    def test_close_keeps_the_profile(self) -> None:
        h = with_b()
        open_list_at_b(h)
        h.session.on_key(DeleteSelected(), 0)
        h.session.on_key(CloseOverlay(), 0)
        assert h.store.deletes == []
        assert isinstance(overlay_of(h), ProfileList)


VERSION = "0.2.0 (dbd838a)"
NOT_UV_TOOL = "Update works only for an installation made with uv tool install"


class TestUpdate:
    def test_u_opens_the_prompt_with_the_version(self) -> None:
        h = Harness(update_version=VERSION)
        h.session.on_key(RequestUpdate(), 0)
        assert overlay_of(h) == UpdatePrompt(version=VERSION)
        assert h.session.update_requested is False
        assert h.session.quit_requested is False

    def test_y_requests_the_update_and_quits(self) -> None:
        h = Harness(update_version=VERSION)
        h.session.on_key(RequestUpdate(), 0)
        h.session.on_key(ConfirmUpdate(), 0)
        assert h.session.update_requested is True
        assert h.session.quit_requested is True

    def test_close_keeps_the_tool_running(self) -> None:
        h = Harness(update_version=VERSION)
        h.session.on_key(RequestUpdate(), 0)
        h.session.on_key(CloseOverlay(), 0)
        assert overlay_of(h) is None
        assert h.session.update_requested is False
        assert h.session.quit_requested is False

    def test_without_an_update_version_the_message_is_shown(self) -> None:
        h = Harness()
        h.session.on_key(RequestUpdate(), 0)
        assert overlay_of(h) is None
        assert (h.session.screen.message, h.session.screen.tone) == (NOT_UV_TOOL, Tone.ERROR)

    def test_the_prompt_blocks_other_keys_and_pad_input_works(self) -> None:
        h = Harness(update_version=VERSION)
        h.session.on_tick(0)
        h.session.on_key(RequestUpdate(), 0)
        for action in (FlipMaster(), Quit(), OpenProfiles(), ConfirmDelete(), LoadSelected()):
            h.session.on_key(action, 0)
        assert overlay_of(h) == UpdatePrompt(version=VERSION)
        assert master_of(h) is True
        assert h.session.quit_requested is False
        h.pad.pending.append((press(Button.LB),))
        h.session.on_readable(10)
        assert h.sink.writes == [(press(Button.RB),)]

    def test_confirm_update_outside_the_prompt_does_nothing(self) -> None:
        h = Harness(update_version=VERSION)
        h.session.on_key(ConfirmUpdate(), 0)
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(ConfirmUpdate(), 0)
        assert isinstance(overlay_of(h), ProfileList)
        assert h.session.update_requested is False
        assert h.session.quit_requested is False


class TestKeyTable:
    def test_show_keys_opens_the_key_table_and_close_closes_it(self) -> None:
        h = with_b()
        h.session.on_key(ShowKeys(), 0)
        assert overlay_of(h) == KeysHelp()
        h.session.on_key(CloseOverlay(), 0)
        assert overlay_of(h) is None

    def test_other_actions_do_nothing_while_the_key_table_is_open_and_pad_input_works(
        self,
    ) -> None:
        h = with_b()
        h.session.on_tick(0)
        h.session.on_key(ShowKeys(), 0)
        h.session.on_key(FlipSwap(0), 0)
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(MoveSelection(1), 0)
        h.session.on_key(TypeText("a"), 0)
        h.session.on_key(Quit(), 0)
        assert overlay_of(h) == KeysHelp()
        assert h.session.screen.swaps == (("Bumpers", True),)
        assert h.session.quit_requested is False
        h.pad.pending.append((press(Button.LB),))
        h.session.on_readable(10)
        assert h.sink.writes[-1] == (press(Button.RB),)

    def test_show_keys_does_nothing_while_the_profile_list_is_open(self) -> None:
        h = with_b()
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(ShowKeys(), 0)
        assert isinstance(overlay_of(h), ProfileList)


class TestNameEntryFile:
    def test_a_new_name_gets_the_first_free_file_name(self) -> None:
        h = with_b()
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(NewProfile(), 0)
        h.session.on_key(TypeText("B"), 0)
        assert overlay_of(h) == NameEntry(text="B", renaming=None, file="b-2.toml")
        h.session.on_key(TypeText("ee"), 0)
        assert overlay_of(h) == NameEntry(text="Bee", renaming=None, file="bee.toml")

    def test_a_rename_keeps_the_file_name_of_the_same_slug(self) -> None:
        h = with_b()
        open_list_at_b(h)
        h.session.on_key(RenameSelected(), 0)
        h.session.on_key(DeleteText(), 0)
        h.session.on_key(TypeText("one hand"), 0)
        assert overlay_of(h) == NameEntry(
            text="one hand", renaming="b.toml", file="one-hand-2.toml"
        )
        for _ in "one hand":
            h.session.on_key(DeleteText(), 0)
        h.session.on_key(TypeText(" b "), 0)
        assert overlay_of(h) == NameEntry(text=" b ", renaming="b.toml", file="b.toml")


def tone_after(h: Harness, *actions: KeyAction) -> tuple[str, Tone]:
    for action in actions:
        h.session.on_key(action, 0)
    return h.session.screen.message, h.session.screen.tone


def connected(h: Harness) -> Harness:
    h.session.on_tick(0)
    return h


def disconnected(h: Harness) -> tuple[str, Tone]:
    h.session.on_tick(0)
    h.pad.pending.append(Disconnected())
    h.session.on_readable(10)
    return h.session.screen.message, h.session.screen.tone


def read_error(h: Harness) -> tuple[str, Tone]:
    h.session.on_tick(0)
    h.pad.pending.append(OSError(errno.EIO, "Input/output error"))
    h.session.on_readable(10)
    return h.session.screen.message, h.session.screen.tone


def cannot_open(_: Harness) -> tuple[str, Tone]:
    h = Harness(opens=[OSError(errno.EACCES, "Permission denied")])
    h.session.on_tick(0)
    return h.session.screen.message, h.session.screen.tone


def create(h: Harness, result: Path | str) -> tuple[str, Tone]:
    h.store.create_results.append(result)
    if isinstance(result, Path):
        h.store.profiles[result] = make_profile(name="New")
    return tone_after(h, OpenProfiles(), NewProfile(), TypeText("New"), ConfirmName())


def rename(h: Harness, result: Path | str) -> tuple[str, Tone]:
    h.store.rename_results.append(result)
    open_list_at_b(h)
    return tone_after(h, RenameSelected(), TypeText("e"), ConfirmName())


def delete(h: Harness, error: str | None) -> tuple[str, Tone]:
    if error is not None:
        h.store.delete_errors.append(error)
    open_list_at_b(h)
    return tone_after(h, DeleteSelected(), ConfirmDelete())


def set_default(h: Harness, error: str | None) -> tuple[str, Tone]:
    if error is not None:
        h.store.default_errors.append(error)
    open_list_at_b(h)
    return tone_after(h, SetDefaultSelected())


def load_b(h: Harness, error: str | None) -> tuple[str, Tone]:
    if error is not None:
        h.store.load_failures[B_PATH] = error
    open_list_at_b(h)
    return tone_after(h, LoadSelected())


def save(h: Harness, error: str | None) -> tuple[str, Tone]:
    if error is not None:
        h.store.save_errors.append(error)
    return tone_after(h, SaveProfile())


def reload(h: Harness, broken: bool) -> tuple[str, Tone]:
    if broken:
        h.store.profiles[PROFILE_PATH] = "/p/one-hand.toml: invalid TOML"
    return tone_after(h, Reload())


def without_profile(action: KeyAction) -> Callable[[Harness], tuple[str, Tone]]:
    def run(_: Harness) -> tuple[str, Tone]:
        h = Harness(start=NoProfile(""))
        return tone_after(h, CloseOverlay(), action)

    return run


def start_without_profile(_: Harness) -> tuple[str, Tone]:
    h = Harness(start=NoProfile("Default profile not set"))
    return h.session.screen.message, h.session.screen.tone


def notify_failure(_: Harness) -> tuple[str, Tone]:
    h = Harness(notify_result="notify-send not found")
    return tone_after(h, FlipMaster())


def broken_entry(_: Harness) -> tuple[str, Tone]:
    h = Harness(others={BROKEN_PATH: "/p/broken.toml: invalid TOML"})
    open_list_at_b(h)
    return tone_after(h, LoadSelected())


TONES: list[tuple[str, Callable[[Harness], tuple[str, Tone]], str, Tone]] = [
    ("start", lambda h: tone_after(h), "", Tone.INFO),
    ("connected", lambda h: tone_after(connected(h)), "Controller connected: Pad", Tone.SUCCESS),
    ("reloaded", lambda h: reload(h, broken=False), "Profile reloaded: One-hand", Tone.SUCCESS),
    ("saved", lambda h: save(h, None), "Profile saved: /p/one-hand.toml", Tone.SUCCESS),
    ("loaded", lambda h: load_b(h, None), "Profile loaded: B", Tone.SUCCESS),
    ("default", lambda h: set_default(h, None), "Default profile: B", Tone.SUCCESS),
    (
        "created",
        lambda h: create(h, Path("/p/new.toml")),
        "Profile created: new.toml",
        Tone.SUCCESS,
    ),
    ("renamed", lambda h: rename(h, Path("/p/be.toml")), "Profile renamed: be.toml", Tone.SUCCESS),
    ("trash", lambda h: delete(h, None), "Moved to trash: b.toml", Tone.SUCCESS),
    ("disconnected", disconnected, "Controller disconnected", Tone.ERROR),
    ("read error", read_error, "Controller disconnected: Input/output error", Tone.ERROR),
    ("cannot open", cannot_open, f"Cannot open {PAD_PATH}: Permission denied", Tone.ERROR),
    (
        "reload failed",
        lambda h: reload(h, broken=True),
        "Reload failed: /p/one-hand.toml: invalid TOML",
        Tone.ERROR,
    ),
    ("save failed", lambda h: save(h, "no"), "Save failed: no", Tone.ERROR),
    ("save without profile", without_profile(SaveProfile()), "No profile loaded", Tone.ERROR),
    ("reload without profile", without_profile(Reload()), "No profile loaded", Tone.ERROR),
    ("on load without profile", without_profile(FlipOnLoad()), "No profile loaded", Tone.ERROR),
    ("load failed", lambda h: load_b(h, "no"), "Load failed: no", Tone.ERROR),
    ("broken entry", broken_entry, "Load failed: /p/broken.toml: invalid TOML", Tone.ERROR),
    ("default failed", lambda h: set_default(h, "no"), "Default failed: no", Tone.ERROR),
    ("create failed", lambda h: create(h, "no"), "Create failed: no", Tone.ERROR),
    (
        "empty name",
        lambda h: tone_after(h, OpenProfiles(), NewProfile(), ConfirmName()),
        "Name is empty",
        Tone.ERROR,
    ),
    ("rename failed", lambda h: rename(h, "no"), "Rename failed: no", Tone.ERROR),
    ("delete failed", lambda h: delete(h, "no"), "Delete failed: no", Tone.ERROR),
    (
        "delete active",
        lambda h: tone_after(h, OpenProfiles(), MoveSelection(1), DeleteSelected()),
        "The active profile cannot be deleted",
        Tone.ERROR,
    ),
    ("start without profile", start_without_profile, "Default profile not set", Tone.ERROR),
    ("notification failure", notify_failure, "Profile OFF; notify-send not found", Tone.ERROR),
    ("master", lambda h: tone_after(h, FlipMaster()), "Profile OFF", Tone.INFO),
    ("swap", lambda h: tone_after(h, FlipSwap(0)), "Swap 1 Bumpers: off", Tone.INFO),
    ("speed", lambda h: tone_after(h, FlipSpeed()), "Speed: on", Tone.INFO),
    ("on load", lambda h: tone_after(h, FlipOnLoad()), "On at load: off", Tone.INFO),
    (
        "factor",
        lambda h: tone_after(h, StepSpeed(Stick.LEFT, up=False)),
        "Left stick speed: 0.95",
        Tone.INFO,
    ),
    (
        "factor limit",
        lambda h: tone_after(
            h, StepSpeed(Stick.LEFT, up=True), *[StepSpeed(Stick.LEFT, up=True)] * 20
        ),
        "Left stick speed: 2.00 (limit)",
        Tone.INFO,
    ),
    (
        "dead zone",
        lambda h: tone_after(h, StepDeadzone(Stick.RIGHT, up=True)),
        "Right stick dead zone: 0.05",
        Tone.INFO,
    ),
    (
        "dead zone limit",
        lambda h: tone_after(h, StepDeadzone(Stick.RIGHT, up=False)),
        "Right stick dead zone: 0.00 (limit)",
        Tone.INFO,
    ),
]


@pytest.mark.parametrize(
    ("scenario", "message", "tone"),
    [pytest.param(run, message, tone, id=name) for name, run, message, tone in TONES],
)
def test_each_message_has_its_tone(
    scenario: Callable[[Harness], tuple[str, Tone]], message: str, tone: Tone
) -> None:
    assert scenario(with_b()) == (message, tone)
