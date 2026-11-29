from pathlib import Path

from controller_layout_swapper.app import (
    CloseOverlay,
    ConfirmName,
    DeleteText,
    FlipDefault,
    FlipMaster,
    KeyAction,
    Loaded,
    OpenedWindow,
    OpenWindowSave,
    Session,
    StepFontSize,
    Tone,
    TypeText,
    WindowMeasure,
    WindowSaveBox,
)
from controller_layout_swapper.profile import DEFAULT_PROFILE_TEXT, Profile, parse_profile
from controller_layout_swapper.profile_dir import TooManyWindows
from controller_layout_swapper.update import OtherInstall
from controller_layout_swapper.windows import CellSize, Font, WindowPreset

from .fakes import FakeFinder, FakeOpener, FakePad, FakeStore, RecordingNotifier, RecordingSink

PROFILE_PATH = Path("/p/one-hand-right.toml")
SIDE = OpenedWindow("Side screen", Font("Hack", 13))
START = CellSize(23, 10)
ZOOMED = CellSize(27, 12)
NO_MENU = "Open the tool from the menu to save its window"


class FakeMeter:
    def __init__(self, *measures: WindowMeasure) -> None:
        self.measures = list(measures)
        self.calls = 0

    def measure(self) -> WindowMeasure:
        self.calls += 1
        return self.measures.pop(0)


class FakeWindowStore:
    def __init__(
        self, default: bool = True, results: list[TooManyWindows | str | None] | None = None
    ) -> None:
        self.default = default
        self.results = results or []
        self.asked: list[str] = []
        self.saved: list[tuple[WindowPreset, bool]] = []

    def is_default(self, name: str) -> bool:
        self.asked.append(name)
        return self.default

    def save(self, preset: WindowPreset, *, default: bool) -> TooManyWindows | str | None:
        self.saved.append((preset, default))
        return self.results.pop(0) if self.results else None


def default_profile() -> Profile:
    profile = parse_profile(DEFAULT_PROFILE_TEXT)
    assert isinstance(profile, Profile)
    return profile


def session(window: OpenedWindow | None, store: FakeWindowStore) -> Session:
    profile = default_profile()
    pad = FakePad(name="Pad", path="/dev/input/event26")
    return Session(
        Loaded(PROFILE_PATH, profile),
        RecordingSink(),
        RecordingNotifier(),
        FakeOpener({"/dev/input/event26": [pad]}),
        FakeFinder("/dev/input/event26"),
        None,
        FakeStore({PROFILE_PATH: profile}),
        installation=OtherInstall("~/repo/.venv"),
        window=window,
        windows=store,
    )


def opened(
    store: FakeWindowStore | None = None, now: CellSize | None = ZOOMED
) -> tuple[Session, FakeWindowStore, FakeMeter]:
    store = store or FakeWindowStore()
    meter = FakeMeter(WindowMeasure(110, 28, START), WindowMeasure(93, 27, now))
    tool = session(SIDE, store)
    tool.on_screen(meter)
    tool.on_key(OpenWindowSave(), 0)
    return tool, store, meter


def act(tool: Session, *actions: KeyAction) -> None:
    for action in actions:
        tool.on_key(action, 0)


class TestOpening:
    def test_on_screen_measures_the_start_cell_in_a_preset_window(self) -> None:
        meter = FakeMeter(WindowMeasure(110, 28, START))
        session(SIDE, FakeWindowStore()).on_screen(meter)
        assert meter.calls == 1

    def test_on_screen_measures_nothing_outside_a_preset_window(self) -> None:
        meter = FakeMeter()
        session(None, FakeWindowStore()).on_screen(meter)
        assert meter.calls == 0

    def test_w_opens_the_box_with_the_estimated_font_size(self) -> None:
        tool, store, meter = opened()
        assert tool.screen.overlay == WindowSaveBox("Side screen", "Hack", 15, 93, 27, default=True)
        assert (meter.calls, store.asked) == (2, ["Side screen"])

    def test_the_default_flag_comes_from_the_store(self) -> None:
        tool, _, _ = opened(FakeWindowStore(default=False))
        assert tool.screen.overlay == WindowSaveBox(
            "Side screen", "Hack", 15, 93, 27, default=False
        )

    def test_without_a_cell_size_the_opened_font_size(self) -> None:
        tool, _, _ = opened(now=None)
        assert tool.screen.overlay == WindowSaveBox("Side screen", "Hack", 13, 93, 27, default=True)

    def test_outside_a_preset_window_the_message(self) -> None:
        tool = session(None, FakeWindowStore())
        tool.on_screen(FakeMeter())
        tool.on_key(OpenWindowSave(), 0)
        assert (tool.screen.overlay, tool.screen.message, tool.screen.tone) == (
            None,
            NO_MENU,
            Tone.ERROR,
        )

    def test_before_the_screen_is_set_up_the_message(self) -> None:
        tool = session(SIDE, FakeWindowStore())
        tool.on_key(OpenWindowSave(), 0)
        assert (tool.screen.overlay, tool.screen.message) == (None, NO_MENU)


class TestEditing:
    def test_font_size_steps(self) -> None:
        tool, _, _ = opened()
        act(tool, StepFontSize(up=True), StepFontSize(up=True), StepFontSize(up=False))
        box = tool.screen.overlay
        assert isinstance(box, WindowSaveBox)
        assert box.font_size == 16

    def test_font_size_stays_within_4_and_100(self) -> None:
        tool, _, _ = opened()
        act(tool, *[StepFontSize(up=True)] * 90)
        box = tool.screen.overlay
        assert isinstance(box, WindowSaveBox)
        assert box.font_size == 100
        act(tool, *[StepFontSize(up=False)] * 100)
        box = tool.screen.overlay
        assert isinstance(box, WindowSaveBox)
        assert box.font_size == 4

    def test_tab_flips_the_default(self) -> None:
        tool, _, _ = opened()
        act(tool, FlipDefault())
        box = tool.screen.overlay
        assert isinstance(box, WindowSaveBox)
        assert box.default is False
        act(tool, FlipDefault())
        box = tool.screen.overlay
        assert isinstance(box, WindowSaveBox)
        assert box.default is True

    def test_typing_edits_the_name_up_to_40_characters(self) -> None:
        tool, _, _ = opened()
        act(tool, *[DeleteText()] * 7, TypeText("ł"), TypeText("x" * 50))
        box = tool.screen.overlay
        assert isinstance(box, WindowSaveBox)
        assert box.name == "Sideł" + "x" * 35

    def test_other_keys_do_nothing_while_the_box_is_open(self) -> None:
        tool, _, _ = opened()
        master = tool.screen.master
        act(tool, FlipMaster())
        assert tool.screen.master == master
        assert isinstance(tool.screen.overlay, WindowSaveBox)

    def test_esc_closes_the_box_without_saving(self) -> None:
        tool, store, _ = opened()
        act(tool, CloseOverlay())
        assert (tool.screen.overlay, store.saved) == (None, [])


class TestSaving:
    def test_enter_saves_the_preset(self) -> None:
        tool, store, _ = opened()
        act(tool, *[DeleteText()] * 11, TypeText("  Desk "), FlipDefault(), ConfirmName())
        assert store.saved == [(WindowPreset("Desk", "Hack", 15, 93, 27), False)]
        assert (tool.screen.overlay, tool.screen.message, tool.screen.tone) == (
            None,
            "Window saved: Desk",
            Tone.SUCCESS,
        )

    def test_an_empty_name(self) -> None:
        tool, store, _ = opened()
        act(tool, *[DeleteText()] * 11, TypeText("   "), ConfirmName())
        assert store.saved == []
        assert (tool.screen.message, tool.screen.tone) == ("Name is empty", Tone.ERROR)
        assert isinstance(tool.screen.overlay, WindowSaveBox)

    def test_a_tenth_preset(self) -> None:
        tool, _, _ = opened(FakeWindowStore(results=[TooManyWindows()]))
        act(tool, ConfirmName())
        assert (tool.screen.message, tool.screen.tone) == ("At most 9 window presets", Tone.ERROR)
        assert isinstance(tool.screen.overlay, WindowSaveBox)

    def test_a_write_error(self) -> None:
        tool, _, _ = opened(FakeWindowStore(results=["/c/settings.toml: Permission denied"]))
        act(tool, ConfirmName())
        assert (tool.screen.message, tool.screen.tone) == (
            "Save window failed: /c/settings.toml: Permission denied",
            Tone.ERROR,
        )
        assert isinstance(tool.screen.overlay, WindowSaveBox)
