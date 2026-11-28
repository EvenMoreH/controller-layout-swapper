"""In-memory implementations of the session boundaries that record calls."""

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from controller_layout_swapper.device import Disconnected
from controller_layout_swapper.events import PadEvent
from controller_layout_swapper.profile import Profile
from controller_layout_swapper.profile_dir import BrokenProfileFile, ProfileEntry, ProfileFile
from controller_layout_swapper.profile_edit import ProfileState

type ReadResult = tuple[PadEvent, ...] | Disconnected | OSError


class FakePad:
    """A physical pad whose reads return queued results."""

    def __init__(
        self,
        name: str = "Pad",
        path: str = "/dev/input/event26",
        initial: tuple[PadEvent, ...] | OSError = (),
    ) -> None:
        self._name = name
        self._path = path
        self._initial = initial
        self.pending: list[ReadResult] = []
        self.closed = False

    @property
    def name(self) -> str:
        return self._name

    @property
    def path(self) -> str:
        return self._path

    def fileno(self) -> int:
        return 99

    def read(self) -> tuple[PadEvent, ...] | Disconnected:
        if not self.pending:
            return ()
        result = self.pending.pop(0)
        if isinstance(result, OSError):
            raise result
        return result

    def state(self) -> tuple[PadEvent, ...]:
        if isinstance(self._initial, OSError):
            raise self._initial
        return self._initial

    def close(self) -> None:
        self.closed = True


class RecordingSink:
    def __init__(self) -> None:
        self.writes: list[tuple[PadEvent, ...]] = []

    def write(self, events: Sequence[PadEvent]) -> None:
        self.writes.append(tuple(events))


class RecordingNotifier:
    def __init__(self, result: str | None = None) -> None:
        self.result = result
        self.calls: list[tuple[bool, str]] = []
        self.shown: list[str] = []
        self.closed = 0

    def master_changed(self, enabled: bool, profile_name: str) -> str | None:
        self.calls.append((enabled, profile_name))
        return self.result

    def show(self, text: str) -> str | None:
        self.shown.append(text)
        return self.result

    def close(self) -> None:
        self.closed += 1


class FakeOpener:
    """Opens pads from a table of path → pad or error; entries are used once each."""

    def __init__(self, results: dict[str, list[FakePad | OSError]]) -> None:
        self._results = results
        self.opened: list[str] = []

    def __call__(self, path: str) -> FakePad:
        self.opened.append(path)
        result = self._results[path].pop(0)
        if isinstance(result, OSError):
            raise result
        return result


class FakeFinder:
    def __init__(self, path: str | None) -> None:
        self.path = path
        self.calls = 0

    def __call__(self) -> str | None:
        self.calls += 1
        return self.path


class FakeStore:
    """Profile files in memory; records the calls that change them."""

    def __init__(self, profiles: dict[Path, Profile] | None = None) -> None:
        self.profiles: dict[Path, Profile | str] = dict(profiles or {})
        self.default_path: Path | None = None
        self.saves: list[tuple[Path, ProfileState]] = []
        self.save_errors: list[str] = []
        self.creates: list[tuple[str, Path | None, ProfileState | None]] = []
        self.create_results: list[Path | str] = []
        self.renames: list[tuple[Path, str]] = []
        self.rename_results: list[Path | str] = []
        self.deletes: list[Path] = []
        self.delete_errors: list[str] = []
        self.default_errors: list[str] = []
        self.load_failures: dict[Path, str] = {}

    def entries(self) -> tuple[ProfileEntry, ...]:
        return tuple(
            ProfileFile(path, value.name)
            if isinstance(value, Profile)
            else BrokenProfileFile(path, value)
            for path, value in sorted(self.profiles.items(), key=lambda item: item[0].name)
        )

    def default(self) -> Path | None:
        return self.default_path

    def load(self, path: Path) -> Profile | str:
        if path in self.load_failures:
            return self.load_failures[path]
        return self.profiles.get(path, f"{path}: file not found")

    def save(self, path: Path, state: ProfileState) -> str | None:
        self.saves.append((path, state))
        return self.save_errors.pop(0) if self.save_errors else None

    def create(self, name: str, source: Path | None, state: ProfileState | None) -> Path | str:
        self.creates.append((name, source, state))
        return self.create_results.pop(0)

    def set_default(self, path: Path) -> str | None:
        if self.default_errors:
            return self.default_errors.pop(0)
        self.default_path = path
        return None

    def rename(self, path: Path, name: str) -> Path | str:
        self.renames.append((path, name))
        result = self.rename_results.pop(0)
        if isinstance(result, Path):
            value = self.profiles.pop(path)
            self.profiles[result] = (
                replace(value, name=name) if isinstance(value, Profile) else value
            )
            if self.default_path == path:
                self.default_path = result
        return result

    def delete(self, path: Path) -> str | None:
        self.deletes.append(path)
        if self.delete_errors:
            return self.delete_errors.pop(0)
        del self.profiles[path]
        if self.default_path == path:
            self.default_path = None
        return None
