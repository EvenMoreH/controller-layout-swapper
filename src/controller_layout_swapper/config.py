"""Profile file location, loading and error messages."""

import os
import shutil
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import assert_never

from controller_layout_swapper.controls import Button, Stick, Trigger
from controller_layout_swapper.profile import (
    DEFAULT_PROFILE_TEXT,
    FACTOR_MAX,
    FACTOR_MIN,
    HOLD_MS_MAX,
    HOLD_MS_MIN,
    MAX_SWAPS,
    ActiveOverlap,
    DuplicateLabel,
    InvalidPair,
    MissingKey,
    OutOfRange,
    Profile,
    ProfileError,
    SelfSwap,
    TomlSyntaxError,
    UnknownControl,
    UnknownKey,
    WrongType,
    parse_profile,
)
from controller_layout_swapper.profile_edit import ProfileState, SwapsDiffer, with_state

APP_DIR = "controller-layout-swapper"
PROFILE_FILE = "profile.toml"


@dataclass(frozen=True, slots=True)
class ProfileNotFound:
    """The profile file named on the command line does not exist."""

    path: Path


@dataclass(frozen=True, slots=True)
class ProfileUnreadable:
    """The profile file or its directory cannot be read or written."""

    path: Path
    reason: str


@dataclass(frozen=True, slots=True)
class ProfileInvalid:
    """The profile file content has a parse error."""

    path: Path
    error: ProfileError


type LoadError = ProfileNotFound | ProfileUnreadable | ProfileInvalid


def default_profile_path(env: Mapping[str, str]) -> Path:
    """Return the default profile path for the environment ``env``.

    ``$XDG_CONFIG_HOME`` is used when set and not empty, otherwise ``$HOME/.config``.
    """
    config_home = env.get("XDG_CONFIG_HOME") or str(
        Path(env.get("HOME") or Path.home()) / ".config"
    )
    return Path(config_home) / APP_DIR / PROFILE_FILE


def load_profile(path: Path, *, create_default: bool) -> Profile | LoadError:
    """Load the profile at ``path``. With ``create_default``, a missing file is created first."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        if not create_default:
            return ProfileNotFound(path)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(DEFAULT_PROFILE_TEXT, encoding="utf-8")
        except OSError as error:
            return ProfileUnreadable(path, os_reason(error))
        text = DEFAULT_PROFILE_TEXT
    except OSError as error:
        return ProfileUnreadable(path, os_reason(error))
    except UnicodeDecodeError:
        return ProfileUnreadable(path, "not UTF-8 text")
    result = parse_profile(text)
    if isinstance(result, Profile):
        return result
    return ProfileInvalid(path, result)


@dataclass(frozen=True, slots=True)
class SwapsChanged:
    """The swap labels in the profile file differ from the loaded profile."""

    path: Path


type SaveError = LoadError | SwapsChanged


def save_state(path: Path, state: ProfileState) -> SaveError | None:
    """Write ``state`` into the profile file at ``path``; return ``None`` after writing.

    The file is changed with ``with_state`` and replaced through a temporary file in its directory. On an
    error the file stays unchanged.
    """
    try:
        target = path.resolve(strict=True)
        text = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ProfileNotFound(path)
    except OSError as error:
        return ProfileUnreadable(path, os_reason(error))
    except UnicodeDecodeError:
        return ProfileUnreadable(path, "not UTF-8 text")
    result = with_state(text, state)
    if isinstance(result, SwapsDiffer):
        return SwapsChanged(path)
    if not isinstance(result, str):
        return ProfileInvalid(path, result)
    try:
        replace_file(target, result)
    except OSError as error:
        return ProfileUnreadable(path, os_reason(error))
    return None


def describe_save_error(error: SaveError) -> str:
    """Return a one-line message for a save error, starting with the file path."""
    if isinstance(error, SwapsChanged):
        return f"{error.path}: swaps differ from the loaded profile"
    return describe_load_error(error)


def replace_file(target: Path, text: str) -> None:
    """Write ``text`` to a temporary file next to ``target`` with its mode, then replace ``target``."""
    descriptor, name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        shutil.copymode(target, temporary)
        temporary.replace(target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


_CONTROL_NAMES = ", ".join(control.value for kind in (Button, Trigger, Stick) for control in kind)

_RANGES = {
    "chord.hold_ms": f"must be {HOLD_MS_MIN} to {HOLD_MS_MAX}",
    "trigger.press": "must be greater than 0 and at most 1",
    "trigger.release": "must be greater than 0 and less than press",
    "swaps": f"at most {MAX_SWAPS} swaps",
    **{
        f"speed.{stick}.{key}": message
        for stick in ("left_stick", "right_stick")
        for key, message in (
            ("factor", f"must be {FACTOR_MIN:g} to {FACTOR_MAX:g}"),
            ("deadzone", "must be at least 0 and less than 1"),
        )
    },
}


def describe_profile_error(error: ProfileError) -> str:
    """Return a one-line message for a profile parse error."""
    match error:
        case TomlSyntaxError(message=message):
            return f"invalid TOML: {message}"
        case MissingKey(path=path):
            return f"{path}: required key is missing"
        case UnknownKey(path=path):
            return f"{path}: unknown key"
        case WrongType(path=path, expected=expected):
            return f"{path}: expected {expected}"
        case UnknownControl(path=path, name=name):
            return f"{path}: unknown control {name!r}; controls: {_CONTROL_NAMES}"
        case InvalidPair(path=path):
            return (
                f"{path}: a pair is two buttons, two triggers, the two sticks,"
                " or a trigger and a button"
            )
        case SelfSwap(path=path):
            return f"{path}: both controls are the same"
        case DuplicateLabel(path=path, label=label):
            return f"{path}: label {label!r} is used by another swap"
        case OutOfRange(path=path):
            return f"{path}: {_RANGES.get(path, 'out of range')}"
        case ActiveOverlap(path=path, other=other):
            return (
                f"{path}: shares a control with enabled swap {other};"
                " only one of them can be enabled"
            )
        case _:
            assert_never(error)


def describe_load_error(error: LoadError) -> str:
    """Return a one-line message for a profile load error, starting with the file path."""
    match error:
        case ProfileNotFound(path=path):
            return f"{path}: file not found"
        case ProfileUnreadable(path=path, reason=reason):
            return f"{path}: {reason}"
        case ProfileInvalid(path=path, error=profile_error):
            return f"{path}: {describe_profile_error(profile_error)}"
        case _:
            assert_never(error)


def os_reason(error: OSError) -> str:
    """Return the OS error text of ``error``."""
    return error.strerror or str(error)
