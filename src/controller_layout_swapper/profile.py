"""Profile model and its TOML file format."""

import tomllib
from dataclasses import dataclass, replace

from controller_layout_swapper.controls import Button, Stick, Trigger


@dataclass(frozen=True, slots=True)
class ButtonSwap:
    """Two different buttons exchange their events."""

    first: Button
    second: Button


@dataclass(frozen=True, slots=True)
class StickSwap:
    """Left and right stick exchange their axes and their clicks (L3 and R3)."""


@dataclass(frozen=True, slots=True)
class TriggerSwap:
    """LT and RT exchange their values."""


@dataclass(frozen=True, slots=True)
class TriggerButtonSwap:
    """A trigger and a button exchange events, with threshold conversion from analog to digital."""

    trigger: Trigger
    button: Button


@dataclass(frozen=True, slots=True)
class TriggerAsButton:
    """The game trigger ``trigger`` acts as a button: 255 from ``threshold`` of the travel (design.md section 6)."""

    trigger: Trigger
    threshold: float


type PairSwap = ButtonSwap | StickSwap | TriggerSwap | TriggerButtonSwap
type Swap = PairSwap | TriggerAsButton
type SwapControl = Button | Trigger | Stick


@dataclass(frozen=True, slots=True)
class ButtonMode:
    """The control a trigger-as-button entry covers: the button mode of game trigger ``trigger``."""

    trigger: Trigger


type SharedControl = SwapControl | ButtonMode

THRESHOLD_MIN = 0.05
THRESHOLD_MAX = 0.95
DEFAULT_THRESHOLD = 0.1


def valid_threshold(value: float) -> bool:
    """Whether ``value`` is a threshold of a trigger-as-button entry: 0.05 to 0.95."""
    return THRESHOLD_MIN <= value <= THRESHOLD_MAX


def swap_controls(swap: Swap) -> frozenset[SharedControl]:
    """Return the controls a swap covers; a trigger-as-button entry covers only its button mode."""
    match swap:
        case ButtonSwap(first=first, second=second):
            return frozenset({first, second})
        case StickSwap():
            return frozenset({Stick.LEFT, Stick.RIGHT, Button.L3, Button.R3})
        case TriggerSwap():
            return frozenset({Trigger.LT, Trigger.RT})
        case TriggerButtonSwap(trigger=trigger, button=button):
            return frozenset({trigger, button})
        case TriggerAsButton(trigger=trigger):
            return frozenset({ButtonMode(trigger)})


def make_swap(first: SwapControl, second: SwapControl) -> PairSwap | None:
    """The swap of two controls; ``None`` when they are not a pair (design.md section 6)."""
    if first == second:
        return None
    match first, second:
        case Button(), Button():
            return ButtonSwap(first, second)
        case Trigger(), Trigger():
            return TriggerSwap()
        case Stick(), Stick():
            return StickSwap()
        case Trigger(), Button():
            return TriggerButtonSwap(first, second)
        case Button(), Trigger():
            return TriggerButtonSwap(second, first)
        case _:
            return None


@dataclass(frozen=True, slots=True)
class SwapEntry:
    """A swap in a profile, with its label and toggle state."""

    label: str
    swap: Swap
    enabled: bool


@dataclass(frozen=True, slots=True)
class TriggerThresholds:
    """Fractions of the trigger range: press at ``press`` or above, release below ``release``."""

    press: float
    release: float


@dataclass(frozen=True, slots=True)
class StickSpeed:
    """Output of one game stick: the game's ``deadzone`` skipped, ``factor`` of the range above it."""

    factor: float
    deadzone: float


@dataclass(frozen=True, slots=True)
class SpeedSettings:
    """Stick speed toggle and the values of the left and right game stick."""

    enabled: bool
    left: StickSpeed
    right: StickSpeed


FACTOR_MIN = 0.1
FACTOR_MAX = 2.0
NEUTRAL_SPEED = StickSpeed(factor=1.0, deadzone=0.0)
DEFAULT_SPEED = SpeedSettings(enabled=False, left=NEUTRAL_SPEED, right=NEUTRAL_SPEED)


def valid_stick_speed(speed: StickSpeed) -> bool:
    """Return whether ``factor`` is 0.1 to 2.0 and ``deadzone`` is at least 0 and below 1."""
    return FACTOR_MIN <= speed.factor <= FACTOR_MAX and 0 <= speed.deadzone < 1


def stick_speed(settings: SpeedSettings, stick: Stick) -> StickSpeed:
    """Return the values of ``stick`` in ``settings``."""
    return settings.left if stick is Stick.LEFT else settings.right


def with_stick_speed(settings: SpeedSettings, stick: Stick, speed: StickSpeed) -> SpeedSettings:
    """Return ``settings`` with the values of ``stick`` replaced by ``speed``."""
    if stick is Stick.LEFT:
        return replace(settings, left=speed)
    return replace(settings, right=speed)


@dataclass(frozen=True, slots=True)
class BoosterSettings:
    """Trigger booster toggle and ``full_at`` of the game LT and RT: full output at that share of the travel."""

    enabled: bool
    lt: float
    rt: float


FULL_AT_MIN = 0.1
FULL_AT_MAX = 1.0
DEFAULT_BOOSTER = BoosterSettings(enabled=False, lt=1.0, rt=1.0)


def valid_full_at(value: float) -> bool:
    """Return whether ``value`` is 0.1 to 1.0."""
    return FULL_AT_MIN <= value <= FULL_AT_MAX


def full_at(settings: BoosterSettings, trigger: Trigger) -> float:
    """Return ``full_at`` of ``trigger`` in ``settings``."""
    return settings.lt if trigger is Trigger.LT else settings.rt


def with_full_at(settings: BoosterSettings, trigger: Trigger, value: float) -> BoosterSettings:
    """Return ``settings`` with ``full_at`` of ``trigger`` replaced by ``value``."""
    if trigger is Trigger.LT:
        return replace(settings, lt=value)
    return replace(settings, rt=value)


@dataclass(frozen=True, slots=True)
class Profile:
    """A named set of swaps, with stick speed and trigger booster settings."""

    name: str
    enabled: bool
    hold_ms: int
    thresholds: TriggerThresholds
    swaps: tuple[SwapEntry, ...]
    speed: SpeedSettings = DEFAULT_SPEED
    booster: BoosterSettings = DEFAULT_BOOSTER


@dataclass(frozen=True, slots=True)
class TomlSyntaxError:
    """The file is not valid TOML."""

    message: str


@dataclass(frozen=True, slots=True)
class MissingKey:
    """A required key is absent."""

    path: str


@dataclass(frozen=True, slots=True)
class UnknownKey:
    """A key is not part of the profile format."""

    path: str


@dataclass(frozen=True, slots=True)
class WrongType:
    """A value has the wrong type."""

    path: str
    expected: str


@dataclass(frozen=True, slots=True)
class UnknownControl:
    """A control name is not one of the profile control names."""

    path: str
    name: str


@dataclass(frozen=True, slots=True)
class InvalidPair:
    """A pair is not two items, or its two controls cannot be swapped with each other."""

    path: str


@dataclass(frozen=True, slots=True)
class SelfSwap:
    """Both items of a pair are the same control."""

    path: str


@dataclass(frozen=True, slots=True)
class DuplicateLabel:
    """Two swaps have the same label."""

    path: str
    label: str


@dataclass(frozen=True, slots=True)
class OutOfRange:
    """A number is outside its allowed range, or there are more than ``MAX_SWAPS`` swaps."""

    path: str


@dataclass(frozen=True, slots=True)
class MixedSwap:
    """A swap has both ``pair`` and ``as_button``."""

    path: str


@dataclass(frozen=True, slots=True)
class ActiveOverlap:
    """Two enabled swaps share a control."""

    path: str
    other: str


type ProfileError = (
    TomlSyntaxError
    | MissingKey
    | UnknownKey
    | WrongType
    | UnknownControl
    | InvalidPair
    | SelfSwap
    | DuplicateLabel
    | OutOfRange
    | ActiveOverlap
    | MixedSwap
)

MAX_SWAPS = 9
HOLD_MS_MIN = 200
HOLD_MS_MAX = 5000

DEFAULT_HOLD_MS = 1000
DEFAULT_THRESHOLDS = TriggerThresholds(press=0.5, release=0.4)

DEFAULT_PROFILE_TEXT = """\
name = "One-hand (right)"
enabled = true            # master switch state on start

[chord]
hold_ms = 1000            # 200 to 5000

[trigger]
press = 0.5               # 0 < release < press <= 1
release = 0.4

[[swaps]]
label = "Sticks"
pair = ["left_stick", "right_stick"]
enabled = true

[[swaps]]
label = "LT / RB"
pair = ["lt", "rb"]
enabled = true

[[swaps]]
label = "LB / RT"
pair = ["lb", "rt"]
enabled = true

[speed]
enabled = false           # stick speed toggle state on start

[speed.left_stick]
factor = 1.0              # 0.1 to 2.0
deadzone = 0.0            # game dead zone to skip: 0 <= deadzone < 1

[speed.right_stick]
factor = 1.0
deadzone = 0.0

[booster]
enabled = false           # trigger booster toggle state on start

[booster.lt]
full_at = 1.0             # full output at this share of the trigger travel: 0.1 to 1.0

[booster.rt]
full_at = 1.0
"""

_TOP_KEYS = frozenset({"name", "enabled", "chord", "trigger", "swaps", "speed", "booster"})
_SPEED_KEYS = frozenset({"enabled", "left_stick", "right_stick"})
_STICK_SPEED_KEYS = frozenset({"factor", "deadzone"})
_BOOSTER_KEYS = frozenset({"enabled", "lt", "rt"})
_TRIGGER_BOOST_KEYS = frozenset({"full_at"})
_CHORD_KEYS = frozenset({"hold_ms"})
_TRIGGER_KEYS = frozenset({"press", "release"})
_SWAP_KEYS = frozenset({"label", "pair", "as_button", "threshold", "enabled"})


class _Invalid(Exception):
    """Carries the first profile error out of nested parsing."""

    def __init__(self, error: ProfileError) -> None:
        super().__init__(error)
        self.error = error


def parse_profile(text: str) -> Profile | ProfileError:
    """Parse profile TOML text into a ``Profile``, or return the first error found."""
    try:
        document: dict[str, object] = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        return TomlSyntaxError(str(error))
    try:
        return _parse_document(document)
    except _Invalid as invalid:
        return invalid.error


def _parse_document(document: dict[str, object]) -> Profile:
    _check_keys(document, _TOP_KEYS, "")
    name = _require_str(document, "name", "name")
    enabled = _optional_bool(document, "enabled", "enabled", default=False)
    hold_ms = _parse_chord(_optional_table(document, "chord"))
    thresholds = _parse_thresholds(_optional_table(document, "trigger"))
    swaps = _parse_swaps(document)
    speed = _parse_speed(_optional_table(document, "speed"))
    booster = _parse_booster(_optional_table(document, "booster"))
    return Profile(
        name=name,
        enabled=enabled,
        hold_ms=hold_ms,
        thresholds=thresholds,
        swaps=swaps,
        speed=speed,
        booster=booster,
    )


def _parse_chord(table: dict[str, object] | None) -> int:
    if table is None:
        return DEFAULT_HOLD_MS
    _check_keys(table, _CHORD_KEYS, "chord.")
    value = table.get("hold_ms", DEFAULT_HOLD_MS)
    if not isinstance(value, int) or isinstance(value, bool):
        raise _Invalid(WrongType("chord.hold_ms", "integer"))
    if not HOLD_MS_MIN <= value <= HOLD_MS_MAX:
        raise _Invalid(OutOfRange("chord.hold_ms"))
    return value


def _parse_thresholds(table: dict[str, object] | None) -> TriggerThresholds:
    if table is None:
        return DEFAULT_THRESHOLDS
    _check_keys(table, _TRIGGER_KEYS, "trigger.")
    press = _number(table, "press", DEFAULT_THRESHOLDS.press, "trigger.press")
    release = _number(table, "release", DEFAULT_THRESHOLDS.release, "trigger.release")
    if not 0 < press <= 1:
        raise _Invalid(OutOfRange("trigger.press"))
    if not 0 < release < press:
        raise _Invalid(OutOfRange("trigger.release"))
    return TriggerThresholds(press=press, release=release)


def _parse_speed(table: dict[str, object] | None) -> SpeedSettings:
    if table is None:
        return DEFAULT_SPEED
    _check_keys(table, _SPEED_KEYS, "speed.")
    enabled = _optional_bool(table, "enabled", "speed.enabled", default=DEFAULT_SPEED.enabled)
    left = _parse_stick_speed(_optional_table(table, "left_stick", "speed."), "speed.left_stick")
    right = _parse_stick_speed(_optional_table(table, "right_stick", "speed."), "speed.right_stick")
    return SpeedSettings(enabled=enabled, left=left, right=right)


def _parse_stick_speed(table: dict[str, object] | None, path: str) -> StickSpeed:
    if table is None:
        return NEUTRAL_SPEED
    _check_keys(table, _STICK_SPEED_KEYS, f"{path}.")
    factor = _number(table, "factor", NEUTRAL_SPEED.factor, f"{path}.factor")
    deadzone = _number(table, "deadzone", NEUTRAL_SPEED.deadzone, f"{path}.deadzone")
    if not FACTOR_MIN <= factor <= FACTOR_MAX:
        raise _Invalid(OutOfRange(f"{path}.factor"))
    speed = StickSpeed(factor=factor, deadzone=deadzone)
    if not valid_stick_speed(speed):
        raise _Invalid(OutOfRange(f"{path}.deadzone"))
    return speed


def _parse_booster(table: dict[str, object] | None) -> BoosterSettings:
    if table is None:
        return DEFAULT_BOOSTER
    _check_keys(table, _BOOSTER_KEYS, "booster.")
    enabled = _optional_bool(table, "enabled", "booster.enabled", default=DEFAULT_BOOSTER.enabled)
    lt = _parse_full_at(_optional_table(table, "lt", "booster."), "booster.lt", DEFAULT_BOOSTER.lt)
    rt = _parse_full_at(_optional_table(table, "rt", "booster."), "booster.rt", DEFAULT_BOOSTER.rt)
    return BoosterSettings(enabled=enabled, lt=lt, rt=rt)


def _parse_full_at(table: dict[str, object] | None, path: str, default: float) -> float:
    if table is None:
        return default
    _check_keys(table, _TRIGGER_BOOST_KEYS, f"{path}.")
    value = _number(table, "full_at", default, f"{path}.full_at")
    if not valid_full_at(value):
        raise _Invalid(OutOfRange(f"{path}.full_at"))
    return value


def _parse_swaps(document: dict[str, object]) -> tuple[SwapEntry, ...]:
    if "swaps" not in document:
        raise _Invalid(MissingKey("swaps"))
    items = document["swaps"]
    if not isinstance(items, list):
        raise _Invalid(WrongType("swaps", "array of tables"))
    raw_items: list[object] = list(items)
    if len(raw_items) > MAX_SWAPS:
        raise _Invalid(OutOfRange("swaps"))
    entries: list[SwapEntry] = []
    for index, item in enumerate(raw_items):
        path = f"swaps[{index}]"
        table = _as_table(item)
        if table is None:
            raise _Invalid(WrongType(path, "table"))
        entries.append(_parse_swap(table, path))
    _check_labels(entries)
    _check_active_overlap(entries)
    return tuple(entries)


def _parse_swap(table: dict[str, object], path: str) -> SwapEntry:
    _check_keys(table, _SWAP_KEYS, f"{path}.")
    label = _require_str(table, "label", f"{path}.label")
    swap: Swap
    if "as_button" in table:
        if "pair" in table:
            raise _Invalid(MixedSwap(path))
        swap = _parse_as_button(table, path)
    else:
        if "threshold" in table:
            raise _Invalid(UnknownKey(f"{path}.threshold"))
        swap = _parse_pair(table, f"{path}.pair")
    enabled = _optional_bool(table, "enabled", f"{path}.enabled", default=False)
    return SwapEntry(label=label, swap=swap, enabled=enabled)


def _parse_pair(table: dict[str, object], path: str) -> Swap:
    if "pair" not in table:
        raise _Invalid(MissingKey(path))
    value = table["pair"]
    if not isinstance(value, list):
        raise _Invalid(WrongType(path, "array"))
    items: list[object] = list(value)
    if len(items) != 2:
        raise _Invalid(InvalidPair(path))
    first = _control(items[0], f"{path}[0]")
    second = _control(items[1], f"{path}[1]")
    if first == second:
        raise _Invalid(SelfSwap(path))
    swap = make_swap(first, second)
    if swap is None:
        raise _Invalid(InvalidPair(path))
    return swap


def _parse_as_button(table: dict[str, object], path: str) -> TriggerAsButton:
    value = table["as_button"]
    if not isinstance(value, str) or value not in Trigger:
        raise _Invalid(WrongType(f"{path}.as_button", '"lt" or "rt"'))
    threshold = _number(table, "threshold", DEFAULT_THRESHOLD, f"{path}.threshold")
    if not valid_threshold(threshold):
        raise _Invalid(OutOfRange(f"{path}.threshold"))
    return TriggerAsButton(Trigger(value), threshold)


def _control(value: object, path: str) -> SwapControl:
    if not isinstance(value, str):
        raise _Invalid(WrongType(path, "string"))
    for kind in (Button, Trigger, Stick):
        if value in kind:
            return kind(value)
    raise _Invalid(UnknownControl(path, value))


def _check_labels(entries: list[SwapEntry]) -> None:
    seen: set[str] = set()
    for index, swap_entry in enumerate(entries):
        if swap_entry.label in seen:
            raise _Invalid(DuplicateLabel(f"swaps[{index}].label", swap_entry.label))
        seen.add(swap_entry.label)


def _check_active_overlap(entries: list[SwapEntry]) -> None:
    for index, swap_entry in enumerate(entries):
        if not swap_entry.enabled:
            continue
        controls = swap_controls(swap_entry.swap)
        for other in range(index):
            earlier = entries[other]
            if earlier.enabled and controls & swap_controls(earlier.swap):
                raise _Invalid(ActiveOverlap(f"swaps[{index}]", other=f"swaps[{other}]"))


def _check_keys(table: dict[str, object], allowed: frozenset[str], prefix: str) -> None:
    for key in table:
        if key not in allowed:
            raise _Invalid(UnknownKey(f"{prefix}{key}"))


def _as_table(value: object) -> dict[str, object] | None:
    if not isinstance(value, dict):
        return None
    return {str(key): item for key, item in value.items()}


def _optional_table(
    document: dict[str, object], key: str, prefix: str = ""
) -> dict[str, object] | None:
    if key not in document:
        return None
    table = _as_table(document[key])
    if table is None:
        raise _Invalid(WrongType(f"{prefix}{key}", "table"))
    return table


def _require_str(table: dict[str, object], key: str, path: str) -> str:
    if key not in table:
        raise _Invalid(MissingKey(path))
    value = table[key]
    if not isinstance(value, str):
        raise _Invalid(WrongType(path, "string"))
    return value


def _optional_bool(table: dict[str, object], key: str, path: str, *, default: bool) -> bool:
    value = table.get(key, default)
    if not isinstance(value, bool):
        raise _Invalid(WrongType(path, "boolean"))
    return value


def _number(table: dict[str, object], key: str, default: float, path: str) -> float:
    value = table.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _Invalid(WrongType(path, "number"))
    return float(value)
