"""Tool state written into profile text, keeping comments and the rest of the text (tomlkit)."""

from collections.abc import MutableMapping
from dataclasses import dataclass
from itertools import pairwise

import tomlkit
from tomlkit.items import AoT, Array

from controller_layout_swapper.profile import (
    BoosterSettings,
    Profile,
    ProfileError,
    SpeedSettings,
    Swap,
    TriggerAsButton,
    parse_profile,
)
from controller_layout_swapper.swaps import pair_names


@dataclass(frozen=True, slots=True)
class SwapState:
    """A swap of the tool: its label, pair and toggle, and where it is in the profile file."""

    label: str
    swap: Swap
    enabled: bool
    origin: int | None
    """Index of the swap in ``ProfileState.base``; ``None`` for a swap added in the TUI."""


@dataclass(frozen=True, slots=True)
class ProfileState:
    """The state of the tool that the profile file stores."""

    on_load: bool
    """The on-load flag: the master switch state when the profile is loaded."""
    base: tuple[str, ...]
    """The swap labels of the profile file the state comes from, in file order."""
    swaps: tuple[SwapState, ...]
    """The swaps from the file in file order, then the added ones."""
    speed: SpeedSettings
    booster: BoosterSettings


def saved_state(profile: Profile) -> ProfileState:
    """The state that the file of ``profile`` stores."""
    return ProfileState(
        on_load=profile.enabled,
        base=tuple(entry.label for entry in profile.swaps),
        swaps=tuple(
            SwapState(entry.label, entry.swap, entry.enabled, index)
            for index, entry in enumerate(profile.swaps)
        ),
        speed=profile.speed,
        booster=profile.booster,
    )


@dataclass(frozen=True, slots=True)
class SwapsDiffer:
    """The swap labels of the profile text differ from the labels of the state."""


type EditError = ProfileError | SwapsDiffer


def with_state(text: str, state: ProfileState) -> str | EditError:
    """Return ``text`` with the on-load flag, swaps, stick speed and booster of ``state``."""
    switched = with_swaps(text, state.on_load, state.base, state.swaps)
    if not isinstance(switched, str):
        return switched
    sped = with_speed(switched, state.speed)
    if not isinstance(sped, str):
        return sped
    return with_booster(sped, state.booster)


def with_name(text: str, name: str) -> str | ProfileError:
    """Return ``text`` with ``name`` as its ``name`` key, or the error of ``text``."""
    current = parse_profile(text)
    if not isinstance(current, Profile):
        return current
    document = tomlkit.parse(text)
    document["name"] = name
    return _checked(tomlkit.dumps(document))


def with_swaps(
    text: str, on_load: bool, base: tuple[str, ...], swaps: tuple[SwapState, ...]
) -> str | EditError:
    """Return ``text`` with ``on_load`` as top-level ``enabled`` and the swap list ``swaps``.

    The swap labels of ``text`` must be ``base``. Raises ``ValueError`` when the origins of ``swaps`` are not
    increasing indices of ``base``, followed by the added swaps.
    """
    _check_origins(len(base), swaps)
    current = parse_profile(text)
    if not isinstance(current, Profile):
        return current
    if tuple(entry.label for entry in current.swaps) != base:
        return SwapsDiffer()
    document = tomlkit.parse(text)
    document["enabled"] = on_load
    entries = document["swaps"]
    # parse_profile has checked that "swaps" is an array of tables.
    if not isinstance(entries, AoT | Array):
        raise TypeError("swaps is not an array")
    ends_with_empty_line = isinstance(entries, AoT) and _ends_with_empty_line(entries)
    kept = {swap.origin: swap for swap in swaps if swap.origin is not None}
    for index in reversed(range(len(entries))):
        swap = kept.get(index)
        if swap is None:
            del entries[index]
            continue
        entry = entries[index]
        if not isinstance(entry, MutableMapping):
            raise TypeError("a swap is not a table")
        if entry["label"] != swap.label:
            entry["label"] = swap.label
        entry["enabled"] = swap.enabled
        if isinstance(swap.swap, TriggerAsButton) and swap.swap != current.swaps[index].swap:
            entry["threshold"] = swap.swap.threshold
    for swap in swaps:
        if swap.origin is None:
            _append(entries, swap, ends_with_empty_line)
    return _checked(tomlkit.dumps(document))


def _check_origins(count: int, swaps: tuple[SwapState, ...]) -> None:
    """Raise ``ValueError`` unless the origins are increasing indices below ``count``, then ``None``."""
    origins = [swap.origin for swap in swaps]
    from_file = [origin for origin in origins if origin is not None]
    if (
        origins[: len(from_file)] != from_file
        or any(origin < 0 or origin >= count for origin in from_file)
        or any(first >= second for first, second in pairwise(from_file))
    ):
        raise ValueError(f"swap origins {origins} do not follow {count} swaps of the file")


def _ends_with_empty_line(entries: AoT) -> bool:
    """Whether the last ``[[swaps]]`` table of ``entries`` ends with an empty line."""
    return bool(entries.body) and entries.body[-1].as_string().endswith("\n\n")


def _append(entries: AoT | Array, swap: SwapState, ends_with_empty_line: bool) -> None:
    """Append ``swap`` to ``entries``: a ``[[swaps]]`` table, or an inline table in an array."""
    items = _swap_items(swap)
    if isinstance(entries, Array):
        inline = tomlkit.inline_table()
        inline.update(items)
        entries.append(inline)
        return
    if entries.body and not _ends_with_empty_line(entries):
        entries.body[-1].add(tomlkit.nl())
    table = tomlkit.table()
    table.update(items)
    if ends_with_empty_line:
        table.add(tomlkit.nl())
    entries.append(table)


def _swap_items(swap: SwapState) -> dict[str, object]:
    """The keys of an added swap in the profile file, in file order."""
    match swap.swap:
        case TriggerAsButton(trigger=trigger, threshold=threshold):
            return {
                "label": swap.label,
                "as_button": str(trigger),
                "threshold": threshold,
                "enabled": swap.enabled,
            }
        case pair:
            first, second = pair_names(pair)
            return {"label": swap.label, "pair": [first, second], "enabled": swap.enabled}


def with_speed(text: str, speed: SpeedSettings) -> str | ProfileError:
    """Return ``text`` with ``speed`` as its ``[speed]`` values, or the error of ``text``.

    ``text`` must parse as a valid profile. Other keys, comments and the order stay. The result is
    checked with ``parse_profile``; its error is returned when ``speed`` is out of range.
    """
    current = parse_profile(text)
    if not isinstance(current, Profile):
        return current
    document = tomlkit.parse(text)
    table = _table(document, "speed")
    table["enabled"] = speed.enabled
    for key, stick in (("left_stick", speed.left), ("right_stick", speed.right)):
        stick_table = _table(table, key)
        stick_table["factor"] = stick.factor
        stick_table["deadzone"] = stick.deadzone
    return _checked(tomlkit.dumps(document))


def with_booster(text: str, booster: BoosterSettings) -> str | ProfileError:
    """Return ``text`` with ``booster`` as its ``[booster]`` values, or the error of ``text``.

    ``text`` must parse as a valid profile. Other keys, comments and the order stay. The result is
    checked with ``parse_profile``; its error is returned when ``booster`` is out of range.
    """
    current = parse_profile(text)
    if not isinstance(current, Profile):
        return current
    document = tomlkit.parse(text)
    table = _table(document, "booster")
    table["enabled"] = booster.enabled
    for key, value in (("lt", booster.lt), ("rt", booster.rt)):
        _table(table, key)["full_at"] = value
    return _checked(tomlkit.dumps(document))


def _checked(text: str) -> str | ProfileError:
    """Return ``text``, or its error when it is not a valid profile."""
    result = parse_profile(text)
    return text if isinstance(result, Profile) else result


def _table(parent: MutableMapping[str, object], key: str) -> MutableMapping[str, object]:
    """Return the table ``key`` of ``parent``, added when missing."""
    if key not in parent:
        parent[key] = tomlkit.table()
    child = parent[key]
    # parse_profile has checked that "speed", "booster" and their keys are tables.
    if not isinstance(child, MutableMapping):
        raise TypeError(f"{key} is not a table")
    return child
