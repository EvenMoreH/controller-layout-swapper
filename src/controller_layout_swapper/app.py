"""Session: connects the physical pad, the engine, the virtual pad and the notifier."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Protocol, assert_never

from controller_layout_swapper.controls import Stick, Trigger
from controller_layout_swapper.device import Disconnected
from controller_layout_swapper.engine import Engine, MasterChanged, Step
from controller_layout_swapper.events import PadEvent
from controller_layout_swapper.notify import Notifier
from controller_layout_swapper.profile import (
    DEFAULT_HOLD_MS,
    DEFAULT_SPEED,
    DEFAULT_THRESHOLDS,
    MAX_SWAPS,
    BoosterSettings,
    Profile,
    SpeedSettings,
    StickSpeed,
    Swap,
    SwapControl,
    SwapEntry,
    TriggerAsButton,
    full_at,
    stick_speed,
    valid_full_at,
    valid_stick_speed,
    valid_threshold,
)
from controller_layout_swapper.profile_dir import (
    BrokenProfileFile,
    ProfileEntry,
    ProfileFile,
    TooManyWindows,
    profile_file_name,
)
from controller_layout_swapper.profile_edit import ProfileState, SwapState, saved_state
from controller_layout_swapper.swaps import (
    LABEL_LIMIT,
    LabelEmpty,
    LabelTaken,
    Partner,
    auto_label,
    check_label,
    control_name,
    first_controls,
    new_swap,
    pair_text,
    partner_name,
    partners,
    percent,
)
from controller_layout_swapper.update import Installation, OtherInstall, UvTool
from controller_layout_swapper.windows import (
    FONT_SIZES,
    MAX_WINDOWS,
    WINDOW_NAME_LIMIT,
    CellSize,
    Font,
    WindowPreset,
    estimate_font_size,
)

RECONNECT_MS = 1000
SPEED_STEP = 0.05
DEADZONE_STEP = 0.05
FULL_AT_STEP = 0.05
THRESHOLD_STEP = 0.05
NOT_UV_TOOL = "Not a uv tool install"
NOT_A_PRESET_WINDOW = "Open the tool from the menu to save its window"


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


class ProfileStore(Protocol):
    """The profile files (design.md section 10a)."""

    def entries(self) -> tuple[ProfileEntry, ...]: ...

    def default(self) -> Path | None: ...

    def load(self, path: Path) -> Profile | str: ...

    def save(self, path: Path, state: ProfileState) -> str | None: ...

    def create(self, name: str, source: Path | None, state: ProfileState | None) -> Path | str: ...

    def set_default(self, path: Path) -> str | None: ...

    def rename(self, path: Path, name: str) -> Path | str: ...

    def delete(self, path: Path) -> str | None: ...


@dataclass(frozen=True, slots=True)
class OpenedWindow:
    """The preset name and the font a window was opened with (``--window``, ``--window-font``)."""

    name: str
    font: Font


@dataclass(frozen=True, slots=True)
class WindowMeasure:
    """The terminal size in cells and the cell size in pixels (``None`` when the terminal does not tell)."""

    columns: int
    rows: int
    cell: CellSize | None


class WindowMeter(Protocol):
    """Measures the terminal window."""

    def measure(self) -> WindowMeasure: ...


class WindowStore(Protocol):
    """The window presets of the settings file."""

    def is_default(self, name: str) -> bool: ...

    def save(self, preset: WindowPreset, *, default: bool) -> TooManyWindows | str | None: ...


@dataclass(frozen=True, slots=True)
class Loaded:
    """Start with the profile loaded from ``path``."""

    path: Path
    profile: Profile


@dataclass(frozen=True, slots=True)
class NoProfile:
    """Start without a profile; ``message`` says why."""

    message: str


type StartProfile = Loaded | NoProfile

NO_PROFILE = Profile(
    name="No profile",
    enabled=False,
    hold_ms=DEFAULT_HOLD_MS,
    thresholds=DEFAULT_THRESHOLDS,
    swaps=(),
    speed=DEFAULT_SPEED,
)
"""The profile of a session without a profile: no swaps, stick speed off."""
NAME_LIMIT = 60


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
class FlipBooster:
    """Flip the booster toggle; also in the booster box."""


@dataclass(frozen=True, slots=True)
class OpenBooster:
    """Open the booster box."""


@dataclass(frozen=True, slots=True)
class StepValue:
    """Move the value of the selected row one step up or down: ``full_at`` in the booster box."""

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


@dataclass(frozen=True, slots=True)
class FlipOnLoad:
    """Flip the on-load flag of the active profile."""


@dataclass(frozen=True, slots=True)
class OpenProfiles:
    """Open the profile list."""


@dataclass(frozen=True, slots=True)
class ShowKeys:
    """Open the key table."""


@dataclass(frozen=True, slots=True)
class MoveSelection:
    """Move the selection of the open list by ``step`` entries."""

    step: int


@dataclass(frozen=True, slots=True)
class LoadSelected:
    """Load the selected profile."""


@dataclass(frozen=True, slots=True)
class SetDefaultSelected:
    """Make the selected profile the default profile."""


@dataclass(frozen=True, slots=True)
class NewProfile:
    """Open the name entry for a new profile."""


@dataclass(frozen=True, slots=True)
class RenameSelected:
    """Open the name entry of the selected profile, or the label entry of the selected swap."""


@dataclass(frozen=True, slots=True)
class DeleteSelected:
    """Open the delete prompt of the selected profile or swap."""


@dataclass(frozen=True, slots=True)
class TypeText:
    """Add ``text`` to the name or label entry."""

    text: str


@dataclass(frozen=True, slots=True)
class DeleteText:
    """Remove the last character of the name or label entry."""


@dataclass(frozen=True, slots=True)
class ConfirmName:
    """Create or rename the profile with the entered name, or rename the swap with the entered label."""


@dataclass(frozen=True, slots=True)
class SaveAndSwitch:
    """Save the active profile, then load the chosen one."""


@dataclass(frozen=True, slots=True)
class DiscardAndSwitch:
    """Load the chosen profile without saving the active one."""


@dataclass(frozen=True, slots=True)
class ConfirmDelete:
    """Move the profile of the delete prompt to the trash, or delete the swap of the swap delete prompt."""


@dataclass(frozen=True, slots=True)
class RequestUpdate:
    """Open the update prompt."""


@dataclass(frozen=True, slots=True)
class ConfirmUpdate:
    """End the TUI with an update request."""


@dataclass(frozen=True, slots=True)
class OpenSwaps:
    """Open the swap editor."""


@dataclass(frozen=True, slots=True)
class NewSwap:
    """Open the first control list of a new swap."""


@dataclass(frozen=True, slots=True)
class ChooseSelected:
    """Choose the selected control of a control list."""


@dataclass(frozen=True, slots=True)
class OpenWindowSave:
    """Open the box that saves the window as a preset."""


@dataclass(frozen=True, slots=True)
class StepFontSize:
    """Add 1 to the font size of the save window box, or take 1."""

    up: bool


@dataclass(frozen=True, slots=True)
class FlipDefault:
    """Flip the default flag of the save window box."""


@dataclass(frozen=True, slots=True)
class CloseOverlay:
    """Close the open list, entry, prompt or key table."""


type MainAction = (
    FlipMaster
    | FlipSwap
    | FlipSpeed
    | StepSpeed
    | StepDeadzone
    | FlipBooster
    | OpenBooster
    | SaveProfile
    | Reload
    | FlipOnLoad
    | OpenProfiles
    | ShowKeys
    | RequestUpdate
    | OpenSwaps
    | OpenWindowSave
    | Quit
)
type OverlayAction = (
    MoveSelection
    | LoadSelected
    | SetDefaultSelected
    | NewProfile
    | RenameSelected
    | DeleteSelected
    | TypeText
    | DeleteText
    | ConfirmName
    | SaveAndSwitch
    | DiscardAndSwitch
    | ConfirmDelete
    | ConfirmUpdate
    | NewSwap
    | ChooseSelected
    | StepFontSize
    | FlipDefault
    | StepValue
    | CloseOverlay
)
type KeyAction = MainAction | OverlayAction


@dataclass(frozen=True, slots=True)
class Connected:
    """A physical pad is open."""

    name: str
    path: str


@dataclass(frozen=True, slots=True)
class Waiting:
    """No physical pad is open."""


@dataclass(frozen=True, slots=True)
class ListEntry:
    """A line of the profile list."""

    file: str
    label: str
    """The profile name, or the load error."""
    active: bool
    default: bool
    loadable: bool


@dataclass(frozen=True, slots=True)
class ProfileList:
    """The profile list is open."""

    entries: tuple[ListEntry, ...]
    selected: int


@dataclass(frozen=True, slots=True)
class UnsavedPrompt:
    """The active profile has unsaved changes and another profile is chosen."""

    profile_name: str
    target_name: str


@dataclass(frozen=True, slots=True)
class NameEntry:
    """A profile name is being typed."""

    text: str
    renaming: str | None
    """File name of the profile being renamed; ``None`` for a new profile."""
    file: str
    """File name the profile gets; empty while the name is empty."""


@dataclass(frozen=True, slots=True)
class DeletePrompt:
    """Deleting a profile waits for confirmation."""

    file: str
    name: str


@dataclass(frozen=True, slots=True)
class KeysHelp:
    """The key table is open."""


@dataclass(frozen=True, slots=True)
class UpdatePrompt:
    """Updating the tool waits for confirmation."""

    version: str


@dataclass(frozen=True, slots=True)
class SwapListEntry:
    """A row of the swap editor."""

    label: str
    pair: str
    """The pair as ``<first> ↔ <second>``, or ``<trigger> as button, <p>%``."""
    enabled: bool
    threshold: int | None = None
    """The threshold percentage of a trigger-as-button entry; ``None`` for a pair swap."""


@dataclass(frozen=True, slots=True)
class SwapEditor:
    """The swap editor is open."""

    entries: tuple[SwapListEntry, ...]
    selected: int


@dataclass(frozen=True, slots=True)
class ControlPicker:
    """A control of a new swap is being chosen."""

    title: str
    options: tuple[str, ...]
    """The control names."""
    selected: int


@dataclass(frozen=True, slots=True)
class LabelEntry:
    """A swap label is being typed."""

    text: str


@dataclass(frozen=True, slots=True)
class SwapDeletePrompt:
    """Deleting a swap waits for confirmation."""

    label: str
    pair: str


@dataclass(frozen=True, slots=True)
class WindowSaveBox:
    """The window is being saved as a preset."""

    name: str
    family: str
    font_size: int
    columns: int
    rows: int
    default: bool


@dataclass(frozen=True, slots=True)
class BoosterBox:
    """The booster box is open; ``selected`` is the trigger whose value the arrow keys step."""

    booster: BoosterSettings
    selected: Trigger


type Overlay = (
    ProfileList
    | UnsavedPrompt
    | NameEntry
    | DeletePrompt
    | KeysHelp
    | UpdatePrompt
    | SwapEditor
    | ControlPicker
    | LabelEntry
    | SwapDeletePrompt
    | WindowSaveBox
    | BoosterBox
)


class Tone(Enum):
    """Kind of a message line text."""

    INFO = "info"
    SUCCESS = "success"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class ScreenModel:
    """Everything the TUI shows."""

    device: Connected | Waiting
    profile_name: str
    profile_file: str | None
    master: bool
    on_load: bool
    default: bool
    unsaved: bool
    swaps: tuple[tuple[str, bool], ...]
    speed: SpeedSettings
    booster: BoosterSettings
    hold_ms: int
    message: str
    tone: Tone
    overlay: Overlay | None


@dataclass(frozen=True, slots=True)
class _Picking:
    entries: tuple[ProfileEntry, ...]
    selected: int


@dataclass(frozen=True, slots=True)
class _Confirming:
    picking: _Picking
    target: ProfileFile


@dataclass(frozen=True, slots=True)
class _Naming:
    picking: _Picking
    text: str
    renaming: ProfileFile | None


@dataclass(frozen=True, slots=True)
class _Deleting:
    picking: _Picking
    target: ProfileEntry


@dataclass(frozen=True, slots=True)
class _Keys:
    pass


@dataclass(frozen=True, slots=True)
class _Updating:
    version: str


@dataclass(frozen=True, slots=True)
class _Editing:
    selected: int


@dataclass(frozen=True, slots=True)
class _ChoosingFirst:
    editing: _Editing
    options: tuple[SwapControl, ...]
    selected: int


@dataclass(frozen=True, slots=True)
class _ChoosingPartner:
    choosing: _ChoosingFirst
    first: SwapControl
    options: tuple[Partner, ...]
    selected: int


@dataclass(frozen=True, slots=True)
class _Labeling:
    editing: _Editing
    text: str


@dataclass(frozen=True, slots=True)
class _DeletingSwap:
    editing: _Editing


@dataclass(frozen=True, slots=True)
class _Boosting:
    selected: Trigger


@dataclass(frozen=True, slots=True)
class _SavingWindow:
    text: str
    font_size: int
    columns: int
    rows: int
    default: bool


type _Mode = (
    _Picking
    | _Confirming
    | _Naming
    | _Deleting
    | _Keys
    | _Updating
    | _Editing
    | _ChoosingFirst
    | _ChoosingPartner
    | _Labeling
    | _DeletingSwap
    | _SavingWindow
    | _Boosting
)


@dataclass(frozen=True, slots=True)
class _ListedSwap:
    """A swap of the swap list; its toggle is in the engine."""

    label: str
    swap: Swap
    origin: int | None


class Session:
    """Moves events from the physical pad through the engine to the virtual pad."""

    def __init__(
        self,
        start: StartProfile,
        sink: PadSink,
        notifier: Notifier,
        opener: Opener,
        finder: Finder,
        device_path: str | None,
        store: ProfileStore,
        *,
        installation: Installation,
        window: OpenedWindow | None = None,
        windows: WindowStore | None = None,
    ) -> None:
        """``installation`` is the environment the tool runs from, for the update key.

        ``window`` is the preset the window was opened with (``--window``); ``windows`` stores presets.
        """
        self._window = window
        self._windows = windows
        self._meter: WindowMeter | None = None
        self._start_cell: CellSize | None = None
        self._store = store
        self._sink = sink
        self._notifier = notifier
        self._opener = opener
        self._finder = finder
        self._device_path = device_path
        self._pad: PadSource | None = None
        self._next_attempt_ms: int | None = None
        self._quit = False
        self._installation = installation
        self._update = False
        self._mode: _Mode | None = None
        match start:
            case Loaded(path=path, profile=profile):
                self._path: Path | None = path
                self._profile = profile
                self._say("", Tone.INFO)
            case NoProfile(message=message):
                self._path = None
                self._profile = NO_PROFILE
                self._say(message, Tone.ERROR)
                self._mode = self._picking()
            case _:
                assert_never(start)
        self._on_load = self._profile.enabled
        self._default = store.default()
        self._listed = _listed_swaps(self._profile)
        self._engine = Engine(self._profile)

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
        """Apply a TUI key action; main screen actions do nothing while an overlay is open."""
        match action:
            case (
                MoveSelection()
                | LoadSelected()
                | SetDefaultSelected()
                | NewProfile()
                | RenameSelected()
                | DeleteSelected()
                | TypeText()
                | DeleteText()
                | ConfirmName()
                | SaveAndSwitch()
                | DiscardAndSwitch()
                | ConfirmDelete()
                | ConfirmUpdate()
                | NewSwap()
                | ChooseSelected()
                | StepFontSize()
                | FlipDefault()
                | StepValue()
                | CloseOverlay()
            ):
                if self._mode is not None:
                    self._on_overlay(self._mode, action)
            case FlipBooster() if isinstance(self._mode, _Boosting):
                self._flip_booster()
            case _:
                if self._mode is None:
                    self._on_main(action)

    def on_screen(self, meter: WindowMeter) -> None:
        """Take the window meter once the screen is set up; measure the start cell size in a preset window."""
        self._meter = meter
        if self._window is not None:
            self._start_cell = meter.measure().cell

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
    def update_requested(self) -> bool:
        """Whether the update was confirmed."""
        return self._update

    @property
    def screen(self) -> ScreenModel:
        """Current TUI content."""
        device: Connected | Waiting = (
            Connected(self._pad.name, self._pad.path) if self._pad is not None else Waiting()
        )
        return ScreenModel(
            device=device,
            profile_name=self._profile.name,
            profile_file=self._path.name if self._path is not None else None,
            master=self._engine.state.master,
            on_load=self._on_load,
            default=self._path is not None and self._path == self._default,
            unsaved=self._unsaved(),
            swaps=self._swap_toggles(),
            speed=self._engine.speed,
            booster=self._engine.booster,
            hold_ms=self._profile.hold_ms,
            message=self._message,
            tone=self._tone,
            overlay=self._overlay(),
        )

    def _on_main(self, action: MainAction) -> None:
        match action:
            case FlipMaster():
                self._apply(self._engine.set_master(not self._engine.state.master))
            case FlipSwap(index=index):
                toggles = self._engine.state.swaps
                if not 0 <= index < len(toggles):
                    return
                self._apply(self._engine.set_swap(index, not toggles[index]))
                state = "on" if self._engine.state.swaps[index] else "off"
                label = self._listed[index].label
                self._say(f"Swap {index + 1} {label}: {state}", Tone.INFO)
            case FlipSpeed():
                enabled = not self._engine.speed.enabled
                self._apply(self._engine.set_speed_enabled(enabled))
                self._say(f"Speed: {'on' if enabled else 'off'}", Tone.INFO)
            case StepSpeed(stick=stick, up=up):
                self._step_speed(stick, up=up)
            case StepDeadzone(stick=stick, up=up):
                self._step_deadzone(stick, up=up)
            case FlipBooster():
                self._flip_booster()
            case OpenBooster():
                self._mode = _Boosting(Trigger.LT)
            case SaveProfile():
                self._save_profile()
            case Reload():
                self._reload()
            case FlipOnLoad():
                self._flip_on_load()
            case OpenProfiles():
                self._mode = self._picking()
            case ShowKeys():
                self._mode = _Keys()
            case RequestUpdate():
                match self._installation:
                    case UvTool(version=version):
                        self._mode = _Updating(version)
                    case OtherInstall(prefix=prefix):
                        self._say(f"{NOT_UV_TOOL}: {prefix}", Tone.ERROR)
                    case _:
                        assert_never(self._installation)
            case OpenSwaps():
                if self._path is None:
                    self._say("No profile loaded", Tone.ERROR)
                else:
                    self._mode = _Editing(0)
            case OpenWindowSave():
                self._open_window_save()
            case Quit():
                self._quit = True
            case _:
                assert_never(action)

    def _on_overlay(self, mode: _Mode, action: OverlayAction) -> None:
        match mode, action:
            case _Picking(), MoveSelection(step=step):
                self._mode = replace(mode, selected=_moved(mode.selected, step, len(mode.entries)))
            case _Picking(), LoadSelected():
                self._load_selected(mode)
            case _Picking(), SetDefaultSelected():
                self._set_default(mode)
            case _Picking(), NewProfile():
                self._mode = _Naming(mode, text="", renaming=None)
            case _Picking(), RenameSelected():
                selected = _selected(mode)
                if isinstance(selected, ProfileFile):
                    self._mode = _Naming(mode, text=selected.name, renaming=selected)
                elif isinstance(selected, BrokenProfileFile):
                    self._say(f"Load failed: {selected.message}", Tone.ERROR)
            case _Picking(), DeleteSelected():
                selected = _selected(mode)
                if selected is not None and selected.path == self._path:
                    self._say("The active profile cannot be deleted", Tone.ERROR)
                elif selected is not None:
                    self._mode = _Deleting(mode, selected)
            case _Picking() | _Keys() | _Updating() | _Editing() | _Boosting(), CloseOverlay():
                self._mode = None
            case _Boosting(selected=selected), MoveSelection(step=step):
                triggers = tuple(Trigger)
                index = _moved(triggers.index(selected), step, len(triggers))
                self._mode = _Boosting(triggers[index])
            case _Boosting(selected=selected), StepValue(up=up):
                self._step_full_at(selected, up=up)
            case _Editing(selected=selected), StepValue(up=up):
                self._step_threshold(selected, up=up)
            case _Editing(), MoveSelection(step=step):
                self._mode = _Editing(_moved(mode.selected, step, len(self._listed)))
            case _Editing(), NewSwap():
                if len(self._listed) >= MAX_SWAPS:
                    self._say(f"At most {MAX_SWAPS} swaps", Tone.ERROR)
                else:
                    self._mode = _ChoosingFirst(mode, first_controls(self._swap_pairs()), 0)
            case _Editing(), RenameSelected():
                if self._listed:
                    self._mode = _Labeling(mode, self._listed[mode.selected].label)
            case _Editing(), DeleteSelected():
                if self._listed:
                    self._mode = _DeletingSwap(mode)
            case _ChoosingFirst() | _ChoosingPartner(), MoveSelection(step=step):
                self._mode = replace(mode, selected=_moved(mode.selected, step, len(mode.options)))
            case _ChoosingFirst(), ChooseSelected():
                if mode.options:
                    first = mode.options[mode.selected]
                    self._mode = _ChoosingPartner(
                        mode, first, partners(first, self._swap_pairs()), 0
                    )
            case _ChoosingPartner(), ChooseSelected():
                if mode.options:
                    self._add_swap(mode.first, mode.options[mode.selected])
            case _Labeling(), TypeText(text=text):
                self._mode = replace(mode, text=(mode.text + text)[:LABEL_LIMIT])
            case _Labeling(), DeleteText():
                self._mode = replace(mode, text=mode.text[:-1])
            case _Labeling(), ConfirmName():
                self._relabel(mode)
            case _DeletingSwap(), ConfirmDelete():
                self._delete_swap(mode.editing)
            case _SavingWindow(), TypeText(text=text):
                self._mode = replace(mode, text=(mode.text + text)[:WINDOW_NAME_LIMIT])
            case _SavingWindow(), DeleteText():
                self._mode = replace(mode, text=mode.text[:-1])
            case _SavingWindow(), StepFontSize(up=up):
                size = mode.font_size + (1 if up else -1)
                if size in FONT_SIZES:
                    self._mode = replace(mode, font_size=size)
            case _SavingWindow(), FlipDefault():
                self._mode = replace(mode, default=not mode.default)
            case _SavingWindow(), ConfirmName():
                self._save_window(mode)
            case _SavingWindow(), CloseOverlay():
                self._mode = None
            case _ChoosingFirst() | _Labeling() | _DeletingSwap(), CloseOverlay():
                self._mode = mode.editing
            case _ChoosingPartner(), CloseOverlay():
                self._mode = mode.choosing
            case _Naming(), TypeText(text=text):
                self._mode = replace(mode, text=(mode.text + text)[:NAME_LIMIT])
            case _Naming(), DeleteText():
                self._mode = replace(mode, text=mode.text[:-1])
            case _Naming(), ConfirmName():
                self._confirm_name(mode)
            case _Confirming(), SaveAndSwitch():
                if self._save_profile():
                    self._switch(mode.picking, mode.target)
                else:
                    self._mode = mode.picking
            case _Confirming(), DiscardAndSwitch():
                self._switch(mode.picking, mode.target)
            case _Deleting(), ConfirmDelete():
                self._delete(mode)
            case _Updating(), ConfirmUpdate():
                self._update = True
                self._quit = True
            case _Naming() | _Confirming() | _Deleting(), CloseOverlay():
                self._mode = mode.picking
            case _:
                pass

    def _load_selected(self, picking: _Picking) -> None:
        selected = _selected(picking)
        match selected:
            case None:
                pass
            case BrokenProfileFile(message=message):
                self._say(f"Load failed: {message}", Tone.ERROR)
            case ProfileFile(path=path) if path == self._path:
                self._mode = None
            case ProfileFile() if self._unsaved():
                self._mode = _Confirming(picking, selected)
            case ProfileFile():
                self._switch(picking, selected)
            case _:
                assert_never(selected)

    def _switch(self, picking: _Picking, target: ProfileFile) -> None:
        result = self._store.load(target.path)
        if isinstance(result, str):
            self._say(f"Load failed: {result}", Tone.ERROR)
            self._mode = picking
            return
        self._activate(target.path, result)
        self._apply(self._engine.set_master(result.enabled))
        self._mode = None
        self._say(f"Profile loaded: {result.name}", Tone.SUCCESS)

    def _activate(self, path: Path, profile: Profile) -> None:
        """Make ``profile`` at ``path`` the active profile; the master switch stays."""
        self._path = path
        self._profile = profile
        self._listed = _listed_swaps(profile)
        self._on_load = profile.enabled
        self._apply(self._engine.set_profile(profile))

    def _set_default(self, picking: _Picking) -> None:
        selected = _selected(picking)
        match selected:
            case None:
                pass
            case BrokenProfileFile(message=message):
                self._say(f"Load failed: {message}", Tone.ERROR)
            case ProfileFile(path=path, name=name):
                error = self._store.set_default(path)
                if error is not None:
                    self._say(f"Default failed: {error}", Tone.ERROR)
                    return
                self._default = self._store.default()
                self._say(f"Default profile: {name}", Tone.SUCCESS)
            case _:
                assert_never(selected)

    def _confirm_name(self, naming: _Naming) -> None:
        name = naming.text.strip()
        if not name:
            self._say("Name is empty", Tone.ERROR)
            return
        if naming.renaming is None:
            self._create(naming.picking, name)
        else:
            self._rename(naming.picking, naming.renaming, name)

    def _create(self, picking: _Picking, name: str) -> None:
        state = self._current_state() if self._path is not None else None
        created = self._store.create(name, self._path, state)
        if isinstance(created, str):
            self._say(f"Create failed: {created}", Tone.ERROR)
            self._mode = self._refreshed(picking)
            return
        loaded = self._store.load(created)
        if isinstance(loaded, str):
            self._say(f"Load failed: {loaded}", Tone.ERROR)
            self._mode = self._refreshed(picking)
            return
        self._activate(created, loaded)
        self._mode = None
        self._say(f"Profile created: {created.name}", Tone.SUCCESS)

    def _rename(self, picking: _Picking, target: ProfileFile, name: str) -> None:
        renamed = self._store.rename(target.path, name)
        if isinstance(renamed, str):
            self._say(f"Rename failed: {renamed}", Tone.ERROR)
            self._mode = picking
            return
        if target.path == self._path:
            self._path = renamed
            self._profile = replace(self._profile, name=name)
        self._default = self._store.default()
        self._mode = self._refreshed(picking, renamed)
        self._say(f"Profile renamed: {renamed.name}", Tone.SUCCESS)

    def _delete(self, deleting: _Deleting) -> None:
        error = self._store.delete(deleting.target.path)
        if error is not None:
            self._say(f"Delete failed: {error}", Tone.ERROR)
            self._mode = deleting.picking
            return
        self._default = self._store.default()
        self._mode = self._refreshed(deleting.picking)
        self._say(f"Moved to trash: {deleting.target.path.name}", Tone.SUCCESS)

    def _open_window_save(self) -> None:
        if self._window is None or self._windows is None or self._meter is None:
            self._say(NOT_A_PRESET_WINDOW, Tone.ERROR)
            return
        measure = self._meter.measure()
        self._mode = _SavingWindow(
            text=self._window.name,
            font_size=estimate_font_size(self._window.font.size, self._start_cell, measure.cell),
            columns=measure.columns,
            rows=measure.rows,
            default=self._windows.is_default(self._window.name),
        )

    def _save_window(self, mode: _SavingWindow) -> None:
        if self._window is None or self._windows is None:
            return
        name = mode.text.strip()
        if not name:
            self._say("Name is empty", Tone.ERROR)
            return
        preset = WindowPreset(
            name, self._window.font.family, mode.font_size, mode.columns, mode.rows
        )
        result = self._windows.save(preset, default=mode.default)
        match result:
            case None:
                self._mode = None
                self._say(f"Window saved: {name}", Tone.SUCCESS)
            case TooManyWindows():
                self._say(f"At most {MAX_WINDOWS} window presets", Tone.ERROR)
            case str():
                self._say(f"Save window failed: {result}", Tone.ERROR)
            case _:
                assert_never(result)

    def _picking(self) -> _Picking:
        entries = self._store.entries()
        active = next((i for i, e in enumerate(entries) if e.path == self._path), 0)
        return _Picking(entries, active)

    def _refreshed(self, picking: _Picking, select: Path | None = None) -> _Picking:
        """``picking`` with the entries read again; the selection keeps its place or goes to ``select``."""
        entries = self._store.entries()
        index = next((i for i, e in enumerate(entries) if e.path == select), picking.selected)
        return _Picking(entries, min(index, max(len(entries) - 1, 0)))

    def _overlay(self) -> Overlay | None:
        match self._mode:
            case None:
                return None
            case _Picking() as picking:
                return ProfileList(
                    entries=tuple(self._list_entry(entry) for entry in picking.entries),
                    selected=picking.selected,
                )
            case _Confirming(target=target):
                return UnsavedPrompt(profile_name=self._profile.name, target_name=target.name)
            case _Naming(picking=picking, text=text, renaming=renaming):
                current = renaming.path.name if renaming is not None else None
                taken = {entry.path.name for entry in picking.entries}
                file = profile_file_name(text, taken, current) if text.strip() else ""
                return NameEntry(text=text, renaming=current, file=file)
            case _Deleting(target=target):
                name = target.name if isinstance(target, ProfileFile) else target.path.name
                return DeletePrompt(file=target.path.name, name=name)
            case _Keys():
                return KeysHelp()
            case _Updating(version=version):
                return UpdatePrompt(version)
            case _Editing(selected=selected):
                return SwapEditor(self._swap_entries(), selected)
            case _ChoosingFirst(options=options, selected=selected):
                return ControlPicker("New swap: first control", _names(options), selected)
            case _ChoosingPartner(first=first, options=options, selected=selected):
                title = f"New swap: {control_name(first)} with"
                return ControlPicker(title, _names(options), selected)
            case _Labeling(text=text):
                return LabelEntry(text)
            case _DeletingSwap(editing=editing):
                listed = self._listed[editing.selected]
                return SwapDeletePrompt(listed.label, pair_text(listed.swap))
            case _SavingWindow(
                text=text, font_size=size, columns=columns, rows=rows, default=default
            ):
                family = "" if self._window is None else self._window.font.family
                return WindowSaveBox(text, family, size, columns, rows, default)
            case _Boosting(selected=selected):
                return BoosterBox(self._engine.booster, selected)
            case _:
                assert_never(self._mode)

    def _list_entry(self, entry: ProfileEntry) -> ListEntry:
        label = entry.name if isinstance(entry, ProfileFile) else entry.message
        return ListEntry(
            file=entry.path.name,
            label=label,
            active=entry.path == self._path,
            default=entry.path == self._default,
            loadable=isinstance(entry, ProfileFile),
        )

    def _flip_on_load(self) -> None:
        if self._path is None:
            self._say("No profile loaded", Tone.ERROR)
            return
        self._on_load = not self._on_load
        self._say(f"On at load: {'on' if self._on_load else 'off'}", Tone.INFO)

    def _current_state(self) -> ProfileState:
        swaps = tuple(
            SwapState(listed.label, listed.swap, enabled, listed.origin)
            for listed, enabled in zip(self._listed, self._engine.state.swaps, strict=True)
        )
        saved = saved_state(self._profile)
        return replace(
            saved,
            on_load=self._on_load,
            swaps=swaps,
            speed=self._engine.speed,
            booster=self._engine.booster,
        )

    def _swap_pairs(self) -> tuple[Swap, ...]:
        return tuple(listed.swap for listed in self._listed)

    def _swap_entries(self) -> tuple[SwapListEntry, ...]:
        return tuple(
            SwapListEntry(listed.label, pair_text(listed.swap), enabled, _threshold_percent(listed))
            for listed, enabled in zip(self._listed, self._engine.state.swaps, strict=True)
        )

    def _step_threshold(self, index: int, *, up: bool) -> None:
        """Step the threshold of the trigger-as-button entry at ``index``; nothing on a pair swap."""
        if index >= len(self._listed):
            return
        listed = self._listed[index]
        if not isinstance(listed.swap, TriggerAsButton):
            return
        current = listed.swap.threshold
        value = round(current + (THRESHOLD_STEP if up else -THRESHOLD_STEP), 2)
        if not valid_threshold(value):
            self._say(f"{listed.label}: threshold {percent(current)}% (limit)", Tone.INFO)
            return
        self._apply(self._engine.set_threshold(index, value))
        changed = list(self._listed)
        changed[index] = replace(listed, swap=replace(listed.swap, threshold=value))
        self._listed = tuple(changed)
        self._say(f"{listed.label}: threshold {percent(value)}%", Tone.INFO)

    def _set_list(self, listed: tuple[_ListedSwap, ...], toggles: tuple[bool, ...]) -> None:
        """Make ``listed`` the swap list with ``toggles``; the engine gets it as a state change."""
        self._listed = listed
        entries = tuple(
            SwapEntry(swap.label, swap.swap, enabled)
            for swap, enabled in zip(listed, toggles, strict=True)
        )
        profile = replace(
            self._profile, swaps=entries, speed=self._engine.speed, booster=self._engine.booster
        )
        self._apply(self._engine.set_profile(profile))

    def _add_swap(self, first: SwapControl, partner: Partner) -> None:
        swap = new_swap(first, partner)
        if swap is None:
            return
        label = auto_label(swap, {listed.label for listed in self._listed})
        listed = (*self._listed, _ListedSwap(label, swap, origin=None))
        self._set_list(listed, (*self._engine.state.swaps, False))
        index = len(listed) - 1
        self._apply(self._engine.set_swap(index, True))
        self._mode = _Editing(index)
        self._say(f"Swap added: {label}", Tone.SUCCESS)

    def _relabel(self, labeling: _Labeling) -> None:
        index = labeling.editing.selected
        others = {listed.label for i, listed in enumerate(self._listed) if i != index}
        result = check_label(labeling.text, others)
        match result:
            case LabelEmpty():
                self._say("Label is empty", Tone.ERROR)
            case LabelTaken(label=label):
                self._say(f"Label already used: {label}", Tone.ERROR)
            case str():
                listed = list(self._listed)
                listed[index] = replace(listed[index], label=result)
                self._listed = tuple(listed)
                self._mode = labeling.editing
                self._say(f"Swap renamed: {result}", Tone.SUCCESS)
            case _:
                assert_never(result)

    def _delete_swap(self, editing: _Editing) -> None:
        index = editing.selected
        removed = self._listed[index]
        toggles = self._engine.state.swaps
        listed = self._listed[:index] + self._listed[index + 1 :]
        self._set_list(listed, toggles[:index] + toggles[index + 1 :])
        self._mode = _Editing(min(index, max(len(listed) - 1, 0)))
        self._say(f"Swap deleted: {removed.label}", Tone.SUCCESS)

    def _unsaved(self) -> bool:
        return self._path is not None and self._current_state() != saved_state(self._profile)

    def _try_open(self, now_ms: int) -> None:
        self._next_attempt_ms = now_ms + RECONNECT_MS
        path = self._device_path if self._device_path is not None else self._finder()
        if path is None:
            return
        try:
            pad = self._opener(path)
        except OSError as error:
            self._say(f"Cannot open {path}: {error.strerror or error}", Tone.ERROR)
            return
        try:
            initial = pad.state()
        except OSError as error:
            pad.close()
            self._say(f"Cannot open {path}: {error.strerror or error}", Tone.ERROR)
            return
        self._pad = pad
        self._say(f"Controller connected: {pad.name}", Tone.SUCCESS)
        self._handle(initial, now_ms)

    def _step_speed(self, stick: Stick, *, up: bool) -> None:
        current = stick_speed(self._engine.speed, stick)
        factor = round(current.factor + (SPEED_STEP if up else -SPEED_STEP), 2)
        candidate = StickSpeed(factor=factor, deadzone=current.deadzone)
        label = "Left" if stick is Stick.LEFT else "Right"
        if not valid_stick_speed(candidate):
            self._say(f"{label} stick speed: {current.factor:.2f} (limit)", Tone.INFO)
            return
        self._apply(self._engine.set_stick_speed(stick, candidate))
        self._say(f"{label} stick speed: {factor:.2f}", Tone.INFO)

    def _step_deadzone(self, stick: Stick, *, up: bool) -> None:
        current = stick_speed(self._engine.speed, stick)
        deadzone = round(current.deadzone + (DEADZONE_STEP if up else -DEADZONE_STEP), 2)
        candidate = StickSpeed(factor=current.factor, deadzone=deadzone)
        label = "Left" if stick is Stick.LEFT else "Right"
        if not valid_stick_speed(candidate):
            self._say(f"{label} stick dead zone: {current.deadzone:.2f} (limit)", Tone.INFO)
            return
        self._apply(self._engine.set_stick_speed(stick, candidate))
        self._say(f"{label} stick dead zone: {deadzone:.2f}", Tone.INFO)

    def _flip_booster(self) -> None:
        enabled = not self._engine.booster.enabled
        self._apply(self._engine.set_booster_enabled(enabled))
        self._say(f"Booster: {'on' if enabled else 'off'}", Tone.INFO)

    def _step_full_at(self, trigger: Trigger, *, up: bool) -> None:
        current = full_at(self._engine.booster, trigger)
        value = round(current + (FULL_AT_STEP if up else -FULL_AT_STEP), 2)
        label = f"{control_name(trigger)} booster: full at"
        if not valid_full_at(value):
            self._say(f"{label} {percent(current)}% (limit)", Tone.INFO)
            return
        self._apply(self._engine.set_full_at(trigger, value))
        self._say(f"{label} {percent(value)}%", Tone.INFO)

    def _swap_toggles(self) -> tuple[tuple[str, bool], ...]:
        """(label, enabled) of each swap of the swap list."""
        return tuple(
            (listed.label, enabled)
            for listed, enabled in zip(self._listed, self._engine.state.swaps, strict=True)
        )

    def _save_profile(self) -> bool:
        """Write the current state into the active profile file; whether it was written."""
        if self._path is None:
            self._say("No profile loaded", Tone.ERROR)
            return False
        state = self._current_state()
        error = self._store.save(self._path, state)
        if error is not None:
            self._say(f"Save failed: {error}", Tone.ERROR)
            return False
        self._profile = _with_state(self._profile, state)
        self._listed = _listed_swaps(self._profile)
        self._say(f"Profile saved: {self._path}", Tone.SUCCESS)
        return True

    def _reload(self) -> None:
        if self._path is None:
            self._say("No profile loaded", Tone.ERROR)
            return
        result = self._store.load(self._path)
        if isinstance(result, str):
            self._say(f"Reload failed: {result}", Tone.ERROR)
            return
        self._profile = result
        self._listed = _listed_swaps(result)
        self._on_load = result.enabled
        self._apply(self._engine.set_profile(result))
        self._say(f"Profile reloaded: {result.name}", Tone.SUCCESS)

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
        self._say(message, Tone.ERROR)
        self._next_attempt_ms = now_ms + RECONNECT_MS

    def _apply(self, step: Step) -> None:
        self._write(step.outputs)
        if step.master_changed is not None:
            self._report(step.master_changed)

    def _report(self, change: MasterChanged) -> None:
        message = f"Profile {'ON' if change.enabled else 'OFF'}"
        failure = self._notifier.master_changed(change.enabled, self._profile.name)
        if failure is None:
            self._say(message, Tone.INFO)
        else:
            self._say(f"{message}; {failure}", Tone.ERROR)

    def _say(self, message: str, tone: Tone) -> None:
        """Set the message line."""
        self._message = message
        self._tone = tone

    def _write(self, events: Sequence[PadEvent]) -> None:
        if events:
            self._sink.write(events)


def _selected(picking: _Picking) -> ProfileEntry | None:
    if not picking.entries:
        return None
    return picking.entries[picking.selected]


def _threshold_percent(listed: _ListedSwap) -> int | None:
    return percent(listed.swap.threshold) if isinstance(listed.swap, TriggerAsButton) else None


def _moved(selected: int, step: int, count: int) -> int:
    """``selected`` moved by ``step`` inside a list of ``count`` entries."""
    return min(max(selected + step, 0), max(count - 1, 0))


def _names(options: tuple[Partner, ...]) -> tuple[str, ...]:
    return tuple(partner_name(option) for option in options)


def _listed_swaps(profile: Profile) -> tuple[_ListedSwap, ...]:
    """The swap list of ``profile`` as its file has it."""
    return tuple(
        _ListedSwap(entry.label, entry.swap, origin=index)
        for index, entry in enumerate(profile.swaps)
    )


def _with_state(profile: Profile, state: ProfileState) -> Profile:
    """``profile`` with the on-load flag, swaps, stick speed and booster of ``state``."""
    swaps = tuple(SwapEntry(swap.label, swap.swap, swap.enabled) for swap in state.swaps)
    return replace(
        profile, enabled=state.on_load, swaps=swaps, speed=state.speed, booster=state.booster
    )
