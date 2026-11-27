"""Stick speed written into profile text, keeping comments and the rest of the text (tomlkit)."""

from collections.abc import MutableMapping

import tomlkit

from controller_layout_swapper.profile import Profile, ProfileError, SpeedSettings, parse_profile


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
    result = tomlkit.dumps(document)
    edited = parse_profile(result)
    if not isinstance(edited, Profile):
        return edited
    return result


def _table(parent: MutableMapping[str, object], key: str) -> MutableMapping[str, object]:
    """Return the table ``key`` of ``parent``, added when missing."""
    if key not in parent:
        parent[key] = tomlkit.table()
    child = parent[key]
    # parse_profile has checked that "speed" and its stick keys are tables.
    if not isinstance(child, MutableMapping):
        raise TypeError(f"{key} is not a table")
    return child
