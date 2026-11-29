"""Swap engine: maps physical pad events to virtual pad events."""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import assert_never

from controller_layout_swapper.booster import boost
from controller_layout_swapper.controls import (
    STICK_REST_LIMIT,
    TRIGGER_REST_LIMIT,
    Button,
    DpadAxis,
    Stick,
    StickAxis,
    Trigger,
)
from controller_layout_swapper.events import (
    ButtonEvent,
    DpadEvent,
    DpadValue,
    PadEvent,
    StickEvent,
    TriggerEvent,
)
from controller_layout_swapper.profile import (
    BoosterSettings,
    ButtonSwap,
    Profile,
    SpeedSettings,
    StickSpeed,
    StickSwap,
    Swap,
    TriggerAsButton,
    TriggerButtonSwap,
    TriggerSwap,
    full_at,
    stick_speed,
    swap_controls,
    valid_full_at,
    valid_stick_speed,
    valid_threshold,
    with_full_at,
    with_stick_speed,
)
from controller_layout_swapper.speed import shape

type Digital = Button | Trigger
"""Controls routed between buttons and triggers."""

type Physical = Button | Trigger | StickAxis | DpadAxis
"""A physical control, used to track muted controls."""

TRIGGER_FULL = 255

CHORD_BUTTONS = frozenset({Button.L3, Button.R3})
"""Physical buttons that form the master switch chord."""

STICK_AXES: dict[Stick, tuple[StickAxis, StickAxis]] = {
    Stick.LEFT: (StickAxis.LX, StickAxis.LY),
    Stick.RIGHT: (StickAxis.RX, StickAxis.RY),
}
"""The x and y axis of each stick."""

_STICK_OF_AXIS = {axis: stick for stick, axes in STICK_AXES.items() for axis in axes}


@dataclass(frozen=True, slots=True)
class MasterChanged:
    """The master switch changed to ``enabled``."""

    enabled: bool


@dataclass(frozen=True, slots=True)
class Step:
    """Result of one engine call: events for the virtual pad and a master switch change, if any."""

    outputs: tuple[PadEvent, ...]
    master_changed: MasterChanged | None


@dataclass(frozen=True, slots=True)
class EngineState:
    """Master switch and per-swap toggle states."""

    master: bool
    swaps: tuple[bool, ...]


def _trigger_at_rest(value: int) -> bool:
    return value <= TRIGGER_REST_LIMIT


def _stick_at_rest(value: int) -> bool:
    return abs(value) <= STICK_REST_LIMIT


@dataclass(frozen=True, slots=True)
class _Routes:
    digital: dict[Digital, Digital]
    sticks: dict[StickAxis, StickAxis]
    trigger_sources: dict[Trigger, Digital]
    """The physical control that drives each game trigger."""
    as_button: dict[Trigger, float]
    """The threshold of each game trigger that acts as a button."""


def _build_routes(swaps: Iterable[Swap]) -> _Routes:
    digital: dict[Digital, Digital] = {control: control for control in [*Button, *Trigger]}
    sticks: dict[StickAxis, StickAxis] = {axis: axis for axis in StickAxis}
    as_button: dict[Trigger, float] = {}
    for swap in swaps:
        match swap:
            case ButtonSwap(first=first, second=second):
                digital[first], digital[second] = second, first
            case TriggerSwap():
                digital[Trigger.LT], digital[Trigger.RT] = Trigger.RT, Trigger.LT
            case TriggerButtonSwap(trigger=trigger, button=button):
                digital[trigger], digital[button] = button, trigger
            case StickSwap():
                digital[Button.L3], digital[Button.R3] = Button.R3, Button.L3
                sticks[StickAxis.LX], sticks[StickAxis.RX] = StickAxis.RX, StickAxis.LX
                sticks[StickAxis.LY], sticks[StickAxis.RY] = StickAxis.RY, StickAxis.LY
            case TriggerAsButton(trigger=trigger, threshold=threshold):
                as_button[trigger] = threshold
            case _:
                assert_never(swap)
    sources = {target: source for source, target in digital.items() if isinstance(target, Trigger)}
    return _Routes(digital=digital, sticks=sticks, trigger_sources=sources, as_button=as_button)


def _button_level(value: int, threshold: float, current: int) -> int:
    """A game trigger as a button: full from ``threshold`` of the travel, 0 below half of it, else ``current``."""
    level = threshold * TRIGGER_FULL
    if value >= level:
        return TRIGGER_FULL
    if value < level / 2:
        return 0
    return current


class Engine:
    """Applies a profile's swaps, stick speed and trigger booster to physical pad events."""

    _profile: Profile
    _hold_ms: int
    _press_level: float
    _release_level: float
    _enabled: list[bool]
    _speed: SpeedSettings
    _booster: BoosterSettings

    def __init__(self, profile: Profile) -> None:
        self._master = profile.enabled
        self._chord_armed_at: int | None = None
        self._load(profile)
        self._routes = self._active_routes()
        self._buttons_out: set[Button] = set()
        self._triggers_out: dict[Trigger, int] = dict.fromkeys(Trigger, 0)
        self._sticks_out: dict[StickAxis, int] = dict.fromkeys(StickAxis, 0)
        self._dpad_out: dict[DpadAxis, DpadValue] = dict.fromkeys(DpadAxis, 0)
        self._buttons_in: set[Button] = set()
        self._triggers_in: dict[Trigger, int] = {}
        self._sticks_in: dict[StickAxis, int] = {}
        self._dpad_in: dict[DpadAxis, DpadValue] = {}
        self._muted: set[Physical] = set()
        self._reset_physical()

    def handle(self, event: PadEvent, now_ms: int) -> Step:
        """Process one physical event at time ``now_ms``.

        A chord whose hold time has elapsed by ``now_ms`` flips the master switch before the event
        is processed.
        """
        fired = self.tick(now_ms)
        out = list(fired.outputs)
        source, at_rest = self._record(event)
        if isinstance(event, ButtonEvent) and event.button in CHORD_BUTTONS:
            self._update_chord(event, now_ms, out)
        if source in self._muted:
            if not at_rest:
                return Step(outputs=tuple(out), master_changed=fired.master_changed)
            self._muted.discard(source)
        self._route(event, out)
        return Step(outputs=tuple(out), master_changed=fired.master_changed)

    def tick(self, now_ms: int) -> Step:
        """Flip the master switch when an armed chord has been held for the hold time."""
        armed_at = self._chord_armed_at
        if armed_at is None or now_ms - armed_at < self._hold_ms:
            return Step(outputs=(), master_changed=None)
        self._chord_armed_at = None
        return self.set_master(not self._master)

    def set_master(self, enabled: bool) -> Step:
        """Set the master switch."""
        if enabled == self._master:
            return Step(outputs=(), master_changed=None)
        out = self._rest_outputs()
        self._master = enabled
        self._apply_change()
        return Step(outputs=out, master_changed=MasterChanged(enabled))

    def set_swap(self, index: int, enabled: bool) -> Step:
        """Set the toggle of the swap at ``index``.

        Turning a swap on turns off every enabled swap that shares a control with it.
        Raises ``IndexError`` when ``index`` is outside the profile's swaps.
        """
        if not 0 <= index < len(self._enabled):
            msg = f"no swap at index {index}"
            raise IndexError(msg)
        toggles = list(self._enabled)
        toggles[index] = enabled
        if enabled:
            controls = swap_controls(self._profile.swaps[index].swap)
            for other, swap_entry in enumerate(self._profile.swaps):
                if other != index and controls & swap_controls(swap_entry.swap):
                    toggles[other] = False
        if toggles == self._enabled:
            return Step(outputs=(), master_changed=None)
        if not self._master:
            self._enabled = toggles
            return Step(outputs=(), master_changed=None)
        out = self._rest_outputs()
        self._enabled = toggles
        self._apply_change()
        return Step(outputs=out, master_changed=None)

    def release_all(self) -> tuple[PadEvent, ...]:
        """Return rest values for every virtual pad output that is not at rest.

        Also resets the tracked physical state to rest and clears muted controls.
        """
        out = self._rest_outputs()
        self._reset_physical()
        return out

    def set_speed_enabled(self, enabled: bool) -> Step:
        """Set the speed toggle and recompute both game sticks."""
        if enabled == self._speed.enabled:
            return Step(outputs=(), master_changed=None)
        self._speed = SpeedSettings(enabled=enabled, left=self._speed.left, right=self._speed.right)
        return Step(outputs=self._recompute_sticks(), master_changed=None)

    def set_stick_speed(self, stick: Stick, speed: StickSpeed) -> Step:
        """Set the values of game stick ``stick`` and recompute both game sticks.

        Raises ``ValueError`` when ``speed`` is outside the allowed ranges.
        """
        if not valid_stick_speed(speed):
            msg = f"invalid stick speed: {speed}"
            raise ValueError(msg)
        self._speed = with_stick_speed(self._speed, stick, speed)
        return Step(outputs=self._recompute_sticks(), master_changed=None)

    def set_booster_enabled(self, enabled: bool) -> Step:
        """Set the booster toggle and recompute both game triggers."""
        if enabled == self._booster.enabled:
            return Step(outputs=(), master_changed=None)
        self._booster = replace(self._booster, enabled=enabled)
        return Step(outputs=self._recompute_triggers(), master_changed=None)

    def set_full_at(self, trigger: Trigger, value: float) -> Step:
        """Set ``full_at`` of game trigger ``trigger`` and recompute both game triggers.

        Raises ``ValueError`` when ``value`` is outside 0.1 to 1.0.
        """
        if not valid_full_at(value):
            msg = f"invalid full_at: {value}"
            raise ValueError(msg)
        self._booster = with_full_at(self._booster, trigger, value)
        return Step(outputs=self._recompute_triggers(), master_changed=None)

    def set_threshold(self, index: int, threshold: float) -> Step:
        """Set the threshold of the trigger-as-button entry at ``index`` and recompute both game triggers.

        Not a state change. Raises ``IndexError`` when ``index`` is outside the profile's swaps and
        ``ValueError`` for a pair swap or a threshold outside 0.05 to 0.95.
        """
        if not 0 <= index < len(self._profile.swaps):
            msg = f"no swap at index {index}"
            raise IndexError(msg)
        swap_entry = self._profile.swaps[index]
        match swap_entry.swap:
            case TriggerAsButton() as as_button:
                changed = replace(as_button, threshold=threshold)
            case _:
                msg = f"swap {index} is not a trigger-as-button entry"
                raise ValueError(msg)
        if not valid_threshold(threshold):
            msg = f"invalid threshold: {threshold}"
            raise ValueError(msg)
        swaps = list(self._profile.swaps)
        swaps[index] = replace(swap_entry, swap=changed)
        self._profile = replace(self._profile, swaps=tuple(swaps))
        self._routes = self._active_routes()
        return Step(outputs=self._recompute_triggers(), master_changed=None)

    def set_profile(self, profile: Profile) -> Step:
        """Replace the profile, keeping the master switch. This is a state change."""
        out = self._rest_outputs()
        self._load(profile)
        self._apply_change()
        return Step(outputs=out, master_changed=None)

    @property
    def speed(self) -> SpeedSettings:
        """Current speed toggle and stick values."""
        return self._speed

    @property
    def booster(self) -> BoosterSettings:
        """Current booster toggle and trigger values."""
        return self._booster

    @property
    def state(self) -> EngineState:
        """Current master switch and swap toggle states."""
        return EngineState(master=self._master, swaps=tuple(self._enabled))

    def _load(self, profile: Profile) -> None:
        """Take swaps, toggles, thresholds, hold time and speed from ``profile``."""
        self._profile = profile
        self._hold_ms = profile.hold_ms
        self._press_level = profile.thresholds.press * TRIGGER_FULL
        self._release_level = profile.thresholds.release * TRIGGER_FULL
        self._enabled = [swap_entry.enabled for swap_entry in profile.swaps]
        self._speed = profile.speed
        self._booster = profile.booster

    def _reset_physical(self) -> None:
        self._buttons_in.clear()
        self._triggers_in = dict.fromkeys(Trigger, 0)
        self._sticks_in = dict.fromkeys(StickAxis, 0)
        self._dpad_in = dict.fromkeys(DpadAxis, 0)
        self._muted.clear()
        self._chord_armed_at = None

    def _record(self, event: PadEvent) -> tuple[Physical, bool]:
        """Store the physical value of ``event`` and return its control and whether it is at rest."""
        match event:
            case ButtonEvent(button=button, pressed=pressed):
                if pressed:
                    self._buttons_in.add(button)
                else:
                    self._buttons_in.discard(button)
                return button, not pressed
            case TriggerEvent(trigger=trigger, value=value):
                self._triggers_in[trigger] = value
                return trigger, _trigger_at_rest(value)
            case StickEvent(axis=axis, value=value):
                self._sticks_in[axis] = value
                return axis, _stick_at_rest(value)
            case DpadEvent(axis=axis, value=value):
                self._dpad_in[axis] = value
                return axis, value == 0
            case _:
                assert_never(event)

    def _update_chord(self, event: ButtonEvent, now_ms: int, out: list[PadEvent]) -> None:
        """Arm the chord when both chord buttons are held, or cancel it when one is released."""
        if not event.pressed:
            self._chord_armed_at = None
            return
        if self._chord_armed_at is not None or not CHORD_BUTTONS <= self._buttons_in:
            return
        self._chord_armed_at = now_ms
        self._muted |= CHORD_BUTTONS
        (first,) = CHORD_BUTTONS - {event.button}
        target = self._routes.digital[first]
        if isinstance(target, Button):
            self._emit_button(target, False, out)
        else:
            self._emit_trigger(target, 0, out)

    def _physical_not_at_rest(self) -> set[Physical]:
        held: set[Physical] = set(self._buttons_in)
        held.update(t for t, v in self._triggers_in.items() if not _trigger_at_rest(v))
        held.update(a for a, v in self._sticks_in.items() if not _stick_at_rest(v))
        held.update(a for a, v in self._dpad_in.items() if v != 0)
        return held

    def _apply_change(self) -> None:
        self._routes = self._active_routes()
        self._muted |= self._physical_not_at_rest()

    def _rest_outputs(self) -> tuple[PadEvent, ...]:
        out: list[PadEvent] = []
        for button in Button:
            self._emit_button(button, False, out)
        for trigger in Trigger:
            self._emit_trigger(trigger, 0, out)
        for axis in StickAxis:
            self._emit_stick(axis, 0, out)
        for dpad_axis in DpadAxis:
            self._emit_dpad(dpad_axis, 0, out)
        return tuple(out)

    def _route(self, event: PadEvent, out: list[PadEvent]) -> None:
        match event:
            case ButtonEvent(button=button, pressed=pressed):
                target = self._routes.digital[button]
                if isinstance(target, Button):
                    self._emit_button(target, pressed, out)
                else:
                    self._drive_trigger(target, TRIGGER_FULL if pressed else 0, out)
            case TriggerEvent(trigger=trigger, value=value):
                target = self._routes.digital[trigger]
                if isinstance(target, Trigger):
                    self._drive_trigger(target, value, out)
                else:
                    self._emit_trigger_as_button(target, value, out)
            case StickEvent(axis=axis):
                self._route_stick(_STICK_OF_AXIS[axis], out)
            case DpadEvent(axis=axis, value=value):
                self._emit_dpad(axis, value, out)
            case _:
                assert_never(event)

    def _route_stick(self, physical: Stick, out: list[PadEvent]) -> None:
        """Emit both axes of the game stick driven by ``physical``; muted axes count as 0."""
        x_axis, y_axis = STICK_AXES[physical]
        x = 0 if x_axis in self._muted else self._sticks_in[x_axis]
        y = 0 if y_axis in self._muted else self._sticks_in[y_axis]
        out_x, out_y = self._routes.sticks[x_axis], self._routes.sticks[y_axis]
        if self._speed.enabled:
            x, y = shape(x, y, stick_speed(self._speed, _STICK_OF_AXIS[out_x]))
        self._emit_stick(out_x, x, out)
        self._emit_stick(out_y, y, out)

    def _drive_trigger(self, trigger: Trigger, value: int, out: list[PadEvent]) -> None:
        """Emit game trigger ``trigger`` for the value routed to it, as a button or through the booster."""
        threshold = self._routes.as_button.get(trigger)
        if threshold is not None:
            value = _button_level(value, threshold, self._triggers_out[trigger])
        if self._booster.enabled:
            value = boost(value, full_at(self._booster, trigger))
        self._emit_trigger(trigger, value, out)

    def _recompute_triggers(self) -> tuple[PadEvent, ...]:
        """Drive both game triggers from the current physical values; muted controls count as 0."""
        out: list[PadEvent] = []
        for trigger in Trigger:
            self._drive_trigger(
                trigger, self._source_value(self._routes.trigger_sources[trigger]), out
            )
        return tuple(out)

    def _source_value(self, source: Digital) -> int:
        """The value a physical control routes to a game trigger: 0 while muted."""
        if source in self._muted:
            return 0
        if isinstance(source, Trigger):
            return self._triggers_in[source]
        return TRIGGER_FULL if source in self._buttons_in else 0

    def _recompute_sticks(self) -> tuple[PadEvent, ...]:
        out: list[PadEvent] = []
        for physical in Stick:
            self._route_stick(physical, out)
        return tuple(out)

    def _active_routes(self) -> _Routes:
        if not self._master:
            return _build_routes(())
        return _build_routes(
            swap_entry.swap
            for swap_entry, enabled in zip(self._profile.swaps, self._enabled, strict=True)
            if enabled
        )

    def _emit_button(self, button: Button, pressed: bool, out: list[PadEvent]) -> None:
        if (button in self._buttons_out) == pressed:
            return
        if pressed:
            self._buttons_out.add(button)
        else:
            self._buttons_out.discard(button)
        out.append(ButtonEvent(button, pressed))

    def _emit_trigger_as_button(self, button: Button, value: int, out: list[PadEvent]) -> None:
        if button in self._buttons_out:
            if value < self._release_level:
                self._emit_button(button, False, out)
        elif value >= self._press_level:
            self._emit_button(button, True, out)

    def _emit_trigger(self, trigger: Trigger, value: int, out: list[PadEvent]) -> None:
        if self._triggers_out[trigger] == value:
            return
        self._triggers_out[trigger] = value
        out.append(TriggerEvent(trigger, value))

    def _emit_stick(self, axis: StickAxis, value: int, out: list[PadEvent]) -> None:
        if self._sticks_out[axis] == value:
            return
        self._sticks_out[axis] = value
        out.append(StickEvent(axis, value))

    def _emit_dpad(self, axis: DpadAxis, value: DpadValue, out: list[PadEvent]) -> None:
        if self._dpad_out[axis] == value:
            return
        self._dpad_out[axis] = value
        out.append(DpadEvent(axis, value))
