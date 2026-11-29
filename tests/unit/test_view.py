from dataclasses import replace

import pytest

from controller_layout_swapper.app import (
    BoosterBox,
    Connected,
    ControlPicker,
    DeletePrompt,
    KeysHelp,
    LabelEntry,
    ListEntry,
    NameEntry,
    ProfileList,
    ScreenModel,
    SwapDeletePrompt,
    SwapEditor,
    SwapListEntry,
    Tone,
    UnsavedPrompt,
    UpdatePrompt,
    Waiting,
    WindowSaveBox,
)
from controller_layout_swapper.controls import Trigger
from controller_layout_swapper.profile import (
    DEFAULT_BOOSTER,
    DEFAULT_SPEED,
    BoosterSettings,
    SpeedSettings,
    StickSpeed,
)
from controller_layout_swapper.view import (
    KeyRow,
    Row,
    SectionRow,
    Style,
    big_text,
    cell_width,
    controls,
    render,
)

W, H = 80, 24
CW, CH = 48, 22
BLANK = " " * W
LIST_KEYS = "Enter load  d default  n new  r rename  x delete  Esc close"
COMPACT_KEYS = " space switch  p profiles  ? keys  Q quit"
CONTROLS = [
    "space    switch on/off",
    "L3+R3    switch, hold 1.0 s",
    "1-9      swap on/off",
    "e        edit swaps",
    "s        stick speed on/off",
    "z x      left speed - +",
    "c v      right speed - +",
    "t        booster on/off",
    "o        on at load on/off",
    "w r      save/reload profile",
    "p        profiles",
    "── with Shift " + "─" * 14,
    "z x      left dead zone - +",
    "c v      right dead zone - +",
    "t        trigger booster",
    "w        save window",
    "u        update the tool",
    "q        quit",
]
BIG_ON = ("▄▀▀▄ █▄ █", "█  █ █▀▄█", "▀▄▄▀ █ ▀█")
BIG_OFF = ("▄▀▀▄ █▀▀▀ █▀▀▀", "█  █ █▀▀  █▀▀ ", "▀▄▄▀ █    █   ")

MAIN = ScreenModel(
    device=Connected("8BitDo Ultimate 2C Wireless Controller", "/dev/input/event28"),
    profile_name="One-hand (right)",
    profile_file="one-hand-right.toml",
    master=True,
    on_load=True,
    default=True,
    unsaved=True,
    swaps=(("Sticks", True), ("LT / RB", True), ("LB / RT", False)),
    speed=SpeedSettings(enabled=True, left=StickSpeed(1.0, 0.0), right=StickSpeed(0.6, 0.25)),
    booster=BoosterSettings(enabled=True, lt=1.0, rt=0.5),
    hold_ms=1000,
    message="Profile saved: /p/one-hand-right.toml",
    tone=Tone.SUCCESS,
    overlay=None,
)

NONE = replace(
    MAIN,
    device=Waiting(),
    profile_name="No profile",
    profile_file=None,
    master=False,
    on_load=False,
    default=False,
    unsaved=False,
    swaps=(),
    speed=DEFAULT_SPEED,
    booster=DEFAULT_BOOSTER,
    message="Default profile not set",
    tone=Tone.ERROR,
)


def texts(rows: tuple[Row, ...]) -> list[str]:
    return ["".join(span.text for span in row) for row in rows]


def widths(rows: tuple[Row, ...]) -> list[int]:
    return [sum(cell_width(span.text) for span in row) for row in rows]


def style_of(rows: tuple[Row, ...], row: int, needle: str) -> Style:
    """Style of the first span of ``row`` whose text contains ``needle``."""
    for span in rows[row]:
        if needle in span.text:
            return span.style
    pytest.fail(f"{needle!r} is not in one span of row {row}: {texts(rows)[row]!r}")


def style_at(rows: tuple[Row, ...], row: int, column: int) -> Style:
    """Style of the cell at ``column`` of ``row``."""
    start = 0
    for span in rows[row]:
        end = start + cell_width(span.text)
        if start <= column < end:
            return span.style
        start = end
    pytest.fail(f"row {row} has no column {column}")


def boxed(content: str, inner: int) -> str:
    return f"│ {content.ljust(inner)} │"


def top(title: str, width: int, right: str = "") -> str:
    """The top border of a panel ``width`` cells wide."""
    if right:
        return f"╭─ {title} " + "─" * (width - 8 - len(title) - len(right)) + f" {right} ─╮"
    return f"╭─ {title} " + "─" * (width - 5 - len(title)) + "╮"


def bottom(width: int) -> str:
    return "╰" + "─" * (width - 2) + "╯"


def left(content: str) -> str:
    """A content row of the left column at 80 columns."""
    return boxed(content, 44)


def control(index: int) -> str:
    """Row ``index`` of the Controls panel at 80 columns."""
    if index == 0:
        return top("Controls", 32)
    if index <= len(CONTROLS):
        return boxed(CONTROLS[index - 1], 28)
    if index == len(CONTROLS) + 1:
        return bottom(32)
    return " " * 32


def full(content: str) -> str:
    """A content row of a panel at the full compact width of 48 columns."""
    return boxed(content, 44)


def switch(letters: tuple[str, str, str]) -> list[str]:
    """The rows of the Switch panel."""
    offset = (14 - len(letters[0])) // 2
    return [top("Switch", 18), *(boxed(" " * offset + row, 14) for row in letters), bottom(18)]


def upper(profile: list[str], letters: tuple[str, str, str]) -> list[str]:
    """Rows 1 to 5: the Profile panel ``profile`` (content rows, 26 cells) and the Switch panel."""
    rows = [top("Profile", 30), *(boxed(row, 26) for row in profile), bottom(30)]
    return [a + b for a, b in zip(rows, switch(letters), strict=True)]


def entry_row(pointer: str, name: str, file: str, tags: str = "") -> str:
    return boxed(f"{pointer} {name.ljust(22)}  {file.ljust(22)}  {tags}", 68)


BOOSTER_ROW = "LT  full at 100%      RT  full at  50%"
PROFILE_ROWS = [
    "One-hand (right) ★ default",
    "one-hand-right.toml",
    "On at load   ON  ● unsaved",
]
WIDE_LEFT = [
    *upper(PROFILE_ROWS, BIG_ON),
    top("Stick speed", 48, "ON"),
    left("Left   1.00  " + "█" * 5 + "░" * 5 + "  dead zone 0.00"),
    left("Right  0.60  " + "█" * 3 + "░" * 7 + "  dead zone 0.25"),
    bottom(48),
    top("Trigger booster", 48, "ON"),
    left(BOOSTER_ROW),
    bottom(48),
    top("Swaps", 48),
    left("1 ■ Sticks   2 ■ LT / RB   3 □ LB / RT"),
    bottom(48),
    " " * 48,
    " " * 48,
    " " * 48,
    " " * 48,
    " " * 48,
]
WIDE_SCREEN = [
    " Controller Layout Swapper" + " " * 3 + "● 8BitDo Ultimate 2C Wireless…  /dev/input/event28 ",
    *[WIDE_LEFT[index] + control(index) for index in range(20)],
    *[BLANK] * 2,
    " ✔ Profile saved: /p/one-hand-right.toml".ljust(W),
]
COMPACT_SCREEN = [
    " ● 8BitDo Ultimate 2C Wire…  /dev/input/event28 ",
    *upper(PROFILE_ROWS, BIG_OFF),
    top("Stick speed", CW, "ON"),
    full("Left   1.00  " + "█" * 5 + "░" * 5 + "  dead zone 0.00"),
    full("Right  0.60  " + "█" * 3 + "░" * 7 + "  dead zone 0.25"),
    bottom(CW),
    top("Trigger booster", CW, "ON"),
    full(BOOSTER_ROW),
    bottom(CW),
    top("Swaps", CW, "not applied"),
    full("1 ■ Sticks   2 ■ LT / RB   3 □ LB / RT"),
    bottom(CW),
    " " * CW,
    " " * CW,
    " " * CW,
    " " * CW,
    " ✔ Profile saved: /p/one-hand-right.toml".ljust(CW),
    COMPACT_KEYS.ljust(CW),
]
NINE_SWAPS = (
    *((f"Swap {n}", n % 2 == 1) for n in range(1, 9)),
    ("A very long label for a swap", True),
)
THIRTY = tuple((f"{n}" + "z" * 29, True) for n in range(1, 10))
FORTY = tuple((f"{n}" + "y" * 39, True) for n in range(1, 10))
TWENTY = tuple(ListEntry(f"p{n:02}.toml", f"P{n:02}", False, False, True) for n in range(1, 21))


class TestCellWidth:
    @pytest.mark.parametrize(
        ("text", "cells"),
        [
            ("", 0),
            ("abc", 3),
            ("Zażółć", 6),
            ("ゲーム", 6),
            ("\N{FULLWIDTH LATIN CAPITAL LETTER A}", 2),
            ("é", 1),
            ("\t", 1),
            ("█░■□●○★▶✔✖╭─╮", 13),
        ],
    )
    def test_counts_terminal_cells(self, text: str, cells: int) -> None:
        assert cell_width(text) == cells


class TestSize:
    @pytest.mark.parametrize(
        ("width", "height"),
        [(80, 24), (80, 22), (80, 21), (120, 40), (48, 22), (48, 21), (60, 30), (79, 24)],
    )
    def test_every_row_has_the_width(self, width: int, height: int) -> None:
        rows = render(MAIN, width, height)
        assert len(rows) == height
        assert widths(rows) == [width] * height

    @pytest.mark.parametrize(("width", "height"), [(80, 22), (80, 24), (120, 40)])
    def test_the_wide_layout_from_80_by_22(self, width: int, height: int) -> None:
        lines = texts(render(MAIN, width, height))
        assert lines[1].endswith(top("Controls", 32))
        assert lines[-1] == " ✔ Profile saved: /p/one-hand-right.toml".ljust(width)

    @pytest.mark.parametrize(("width", "height"), [(79, 24), (79, 22), (48, 22), (60, 30)])
    def test_the_compact_layout_from_48_by_22(self, width: int, height: int) -> None:
        lines = texts(render(MAIN, width, height))
        assert lines[1] == top("Profile", width - 18) + top("Switch", 18)
        assert lines[-2] == " ✔ Profile saved: /p/one-hand-right.toml".ljust(width)
        assert lines[-1] == COMPACT_KEYS.ljust(width)

    def test_a_wider_screen_widens_the_left_column(self) -> None:
        lines = texts(render(MAIN, 120, 40))
        assert lines[0].endswith("● 8BitDo Ultimate 2C Wireless Controller  /dev/input/event28 ")
        assert lines[1] == top("Profile", 70) + top("Switch", 18) + top("Controls", 32)
        assert lines[2] == (
            boxed("One-hand (right)" + " " * 41 + "★ default", 66) + switch(BIG_ON)[1] + control(1)
        )

    @pytest.mark.parametrize(
        ("width", "height", "row", "line"),
        [
            (
                47,
                22,
                11,
                "  Terminal too small: 47 \N{MULTIPLICATION SIGN} 22, needs 48 \N{MULTIPLICATION SIGN} 22   ",
            ),
            (
                48,
                21,
                10,
                "   Terminal too small: 48 \N{MULTIPLICATION SIGN} 21, needs 48 \N{MULTIPLICATION SIGN} 22   ",
            ),
            (
                80,
                21,
                10,
                " " * 19
                + "Terminal too small: 80 \N{MULTIPLICATION SIGN} 21, needs 48 \N{MULTIPLICATION SIGN} 22"
                + " " * 19,
            ),
            (10, 3, 1, "Terminal… "),
        ],
    )
    def test_a_small_terminal_shows_the_size_message(
        self, width: int, height: int, row: int, line: str
    ) -> None:
        rows = render(MAIN, width, height)
        lines = texts(rows)
        assert lines == [" " * width] * row + [line] + [" " * width] * (height - row - 1)
        assert style_of(rows, row, "Terminal") is Style.WARN


def test_controls_lists_the_shift_keys_below_the_section_row() -> None:
    assert controls(1500) == (
        KeyRow("space", "switch on/off"),
        KeyRow("L3+R3", "switch, hold 1.5 s"),
        KeyRow("1-9", "swap on/off"),
        KeyRow("e", "edit swaps"),
        KeyRow("s", "stick speed on/off"),
        KeyRow("z x", "left speed - +"),
        KeyRow("c v", "right speed - +"),
        KeyRow("t", "booster on/off"),
        KeyRow("o", "on at load on/off"),
        KeyRow("w r", "save/reload profile"),
        KeyRow("p", "profiles"),
        SectionRow("with Shift"),
        KeyRow("z x", "left dead zone - +"),
        KeyRow("c v", "right dead zone - +"),
        KeyRow("t", "trigger booster"),
        KeyRow("w", "save window"),
        KeyRow("u", "update the tool"),
        KeyRow("q", "quit"),
    )


class TestWideLayout:
    def test_connected_profile_with_swaps_and_speed(self) -> None:
        assert texts(render(MAIN, W, H)) == WIDE_SCREEN

    def test_the_section_row_has_border_lines_and_a_title(self) -> None:
        rows = render(MAIN, W, H)
        styles = [style_at(rows, 13, column) for column in range(50, 78)]
        assert styles == [Style.BORDER] * 3 + [Style.TITLE] * 10 + [Style.BORDER] * 15
        assert style_at(rows, 14, 50) is Style.KEY
        assert style_at(rows, 14, 59) is Style.NORMAL

    def test_the_controls_panel_fits_80_by_22_above_the_message(self) -> None:
        lines = texts(render(MAIN, W, 22))
        assert [line[48:] for line in lines[1:21]] == [control(index) for index in range(20)]
        assert lines[21] == " ✔ Profile saved: /p/one-hand-right.toml".ljust(W)

    def test_waiting_without_a_profile(self) -> None:
        lines = texts(render(NONE, W, H))
        assert lines[0] == " Controller Layout Swapper" + " " * 29 + "○ waiting for controller "
        assert [line[:48] for line in lines[1:19]] == [
            *upper(["No profile", "Press p to load a profile", "On at load   OFF"], BIG_OFF),
            top("Stick speed", 48, "OFF"),
            left("Left   1.00  " + "█" * 5 + "░" * 5 + "  dead zone 0.00"),
            left("Right  1.00  " + "█" * 5 + "░" * 5 + "  dead zone 0.00"),
            bottom(48),
            top("Trigger booster", 48, "OFF"),
            left("LT  full at 100%      RT  full at 100%"),
            bottom(48),
            top("Swaps", 48),
            left("(no swaps in profile)"),
            bottom(48),
            " " * 48,
            " " * 48,
            " " * 48,
        ]
        assert lines[23] == " ✖ Default profile not set".ljust(W)

    def test_nine_swaps_wrap_into_lines_at_80_by_22(self) -> None:
        rows = render(replace(MAIN, swaps=NINE_SWAPS, master=False), W, 22)
        lines = texts(rows)
        assert [line[:48] for line in lines[13:22]] == [
            top("Swaps", 48, "not applied"),
            left("1 ■ Swap 1   2 □ Swap 2   3 ■ Swap 3"),
            left("4 □ Swap 4   5 ■ Swap 5   6 □ Swap 6"),
            left("7 ■ Swap 7   8 □ Swap 8"),
            left("9 ■ A very long label for a swap"),
            bottom(48),
            " " * 48,
            " " * 48,
            " ✔ Profile saved: /p/one-hand-right.toml".ljust(48),
        ]
        assert style_of(rows, 13, "not applied") is Style.DIM
        assert style_of(rows, 15, "4") is Style.KEY
        assert style_of(rows, 15, "□") is Style.DIM
        assert style_of(rows, 15, "Swap 4") is Style.DIM

    def test_two_swaps_that_fill_the_line_exactly_stay_in_it(self) -> None:
        swaps = (("a" * 16, True), ("b" * 17, True), ("c", True))
        lines = [line[:48] for line in texts(render(replace(MAIN, swaps=swaps), W, H))]
        assert lines[14:16] == [left("1 ■ " + "a" * 16 + "   2 ■ " + "b" * 17), left("3 ■ c")]

    def test_a_label_longer_than_a_line_is_shortened(self) -> None:
        line = texts(render(replace(MAIN, swaps=(("x" * 60, True),)), W, H))[14]
        assert line[:48] == left("1 ■ " + "x" * 39 + "…")

    def test_the_last_row_counts_the_swaps_that_do_not_fit(self) -> None:
        rows = render(replace(MAIN, swaps=THIRTY), W, 22)
        lines = [line[:48] for line in texts(rows)]
        assert lines[14:21] == [
            *[left(f"{n} ■ {n}" + "z" * 29) for n in range(1, 6)],
            left("6 ■ 6" + "z" * 29 + "   +3 more"),
            bottom(48),
        ]
        assert style_of(rows, 19, "+3 more") is Style.DIM

    def test_only_the_count_when_no_swap_fits_beside_it(self) -> None:
        lines = [line[:48] for line in texts(render(replace(MAIN, swaps=FORTY), W, 22))]
        assert lines[14:21] == [
            *[left(f"{n} ■ {n}" + "y" * 39) for n in range(1, 6)],
            left("+4 more"),
            bottom(48),
        ]

    def test_a_taller_terminal_shows_all_lines(self) -> None:
        lines = [line[:48] for line in texts(render(replace(MAIN, swaps=THIRTY), W, 26))]
        assert lines[14:25] == [
            *[left(f"{n} ■ {n}" + "z" * 29) for n in range(1, 10)],
            bottom(48),
            " " * 48,
        ]

    def test_the_key_table_shows_the_hold_time_with_one_decimal(self) -> None:
        line = texts(render(replace(MAIN, hold_ms=2500), W, H))[3]
        assert line[48:] == boxed("L3+R3    switch, hold 2.5 s", 28)

    def test_an_info_message_has_no_symbol(self) -> None:
        rows = render(replace(MAIN, message="Speed: on", tone=Tone.INFO), W, H)
        assert texts(rows)[23] == " Speed: on".ljust(W)
        assert style_of(rows, 23, "Speed: on") is Style.NORMAL


class TestCompactLayout:
    def test_profile_with_the_master_switch_off(self) -> None:
        assert texts(render(replace(MAIN, master=False), CW, CH)) == COMPACT_SCREEN

    def test_swaps_on_five_rows_count_the_rest_at_48_by_22(self) -> None:
        rows = render(replace(MAIN, swaps=THIRTY), CW, CH)
        assert texts(rows)[13:22] == [
            top("Swaps", CW),
            *[full(f"{n} ■ {n}" + "z" * 29) for n in range(1, 5)],
            full("5 ■ 5" + "z" * 29 + "   +4 more"),
            bottom(CW),
            " ✔ Profile saved: /p/one-hand-right.toml".ljust(CW),
            COMPACT_KEYS.ljust(CW),
        ]
        assert style_of(rows, 18, "+4 more") is Style.DIM

    def test_nine_swaps_wrap_into_lines_at_48_by_24(self) -> None:
        lines = texts(render(replace(MAIN, swaps=NINE_SWAPS), CW, 24))
        assert lines[13:19] == [
            top("Swaps", CW),
            full("1 ■ Swap 1   2 □ Swap 2   3 ■ Swap 3"),
            full("4 □ Swap 4   5 ■ Swap 5   6 □ Swap 6"),
            full("7 ■ Swap 7   8 □ Swap 8"),
            full("9 ■ A very long label for a swap"),
            bottom(CW),
        ]

    @pytest.mark.parametrize(
        ("device", "line"),
        [
            (Connected("Pad", "/dev/input/event5"), " ● Pad  /dev/input/event5"),
            (
                Connected(
                    "8BitDo Ultimate 2C Wireless Controller",
                    "/dev/input/by-id/" + "x" * 50 + "-event-joystick",
                ),
                " ● 8BitDo…  …" + "x" * 19 + "-event-joystick",
            ),
            (Waiting(), " ○ waiting for controller"),
        ],
    )
    def test_the_header_has_no_title_and_starts_at_column_1(
        self, device: Connected | Waiting, line: str
    ) -> None:
        assert texts(render(replace(MAIN, device=device), CW, CH))[0] == line.ljust(CW)

    def test_styles(self) -> None:
        rows = render(replace(MAIN, master=False), CW, CH)
        assert style_of(rows, 0, "●") is Style.ON
        assert style_of(rows, 2, BIG_OFF[0]) is Style.OFF
        assert style_of(rows, 20, "✔ Profile saved") is Style.SUCCESS
        assert style_of(rows, 21, "space") is Style.KEY
        assert style_of(rows, 21, "?") is Style.KEY
        assert style_of(rows, 21, " keys") is Style.NORMAL


class TestBigText:
    @pytest.mark.parametrize(("text", "rows"), [("ON", BIG_ON), ("OFF", BIG_OFF)])
    def test_block_letters_three_rows_high(self, text: str, rows: tuple[str, str, str]) -> None:
        assert big_text(text) == rows


class TestHeader:
    @pytest.mark.parametrize(
        ("device", "line"),
        [
            (
                Connected("Pad", "/dev/input/event5"),
                " Controller Layout Swapper" + " " * 29 + "● Pad  /dev/input/event5 ",
            ),
            (
                Connected(
                    "8BitDo Ultimate 2C Wireless Controller",
                    "/dev/input/by-id/" + "x" * 50 + "-event-joystick",
                ),
                " Controller Layout Swapper  ● 8BitDo…  …" + "x" * 24 + "-event-joystick ",
            ),
        ],
    )
    def test_the_name_is_shortened_first_then_the_path_keeps_its_end(
        self, device: Connected, line: str
    ) -> None:
        assert texts(render(replace(MAIN, device=device), W, H))[0] == line


class TestStyles:
    def test_main_screen_styles(self) -> None:
        rows = render(MAIN, W, H)
        assert style_of(rows, 0, "Controller Layout Swapper") is Style.TITLE
        assert style_of(rows, 0, "●") is Style.ON
        assert style_of(rows, 0, "8BitDo") is Style.NORMAL
        assert style_of(rows, 0, "/dev/input/event28") is Style.DIM
        assert style_of(rows, 1, "─") is Style.BORDER
        assert style_of(rows, 1, "Profile") is Style.TITLE
        assert style_of(rows, 1, "Switch") is Style.TITLE
        assert style_of(rows, 1, "Controls") is Style.TITLE
        assert style_of(rows, 2, "One-hand (right)") is Style.STRONG
        assert style_of(rows, 2, "★ default") is Style.WARN
        assert style_of(rows, 2, BIG_ON[0]) is Style.ON
        assert style_of(rows, 2, "space") is Style.KEY
        assert style_of(rows, 2, "switch on/off") is Style.NORMAL
        assert style_of(rows, 3, "one-hand-right.toml") is Style.DIM
        assert style_of(rows, 3, BIG_ON[1]) is Style.ON
        assert style_of(rows, 4, "ON") is Style.ON
        assert style_of(rows, 4, "● unsaved") is Style.WARN
        assert style_of(rows, 4, BIG_ON[2]) is Style.ON
        assert style_of(rows, 6, "ON") is Style.ON
        assert style_of(rows, 7, "1.00") is Style.NORMAL
        assert style_of(rows, 7, "█████") is Style.ACCENT
        assert style_of(rows, 7, "░░░░░") is Style.DIM
        assert style_of(rows, 7, "dead zone 0.00") is Style.DIM
        assert style_of(rows, 10, "Trigger booster") is Style.TITLE
        assert style_of(rows, 10, "ON") is Style.ON
        assert style_of(rows, 11, "LT") is Style.NORMAL
        assert style_of(rows, 11, "full at 100%") is Style.NORMAL
        assert style_of(rows, 11, "full at  50%") is Style.NORMAL
        assert style_of(rows, 14, "1") is Style.KEY
        assert style_of(rows, 14, "■") is Style.ON
        assert style_of(rows, 14, "Sticks") is Style.NORMAL
        assert style_of(rows, 14, "□") is Style.DIM
        assert style_of(rows, 14, "LB / RT") is Style.DIM
        assert style_of(rows, 23, "✔ Profile saved") is Style.SUCCESS

    def test_off_styles(self) -> None:
        rows = render(NONE, W, H)
        assert style_of(rows, 0, "○ waiting for controller") is Style.DIM
        assert style_of(rows, 2, "No profile") is Style.DIM
        assert style_of(rows, 3, "Press p to load a profile") is Style.DIM
        assert style_of(rows, 2, BIG_OFF[0]) is Style.OFF
        assert style_of(rows, 3, BIG_OFF[1]) is Style.OFF
        assert style_of(rows, 4, BIG_OFF[2]) is Style.OFF
        assert style_of(rows, 4, "OFF") is Style.OFF
        assert style_of(rows, 6, "OFF") is Style.OFF
        assert style_of(rows, 7, "1.00") is Style.DIM
        assert style_of(rows, 7, "█████") is Style.DIM
        assert style_of(rows, 10, "OFF") is Style.OFF
        assert style_of(rows, 11, "LT") is Style.NORMAL
        assert style_of(rows, 11, "RT") is Style.NORMAL
        assert style_of(rows, 11, "full at 100%") is Style.DIM
        assert style_of(rows, 14, "(no swaps in profile)") is Style.DIM
        assert style_of(rows, 23, "✖ Default profile not set") is Style.ERROR


class TestSpeedBar:
    @pytest.mark.parametrize(
        ("factor", "filled"), [(0.1, 1), (0.25, 1), (0.75, 4), (1.0, 5), (1.95, 10), (2.0, 10)]
    )
    def test_the_bar_fills_factor_times_5_rounded_half_up(self, factor: float, filled: int) -> None:
        speed = SpeedSettings(
            enabled=True, left=StickSpeed(factor, 0.0), right=StickSpeed(1.0, 0.0)
        )
        line = texts(render(replace(MAIN, speed=speed), W, H))[7]
        assert line[2:].startswith(
            f"Left   {factor:.2f}  " + "█" * filled + "░" * (10 - filled) + "  dead zone"
        )


class TestKeyTable:
    def test_a_box_in_the_middle_of_the_wide_layout(self) -> None:
        rows = render(replace(MAIN, overlay=KeysHelp()), W, H)
        lines = texts(rows)
        assert [line[24:56] for line in lines[1:23]] == [
            top("Keys", 32),
            *[boxed(text, 28) for text in CONTROLS],
            "├" + "─" * 30 + "┤",
            boxed("Esc close", 28),
            bottom(32),
        ]
        assert style_of(rows, 0, "Controller Layout Swapper") is Style.DIM
        assert style_of(rows, 1, "Keys") is Style.TITLE
        assert style_of(rows, 2, "space") is Style.KEY
        assert style_of(rows, 2, "switch on/off") is Style.NORMAL
        assert style_of(rows, 21, "Esc") is Style.KEY
        assert style_at(rows, 13, 26) is Style.BORDER
        assert style_at(rows, 13, 29) is Style.TITLE

    def test_a_box_in_the_middle_of_the_compact_layout_with_the_hold_time(self) -> None:
        lines = texts(render(replace(MAIN, hold_ms=500, overlay=KeysHelp()), CW, CH))
        assert lines[0][8:40] == top("Keys", 32)
        assert lines[2][8:40] == boxed("L3+R3    switch, hold 0.5 s", 28)
        assert lines[21][8:40] == bottom(32)

    def test_the_compact_box_lists_every_key(self) -> None:
        lines = texts(render(replace(MAIN, overlay=KeysHelp()), CW, CH))
        assert [line[8:40] for line in lines[1:19]] == [boxed(text, 28) for text in CONTROLS]
        assert lines[19][8:40] == "├" + "─" * 30 + "┤"
        assert lines[20][8:40] == boxed("Esc close", 28)


ENTRIES = (
    ListEntry("b.toml", "B", active=False, default=True, loadable=True),
    ListEntry("broken.toml", "/p/broken.toml: invalid TOML", False, False, False),
    ListEntry("one-hand-right.toml", "One-hand (right)", active=True, default=False, loadable=True),
)


class TestProfileList:
    def test_a_box_in_the_middle_over_the_dim_main_screen(self) -> None:
        rows = render(replace(MAIN, overlay=ProfileList(ENTRIES, selected=2)), W, H)
        lines = texts(rows)
        assert [line[4:76] for line in lines[8:15]] == [
            "╭─ Profiles " + "─" * 59 + "╮",
            entry_row(" ", "B", "b.toml", "★ default"),
            boxed("  " + "! broken.toml".ljust(22) + "  /p/broken.toml: invalid TOML", 68),
            entry_row("▶", "One-hand (right)", "one-hand-right.toml", "active"),
            "├" + "─" * 70 + "┤",
            boxed(LIST_KEYS, 68),
            "╰" + "─" * 70 + "╯",
        ]
        assert [line[:4] + line[76:] for line in lines[8:15]] == [
            WIDE_SCREEN[row][:4] + WIDE_SCREEN[row][76:] for row in range(8, 15)
        ]
        assert lines[:8] == WIDE_SCREEN[:8]
        assert lines[15:] == WIDE_SCREEN[15:]

    def test_styles(self) -> None:
        rows = render(replace(MAIN, overlay=ProfileList(ENTRIES, selected=2)), W, H)
        assert style_of(rows, 0, "Controller Layout Swapper") is Style.DIM
        assert style_of(rows, 2, "One-hand (right)") is Style.DIM
        assert style_of(rows, 2, "space") is Style.DIM
        assert style_of(rows, 8, "Profiles") is Style.TITLE
        assert style_of(rows, 9, "B") is Style.NORMAL
        assert style_of(rows, 9, "b.toml") is Style.DIM
        assert style_of(rows, 9, "★ default") is Style.WARN
        assert style_of(rows, 10, "! broken.toml") is Style.ERROR
        assert style_of(rows, 10, "/p/broken.toml: invalid TOML") is Style.DIM
        assert style_of(rows, 11, "▶ One-hand (right)") is Style.SELECTED
        assert style_of(rows, 11, "active") is Style.SELECTED
        assert style_of(rows, 13, "Enter") is Style.KEY
        assert style_of(rows, 13, "load") is Style.NORMAL

    def test_active_and_default_marks_together(self) -> None:
        entry = ListEntry("a.toml", "A", active=True, default=True, loadable=True)
        rows = render(replace(MAIN, overlay=ProfileList((entry, *ENTRIES[:1]), 1)), W, H)
        assert texts(rows)[10][4:76] == entry_row(" ", "A", "a.toml", "active ★ default")
        assert style_of(rows, 10, "active") is Style.ACCENT

    def test_an_empty_list(self) -> None:
        rows = render(replace(NONE, overlay=ProfileList((), 0)), W, H)
        assert [line[4:76] for line in texts(rows)[9:14]] == [
            "╭─ Profiles " + "─" * 59 + "╮",
            boxed("(no profiles)", 68),
            "├" + "─" * 70 + "┤",
            boxed(LIST_KEYS, 68),
            "╰" + "─" * 70 + "╯",
        ]
        assert style_of(rows, 10, "(no profiles)") is Style.DIM

    @pytest.mark.parametrize(
        ("selected", "first", "range_text"),
        [(19, 3, " 3\N{EN DASH}20 of 20 "), (0, 1, " 1\N{EN DASH}18 of 20 ")],
    )
    def test_a_long_list_scrolls_to_the_selection(
        self, selected: int, first: int, range_text: str
    ) -> None:
        rows = render(replace(MAIN, overlay=ProfileList(TWENTY, selected)), W, H)
        lines = [line[4:76] for line in texts(rows)]
        assert lines[1] == "╭─ Profiles " + "─" * 59 + "╮"
        assert lines[2:20] == [
            entry_row("▶" if n == selected + 1 else " ", f"P{n:02}", f"p{n:02}.toml")
            for n in range(first, first + 18)
        ]
        assert lines[20] == "├" + "─" * 57 + range_text + "─┤"
        assert lines[21] == boxed(LIST_KEYS, 68)
        assert lines[22] == "╰" + "─" * 70 + "╯"

    def test_a_lower_screen_shows_fewer_entries(self) -> None:
        lines = texts(render(replace(MAIN, overlay=ProfileList(TWENTY, 0)), W, 22))
        assert lines[18][4:76] == "├" + "─" * 57 + " 1\N{EN DASH}16 of 20 ─┤"


class TestNarrowProfileList:
    def test_names_and_marks_without_the_file_column_and_keys_in_two_rows(self) -> None:
        rows = render(replace(MAIN, overlay=ProfileList(ENTRIES, selected=2)), CW, CH)
        lines = texts(rows)
        assert [line[4:44] for line in lines[7:15]] == [
            top("Profiles", 40),
            boxed("  B".ljust(35) + "★", 36),
            boxed("  ! broken.toml  /p/broken.toml: in…", 36),
            boxed("▶ One-hand (right)".ljust(30) + "active", 36),
            "├" + "─" * 38 + "┤",
            boxed("Enter load  d default  n new", 36),
            boxed("r rename  x delete  Esc close", 36),
            bottom(40),
        ]
        assert style_of(rows, 8, "★") is Style.WARN
        assert style_of(rows, 9, "! broken.toml") is Style.ERROR
        assert style_of(rows, 9, "/p/broken.toml: in…") is Style.DIM
        assert style_of(rows, 10, "active") is Style.SELECTED
        assert style_of(rows, 13, "r") is Style.KEY

    def test_a_long_name_is_shortened_before_both_marks(self) -> None:
        entry = ListEntry("a.toml", "A profile with a very long name", True, True, True)
        line = texts(render(replace(MAIN, overlay=ProfileList((entry,), 0)), CW, CH))[9]
        assert line[4:44] == boxed("▶ A profile with a very lo…" + " active ★", 36)

    def test_a_long_list_shows_fewer_entries_for_the_second_key_row(self) -> None:
        lines = texts(render(replace(MAIN, overlay=ProfileList(TWENTY, 0)), CW, CH))
        assert lines[1][4:44] == top("Profiles", 40)
        assert lines[17][4:44] == "├" + "─" * 25 + " 1\N{EN DASH}15 of 20 ─┤"

    @pytest.mark.parametrize(
        ("width", "line"),
        [
            (79, boxed("  " + "B".ljust(22) + "  " + "b.toml".ljust(22) + "  ★ default", 67)),
            (78, boxed("  " + "B".ljust(22) + "  " + "b.toml".ljust(22) + "  ★ default", 66)),
            (73, boxed("  B".ljust(60) + "★", 61)),
        ],
    )
    def test_the_file_column_shows_from_66_content_cells(self, width: int, line: str) -> None:
        lines = texts(render(replace(MAIN, overlay=ProfileList(ENTRIES, 2)), width, H))
        left_edge = (width - min(width - 8, 72)) // 2
        assert lines[9][left_edge : left_edge + len(line)] == line
        assert lines[13][left_edge:].startswith(boxed(LIST_KEYS, len(line) - 4))


class TestPrompts:
    def test_unsaved_prompt(self) -> None:
        overlay = UnsavedPrompt(profile_name="One-hand (right)", target_name="SnowRunner")
        rows = render(replace(MAIN, overlay=overlay), W, H)
        assert [line[19:60] for line in texts(rows)[9:15]] == [
            "╭─ Unsaved changes " + "─" * 21 + "╮",
            boxed("One-hand (right) has unsaved changes.", 37),
            boxed("w  save, then load SnowRunner", 37),
            boxed("n  discard, then load SnowRunner", 37),
            boxed("Esc  back", 37),
            "╰" + "─" * 39 + "╯",
        ]
        assert style_of(rows, 11, "w") is Style.KEY
        assert style_of(rows, 12, "n") is Style.KEY
        assert style_of(rows, 13, "Esc") is Style.KEY

    def test_name_entry_for_a_new_profile(self) -> None:
        overlay = NameEntry(text="Snow", renaming=None, file="snow.toml")
        rows = render(replace(MAIN, overlay=overlay), W, H)
        assert [line[12:68] for line in texts(rows)[9:14]] == [
            "╭─ New profile " + "─" * 40 + "╮",
            boxed("Name: Snow█", 52),
            boxed("File: snow.toml", 52),
            boxed("Enter create  Esc back", 52),
            "╰" + "─" * 54 + "╯",
        ]
        assert style_of(rows, 10, "█") is Style.KEY
        assert style_of(rows, 11, "File: snow.toml") is Style.DIM
        assert style_of(rows, 12, "Enter") is Style.KEY

    def test_name_entry_for_a_rename_with_a_long_name(self) -> None:
        overlay = NameEntry(text="x" * 60, renaming="b.toml", file="x" * 60 + ".toml")
        lines = texts(render(replace(MAIN, overlay=overlay), W, H))
        assert [line[12:68] for line in lines[9:13]] == [
            "╭─ Rename b.toml " + "─" * 38 + "╮",
            boxed("Name: …" + "x" * 44 + "█", 52),
            boxed("File: " + "x" * 45 + "…", 52),
            boxed("Enter rename  Esc back", 52),
        ]

    def test_delete_prompt(self) -> None:
        rows = render(replace(MAIN, overlay=DeletePrompt(file="b.toml", name="B")), W, H)
        assert [line[20:60] for line in texts(rows)[9:14]] == [
            "╭─ Move to trash " + "─" * 22 + "╮",
            boxed("B (b.toml)", 36),
            boxed("y  move to the trash", 36),
            boxed("Esc  back", 36),
            "╰" + "─" * 38 + "╯",
        ]
        assert style_of(rows, 11, "y") is Style.KEY

    UPDATE_LINES = (
        "Installed: 0.2.0 (dbd838a)",
        "Closes the tool, installs the latest",
        "version and starts the tool again.",
        "The game loses the pad until then.",
        "y  update",
        "Esc  back",
    )

    def test_update_prompt(self) -> None:
        rows = render(replace(MAIN, overlay=UpdatePrompt(version="0.2.0 (dbd838a)")), W, H)
        assert [line[20:60] for line in texts(rows)[8:16]] == [
            top("Update", 40),
            *[boxed(text, 36) for text in self.UPDATE_LINES],
            bottom(40),
        ]
        assert style_of(rows, 8, "Update") is Style.TITLE
        assert style_of(rows, 9, "Installed: 0.2.0 (dbd838a)") is Style.NORMAL
        assert [span.style for span in rows[13] if span.text == "y"] == [Style.KEY]
        assert style_of(rows, 13, "  update ") is Style.NORMAL
        assert [span.style for span in rows[14] if span.text == "Esc"] == [Style.KEY]

    def test_update_prompt_in_the_compact_layout(self) -> None:
        lines = texts(render(replace(MAIN, overlay=UpdatePrompt(version="0.2.0")), CW, CH))
        assert [line[4:44] for line in lines[7:15]] == [
            top("Update", 40),
            boxed("Installed: 0.2.0", 36),
            *[boxed(text, 36) for text in self.UPDATE_LINES[1:]],
            bottom(40),
        ]


EDITED = (
    SwapListEntry("Sticks", "Left stick ↔ Right stick", enabled=True),
    SwapListEntry("LT / RB", "LT ↔ RB", enabled=True),
    SwapListEntry("A very long label for the third swap", "LB ↔ RT", enabled=False),
)
EDITOR_KEYS = "n new  r rename  x delete  ←→ threshold  Esc close"
EDITOR_KEYS_ROWS = ("n new  r rename  x delete", "←→ threshold  Esc close")
WITH_ENTRY = (
    SwapListEntry("Bumpers", "LB ↔ RB", enabled=True),
    SwapListEntry("RT button", "RT as button, 10%", enabled=True, threshold=10),
    SwapListEntry("A long label for the LT button", "LT as button, 95%", False, threshold=95),
)
CONTROL_NAMES = (
    "A",
    "B",
    "X",
    "Y",
    "LB",
    "RB",
    "Back",
    "Start",
    "Guide",
    "L3",
    "R3",
    "LT",
    "RT",
    "Left stick",
    "Right stick",
)


def swap_row(pointer: str, number: int, toggle: str, label: str, pair: str) -> str:
    return boxed(f"{pointer} {number} {toggle} {label.ljust(24)}  {pair}", 56)


class TestSwapEditor:
    def test_a_box_with_the_pair_column_in_the_wide_layout(self) -> None:
        rows = render(replace(MAIN, overlay=SwapEditor(EDITED, selected=1)), W, H)
        lines = texts(rows)
        assert [line[10:70] for line in lines[8:15]] == [
            top("Swaps", 60),
            swap_row(" ", 1, "■", "Sticks", "Left stick ↔ Right stick"),
            swap_row("▶", 2, "■", "LT / RB", "LT ↔ RB"),
            swap_row(" ", 3, "□", "A very long label for t…", "LB ↔ RT"),
            "├" + "─" * 58 + "┤",
            boxed(EDITOR_KEYS, 56),
            bottom(60),
        ]
        assert lines[:8] == WIDE_SCREEN[:8]

    def test_styles(self) -> None:
        rows = render(replace(MAIN, overlay=SwapEditor(EDITED, selected=1)), W, H)
        assert style_of(rows, 8, "Swaps") is Style.TITLE
        assert style_at(rows, 9, 14) is Style.KEY
        assert style_at(rows, 9, 16) is Style.ON
        assert style_at(rows, 9, 18) is Style.NORMAL
        assert style_at(rows, 9, 44) is Style.DIM
        assert style_at(rows, 11, 16) is Style.OFF
        assert {style_at(rows, 10, column) for column in range(11, 69)} == {Style.SELECTED}
        assert style_of(rows, 13, "n") is Style.KEY
        assert style_of(rows, 13, " new") is Style.NORMAL
        assert style_of(rows, 13, "←→") is Style.KEY
        assert style_of(rows, 13, " threshold") is Style.NORMAL

    def test_a_narrow_box_has_no_pair_column(self) -> None:
        lines = texts(render(replace(MAIN, overlay=SwapEditor(EDITED, selected=0)), CW, CH))
        assert [line[4:44] for line in lines[7:15]] == [
            top("Swaps", 40),
            boxed("▶ 1 ■ Sticks", 36),
            boxed("  2 ■ LT / RB", 36),
            boxed("  3 □ A very long label for the thi…", 36),
            "├" + "─" * 38 + "┤",
            *[boxed(row, 36) for row in EDITOR_KEYS_ROWS],
            bottom(40),
        ]

    @pytest.mark.parametrize(("width", "shown"), [(68, True), (67, False)])
    def test_the_pair_column_shows_from_56_content_cells(self, width: int, shown: bool) -> None:
        lines = texts(render(replace(MAIN, overlay=SwapEditor(EDITED, selected=0)), width, H))
        assert ("Left stick ↔ Right stick" in lines[9]) is shown

    @pytest.mark.parametrize(("width", "rows"), [(62, (EDITOR_KEYS,)), (61, EDITOR_KEYS_ROWS)])
    def test_the_keys_take_two_rows_below_50_content_cells(
        self, width: int, rows: tuple[str, ...]
    ) -> None:
        lines = texts(render(replace(MAIN, overlay=SwapEditor(EDITED, selected=0)), width, H))
        inner = min(width - 8, 60) - 4
        left_edge = (width - inner - 4) // 2
        keys_row = (H - 3 - len(EDITED) - len(rows)) // 2 + 1 + len(EDITED) + 1
        assert [
            line[left_edge : left_edge + inner + 4]
            for line in lines[keys_row : keys_row + len(rows) + 1]
        ] == [*[boxed(row, inner) for row in rows], bottom(inner + 4)]

    def test_entry_rows_in_the_wide_layout(self) -> None:
        rows = render(replace(MAIN, overlay=SwapEditor(WITH_ENTRY, selected=1)), W, H)
        assert [line[10:70] for line in texts(rows)[9:12]] == [
            swap_row(" ", 1, "■", "Bumpers", "LB ↔ RB"),
            swap_row("▶", 2, "■", "RT button", "RT as button, 10%"),
            swap_row(" ", 3, "□", "A long label for the LT…", "LT as button, 95%"),
        ]

    def test_entry_rows_end_with_the_threshold_in_a_narrow_box(self) -> None:
        rows = render(replace(MAIN, overlay=SwapEditor(WITH_ENTRY, selected=0)), CW, CH)
        assert [line[4:44] for line in texts(rows)[8:11]] == [
            boxed("▶ 1 ■ Bumpers", 36),
            boxed("  2 ■ RT button".ljust(33) + "10%", 36),
            boxed("  3 □ A long label for the LT b… 95%", 36),
        ]
        assert style_of(rows, 9, "10%") is Style.DIM
        assert style_of(rows, 9, "RT button") is Style.NORMAL

    def test_an_empty_list(self) -> None:
        rows = render(replace(MAIN, overlay=SwapEditor((), selected=0)), W, H)
        assert [line[10:70] for line in texts(rows)[9:14]] == [
            top("Swaps", 60),
            boxed("(no swaps)", 56),
            "├" + "─" * 58 + "┤",
            boxed(EDITOR_KEYS, 56),
            bottom(60),
        ]
        assert style_of(rows, 10, "(no swaps)") is Style.DIM


class TestControlPicker:
    def test_every_control_fits_the_wide_layout(self) -> None:
        overlay = ControlPicker("New swap: first control", CONTROL_NAMES, selected=4)
        rows = render(replace(MAIN, overlay=overlay), W, H)
        lines = [line[20:60] for line in texts(rows)]
        assert lines[2:21] == [
            top("New swap: first control", 40),
            *[boxed(("▶ " if n == 4 else "  ") + name, 36) for n, name in enumerate(CONTROL_NAMES)],
            "├" + "─" * 38 + "┤",
            boxed("Enter choose  Esc back", 36),
            bottom(40),
        ]
        assert {style_at(rows, 7, column) for column in range(21, 59)} == {Style.SELECTED}
        assert style_at(rows, 6, 24) is Style.NORMAL
        assert style_of(rows, 19, "Enter") is Style.KEY

    @pytest.mark.parametrize(
        ("selected", "first", "range_text"),
        [(0, 0, " 1\N{EN DASH}16 of 17 "), (16, 1, " 2\N{EN DASH}17 of 17 ")],
    )
    def test_a_lower_screen_scrolls_to_the_selection(
        self, selected: int, first: int, range_text: str
    ) -> None:
        names = (*CONTROL_NAMES, "One more", "Last")
        overlay = ControlPicker("New swap: LB with", names, selected)
        lines = [line[4:44] for line in texts(render(replace(MAIN, overlay=overlay), CW, CH))]
        assert lines[1] == top("New swap: LB with", 40)
        assert lines[2:18] == [
            boxed(("▶ " if n == selected else "  ") + names[n], 36)
            for n in range(first, first + 16)
        ]
        assert lines[18] == "├" + "─" * (38 - 1 - len(range_text)) + range_text + "─┤"
        assert lines[19] == boxed("Enter choose  Esc back", 36)
        assert lines[20] == bottom(40)


class TestSwapBoxes:
    def test_label_entry(self) -> None:
        rows = render(replace(MAIN, overlay=LabelEntry("Sticks")), W, H)
        assert [line[12:68] for line in texts(rows)[10:14]] == [
            top("Rename swap", 56),
            boxed("Label: Sticks█", 52),
            boxed("Enter rename  Esc back", 52),
            bottom(56),
        ]
        assert style_of(rows, 11, "█") is Style.KEY
        assert style_of(rows, 12, "Enter") is Style.KEY

    def test_a_long_label_keeps_its_end_in_the_compact_layout(self) -> None:
        lines = texts(render(replace(MAIN, overlay=LabelEntry("x" * 39 + "y")), CW, CH))
        assert lines[10][4:44] == boxed("Label: …" + "x" * 26 + "y█", 36)

    def test_swap_delete_prompt(self) -> None:
        overlay = SwapDeletePrompt("Sticks", "Left stick ↔ Right stick")
        rows = render(replace(MAIN, overlay=overlay), W, H)
        assert [line[20:60] for line in texts(rows)[9:14]] == [
            top("Delete swap", 40),
            boxed("Sticks (Left stick ↔ Right stick)", 36),
            boxed("y  delete", 36),
            boxed("Esc  back", 36),
            bottom(40),
        ]
        assert style_of(rows, 11, "y") is Style.KEY


class TestCharacters:
    def test_wide_characters_keep_the_borders_in_place(self) -> None:
        rows = render(replace(MAIN, profile_name="ゲーム設定", default=False), W, H)
        assert texts(rows)[2].startswith("│ ゲーム設定" + " " * 16 + " ││   " + BIG_ON[0])
        assert widths(rows)[2] == W

    def test_non_printable_characters_show_as_question_marks(self) -> None:
        line = texts(render(replace(MAIN, profile_name="Tab\there", default=False), W, H))[2]
        assert line.startswith("│ Tab?here ")

    def test_a_combining_character_stays_with_its_letter(self) -> None:
        rows = render(replace(MAIN, profile_name="Café", default=False), W, H)
        assert texts(rows)[2].startswith("│ Café" + " " * 22 + " ││")
        assert widths(rows)[2] == W

    @pytest.mark.parametrize(
        ("message", "line"),
        [
            ("a" * 40 + "設定", " ✔ a" + bottom(40) + " 定 "),
            ("設定", " ✔  " + bottom(40) + "    "),
        ],
        ids=["right edge over the first half", "left edge over the second half"],
    )
    def test_an_overlay_over_half_of_a_wide_character_leaves_a_space(
        self, message: str, line: str
    ) -> None:
        model = replace(MAIN, message=message, overlay=ProfileList(TWENTY, 0))
        rows = render(model, CW, CH)
        assert texts(rows)[20] == line
        assert widths(rows)[20] == CW


class TestWindowSaveBox:
    def test_wide(self) -> None:
        box = WindowSaveBox("Side screen", "Hack", 13, 93, 27, default=True)
        rows = render(replace(MAIN, overlay=box), W, H)
        assert [line[12:68] for line in texts(rows)[8:16]] == [
            top("Save window", 56),
            boxed("Name: Side screen█", 52),
            boxed(f"{'Font: Hack 13':<50}↑↓", 52),
            boxed("Size: 93 \N{MULTIPLICATION SIGN} 27", 52),
            boxed(f"{'Default: yes':<49}Tab", 52),
            "├" + "─" * 54 + "┤",
            boxed("Enter save  Esc back", 52),
            bottom(56),
        ]
        assert style_of(rows, 9, "█") is Style.KEY
        assert style_of(rows, 10, "↑↓") is Style.KEY
        assert style_of(rows, 12, "Tab") is Style.KEY
        assert style_of(rows, 14, "Enter") is Style.KEY
        assert style_of(rows, 11, "Size") is Style.NORMAL

    def test_compact_shortens_the_family_and_keeps_the_end_of_the_name(self) -> None:
        box = WindowSaveBox(
            "n" * 39 + "e", "MesloLGL Nerd Font Mono Extra", 100, 48, 20, default=False
        )
        lines = texts(render(replace(MAIN, overlay=box), CW, CH))
        assert [line[4:44] for line in lines[7:15]] == [
            top("Save window", 40),
            boxed("Name: …" + "n" * 27 + "e█", 36),
            boxed("Font: MesloLGL Nerd Font Mon… 100 ↑↓", 36),
            boxed("Size: 48 \N{MULTIPLICATION SIGN} 20", 36),
            boxed(f"{'Default: no':<33}Tab", 36),
            "├" + "─" * 38 + "┤",
            boxed("Enter save  Esc back", 36),
            bottom(40),
        ]


class TestBoosterPanel:
    @pytest.mark.parametrize(
        ("booster", "row"),
        [
            (BoosterSettings(True, lt=0.1, rt=1.0), "LT  full at  10%      RT  full at 100%"),
            (BoosterSettings(True, lt=0.55, rt=0.95), "LT  full at  55%      RT  full at  95%"),
        ],
    )
    def test_both_values_in_one_row(self, booster: BoosterSettings, row: str) -> None:
        lines = texts(render(replace(MAIN, booster=booster), W, H))
        assert lines[11][:48] == left(row)

    def test_the_compact_panel_off(self) -> None:
        model = replace(MAIN, booster=BoosterSettings(False, lt=1.0, rt=0.5))
        rows = render(model, CW, CH)
        assert texts(rows)[10:13] == [
            top("Trigger booster", CW, "OFF"),
            full(BOOSTER_ROW),
            bottom(CW),
        ]
        assert style_of(rows, 10, "OFF") is Style.OFF
        assert style_of(rows, 11, "full at  50%") is Style.DIM


class TestBoosterBox:
    def test_a_box_in_the_middle_of_the_wide_layout(self) -> None:
        overlay = BoosterBox(BoosterSettings(True, lt=1.0, rt=0.5), Trigger.LT)
        rows = render(replace(MAIN, overlay=overlay), W, H)
        assert [line[20:60] for line in texts(rows)[9:15]] == [
            top("Trigger booster", 40, "ON"),
            boxed("▶ LT  full at 100%", 36),
            boxed("  RT  full at  50%", 36),
            "├" + "─" * 38 + "┤",
            boxed("←→ - +  t on/off  Esc close", 36),
            bottom(40),
        ]
        assert style_of(rows, 9, "Trigger booster") is Style.TITLE
        assert style_of(rows, 9, "ON") is Style.ON
        assert {style_at(rows, 10, column) for column in range(21, 59)} == {Style.SELECTED}
        assert style_at(rows, 11, 24) is Style.NORMAL
        assert style_at(rows, 11, 28) is Style.NORMAL
        assert style_of(rows, 13, "←→") is Style.KEY
        assert style_of(rows, 13, " - +") is Style.NORMAL
        assert style_of(rows, 13, "t") is Style.KEY

    def test_the_selected_rt_and_the_booster_off_in_the_compact_layout(self) -> None:
        overlay = BoosterBox(BoosterSettings(False, lt=0.35, rt=1.0), Trigger.RT)
        rows = render(replace(MAIN, overlay=overlay), CW, CH)
        assert [line[4:44] for line in texts(rows)[8:14]] == [
            top("Trigger booster", 40, "OFF"),
            boxed("  LT  full at  35%", 36),
            boxed("▶ RT  full at 100%", 36),
            "├" + "─" * 38 + "┤",
            boxed("←→ - +  t on/off  Esc close", 36),
            bottom(40),
        ]
        assert style_of(rows, 8, "OFF") is Style.OFF
        assert style_at(rows, 9, 8) is Style.NORMAL
        assert style_at(rows, 9, 12) is Style.DIM
        assert {style_at(rows, 10, column) for column in range(5, 43)} == {Style.SELECTED}
