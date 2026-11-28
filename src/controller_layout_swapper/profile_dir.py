"""Profile directory, settings file and trash (design.md section 10a)."""

import itertools
import re
import shutil
import tomllib
import unicodedata
from collections.abc import Callable, Collection, Iterator, Mapping, MutableMapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import tomlkit

from controller_layout_swapper.config import (
    APP_DIR,
    ProfileInvalid,
    ProfileNotFound,
    ProfileUnreadable,
    SaveError,
    SwapsChanged,
    describe_load_error,
    describe_save_error,
    load_profile,
    os_reason,
    replace_file,
    save_state,
)
from controller_layout_swapper.profile import DEFAULT_PROFILE_TEXT, Profile
from controller_layout_swapper.profile_edit import ProfileState, SwapsDiffer, with_name, with_state
from controller_layout_swapper.windows import (
    DEFAULT_WINDOW_KEY,
    MAX_WINDOWS,
    WINDOWS_KEY,
    WindowPreset,
    WindowPresets,
    find_preset,
    parse_windows,
)

PROFILES_DIR = "profiles"
SETTINGS_FILE = "settings.toml"
LEGACY_PROFILE_FILE = "profile.toml"
DEFAULT_PROFILE_FILE = "one-hand-right.toml"
DEFAULT_KEY = "default_profile"
LAUNCHER_KEY = "launcher"
_FILE_NAME_REASON = f"{DEFAULT_KEY}: must be a file name in {PROFILES_DIR}/"
# Letters that NFKD does not split into an ASCII letter and an accent.
_LETTERS = str.maketrans({"ł": "l", "đ": "d", "ø": "o", "ß": "ss", "æ": "ae", "œ": "oe", "þ": "th"})


@dataclass(frozen=True, slots=True)
class ConfigDir:
    """The configuration directory of the tool."""

    root: Path

    @property
    def profiles(self) -> Path:
        """Directory of the profile files."""
        return self.root / PROFILES_DIR

    @property
    def settings(self) -> Path:
        """The settings file."""
        return self.root / SETTINGS_FILE


@dataclass(frozen=True, slots=True)
class ProfileFile:
    """A profile file that loads."""

    path: Path
    name: str


@dataclass(frozen=True, slots=True)
class BrokenProfileFile:
    """A profile file with a load error."""

    path: Path
    message: str


type ProfileEntry = ProfileFile | BrokenProfileFile


@dataclass(frozen=True, slots=True)
class SettingsInvalid:
    """The settings file cannot be read or has an invalid value."""

    path: Path
    reason: str


def config_dir(env: Mapping[str, str]) -> ConfigDir:
    """Return the configuration directory: ``$XDG_CONFIG_HOME/controller-layout-swapper``.

    ``$HOME/.config`` is used when ``XDG_CONFIG_HOME`` is unset or empty.
    """
    return ConfigDir(config_home(env) / APP_DIR)


def config_home(env: Mapping[str, str]) -> Path:
    """Return ``$XDG_CONFIG_HOME``; ``$HOME/.config`` when it is unset or empty."""
    return Path(env.get("XDG_CONFIG_HOME") or Path(env.get("HOME") or Path.home()) / ".config")


def state_home(env: Mapping[str, str]) -> Path:
    """Return ``$XDG_STATE_HOME``; ``$HOME/.local/state`` when it is unset or empty."""
    return Path(
        env.get("XDG_STATE_HOME") or Path(env.get("HOME") or Path.home()) / ".local" / "state"
    )


def data_home(env: Mapping[str, str]) -> Path:
    """Return ``$XDG_DATA_HOME``; ``$HOME/.local/share`` when it is unset or empty."""
    return Path(
        env.get("XDG_DATA_HOME") or Path(env.get("HOME") or Path.home()) / ".local" / "share"
    )


def trash_dir(env: Mapping[str, str]) -> Path:
    """Return the trash directory: ``$XDG_DATA_HOME/Trash`` (``$HOME/.local/share/Trash``)."""
    return data_home(env) / "Trash"


def prepare_profiles(directory: ConfigDir) -> SaveError | SettingsInvalid | None:
    """Fill an empty profile directory with the earlier profile file or the default profile."""
    profiles = directory.profiles
    try:
        profiles.mkdir(parents=True, exist_ok=True)
        if list_profiles(profiles):
            return None
        legacy = directory.root / LEGACY_PROFILE_FILE
        if legacy.is_file():
            target = profiles / LEGACY_PROFILE_FILE
            legacy.replace(target)
        else:
            target = profiles / DEFAULT_PROFILE_FILE
            _write_new(target, DEFAULT_PROFILE_TEXT)
    except OSError as error:
        return ProfileUnreadable(profiles, os_reason(error))
    current = read_default(directory)
    if isinstance(current, SettingsInvalid):
        return current
    return write_default(directory, target) if current is None else None


def list_profiles(directory: Path) -> tuple[ProfileEntry, ...]:
    """Return the ``*.toml`` files of ``directory`` sorted by file name."""
    try:
        paths = sorted(
            (
                path
                for path in directory.iterdir()
                if path.suffix == ".toml" and not path.name.startswith(".") and path.is_file()
            ),
            key=lambda path: path.name,
        )
    except OSError:
        return ()
    entries: list[ProfileEntry] = []
    for path in paths:
        result = load_profile(path)
        if isinstance(result, Profile):
            entries.append(ProfileFile(path, result.name))
        else:
            entries.append(BrokenProfileFile(path, describe_load_error(result)))
    return tuple(entries)


def read_default(directory: ConfigDir) -> Path | SettingsInvalid | None:
    """Return the default profile path from the settings file, or ``None`` when it is unset."""
    settings = _load_settings(directory.settings)
    if isinstance(settings, SettingsInvalid):
        return settings
    value = settings.values.get(DEFAULT_KEY)
    if value is None:
        return None
    if not isinstance(value, str):
        return SettingsInvalid(directory.settings, f"{DEFAULT_KEY}: expected string")
    if value in ("", ".", "..") or Path(value).name != value:
        return SettingsInvalid(directory.settings, _FILE_NAME_REASON)
    return directory.profiles / value


def write_default(directory: ConfigDir, profile: Path | None) -> SaveError | SettingsInvalid | None:
    """Set the default profile in the settings file; ``None`` removes it."""
    current = read_default(directory)
    if isinstance(current, SettingsInvalid):
        return current
    return _write_setting(directory, DEFAULT_KEY, None if profile is None else profile.name)


def read_launcher(directory: ConfigDir) -> bool | SettingsInvalid:
    """Return whether the menu entry is on: the ``launcher`` key, ``True`` when it is missing."""
    settings = _load_settings(directory.settings)
    if isinstance(settings, SettingsInvalid):
        return settings
    value = settings.values.get(LAUNCHER_KEY, True)
    if not isinstance(value, bool):
        return SettingsInvalid(directory.settings, f"{LAUNCHER_KEY}: expected boolean")
    return value


def write_launcher(
    directory: ConfigDir, *, enabled: bool
) -> ProfileUnreadable | SettingsInvalid | None:
    """Set the ``launcher`` key; the settings file and its directory are created when missing."""
    return _write_setting(directory, LAUNCHER_KEY, enabled)


@dataclass(frozen=True, slots=True)
class TooManyWindows:
    """A new preset would be the tenth."""


def read_windows(directory: ConfigDir) -> WindowPresets | SettingsInvalid:
    """Return the window presets and ``default_window`` of the settings file (design.md section 14d)."""
    settings = _load_settings(directory.settings)
    if isinstance(settings, SettingsInvalid):
        return settings
    presets = parse_windows(settings.values)
    if isinstance(presets, str):
        return SettingsInvalid(directory.settings, presets)
    return presets


def write_window(
    directory: ConfigDir, preset: WindowPreset, *, default: bool
) -> ProfileUnreadable | SettingsInvalid | TooManyWindows | None:
    """Write ``preset`` as ``[windows."<name>"]``, keeping other content; no ``font`` key without a family.

    ``default`` sets ``default_window`` to the preset; without it, ``default_window`` is removed when it
    names the preset. The configuration directory and the file are created when missing.
    """
    settings = _load_settings(directory.settings)
    if isinstance(settings, SettingsInvalid):
        return settings
    presets = parse_windows(settings.values)
    if isinstance(presets, str):
        return SettingsInvalid(directory.settings, presets)
    if find_preset(presets, preset.name) is None and len(presets.presets) >= MAX_WINDOWS:
        return TooManyWindows()
    document = tomlkit.parse(settings.text)
    if WINDOWS_KEY not in document:
        document[WINDOWS_KEY] = tomlkit.table(is_super_table=True)
    windows = document[WINDOWS_KEY]
    # parse_windows has checked that "windows" and every preset are tables.
    if not isinstance(windows, MutableMapping):
        raise TypeError("windows is not a table")
    if preset.name not in windows:
        windows[preset.name] = tomlkit.table()
    table = windows[preset.name]
    if not isinstance(table, MutableMapping):
        raise TypeError("a window preset is not a table")
    if preset.font is None:
        table.pop("font", None)
    else:
        table["font"] = preset.font
    table["font_size"] = preset.font_size
    table["columns"] = preset.columns
    table["rows"] = preset.rows
    if default:
        document[DEFAULT_WINDOW_KEY] = preset.name
    elif presets.default == preset.name:
        del document[DEFAULT_WINDOW_KEY]
    return _write_document(directory, tomlkit.dumps(document))


def describe_settings_error(error: SettingsInvalid) -> str:
    """Return a one-line message for a settings error, starting with the file path."""
    return f"{error.path}: {error.reason}"


def profile_slug(name: str) -> str:
    """Return the file name stem for a profile named ``name``."""
    decomposed = unicodedata.normalize("NFKD", name.lower().translate(_LETTERS))
    letters = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", "-", letters).strip("-") or "profile"


def profile_file_name(name: str, taken: Collection[str], current: str | None) -> str:
    """The file name a profile named ``name`` gets: the first candidate that is ``current`` or not ``taken``."""
    return next(
        file
        for file in _candidate_names(profile_slug(name))
        if file == current or file not in taken
    )


def create_profile(directory: Path, name: str, text: str) -> Path | SaveError:
    """Write ``text`` to a new file named after ``name`` in ``directory``; never overwrites."""
    for path in _candidates(directory, profile_slug(name)):
        try:
            _write_new(path, text)
        except FileExistsError:
            continue
        except OSError as error:
            return ProfileUnreadable(path, os_reason(error))
        return path
    raise AssertionError("unreachable: the candidates do not end")


def rename_profile(path: Path, name: str) -> Path | SaveError:
    """Write ``name`` into the profile file and move it to the file name of ``name``."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ProfileNotFound(path)
    except OSError as error:
        return ProfileUnreadable(path, os_reason(error))
    except UnicodeDecodeError:
        return ProfileUnreadable(path, "not UTF-8 text")
    renamed = with_name(text, name)
    if not isinstance(renamed, str):
        return ProfileInvalid(path, renamed)
    for candidate in _candidates(path.parent, profile_slug(name)):
        try:
            if candidate == path:
                replace_file(path, renamed)
                return path
            _write_new(candidate, renamed)
        except FileExistsError:
            continue
        except OSError as error:
            return ProfileUnreadable(path, os_reason(error))
        try:
            path.unlink()
        except OSError as error:
            candidate.unlink(missing_ok=True)
            return ProfileUnreadable(path, os_reason(error))
        return candidate
    raise AssertionError("unreachable: the candidates do not end")


def trash_profile(path: Path, trash: Path, now: datetime) -> SaveError | None:
    """Move the file at ``path`` into the trash directory ``trash``."""
    if not path.is_file():
        return ProfileNotFound(path)
    files, info = trash / "files", trash / "info"
    entry = (
        "[Trash Info]\n"
        f"Path={quote(str(path.resolve()))}\n"
        f"DeletionDate={now.strftime('%Y-%m-%dT%H:%M:%S')}\n"
    )
    try:
        files.mkdir(parents=True, exist_ok=True)
        info.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        return ProfileUnreadable(path, os_reason(error))
    for number in itertools.count(1):
        name = path.name if number == 1 else f"{path.stem}.{number}{path.suffix}"
        info_path = info / f"{name}.trashinfo"
        try:
            _write_new(info_path, entry)
        except FileExistsError:
            continue
        except OSError as error:
            return ProfileUnreadable(path, os_reason(error))
        target = files / name
        if target.exists():
            info_path.unlink()
            continue
        try:
            shutil.move(path, target)
        except OSError as error:
            info_path.unlink(missing_ok=True)
            return ProfileUnreadable(path, os_reason(error))
        return None
    raise AssertionError("unreachable: the names do not end")


class FileProfileStore:
    """Profiles in a configuration directory."""

    def __init__(self, directory: ConfigDir, trash: Path, clock: Callable[[], datetime]) -> None:
        self._directory = directory
        self._trash = trash
        self._clock = clock

    def entries(self) -> tuple[ProfileEntry, ...]:
        """The profile files."""
        return list_profiles(self._directory.profiles)

    def default(self) -> Path | None:
        """The default profile path; ``None`` when unset or the settings file has an error."""
        result = read_default(self._directory)
        return None if isinstance(result, SettingsInvalid) else result

    def load(self, path: Path) -> Profile | str:
        """The profile at ``path``, or the load error message."""
        result = load_profile(path)
        return result if isinstance(result, Profile) else describe_load_error(result)

    def save(self, path: Path, state: ProfileState) -> str | None:
        """Write ``state`` into the profile at ``path``; the error message, or ``None``."""
        error = save_state(path, state)
        return None if error is None else describe_save_error(error)

    def create(self, name: str, source: Path | None, state: ProfileState | None) -> Path | str:
        """Create a profile named ``name``: a copy of ``source`` with ``state`` applied.

        Without ``source``, the default profile text with the new name; ``state`` is not used.
        """
        if source is None:
            text: str | SaveError = DEFAULT_PROFILE_TEXT
            origin = self._directory.profiles
        else:
            text = _copy_text(source, state)
            origin = source
        if not isinstance(text, str):
            return describe_save_error(text)
        named = with_name(text, name)
        if not isinstance(named, str):
            return describe_save_error(ProfileInvalid(origin, named))
        created = create_profile(self._directory.profiles, name, named)
        return created if isinstance(created, Path) else describe_save_error(created)

    def set_default(self, path: Path) -> str | None:
        """Make ``path`` the default profile; the error message, or ``None``."""
        return self._write_default(path)

    def rename(self, path: Path, name: str) -> Path | str:
        """Rename the profile at ``path``; the new path, or the error message."""
        renamed = rename_profile(path, name)
        if not isinstance(renamed, Path):
            return describe_save_error(renamed)
        if self.default() == path:
            error = self._write_default(renamed)
            if error is not None:
                return error
        return renamed

    def delete(self, path: Path) -> str | None:
        """Move the profile at ``path`` to the trash; the error message, or ``None``."""
        was_default = self.default() == path
        error = trash_profile(path, self._trash, self._clock())
        if error is not None:
            return describe_save_error(error)
        return self._write_default(None) if was_default else None

    def _write_default(self, path: Path | None) -> str | None:
        error = write_default(self._directory, path)
        if error is None:
            return None
        if isinstance(error, SettingsInvalid):
            return describe_settings_error(error)
        return describe_save_error(error)


def _candidates(directory: Path, stem: str) -> Iterator[Path]:
    """``<stem>.toml``, then ``<stem>-2.toml``, ``<stem>-3.toml``, … in ``directory``."""
    return (directory / file for file in _candidate_names(stem))


def _candidate_names(stem: str) -> Iterator[str]:
    """``<stem>.toml``, then ``<stem>-2.toml``, ``<stem>-3.toml``, …"""
    yield f"{stem}.toml"
    for number in itertools.count(2):
        yield f"{stem}-{number}.toml"


def _write_new(path: Path, text: str) -> None:
    """Create the file ``path`` with ``text``; ``FileExistsError`` when it exists."""
    with path.open("x", encoding="utf-8") as file:
        file.write(text)


@dataclass(frozen=True, slots=True)
class _Settings:
    """The text of the settings file and its parsed values."""

    text: str
    values: Mapping[str, object]


def _load_settings(path: Path) -> _Settings | SettingsInvalid:
    """The settings text and values; empty when the file does not exist."""
    text = _read_settings(path)
    if isinstance(text, SettingsInvalid):
        return text
    try:
        values = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        return SettingsInvalid(path, f"invalid TOML: {error}")
    return _Settings(text, values)


def _write_setting(
    directory: ConfigDir, key: str, value: str | bool | None
) -> ProfileUnreadable | SettingsInvalid | None:
    """Set ``key`` in the settings file, keeping other content; ``None`` removes it.

    The configuration directory and the file are created when missing.
    """
    settings = _load_settings(directory.settings)
    if isinstance(settings, SettingsInvalid):
        return settings
    document = tomlkit.parse(settings.text)
    if value is None:
        document.pop(key, None)
    else:
        document[key] = value
    return _write_document(directory, tomlkit.dumps(document))


def _write_document(directory: ConfigDir, text: str) -> ProfileUnreadable | None:
    """Write ``text`` into the settings file; the directory and the file are created when missing."""
    try:
        directory.root.mkdir(parents=True, exist_ok=True)
        if directory.settings.exists():
            replace_file(directory.settings, text)
        else:
            _write_new(directory.settings, text)
    except OSError as error:
        return ProfileUnreadable(directory.settings, os_reason(error))
    return None


def _read_settings(path: Path) -> str | SettingsInvalid:
    """The settings text; empty when the file does not exist."""
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    except OSError as error:
        return SettingsInvalid(path, os_reason(error))
    except UnicodeDecodeError:
        return SettingsInvalid(path, "not UTF-8 text")


def _copy_text(source: Path, state: ProfileState | None) -> str | SaveError:
    """The text of ``source`` with ``state`` applied when given."""
    try:
        text = source.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ProfileNotFound(source)
    except OSError as error:
        return ProfileUnreadable(source, os_reason(error))
    except UnicodeDecodeError:
        return ProfileUnreadable(source, "not UTF-8 text")
    if state is None:
        return text
    changed = with_state(text, state)
    if isinstance(changed, SwapsDiffer):
        return SwapsChanged(source)
    if not isinstance(changed, str):
        return ProfileInvalid(source, changed)
    return changed
