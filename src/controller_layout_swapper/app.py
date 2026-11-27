"""Session: connects the physical pad, the engine, the virtual pad and the notifier."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, assert_never

from controller_layout_swapper.controls import Stick
from controller_layout_swapper.device import Disconnected
from controller_layout_swapper.engine import Engine, MasterChanged, Step
from controller_layout_swapper.events import PadEvent
from controller_layout_swapper.notify import Notifier
from controller_layout_swapper.profile import (
    Profile,
    SpeedSettings,
    StickSpeed,
    stick_speed,
    valid_stick_speed,
)
from controller_layout_swapper.profile_edit import ProfileState

RECONNECT_MS = 1000
SPEED_STEP = 0.05
DEADZONE_STEP = 0.05


class PadSource(Protocol):
    """A physical pad that can be read."""

    @property
    def name(self) -> str: ...

    @property
    def path(self) -> str: ...

    def fileno(self) -> int: ...

    def read(self) -> tuple[PadEvent, ...] | Disconnected: ...

    def state(self) -> tuple[PadEvent, ...]: ...

    def close(self) -> None: ...


class PadSink(Protocol):
    """The virtual pad."""

    def write(self, events: Sequence[PadEvent]) -> None: ...


type Opener = Callable[[str], PadSource]
type Finder = Callable[[], str | None]
type Reloader = Callable[[], Profile | str]
"""Reads the profile file again: the new profile, or the load error message."""


@dataclass(frozen=True, slots=True)
class Saved:
    """The profile state is written into the profile file at ``path``."""

    path: Path


type Saver = Callable[[ProfileState], Saved | str]
"""Writes the profile state into the profile file: saved, or the save error message."""


@dataclass(frozen=True, slots=True)
class FlipMaster:
    """Flip the master switch."""


@dataclass(frozen=True, slots=True)
class FlipSwap:
    """Flip the toggle of the swap at ``index`` (0-based)."""

    index: int


@dataclass(frozen=True, slots=True)
class FlipSpeed:
    """Flip the speed toggle."""


@dataclass(frozen=True, slots=True)
class StepSpeed:
    """Move the factor of game stick ``stick`` one step up or down."""

    stick: Stick
    up: bool


@dataclass(frozen=True, slots=True)
class StepDeadzone:
    """Move the dead zone of game stick ``stick`` one step up or down."""

    stick: Stick
    up: bool


@dataclass(frozen=True, slots=True)
class SaveProfile:
    """Write the master switch, swap toggles and stick speed into the profile file."""


@dataclass(frozen=True, slots=True)
class Reload:
    """Read the profile file again."""


@dataclass(frozen=True, slots=True)
class Quit:
    """End the session."""


type KeyAction = (
    FlipMaster | FlipSwap | FlipSpeed | StepSpeed | StepDeadzone | SaveProfile | Reload | Quit
)


@dataclass(frozen=True, slots=True)
class Connected:
    """A physical pad is open."""

    name: str
    path: str


@dataclass(frozen=True, slots=True)
class Waiting:
    """No physical pad is open."""


@dataclass(frozen=True, slots=True)
class ScreenModel:
    """Everything the TUI shows."""

    device: Connected | Waiting
    profile_name: str
    master: bool
    swaps: tuple[tuple[str, bool], ...]
    speed: SpeedSettings
    hold_ms: int
    message: str


class Session:
    """Moves events from the physical pad through the engine to the virtual pad."""

    def __init__(
        self,
        profile: Profile,
        sink: PadSink,
        notifier: Notifier,
        opener: Opener,
        finder: Finder,
        device_path: str | None,
        reloader: Reloader,
        saver: Saver,
    ) -> None:
        self._profile = profile
        self._reloader = reloader
        self._saver = saver
        self._engine = Engine(profile)
        self._sink = sink
        self._notifier = notifier
        self._opener = opener
        self._finder = finder
        self._device_path = device_path
        self._pad: PadSource | None = None
        self._next_attempt_ms: int | None = None
        self._message = ""
        self._quit = False

    def fileno(self) -> int | None:
        """File descriptor of the open physical pad, if any."""
        return self._pad.fileno() if self._pad is not None else None

    def on_readable(self, now_ms: int) -> None:
        """Read pending input from the physical pad."""
        if self._pad is None:
            return
        try:
            result = self._pad.read()
        except OSError as error:
            self._disconnect(now_ms, f"Controller disconnected: {error.strerror or error}")
            return
        if isinstance(result, Disconnected):
            self._disconnect(now_ms, "Controller disconnected")
            return
        self._handle(result, now_ms)

    def on_key(self, action: KeyAction, now_ms: int) -> None:
        """Apply a TUI key action."""
        match action:
            case FlipMaster():
                self._apply(self._engine.set_master(not self._engine.state.master))
            case FlipSwap(index=index):
                toggles = self._engine.state.swaps
                if not 0 <= index < len(toggles):
                    return
                self._apply(self._engine.set_swap(index, not toggles[index]))
                state = "on" if self._engine.state.swaps[index] else "off"
                label = self._profile.swaps[index].label
                self._message = f"Swap {index + 1} {label}: {state}"
            case FlipSpeed():
                enabled = not self._engine.speed.enabled
                self._apply(self._engine.set_speed_enabled(enabled))
                self._message = f"Speed: {'on' if enabled else 'off'}"
            case StepSpeed(stick=stick, up=up):
                self._step_speed(stick, up=up)
            case StepDeadzone(stick=stick, up=up):
                self._step_deadzone(stick, up=up)
            case SaveProfile():
                self._save_profile()
            case Reload():
                self._reload()
            case Quit():
                self._quit = True
            case _:
                assert_never(action)

    def on_tick(self, now_ms: int) -> None:
        """Advance the chord timer and try to open a pad when none is open."""
        self._apply(self._engine.tick(now_ms))
        if self._pad is None and (self._next_attempt_ms is None or now_ms >= self._next_attempt_ms):
            self._try_open(now_ms)

    def shutdown(self) -> None:
        """Release all virtual pad outputs and close the physical pad."""
        self._write(self._engine.release_all())
        if self._pad is not None:
            self._pad.close()
            self._pad = None

    @property
    def quit_requested(self) -> bool:
        """Whether a quit key was pressed."""
        return self._quit

    @property
    def screen(self) -> ScreenModel:
        """Current TUI content."""
        state = self._engine.state
        device: Connected | Waiting = (
            Connected(self._pad.name, self._pad.path) if self._pad is not None else Waiting()
        )
        return ScreenModel(
            device=device,
            profile_name=self._profile.name,
            master=state.master,
            swaps=self._swap_toggles(),
            speed=self._engine.speed,
            hold_ms=self._profile.hold_ms,
            message=self._message,
        )

    def _try_open(self, now_ms: int) -> None:
        self._next_attempt_ms = now_ms + RECONNECT_MS
        path = self._device_path if self._device_path is not None else self._finder()
        if path is None:
            return
        try:
            pad = self._opener(path)
        except OSError as error:
            self._message = f"Cannot open {path}: {error.strerror or error}"
            return
        try:
            initial = pad.state()
        except OSError as error:
            pad.close()
            self._message = f"Cannot open {path}: {error.strerror or error}"
            return
        self._pad = pad
        self._message = f"Controller connected: {pad.name}"
        self._handle(initial, now_ms)

    def _step_speed(self, stick: Stick, *, up: bool) -> None:
        current = stick_speed(self._engine.speed, stick)
        factor = round(current.factor + (SPEED_STEP if up else -SPEED_STEP), 2)
        candidate = StickSpeed(factor=factor, deadzone=current.deadzone)
        label = "Left" if stick is Stick.LEFT else "Right"
        if not valid_stick_speed(candidate):
            self._message = f"{label} stick speed: {current.factor:.2f} (limit)"
            return
        self._apply(self._engine.set_stick_speed(stick, candidate))
        self._message = f"{label} stick speed: {factor:.2f}"

    def _step_deadzone(self, stick: Stick, *, up: bool) -> None:
        current = stick_speed(self._engine.speed, stick)
        deadzone = round(current.deadzone + (DEADZONE_STEP if up else -DEADZONE_STEP), 2)
        candidate = StickSpeed(factor=current.factor, deadzone=deadzone)
        label = "Left" if stick is Stick.LEFT else "Right"
        if not valid_stick_speed(candidate):
            self._message = f"{label} stick dead zone: {current.deadzone:.2f} (limit)"
            return
        self._apply(self._engine.set_stick_speed(stick, candidate))
        self._message = f"{label} stick dead zone: {deadzone:.2f}"

    def _swap_toggles(self) -> tuple[tuple[str, bool], ...]:
        """(label, enabled) of each swap of the loaded profile."""
        return tuple(
            (swap_entry.label, enabled)
            for swap_entry, enabled in zip(
                self._profile.swaps, self._engine.state.swaps, strict=True
            )
        )

    def _save_profile(self) -> None:
        state = ProfileState(
            on_load=self._engine.state.master, swaps=self._swap_toggles(), speed=self._engine.speed
        )
        result = self._saver(state)
        match result:
            case Saved(path=path):
                self._message = f"Profile saved: {path}"
            case str():
                self._message = f"Save failed: {result}"
            case _:
                assert_never(result)

    def _reload(self) -> None:
        result = self._reloader()
        if isinstance(result, str):
            self._message = f"Reload failed: {result}"
            return
        self._profile = result
        self._apply(self._engine.set_profile(result))
        self._message = f"Profile reloaded: {result.name}"

    def _handle(self, events: Sequence[PadEvent], now_ms: int) -> None:
        """Pass physical events through the engine and write the outputs in one write."""
        outputs: list[PadEvent] = []
        for event in events:
            step = self._engine.handle(event, now_ms)
            outputs.extend(step.outputs)
            if step.master_changed is not None:
                self._report(step.master_changed)
        self._write(outputs)

    def _disconnect(self, now_ms: int, message: str) -> None:
        self._write(self._engine.release_all())
        if self._pad is not None:
            self._pad.close()
            self._pad = None
        self._message = message
        self._next_attempt_ms = now_ms + RECONNECT_MS

    def _apply(self, step: Step) -> None:
        self._write(step.outputs)
        if step.master_changed is not None:
            self._report(step.master_changed)

    def _report(self, change: MasterChanged) -> None:
        message = f"Profile {'ON' if change.enabled else 'OFF'}"
        failure = self._notifier.master_changed(change.enabled, self._profile.name)
        self._message = message if failure is None else f"{message}; {failure}"

    def _write(self, events: Sequence[PadEvent]) -> None:
        if events:
            self._sink.write(events)
