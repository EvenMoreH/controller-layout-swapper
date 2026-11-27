"""In-memory implementations of the session boundaries that record calls."""

from collections.abc import Sequence

from controller_layout_swapper.app import Saved
from controller_layout_swapper.device import Disconnected
from controller_layout_swapper.events import PadEvent
from controller_layout_swapper.profile import Profile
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

    def master_changed(self, enabled: bool, profile_name: str) -> str | None:
        self.calls.append((enabled, profile_name))
        return self.result

    def close(self) -> None:
        pass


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


class FakeReloader:
    """Returns queued reload results, in order."""

    def __init__(self) -> None:
        self.results: list[Profile | str] = []
        self.calls = 0

    def __call__(self) -> Profile | str:
        self.calls += 1
        return self.results.pop(0)


class FakeSaver:
    """Records the profile states it gets and returns queued save results, in order."""

    def __init__(self) -> None:
        self.results: list[Saved | str] = []
        self.calls: list[ProfileState] = []

    def __call__(self, state: ProfileState) -> Saved | str:
        self.calls.append(state)
        return self.results.pop(0)
