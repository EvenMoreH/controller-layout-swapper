from dataclasses import replace

import pytest

from controller_layout_swapper.app import (
    Connected,
    DeletePrompt,
    ListEntry,
    NameEntry,
    ProfileList,
    ScreenModel,
    Tone,
    UnsavedPrompt,
    Waiting,
)
from controller_layout_swapper.profile import DEFAULT_SPEED, SpeedSettings, StickSpeed
from controller_layout_swapper.view import Row, Style, cell_width, render

W, H = 80, 24
BLANK = " " * W
KEYS_1 = " space switch  1-9 swap  w save  r reload  o on at load  p profiles  q quit"
KEYS_2 = " s speed  z/x left speed -/+  c/v right speed -/+  Z/X C/V dead zone -/+"
LIST_KEYS = "Enter load  d default  n new  r rename  x delete  Esc close"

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


def panels(left: str, right: str) -> str:
    """A content row of the Profile and Stick speed panels at 80 columns."""
    return f"│ {left.ljust(36)} ││ {right.ljust(36)} │"


def wide(content: str) -> str:
    """A content row of a full-width panel at 80 columns."""
    return f"│ {content.ljust(76)} │"


def boxed(content: str, inner: int) -> str:
    return f"│ {content.ljust(inner)} │"


def entry_row(pointer: str, name: str, file: str, tags: str = "") -> str:
    return boxed(f"{pointer} {name.ljust(22)}  {file.ljust(22)}  {tags}", 68)


PANELS_TOP = "╭─ Profile " + "─" * 28 + "╮" + "╭─ Stick speed " + "─" * 19 + " ON ─╮"
PANELS_BOTTOM = "╰" + "─" * 38 + "╯" + "╰" + "─" * 38 + "╯"

MAIN_SCREEN = [
    " Controller Layout Swapper" + " " * 3 + "● 8BitDo Ultimate 2C Wireless…  /dev/input/event28 ",
    PANELS_TOP,
    panels("One-hand (right)" + " " * 11 + "★ default", "Left    1.00  " + "█" * 5 + "░" * 5),
    panels("one-hand-right.toml", " " * 8 + "dead zone 0.00"),
    panels(
        "Switch" + " " * 7 + " ON " + "  hold L3+R3 1.0 s", "Right   0.60  " + "█" * 3 + "░" * 7
    ),
    panels("On at load   ON" + " " * 12 + "● unsaved", " " * 8 + "dead zone 0.25"),
    PANELS_BOTTOM,
    "╭─ Swaps " + "─" * 70 + "╮",
    wide("1 ■ Sticks".ljust(25) + "2 ■ LT / RB".ljust(25) + "3 □ LB / RT"),
    "╰" + "─" * 78 + "╯",
    *[BLANK] * 11,
    " ✔ Profile saved: /p/one-hand-right.toml".ljust(W),
    KEYS_1.ljust(W),
    KEYS_2.ljust(W),
]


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
    @pytest.mark.parametrize(("width", "height"), [(80, 24), (80, 20), (120, 40)])
    def test_every_row_has_the_width(self, width: int, height: int) -> None:
        rows = render(MAIN, width, height)
        assert len(rows) == height
        assert widths(rows) == [width] * height

    def test_a_wider_screen_splits_the_panels_at_half_width(self) -> None:
        lines = texts(render(MAIN, 120, 40))
        assert lines[0].endswith("● 8BitDo Ultimate 2C Wireless Controller  /dev/input/event28 ")
        assert lines[1] == (
            "╭─ Profile " + "─" * 48 + "╮" + "╭─ Stick speed " + "─" * 39 + " ON ─╮"
        )
        assert lines[37:] == [
            " ✔ Profile saved: /p/one-hand-right.toml".ljust(120),
            KEYS_1.ljust(120),
            KEYS_2.ljust(120),
        ]

    @pytest.mark.parametrize(
        ("width", "height", "row", "line"),
        [
            (
                79,
                30,
                15,
                " " * 18
                + "Terminal too small: 79 \N{MULTIPLICATION SIGN} 30, needs 80 \N{MULTIPLICATION SIGN} 20"
                + " " * 19,
            ),
            (
                80,
                19,
                9,
                " " * 19
                + "Terminal too small: 80 \N{MULTIPLICATION SIGN} 19, needs 80 \N{MULTIPLICATION SIGN} 20"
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


class TestMainScreen:
    def test_connected_profile_with_swaps_and_speed(self) -> None:
        assert texts(render(MAIN, W, H)) == MAIN_SCREEN

    def test_waiting_without_a_profile(self) -> None:
        assert texts(render(NONE, W, H)) == [
            " Controller Layout Swapper" + " " * 29 + "○ waiting for controller ",
            "╭─ Profile " + "─" * 28 + "╮" + "╭─ Stick speed " + "─" * 18 + " OFF ─╮",
            panels("No profile", "Left    1.00  " + "█" * 5 + "░" * 5),
            panels("Press p to load a profile", " " * 8 + "dead zone 0.00"),
            panels(
                "Switch" + " " * 7 + " OFF " + "  hold L3+R3 1.0 s",
                "Right   1.00  " + "█" * 5 + "░" * 5,
            ),
            panels("On at load   OFF", " " * 8 + "dead zone 0.00"),
            PANELS_BOTTOM,
            "╭─ Swaps " + "─" * 70 + "╮",
            wide("(no swaps in profile)"),
            "╰" + "─" * 78 + "╯",
            *[BLANK] * 11,
            " ✖ Default profile not set".ljust(W),
            KEYS_1.ljust(W),
            KEYS_2.ljust(W),
        ]

    def test_an_info_message_has_no_symbol(self) -> None:
        rows = render(replace(MAIN, message="Speed: on", tone=Tone.INFO), W, H)
        assert texts(rows)[21] == " Speed: on".ljust(W)
        assert style_of(rows, 21, "Speed: on") is Style.NORMAL

    def test_hold_time_has_one_decimal(self) -> None:
        line = texts(render(replace(MAIN, hold_ms=2500), W, H))[4]
        assert line.startswith("│ Switch" + " " * 7 + " ON " + "  hold L3+R3 2.5 s ")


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
        assert style_of(rows, 1, "ON") is Style.ON
        assert style_of(rows, 2, "One-hand (right)") is Style.STRONG
        assert style_of(rows, 2, "★ default") is Style.WARN
        assert style_of(rows, 2, "1.00") is Style.NORMAL
        assert style_of(rows, 2, "█████") is Style.ACCENT
        assert style_of(rows, 2, "░░░░░") is Style.DIM
        assert style_of(rows, 3, "one-hand-right.toml") is Style.DIM
        assert style_of(rows, 3, "dead zone 0.00") is Style.DIM
        assert style_of(rows, 4, " ON ") is Style.BADGE_ON
        assert style_of(rows, 4, "hold L3+R3 1.0 s") is Style.DIM
        assert style_of(rows, 5, "ON") is Style.ON
        assert style_of(rows, 5, "● unsaved") is Style.WARN
        assert style_of(rows, 8, "1") is Style.KEY
        assert style_of(rows, 8, "■") is Style.ON
        assert style_of(rows, 8, "Sticks") is Style.NORMAL
        assert style_of(rows, 8, "□") is Style.DIM
        assert style_of(rows, 8, "LB / RT") is Style.DIM
        assert style_of(rows, 21, "✔ Profile saved") is Style.SUCCESS
        assert style_of(rows, 22, "space") is Style.KEY
        assert style_of(rows, 22, "switch") is Style.NORMAL
        assert style_of(rows, 23, "Z/X C/V") is Style.KEY

    def test_off_styles(self) -> None:
        rows = render(NONE, W, H)
        assert style_of(rows, 0, "○ waiting for controller") is Style.DIM
        assert style_of(rows, 1, "OFF") is Style.OFF
        assert style_of(rows, 2, "No profile") is Style.DIM
        assert style_of(rows, 2, "1.00") is Style.DIM
        assert style_of(rows, 2, "█████") is Style.DIM
        assert style_of(rows, 3, "Press p to load a profile") is Style.DIM
        assert style_of(rows, 4, " OFF ") is Style.BADGE_OFF
        assert style_of(rows, 5, "OFF") is Style.OFF
        assert style_of(rows, 8, "(no swaps in profile)") is Style.DIM
        assert style_of(rows, 21, "✖ Default profile not set") is Style.ERROR


class TestSpeedBar:
    @pytest.mark.parametrize(
        ("factor", "filled"), [(0.1, 1), (0.25, 1), (0.75, 4), (1.0, 5), (1.95, 10), (2.0, 10)]
    )
    def test_the_bar_fills_factor_times_5_rounded_half_up(self, factor: float, filled: int) -> None:
        speed = SpeedSettings(
            enabled=True, left=StickSpeed(factor, 0.0), right=StickSpeed(1.0, 0.0)
        )
        line = texts(render(replace(MAIN, speed=speed), W, H))[2]
        assert line[42:].startswith(
            f"Left    {factor:.2f}  " + "█" * filled + "░" * (10 - filled) + " "
        )


class TestSwaps:
    def test_nine_swaps_in_three_rows_with_a_shortened_label_and_the_switch_off(self) -> None:
        swaps = (
            *((f"Swap {n}", n % 2 == 1) for n in range(1, 9)),
            ("A very long label for a swap", True),
        )
        rows = render(replace(MAIN, swaps=swaps, master=False), W, H)
        assert texts(rows)[7:12] == [
            "╭─ Swaps " + "─" * 56 + " not applied ─╮",
            wide("1 ■ Swap 1".ljust(25) + "2 □ Swap 2".ljust(25) + "3 ■ Swap 3"),
            wide("4 □ Swap 4".ljust(25) + "5 ■ Swap 5".ljust(25) + "6 □ Swap 6"),
            wide("7 ■ Swap 7".ljust(25) + "8 □ Swap 8".ljust(25) + "9 ■ A very long label f…"),
            "╰" + "─" * 78 + "╯",
        ]
        assert style_of(rows, 7, "not applied") is Style.DIM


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
            MAIN_SCREEN[row][:4] + MAIN_SCREEN[row][76:] for row in range(8, 15)
        ]
        assert lines[:8] == MAIN_SCREEN[:8]
        assert lines[15:] == MAIN_SCREEN[15:]

    def test_styles(self) -> None:
        rows = render(replace(MAIN, overlay=ProfileList(ENTRIES, selected=2)), W, H)
        assert style_of(rows, 0, "Controller Layout Swapper") is Style.DIM
        assert style_of(rows, 2, "One-hand (right)") is Style.DIM
        assert style_of(rows, 22, "space") is Style.DIM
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
        entries = tuple(
            ListEntry(f"p{n:02}.toml", f"P{n:02}", False, False, True) for n in range(1, 21)
        )
        rows = render(replace(MAIN, overlay=ProfileList(entries, selected)), W, H)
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
        entries = tuple(
            ListEntry(f"p{n:02}.toml", f"P{n:02}", False, False, True) for n in range(1, 21)
        )
        lines = texts(render(replace(MAIN, overlay=ProfileList(entries, 0)), W, 20))
        assert lines[16][4:76] == "├" + "─" * 57 + " 1\N{EN DASH}14 of 20 ─┤"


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


class TestCharacters:
    def test_wide_characters_keep_the_borders_in_place(self) -> None:
        rows = render(replace(MAIN, profile_name="ゲーム設定", default=False), W, H)
        assert texts(rows)[2].startswith("│ ゲーム設定" + " " * 26 + " ││ Left")
        assert widths(rows)[2] == W

    def test_non_printable_characters_show_as_question_marks(self) -> None:
        line = texts(render(replace(MAIN, profile_name="Tab\there", default=False), W, H))[2]
        assert line.startswith("│ Tab?here ")

    def test_a_combining_character_stays_with_its_letter(self) -> None:
        rows = render(replace(MAIN, profile_name="Café", default=False), W, H)
        assert texts(rows)[2].startswith("│ Café" + " " * 32 + " ││")
        assert widths(rows)[2] == W

    @pytest.mark.parametrize(
        ("message", "line"),
        [
            ("a" * 72 + "設定", " ✔ a" + boxed(LIST_KEYS, 68) + " 定 "),
            ("設定", " ✔  " + boxed(LIST_KEYS, 68) + "    "),
        ],
        ids=["right edge over the first half", "left edge over the second half"],
    )
    def test_an_overlay_over_half_of_a_wide_character_leaves_a_space(
        self, message: str, line: str
    ) -> None:
        entries = tuple(
            ListEntry(f"p{n:02}.toml", f"P{n:02}", False, False, True) for n in range(1, 21)
        )
        model = replace(MAIN, message=message, overlay=ProfileList(entries, 0))
        rows = render(model, W, H)
        assert texts(rows)[21] == line
        assert widths(rows)[21] == W
