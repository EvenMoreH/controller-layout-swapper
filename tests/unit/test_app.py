import errno
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from controller_layout_swapper.app import (
    NAME_LIMIT,
    BoosterBox,
    ChooseSelected,
    CloseOverlay,
    ConfirmDelete,
    ConfirmName,
    ConfirmUpdate,
    Connected,
    ControlPicker,
    DeletePrompt,
    DeleteSelected,
    DeleteText,
    DiscardAndSwitch,
    FlipBooster,
    FlipMaster,
    FlipOnLoad,
    FlipSpeed,
    FlipSwap,
    KeyAction,
    KeysHelp,
    LabelEntry,
    ListEntry,
    Loaded,
    LoadSelected,
    MoveSelection,
    NameEntry,
    NewProfile,
    NewSwap,
    NoProfile,
    OpenBooster,
    OpenProfiles,
    OpenSwaps,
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
    StepValue,
    SwapDeletePrompt,
    SwapEditor,
    SwapListEntry,
    Tone,
    TypeText,
    UnsavedPrompt,
    UpdatePrompt,
    Waiting,
)
from controller_layout_swapper.controls import Button, Stick, StickAxis, Trigger
from controller_layout_swapper.device import Disconnected
from controller_layout_swapper.events import ButtonEvent, StickEvent, TriggerEvent
from controller_layout_swapper.profile import (
    DEFAULT_BOOSTER,
    DEFAULT_SPEED,
    MAX_SWAPS,
    BoosterSettings,
    ButtonSwap,
    Profile,
    SpeedSettings,
    StickSpeed,
    SwapEntry,
    TriggerAsButton,
    TriggerButtonSwap,
    TriggerSwap,
    TriggerThresholds,
)
from controller_layout_swapper.profile_edit import ProfileState, SwapState
from controller_layout_swapper.swaps import ALL_CONTROLS, control_name
from controller_layout_swapper.update import Installation, OtherInstall, UvTool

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
REPO_COPY = OtherInstall("~/repo/.venv")


def make_profile(
    *swaps: SwapEntry,
    master: bool = True,
    speed: SpeedSettings = DEFAULT_SPEED,
    name: str = "One-hand",
    booster: BoosterSettings = DEFAULT_BOOSTER,
) -> Profile:
    return Profile(
        name=name,
        enabled=master,
        hold_ms=1000,
        thresholds=TriggerThresholds(press=0.5, release=0.4),
        swaps=swaps,
        speed=speed,
        booster=booster,
    )


def state_of(
    on_load: bool,
    swaps: Sequence[SwapEntry],
    speed: SpeedSettings,
    booster: BoosterSettings = DEFAULT_BOOSTER,
) -> ProfileState:
    """The state of a profile file whose swaps are ``swaps``, with their toggles."""
    return ProfileState(
        on_load=on_load,
        base=tuple(entry.label for entry in swaps),
        swaps=tuple(
            SwapState(entry.label, entry.swap, entry.enabled, index)
            for index, entry in enumerate(swaps)
        ),
        speed=speed,
        booster=booster,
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
        installation: Installation = REPO_COPY,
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
            installation=installation,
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
        Loaded(PROFILE_PATH, h.profile),
        h.sink,
        h.notifier,
        h.opener,
        h.finder,
        None,
        h.store,
        installation=REPO_COPY,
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
            state_of(True, [BUMPERS, replace(FACE, enabled=True)], speed),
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
            state_of(True, [BUMPERS], speed_settings()),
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


def booster_of(h: Harness) -> BoosterSettings:
    return h.session.screen.booster


class TestBooster:
    def test_booster_key_flips_the_booster_and_writes_the_triggers(self) -> None:
        h = Harness(make_profile(booster=BoosterSettings(enabled=False, lt=1.0, rt=0.5)))
        h.session.on_tick(0)
        h.pad.pending.append((TriggerEvent(Trigger.RT, 64),))
        h.session.on_readable(10)
        h.session.on_key(FlipBooster(), 20)
        assert booster_of(h).enabled
        assert h.session.screen.message == "Booster: on"
        assert h.sink.writes[-1] == (TriggerEvent(Trigger.RT, 128),)
        h.session.on_key(FlipBooster(), 30)
        assert not booster_of(h).enabled
        assert h.session.screen.message == "Booster: off"
        assert h.sink.writes[-1] == (TriggerEvent(Trigger.RT, 64),)
        assert h.notifier.calls == []

    def test_the_box_opens_on_lt_and_the_selection_moves_between_the_triggers(self) -> None:
        h = Harness(make_profile(booster=BoosterSettings(enabled=True, lt=1.0, rt=0.5)))
        h.session.on_key(OpenBooster(), 0)
        booster = BoosterSettings(enabled=True, lt=1.0, rt=0.5)
        assert h.session.screen.overlay == BoosterBox(booster, Trigger.LT)
        h.session.on_key(MoveSelection(1), 0)
        assert h.session.screen.overlay == BoosterBox(booster, Trigger.RT)
        h.session.on_key(MoveSelection(1), 0)
        assert h.session.screen.overlay == BoosterBox(booster, Trigger.RT)
        h.session.on_key(MoveSelection(-1), 0)
        assert h.session.screen.overlay == BoosterBox(booster, Trigger.LT)

    def test_steps_move_full_at_of_the_selected_trigger_and_write_its_output(self) -> None:
        h = Harness(make_profile(booster=BoosterSettings(enabled=True, lt=1.0, rt=1.0)))
        h.session.on_tick(0)
        h.pad.pending.append((TriggerEvent(Trigger.RT, 100),))
        h.session.on_readable(10)
        h.session.on_key(OpenBooster(), 20)
        h.session.on_key(MoveSelection(1), 20)
        h.session.on_key(StepValue(up=False), 20)
        assert booster_of(h) == BoosterSettings(enabled=True, lt=1.0, rt=0.95)
        assert h.session.screen.message == "RT booster: full at 95%"
        assert h.sink.writes[-1] == (TriggerEvent(Trigger.RT, 105),)
        assert h.session.screen.overlay == BoosterBox(booster_of(h), Trigger.RT)
        h.session.on_key(MoveSelection(-1), 30)
        h.session.on_key(StepValue(up=False), 30)
        assert booster_of(h) == BoosterSettings(enabled=True, lt=0.95, rt=0.95)
        assert h.session.screen.message == "LT booster: full at 95%"

    @pytest.mark.parametrize(
        ("booster", "move", "up", "message"),
        [
            (BoosterSettings(True, lt=1.0, rt=1.0), 0, True, "LT booster: full at 100% (limit)"),
            (BoosterSettings(True, lt=1.0, rt=0.1), 1, False, "RT booster: full at 10% (limit)"),
        ],
    )
    def test_a_step_outside_the_range_does_nothing(
        self, booster: BoosterSettings, move: int, up: bool, message: str
    ) -> None:
        h = Harness(make_profile(booster=booster))
        h.session.on_key(OpenBooster(), 0)
        h.session.on_key(MoveSelection(move), 0)
        h.session.on_key(StepValue(up=up), 0)
        assert booster_of(h) == booster
        assert h.session.screen.message == message

    def test_steps_keep_two_decimals_after_a_file_value(self) -> None:
        h = Harness(make_profile(booster=BoosterSettings(enabled=True, lt=0.62, rt=1.0)))
        h.session.on_key(OpenBooster(), 0)
        for _ in range(3):
            h.session.on_key(StepValue(up=True), 0)
        assert booster_of(h).lt == 0.77
        assert h.session.screen.message == "LT booster: full at 77%"

    def test_the_booster_key_works_in_the_box_and_the_box_stays_open(self) -> None:
        h = Harness(make_profile())
        h.session.on_key(OpenBooster(), 0)
        h.session.on_key(FlipBooster(), 0)
        assert booster_of(h).enabled
        assert h.session.screen.message == "Booster: on"
        assert h.session.screen.overlay == BoosterBox(booster_of(h), Trigger.LT)

    def test_close_closes_the_box(self) -> None:
        h = Harness(make_profile())
        h.session.on_key(OpenBooster(), 0)
        h.session.on_key(CloseOverlay(), 0)
        assert h.session.screen.overlay is None

    def test_main_keys_do_nothing_while_the_box_is_open_and_pad_input_works(self) -> None:
        h = Harness(make_profile(BUMPERS))
        h.session.on_tick(0)
        h.session.on_key(OpenBooster(), 0)
        h.session.on_key(FlipMaster(), 0)
        h.session.on_key(OpenBooster(), 0)
        assert master_of(h) is True
        assert h.session.screen.overlay == BoosterBox(DEFAULT_BOOSTER, Trigger.LT)
        h.pad.pending.append((press(Button.LB),))
        h.session.on_readable(10)
        assert h.sink.writes[-1] == (press(Button.RB),)

    def test_booster_changes_are_unsaved_and_saved_with_w(self) -> None:
        h = Harness(make_profile(BUMPERS))
        h.session.on_key(FlipBooster(), 0)
        assert unsaved_of(h) is True
        h.session.on_key(FlipBooster(), 0)
        assert unsaved_of(h) is False
        h.session.on_key(OpenBooster(), 0)
        h.session.on_key(MoveSelection(1), 0)
        h.session.on_key(StepValue(up=False), 0)
        h.session.on_key(CloseOverlay(), 0)
        assert unsaved_of(h) is True
        h.session.on_key(SaveProfile(), 0)
        booster = BoosterSettings(enabled=False, lt=1.0, rt=0.95)
        assert h.store.saves == [
            (PROFILE_PATH, state_of(True, [BUMPERS], DEFAULT_SPEED, booster)),
        ]
        assert unsaved_of(h) is False
        assert booster_of(h) == booster

    def test_reload_takes_the_booster_of_the_file(self) -> None:
        h = Harness(make_profile(BUMPERS))
        booster = BoosterSettings(enabled=True, lt=0.4, rt=0.6)
        h.store.profiles[PROFILE_PATH] = make_profile(BUMPERS, booster=booster)
        h.session.on_key(FlipBooster(), 0)
        h.session.on_key(Reload(), 0)
        assert booster_of(h) == booster
        assert unsaved_of(h) is False

    def test_a_new_profile_copies_the_current_booster(self) -> None:
        h = Harness(make_profile(BUMPERS))
        h.session.on_key(FlipBooster(), 0)
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(NewProfile(), 0)
        h.session.on_key(TypeText("Kid"), 0)
        new = Path("/p/kid.toml")
        h.store.create_results.append(new)
        h.store.profiles[new] = make_profile(BUMPERS, name="Kid")
        h.session.on_key(ConfirmName(), 0)
        booster = BoosterSettings(enabled=True, lt=1.0, rt=1.0)
        assert h.store.creates == [
            ("Kid", PROFILE_PATH, state_of(True, [BUMPERS], DEFAULT_SPEED, booster))
        ]

    def test_editing_the_swap_list_keeps_the_booster(self) -> None:
        h = Harness(make_profile(BUMPERS, FACE))
        h.session.on_key(FlipBooster(), 0)
        h.session.on_key(OpenSwaps(), 0)
        h.session.on_key(DeleteSelected(), 0)
        h.session.on_key(ConfirmDelete(), 0)
        assert booster_of(h).enabled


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
                state_of(False, [replace(BUMPERS, enabled=False)], DEFAULT_SPEED),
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
                state_of(True, [replace(BUMPERS, enabled=False)], DEFAULT_SPEED),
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
                state_of(True, [replace(BUMPERS, enabled=False)], DEFAULT_SPEED),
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
NOT_UV_TOOL = "Not a uv tool install: ~/repo/.venv"


class TestUpdate:
    def test_u_opens_the_prompt_with_the_version(self) -> None:
        h = Harness(installation=UvTool(VERSION))
        h.session.on_key(RequestUpdate(), 0)
        assert overlay_of(h) == UpdatePrompt(version=VERSION)
        assert h.session.update_requested is False
        assert h.session.quit_requested is False

    def test_y_requests_the_update_and_quits(self) -> None:
        h = Harness(installation=UvTool(VERSION))
        h.session.on_key(RequestUpdate(), 0)
        h.session.on_key(ConfirmUpdate(), 0)
        assert h.session.update_requested is True
        assert h.session.quit_requested is True

    def test_close_keeps_the_tool_running(self) -> None:
        h = Harness(installation=UvTool(VERSION))
        h.session.on_key(RequestUpdate(), 0)
        h.session.on_key(CloseOverlay(), 0)
        assert overlay_of(h) is None
        assert h.session.update_requested is False
        assert h.session.quit_requested is False

    def test_outside_a_uv_tool_install_the_message_shows_its_path(self) -> None:
        h = Harness(installation=REPO_COPY)
        h.session.on_key(RequestUpdate(), 0)
        assert overlay_of(h) is None
        assert (h.session.screen.message, h.session.screen.tone) == (NOT_UV_TOOL, Tone.ERROR)

    def test_the_prompt_blocks_other_keys_and_pad_input_works(self) -> None:
        h = Harness(installation=UvTool(VERSION))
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
        h = Harness(installation=UvTool(VERSION))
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


def add_lb_rt(h: Harness) -> tuple[str, Tone]:
    h.session.on_key(OpenSwaps(), 0)
    return tone_after(h, *choose_pair(h, Button.LB, Trigger.RT))


def nine_swaps_then_new() -> tuple[str, Tone]:
    return tone_after(Harness(NINE), OpenSwaps(), NewSwap())


def taken_label() -> tuple[str, Tone]:
    h = Harness(make_profile(BUMPERS, FACE))
    return tone_after(
        h, OpenSwaps(), RenameSelected(), *[DeleteText()] * 7, TypeText("Face"), ConfirmName()
    )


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
    ("swaps without profile", without_profile(OpenSwaps()), "No profile loaded", Tone.ERROR),
    ("swap added", lambda h: add_lb_rt(h), "Swap added: LB / RT", Tone.SUCCESS),
    (
        "swap renamed",
        lambda h: tone_after(h, OpenSwaps(), RenameSelected(), TypeText("s"), ConfirmName()),
        "Swap renamed: Bumperss",
        Tone.SUCCESS,
    ),
    (
        "swap deleted",
        lambda h: tone_after(h, OpenSwaps(), DeleteSelected(), ConfirmDelete()),
        "Swap deleted: Bumpers",
        Tone.SUCCESS,
    ),
    ("at most 9 swaps", lambda h: nine_swaps_then_new(), "At most 9 swaps", Tone.ERROR),
    (
        "empty label",
        lambda h: tone_after(h, OpenSwaps(), RenameSelected(), *[DeleteText()] * 7, ConfirmName()),
        "Label is empty",
        Tone.ERROR,
    ),
    ("taken label", lambda h: taken_label(), "Label already used: Face", Tone.ERROR),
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
    ("booster", lambda h: tone_after(h, FlipBooster()), "Booster: on", Tone.INFO),
    (
        "full at",
        lambda h: tone_after(h, OpenBooster(), StepValue(up=False)),
        "LT booster: full at 95%",
        Tone.INFO,
    ),
    (
        "full at limit",
        lambda h: tone_after(h, OpenBooster(), StepValue(up=True)),
        "LT booster: full at 100% (limit)",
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


LB_RT = TriggerButtonSwap(Trigger.RT, Button.LB)
NINE = make_profile(
    *(
        SwapEntry(f"S{index}", ButtonSwap(Button.A, other), enabled=False)
        for index, other in enumerate(list(Button)[1 : MAX_SWAPS + 1])
    )
)
BUTTON_NAMES = ("A", "B", "X", "Y", "LB", "RB", "Back", "Start", "Guide", "L3", "R3")


def choose_pair(
    h: Harness, first: Button | Trigger | Stick, second: Button | Trigger | Stick
) -> list[KeyAction]:
    """The actions that add the swap of ``first`` and ``second`` from the open swap editor."""
    h.session.on_key(NewSwap(), 0)
    picker = overlay_of(h)
    assert isinstance(picker, ControlPicker)
    h.session.on_key(MoveSelection(picker.options.index(control_name(first))), 0)
    h.session.on_key(ChooseSelected(), 0)
    partner = overlay_of(h)
    assert isinstance(partner, ControlPicker)
    return [MoveSelection(partner.options.index(control_name(second))), ChooseSelected()]


def add_swap(h: Harness, first: Button | Trigger | Stick, second: Button | Trigger | Stick) -> None:
    for action in choose_pair(h, first, second):
        h.session.on_key(action, 0)


def act(h: Harness, *actions: KeyAction) -> None:
    for action in actions:
        h.session.on_key(action, 0)


def editor_of(h: Harness) -> SwapEditor:
    overlay = overlay_of(h)
    assert isinstance(overlay, SwapEditor)
    return overlay


def two_swaps() -> Harness:
    h = Harness(make_profile(BUMPERS, FACE))
    h.session.on_tick(0)
    h.session.on_key(OpenSwaps(), 0)
    return h


def pressed_outputs(h: Harness, *events: ButtonEvent) -> tuple[object, ...]:
    h.pad.pending.append(events)
    h.session.on_readable(10)
    return tuple(h.sink.writes[-1])


class TestSwapEditor:
    def test_e_opens_the_editor_on_the_first_swap_and_close_closes_it(self) -> None:
        h = two_swaps()
        assert overlay_of(h) == SwapEditor(
            entries=(
                SwapListEntry("Bumpers", "LB ↔ RB", enabled=True),
                SwapListEntry("Face", "A ↔ B", enabled=False),
            ),
            selected=0,
        )
        h.session.on_key(CloseOverlay(), 0)
        assert overlay_of(h) is None

    def test_without_a_profile_nothing_opens(self) -> None:
        h = Harness(start=NoProfile(""))
        h.session.on_key(CloseOverlay(), 0)
        h.session.on_key(OpenSwaps(), 0)
        assert overlay_of(h) is None
        assert h.session.screen.message == "No profile loaded"

    def test_the_selection_moves_inside_the_list(self) -> None:
        h = two_swaps()
        h.session.on_key(MoveSelection(5), 0)
        assert editor_of(h).selected == 1
        h.session.on_key(MoveSelection(-5), 0)
        assert editor_of(h).selected == 0

    def test_main_keys_do_nothing_while_the_editor_is_open_and_pad_input_works(self) -> None:
        h = two_swaps()
        h.session.on_key(FlipSwap(0), 0)
        h.session.on_key(OpenProfiles(), 0)
        h.session.on_key(Quit(), 0)
        assert h.session.screen.swaps == (("Bumpers", True), ("Face", False))
        assert isinstance(overlay_of(h), SwapEditor)
        assert h.session.quit_requested is False
        assert pressed_outputs(h, press(Button.LB)) == (press(Button.RB),)

    def test_an_empty_list_has_no_rename_or_delete(self) -> None:
        h = Harness(make_profile())
        h.session.on_key(OpenSwaps(), 0)
        h.session.on_key(RenameSelected(), 0)
        h.session.on_key(DeleteSelected(), 0)
        assert overlay_of(h) == SwapEditor(entries=(), selected=0)


class TestNewSwap:
    def test_the_first_list_has_every_control_with_a_partner(self) -> None:
        h = two_swaps()
        h.session.on_key(NewSwap(), 0)
        assert overlay_of(h) == ControlPicker(
            "New swap: first control",
            tuple(control_name(control) for control in ALL_CONTROLS),
            selected=0,
        )

    def test_the_partner_list_leaves_out_the_control_and_existing_pairs(self) -> None:
        h = two_swaps()
        h.session.on_key(NewSwap(), 0)
        h.session.on_key(MoveSelection(4), 0)
        h.session.on_key(ChooseSelected(), 0)
        names = tuple(name for name in BUTTON_NAMES if name not in ("LB", "RB"))
        assert overlay_of(h) == ControlPicker("New swap: LB with", (*names, "LT", "RT"), selected=0)

    def test_choosing_the_partner_adds_the_swap_selected_and_enabled(self) -> None:
        h = two_swaps()
        add_swap(h, Button.X, Button.Y)
        assert editor_of(h) == SwapEditor(
            entries=(
                SwapListEntry("Bumpers", "LB ↔ RB", enabled=True),
                SwapListEntry("Face", "A ↔ B", enabled=False),
                SwapListEntry("X / Y", "X ↔ Y", enabled=True),
            ),
            selected=2,
        )
        assert h.session.screen.message == "Swap added: X / Y"
        assert h.session.screen.swaps == (("Bumpers", True), ("Face", False), ("X / Y", True))

    def test_an_added_swap_turns_off_enabled_swaps_that_share_a_control(self) -> None:
        h = two_swaps()
        add_swap(h, Button.LB, Trigger.RT)
        assert h.session.screen.swaps == (("Bumpers", False), ("Face", False), ("LB / RT", True))
        assert pressed_outputs(h, press(Button.LB)) == (TriggerEvent(Trigger.RT, 255),)
        assert pressed_outputs(h, press(Button.RB)) == (press(Button.RB),)

    def test_a_taken_label_gets_a_number(self) -> None:
        h = Harness(make_profile(replace(FACE, label="LB / RT")))
        h.session.on_key(OpenSwaps(), 0)
        add_swap(h, Trigger.RT, Button.LB)
        assert editor_of(h).entries[-1].label == "LB / RT 2"

    def test_esc_goes_back_one_box_and_keeps_the_selection(self) -> None:
        h = two_swaps()
        h.session.on_key(MoveSelection(1), 0)
        h.session.on_key(NewSwap(), 0)
        h.session.on_key(MoveSelection(4), 0)
        h.session.on_key(ChooseSelected(), 0)
        h.session.on_key(MoveSelection(99), 0)
        partner = overlay_of(h)
        assert isinstance(partner, ControlPicker)
        assert partner.selected == len(partner.options) - 1
        h.session.on_key(CloseOverlay(), 0)
        first = overlay_of(h)
        assert isinstance(first, ControlPicker)
        assert (first.title, first.selected) == ("New swap: first control", 4)
        h.session.on_key(CloseOverlay(), 0)
        assert editor_of(h).selected == 1
        assert len(editor_of(h).entries) == 2
        assert unsaved_of(h) is False

    def test_a_list_with_nine_swaps_refuses_a_new_swap(self) -> None:
        h = Harness(NINE)
        h.session.on_key(OpenSwaps(), 0)
        h.session.on_key(NewSwap(), 0)
        assert isinstance(overlay_of(h), SwapEditor)
        assert h.session.screen.message == "At most 9 swaps"


RT_BUTTON = SwapEntry("RT button", TriggerAsButton(Trigger.RT, 0.1), enabled=True)


def add_as_button(h: Harness, trigger: Trigger) -> None:
    h.session.on_key(NewSwap(), 0)
    first = overlay_of(h)
    assert isinstance(first, ControlPicker)
    h.session.on_key(MoveSelection(first.options.index(control_name(trigger))), 0)
    h.session.on_key(ChooseSelected(), 0)
    partner = overlay_of(h)
    assert isinstance(partner, ControlPicker)
    h.session.on_key(MoveSelection(partner.options.index("As button")), 0)
    h.session.on_key(ChooseSelected(), 0)


def with_entry(threshold: float) -> Harness:
    """A connected session with Bumpers and an RT entry, the editor open on the entry."""
    h = Harness(
        make_profile(BUMPERS, replace(RT_BUTTON, swap=TriggerAsButton(Trigger.RT, threshold)))
    )
    h.session.on_tick(0)
    h.session.on_key(OpenSwaps(), 0)
    h.session.on_key(MoveSelection(1), 0)
    return h


def rt_output(h: Harness, value: int) -> tuple[object, ...]:
    """The events written for physical RT at ``value``."""
    before = len(h.sink.writes)
    h.pad.pending.append((TriggerEvent(Trigger.RT, value),))
    h.session.on_readable(10)
    return tuple(event for write in h.sink.writes[before:] for event in write)


class TestTriggerAsButtonEntry:
    def test_as_button_ends_the_partner_list_of_a_trigger(self) -> None:
        h = two_swaps()
        h.session.on_key(NewSwap(), 0)
        h.session.on_key(MoveSelection(ALL_CONTROLS.index(Trigger.RT)), 0)
        h.session.on_key(ChooseSelected(), 0)
        assert overlay_of(h) == ControlPicker(
            "New swap: RT with", (*BUTTON_NAMES, "LT", "As button"), selected=0
        )

    def test_choosing_as_button_adds_the_entry_enabled_and_selected(self) -> None:
        h = two_swaps()
        add_as_button(h, Trigger.RT)
        assert editor_of(h) == SwapEditor(
            entries=(
                SwapListEntry("Bumpers", "LB ↔ RB", enabled=True),
                SwapListEntry("Face", "A ↔ B", enabled=False),
                SwapListEntry("RT button", "RT as button, 10%", enabled=True, threshold=10),
            ),
            selected=2,
        )
        assert h.session.screen.message == "Swap added: RT button"
        assert h.session.screen.swaps == (("Bumpers", True), ("Face", False), ("RT button", True))
        assert rt_output(h, 30) == (TriggerEvent(Trigger.RT, 255),)

    def test_the_partner_list_has_no_as_button_while_the_trigger_has_an_entry(self) -> None:
        h = Harness(make_profile(RT_BUTTON))
        h.session.on_key(OpenSwaps(), 0)
        h.session.on_key(NewSwap(), 0)
        h.session.on_key(MoveSelection(ALL_CONTROLS.index(Trigger.RT)), 0)
        h.session.on_key(ChooseSelected(), 0)
        partner = overlay_of(h)
        assert isinstance(partner, ControlPicker)
        assert partner.options == (*BUTTON_NAMES, "LT")
        h.session.on_key(CloseOverlay(), 0)
        h.session.on_key(MoveSelection(-1), 0)
        h.session.on_key(ChooseSelected(), 0)
        partner = overlay_of(h)
        assert isinstance(partner, ControlPicker)
        assert (partner.title, partner.options[-1]) == ("New swap: LT with", "As button")

    def test_a_taken_label_gets_a_number(self) -> None:
        h = Harness(make_profile(replace(RT_BUTTON, label="RT button", swap=TriggerSwap())))
        h.session.on_key(OpenSwaps(), 0)
        add_as_button(h, Trigger.RT)
        assert editor_of(h).entries[-1].label == "RT button 2"

    def test_the_delete_prompt_shows_the_entry(self) -> None:
        h = Harness(make_profile(RT_BUTTON))
        h.session.on_key(OpenSwaps(), 0)
        h.session.on_key(DeleteSelected(), 0)
        assert overlay_of(h) == SwapDeletePrompt("RT button", "RT as button, 10%")


class TestThresholdSteps:
    def test_steps_move_the_threshold_of_the_selected_entry_and_recompute_the_trigger(self) -> None:
        h = with_entry(0.15)
        h.pad.pending.append((TriggerEvent(Trigger.RT, 30),))
        h.session.on_readable(10)
        h.session.on_key(StepValue(up=False), 20)
        assert editor_of(h).entries[1] == SwapListEntry(
            "RT button", "RT as button, 10%", enabled=True, threshold=10
        )
        assert h.session.screen.message == "RT button: threshold 10%"
        assert h.sink.writes[-1] == (TriggerEvent(Trigger.RT, 255),)
        for _ in range(3):
            h.session.on_key(StepValue(up=True), 30)
        assert h.session.screen.message == "RT button: threshold 25%"
        assert h.sink.writes[-1] == (TriggerEvent(Trigger.RT, 0),)
        assert editor_of(h).selected == 1

    @pytest.mark.parametrize(
        ("threshold", "up", "message"),
        [
            (0.95, True, "RT button: threshold 95% (limit)"),
            (0.05, False, "RT button: threshold 5% (limit)"),
        ],
    )
    def test_a_step_outside_the_range_does_nothing(
        self, threshold: float, up: bool, message: str
    ) -> None:
        h = with_entry(threshold)
        h.session.on_key(StepValue(up=up), 0)
        assert editor_of(h).entries[1].threshold == round(threshold * 100)
        assert h.session.screen.message == message
        assert unsaved_of(h) is False

    def test_steps_keep_two_decimals_after_a_file_value(self) -> None:
        h = with_entry(0.12)
        h.session.on_key(StepValue(up=True), 0)
        assert editor_of(h).entries[1].pair == "RT as button, 17%"
        assert h.session.screen.message == "RT button: threshold 17%"

    def test_steps_do_nothing_on_a_pair_swap(self) -> None:
        h = with_entry(0.1)
        h.session.on_key(MoveSelection(-1), 0)
        message = h.session.screen.message
        h.session.on_key(StepValue(up=True), 0)
        h.session.on_key(StepValue(up=False), 0)
        assert h.session.screen.message == message
        assert unsaved_of(h) is False

    def test_a_threshold_change_is_unsaved_until_it_is_back_and_w_writes_it(self) -> None:
        h = with_entry(0.1)
        h.session.on_key(StepValue(up=True), 0)
        assert unsaved_of(h) is True
        h.session.on_key(StepValue(up=False), 0)
        assert unsaved_of(h) is False
        h.session.on_key(StepValue(up=True), 0)
        h.session.on_key(CloseOverlay(), 0)
        h.session.on_key(SaveProfile(), 0)
        entry = replace(RT_BUTTON, swap=TriggerAsButton(Trigger.RT, 0.15))
        assert h.store.saves == [(PROFILE_PATH, state_of(True, [BUMPERS, entry], DEFAULT_SPEED))]
        assert unsaved_of(h) is False

    def test_a_state_change_keeps_the_new_threshold(self) -> None:
        h = with_entry(0.1)
        h.session.on_key(StepValue(up=True), 0)
        h.session.on_key(CloseOverlay(), 0)
        h.session.on_key(FlipMaster(), 0)
        h.session.on_key(FlipMaster(), 0)
        assert rt_output(h, 26) == ()
        assert rt_output(h, 40) == (TriggerEvent(Trigger.RT, 255),)


class TestRenameSwap:
    def test_r_opens_the_label_entry_with_the_label(self) -> None:
        h = two_swaps()
        h.session.on_key(MoveSelection(1), 0)
        h.session.on_key(RenameSelected(), 0)
        assert overlay_of(h) == LabelEntry("Face")

    def test_enter_renames_with_the_stripped_label_and_keeps_the_engine(self) -> None:
        h = two_swaps()
        writes = len(h.sink.writes)
        h.session.on_key(RenameSelected(), 0)
        act(h, *[DeleteText()] * 7, TypeText("  Shoulders "), ConfirmName())
        assert editor_of(h).entries[0] == SwapListEntry("Shoulders", "LB ↔ RB", enabled=True)
        assert h.session.screen.message == "Swap renamed: Shoulders"
        assert h.session.screen.swaps[0] == ("Shoulders", True)
        assert len(h.sink.writes) == writes
        h.session.on_key(CloseOverlay(), 0)
        h.session.on_key(FlipSwap(0), 0)
        assert h.session.screen.message == "Swap 1 Shoulders: off"

    @pytest.mark.parametrize(
        ("actions", "message"),
        [
            ([*[DeleteText()] * 7, TypeText("  ")], "Label is empty"),
            ([*[DeleteText()] * 7, TypeText("Face")], "Label already used: Face"),
        ],
    )
    def test_an_empty_or_taken_label_keeps_the_entry(
        self, actions: list[KeyAction], message: str
    ) -> None:
        h = two_swaps()
        h.session.on_key(RenameSelected(), 0)
        for action in [*actions, ConfirmName()]:
            h.session.on_key(action, 0)
        assert isinstance(overlay_of(h), LabelEntry)
        assert h.session.screen.message == message
        assert h.session.screen.swaps[0] == ("Bumpers", True)

    def test_the_label_keeps_at_most_40_characters(self) -> None:
        h = two_swaps()
        h.session.on_key(RenameSelected(), 0)
        h.session.on_key(TypeText("x" * 50), 0)
        assert overlay_of(h) == LabelEntry(("Bumpers" + "x" * 50)[:40])

    def test_esc_goes_back_without_a_change(self) -> None:
        h = two_swaps()
        h.session.on_key(RenameSelected(), 0)
        h.session.on_key(TypeText("x"), 0)
        h.session.on_key(CloseOverlay(), 0)
        assert editor_of(h).entries[0].label == "Bumpers"


class TestDeleteSwap:
    def test_x_opens_the_prompt_and_y_deletes_the_swap(self) -> None:
        h = two_swaps()
        h.session.on_key(DeleteSelected(), 0)
        assert overlay_of(h) == SwapDeletePrompt("Bumpers", "LB ↔ RB")
        h.session.on_key(ConfirmDelete(), 0)
        assert editor_of(h) == SwapEditor((SwapListEntry("Face", "A ↔ B", enabled=False),), 0)
        assert h.session.screen.message == "Swap deleted: Bumpers"
        assert pressed_outputs(h, press(Button.LB)) == (press(Button.LB),)

    def test_deleting_the_last_row_selects_the_new_last_row(self) -> None:
        h = two_swaps()
        h.session.on_key(MoveSelection(1), 0)
        h.session.on_key(DeleteSelected(), 0)
        h.session.on_key(ConfirmDelete(), 0)
        assert editor_of(h).selected == 0
        h.session.on_key(DeleteSelected(), 0)
        h.session.on_key(ConfirmDelete(), 0)
        assert editor_of(h) == SwapEditor((), 0)
        assert h.session.screen.swaps == ()

    def test_esc_keeps_the_swap(self) -> None:
        h = two_swaps()
        h.session.on_key(DeleteSelected(), 0)
        h.session.on_key(CloseOverlay(), 0)
        assert len(editor_of(h).entries) == 2


class TestEditedList:
    def test_number_keys_follow_the_list(self) -> None:
        h = two_swaps()
        add_swap(h, Button.X, Button.Y)
        h.session.on_key(CloseOverlay(), 0)
        h.session.on_key(FlipSwap(2), 0)
        assert h.session.screen.message == "Swap 3 X / Y: off"
        assert pressed_outputs(h, press(Button.X)) == (press(Button.X),)

    def test_unsaved_shows_while_the_list_differs_from_the_file(self) -> None:
        h = two_swaps()
        add_swap(h, Button.X, Button.Y)
        assert unsaved_of(h) is True
        h.session.on_key(DeleteSelected(), 0)
        h.session.on_key(ConfirmDelete(), 0)
        assert unsaved_of(h) is False

    def test_a_rename_is_unsaved_until_the_label_is_back(self) -> None:
        h = two_swaps()
        for text in ("Shoulders", "Bumpers"):
            h.session.on_key(RenameSelected(), 0)
            act(h, *[DeleteText()] * 9, TypeText(text), ConfirmName())
            assert unsaved_of(h) is (text != "Bumpers")

    def test_the_edits_apply_with_the_master_switch_off(self) -> None:
        h = two_swaps()
        h.session.on_key(CloseOverlay(), 0)
        h.session.on_key(FlipMaster(), 0)
        h.session.on_key(OpenSwaps(), 0)
        add_swap(h, Button.X, Button.Y)
        assert master_of(h) is False
        h.session.on_key(CloseOverlay(), 0)
        h.session.on_key(FlipMaster(), 0)
        assert pressed_outputs(h, press(Button.X)) == (press(Button.Y),)


class TestSavingTheList:
    def edited(self) -> Harness:
        h = two_swaps()
        add_swap(h, Button.LB, Trigger.RT)
        h.session.on_key(CloseOverlay(), 0)
        return h

    def test_w_writes_the_list_and_makes_it_the_saved_state(self) -> None:
        h = self.edited()
        h.session.on_key(SaveProfile(), 0)
        assert h.store.saves == [
            (
                PROFILE_PATH,
                ProfileState(
                    on_load=True,
                    base=("Bumpers", "Face"),
                    swaps=(
                        SwapState("Bumpers", BUMPERS.swap, enabled=False, origin=0),
                        SwapState("Face", FACE.swap, enabled=False, origin=1),
                        SwapState("LB / RT", LB_RT, enabled=True, origin=None),
                    ),
                    speed=DEFAULT_SPEED,
                    booster=DEFAULT_BOOSTER,
                ),
            )
        ]
        assert unsaved_of(h) is False
        h.session.on_key(SaveProfile(), 0)
        second = h.store.saves[1][1]
        assert second.base == ("Bumpers", "Face", "LB / RT")
        assert [swap.origin for swap in second.swaps] == [0, 1, 2]

    def test_a_failed_save_keeps_the_list_unsaved(self) -> None:
        h = self.edited()
        h.store.save_errors.append("/p/one-hand.toml: Permission denied")
        h.session.on_key(SaveProfile(), 0)
        assert unsaved_of(h) is True
        assert len(h.session.screen.swaps) == 3

    def test_reload_drops_the_edits(self) -> None:
        h = self.edited()
        h.session.on_key(Reload(), 0)
        assert h.session.screen.swaps == (("Bumpers", True), ("Face", False))
        assert unsaved_of(h) is False
        assert pressed_outputs(h, press(Button.LB)) == (press(Button.RB),)

    def test_loading_another_profile_asks_and_drops_the_edits(self) -> None:
        h = self.edited()
        h.store.profiles[B_PATH] = B
        open_list_at_b(h)
        h.session.on_key(LoadSelected(), 0)
        assert isinstance(overlay_of(h), UnsavedPrompt)
        h.session.on_key(DiscardAndSwitch(), 0)
        assert h.session.screen.swaps == (("Face", False),)
        h.session.on_key(OpenSwaps(), 0)
        assert editor_of(h).entries == (SwapListEntry("Face", "A ↔ B", enabled=False),)

    def test_a_new_profile_copies_the_edited_list(self) -> None:
        h = self.edited()
        new = Path("/p/snow.toml")
        h.store.create_results.append(new)
        h.store.profiles[new] = make_profile(name="Snow")
        for action in (OpenProfiles(), NewProfile(), TypeText("Snow"), ConfirmName()):
            h.session.on_key(action, 0)
        state = h.store.creates[0][2]
        assert state is not None
        assert [(swap.label, swap.origin) for swap in state.swaps] == [
            ("Bumpers", 0),
            ("Face", 1),
            ("LB / RT", None),
        ]
        assert state.base == ("Bumpers", "Face")
