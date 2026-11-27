"""Tool state written into profile text, keeping comments and the rest of the text (tomlkit)."""

from collections.abc import MutableMapping
from dataclasses import dataclass

import tomlkit

from controller_layout_swapper.profile import Profile, ProfileError, SpeedSettings, parse_profile


@dataclass(frozen=True, slots=True)
class ProfileState:
    """The state of the tool that the profile file stores."""

    on_load: bool
    """The on-load flag: the master switch state when the profile is loaded."""
    swaps: tuple[tuple[str, bool], ...]
    """(label, enabled) of each swap, in profile order."""
    speed: SpeedSettings


@dataclass(frozen=True, slots=True)
class SwapsDiffer:
    """The swap labels of the profile text differ from the labels of the state."""


type EditError = ProfileError | SwapsDiffer


def with_state(text: str, state: ProfileState) -> str | EditError:
    """Return ``text`` with the master switch, swap toggles and stick speed of ``state``."""
    switched = with_switches(text, state.on_load, state.swaps)
    if not isinstance(switched, str):
        return switched
    return with_speed(switched, state.speed)


def with_name(text: str, name: str) -> str | ProfileError:
    """Return ``text`` with ``name`` as its ``name`` key, or the error of ``text``."""
    current = parse_profile(text)
    if not isinstance(current, Profile):
        return current
    document = tomlkit.parse(text)
    document["name"] = name
    return _checked(tomlkit.dumps(document))


def with_switches(text: str, master: bool, swaps: tuple[tuple[str, bool], ...]) -> str | EditError:
    """Return ``text`` with ``master`` as top-level ``enabled`` and the toggles of ``swaps``.

    The labels of ``swaps`` must be the swap labels of ``text``, in the same order.
    """
    current = parse_profile(text)
    if not isinstance(current, Profile):
        return current
    if tuple(entry.label for entry in current.swaps) != tuple(label for label, _ in swaps):
        return SwapsDiffer()
    document = tomlkit.parse(text)
    document["enabled"] = master
    if swaps:
        entries = document["swaps"]
        # parse_profile has checked that "swaps" is an array of tables.
        if not isinstance(entries, list):
            raise TypeError("swaps is not an array")
        for entry, (_, enabled) in zip(entries, swaps, strict=True):
            if not isinstance(entry, MutableMapping):
                raise TypeError("a swap is not a table")
            entry["enabled"] = enabled
    return _checked(tomlkit.dumps(document))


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


def _checked(text: str) -> str | ProfileError:
    """Return ``text``, or its error when it is not a valid profile."""
    result = parse_profile(text)
    return text if isinstance(result, Profile) else result


def _table(parent: MutableMapping[str, object], key: str) -> MutableMapping[str, object]:
    """Return the table ``key`` of ``parent``, added when missing."""
    if key not in parent:
        parent[key] = tomlkit.table()
    child = parent[key]
    # parse_profile has checked that "speed" and its stick keys are tables.
    if not isinstance(child, MutableMapping):
        raise TypeError(f"{key} is not a table")
    return child
