import pytest

from controller_layout_swapper.windows import (
    FALLBACK_FONT,
    NO_PRESETS,
    CellSize,
    Font,
    WindowPreset,
    WindowPresets,
    default_name,
    default_preset,
    estimate_font_size,
    find_preset,
    font_text,
    ini_value,
    konsole_command,
    parse_cell_answer,
    parse_font_text,
    parse_windows,
    qt_font,
    window_font,
    without_window_size,
)

SIDE = WindowPreset("Side screen", "Hack", 13, 93, 27)
DESK = WindowPreset("Desk", None, 11, 120, 40)
BOTH = WindowPresets((SIDE, DESK), None)


def preset_values(**changes: object) -> dict[str, object]:
    values: dict[str, object] = {"font_size": 13, "columns": 93, "rows": 27}
    values.update(changes)
    return values


class TestParseWindows:
    def test_without_presets(self) -> None:
        assert parse_windows({}) == NO_PRESETS

    def test_presets_in_file_order_with_the_default(self) -> None:
        values = {
            "default_window": "Desk",
            "windows": {
                "Side screen": preset_values(font="Hack", comment="other keys are not read"),
                "Desk": {"font_size": 11, "columns": 120, "rows": 40},
            },
        }
        assert parse_windows(values) == WindowPresets((SIDE, DESK), "Desk")

    def test_limits_that_are_allowed(self) -> None:
        name = "n" * 40
        values = {"windows": {name: {"font_size": 4, "columns": 48, "rows": 20}}}
        assert parse_windows(values) == WindowPresets((WindowPreset(name, None, 4, 48, 20),), None)
        values = {"windows": {"Big": {"font_size": 100, "columns": 1000, "rows": 1000}}}
        assert parse_windows(values) == WindowPresets(
            (WindowPreset("Big", None, 100, 1000, 1000),), None
        )

    def test_nine_presets(self) -> None:
        windows = {f"W{number}": preset_values() for number in range(9)}
        result = parse_windows({"windows": windows})
        assert isinstance(result, WindowPresets)
        assert [preset.name for preset in result.presets] == [f"W{n}" for n in range(9)]

    @pytest.mark.parametrize(
        ("values", "reason"),
        [
            ({"windows": 1}, "windows: expected table"),
            (
                {"windows": {f"W{number}": preset_values() for number in range(10)}},
                "windows: at most 9",
            ),
            ({"windows": {"": preset_values()}}, 'windows: invalid name ""'),
            ({"windows": {" Side": preset_values()}}, 'windows: invalid name " Side"'),
            ({"windows": {"Side ": preset_values()}}, 'windows: invalid name "Side "'),
            ({"windows": {"A\tB": preset_values()}}, 'windows: invalid name "A\tB"'),
            ({"windows": {"A\x7fB": preset_values()}}, 'windows: invalid name "A\x7fB"'),
            ({"windows": {"n" * 41: preset_values()}}, f'windows: invalid name "{"n" * 41}"'),
            ({"windows": {"A": 1}}, 'windows."A": expected table'),
            (
                {"windows": {"A": {"columns": 93, "rows": 27}}},
                'windows."A".font_size: missing',
            ),
            (
                {"windows": {"A": {"font_size": 13, "rows": 27}}},
                'windows."A".columns: missing',
            ),
            (
                {"windows": {"A": {"font_size": 13, "columns": 93}}},
                'windows."A".rows: missing',
            ),
            (
                {"windows": {"A": preset_values(font_size=3)}},
                'windows."A".font_size: expected integer from 4 to 100',
            ),
            (
                {"windows": {"A": preset_values(font_size=101)}},
                'windows."A".font_size: expected integer from 4 to 100',
            ),
            (
                {"windows": {"A": preset_values(font_size=True)}},
                'windows."A".font_size: expected integer from 4 to 100',
            ),
            (
                {"windows": {"A": preset_values(font_size=13.0)}},
                'windows."A".font_size: expected integer from 4 to 100',
            ),
            (
                {"windows": {"A": preset_values(font_size="13")}},
                'windows."A".font_size: expected integer from 4 to 100',
            ),
            (
                {"windows": {"A": preset_values(columns=47)}},
                'windows."A".columns: expected integer from 48 to 1000',
            ),
            (
                {"windows": {"A": preset_values(columns=1001)}},
                'windows."A".columns: expected integer from 48 to 1000',
            ),
            (
                {"windows": {"A": preset_values(rows=19)}},
                'windows."A".rows: expected integer from 20 to 1000',
            ),
            (
                {"windows": {"A": preset_values(rows=1001)}},
                'windows."A".rows: expected integer from 20 to 1000',
            ),
            (
                {"windows": {"A": preset_values(font="")}},
                'windows."A".font: expected font family',
            ),
            (
                {"windows": {"A": preset_values(font="Hack,10")}},
                'windows."A".font: expected font family',
            ),
            (
                {"windows": {"A": preset_values(font="Ha\nck")}},
                'windows."A".font: expected font family',
            ),
            (
                {"windows": {"A": preset_values(font=10)}},
                'windows."A".font: expected font family',
            ),
            ({"default_window": 3}, "default_window: expected string"),
            ({"default_window": "Desk"}, 'default_window: no window "Desk"'),
            (
                {"default_window": "Desk", "windows": {"Side": preset_values()}},
                'default_window: no window "Desk"',
            ),
        ],
    )
    def test_errors(self, values: dict[str, object], reason: str) -> None:
        assert parse_windows(values) == reason


class TestDefaultPreset:
    def test_the_default_window(self) -> None:
        presets = WindowPresets((SIDE, DESK), "Desk")
        assert default_preset(presets, FALLBACK_FONT) == DESK
        assert default_name(presets) == "Desk"

    def test_the_first_preset_without_default_window(self) -> None:
        assert default_preset(BOTH, FALLBACK_FONT) == SIDE
        assert default_name(BOTH) == "Side screen"

    def test_the_built_in_preset_without_presets(self) -> None:
        assert default_preset(NO_PRESETS, Font("Noto Sans Mono", 12)) == WindowPreset(
            "Default", None, 12, 100, 30
        )
        assert default_name(NO_PRESETS) is None

    def test_find_preset(self) -> None:
        assert find_preset(BOTH, "Desk") == DESK
        assert find_preset(BOTH, "desk") is None

    def test_window_font_takes_the_default_family_without_font(self) -> None:
        assert window_font(SIDE, Font("Noto Sans Mono", 10)) == Font("Hack", 13)
        assert window_font(DESK, Font("Noto Sans Mono", 10)) == Font("Noto Sans Mono", 11)


class TestFonts:
    @pytest.mark.parametrize(
        ("text", "font"),
        [
            ("Hack,10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1", Font("Hack", 10)),
            ("Noto Sans Mono,13", Font("Noto Sans Mono", 13)),
            ("Hack,10.4", Font("Hack", 10)),
            ("Hack,10.5", Font("Hack", 11)),
            ("Hack,12.5", Font("Hack", 13)),
            ("Hack,4", Font("Hack", 4)),
            ("Hack,100", Font("Hack", 100)),
        ],
    )
    def test_qt_font(self, text: str, font: Font) -> None:
        assert qt_font(text) == font

    @pytest.mark.parametrize(
        "text",
        [
            "",
            "Hack",
            ",10",
            "Hack,-1,12",
            "Hack,3",
            "Hack,101",
            "Hack,abc",
            "Hack,nan",
            "Hack,inf",
            "Ha\x01ck,10",
        ],
    )
    def test_qt_font_without_a_usable_value(self, text: str) -> None:
        assert qt_font(text) is None

    def test_font_text_and_back(self) -> None:
        assert font_text(Font("Noto Sans Mono", 13)) == "Noto Sans Mono,13"
        assert parse_font_text("Noto Sans Mono,13") == Font("Noto Sans Mono", 13)

    @pytest.mark.parametrize(
        "text",
        ["Hack", ",13", "Hack,13.0", "Hack,13,1", "Hack, 13", "Hack,3", "Hack,101", "Ha\tck,13"],
    )
    def test_parse_font_text_refuses_other_text(self, text: str) -> None:
        assert parse_font_text(text) is None


class TestKonsoleCommand:
    TOOL = ("/venv/bin/python", "-m", "controller_layout_swapper")

    def test_with_xdg_state_home_unset(self) -> None:
        assert konsole_command(SIDE, Font("Hack", 13), self.TOOL, (), None) == [
            "konsole",
            "--separate",
            "-qwindowtitle",
            "Controller Layout Swapper",
            "-qwindowicon",
            "input-gaming",
            "-p",
            "Font=Hack,13",
            "-p",
            "TerminalColumns=93",
            "-p",
            "TerminalRows=27",
            "-e",
            "env",
            "-u",
            "XDG_STATE_HOME",
            "/venv/bin/python",
            "-m",
            "controller_layout_swapper",
            "--window",
            "Side screen",
            "--window-font",
            "Hack,13",
        ]

    def test_with_xdg_state_home_and_options(self) -> None:
        command = konsole_command(
            DESK, Font("Noto Sans Mono", 11), self.TOOL, ("--name", "8BitDo", "--no-notify"), ""
        )
        assert command[6:] == [
            "-p",
            "Font=Noto Sans Mono,11",
            "-p",
            "TerminalColumns=120",
            "-p",
            "TerminalRows=40",
            "-e",
            "env",
            "XDG_STATE_HOME=",
            "/venv/bin/python",
            "-m",
            "controller_layout_swapper",
            "--window",
            "Desk",
            "--window-font",
            "Noto Sans Mono,11",
            "--name",
            "8BitDo",
            "--no-notify",
        ]


class TestKonsoleState:
    def test_window_size_and_place_keys_are_removed(self) -> None:
        text = (
            "[MainWindow]\n"
            "2 screens: Height=669\n"
            "2 screens: Width=963\n"
            "State=AAAA\n"
            "Window-Maximized 2 screens=true\n"
            "2 screens: XPosition=10\n"
            "2 screens: YPosition=20\n"
            "ToolBarsMovable=Disabled\n"
            "\n"
            "[Other]\n"
            "2 screens: Width=5\n"
        )
        assert without_window_size(text) == (
            "[MainWindow]\nState=AAAA\nToolBarsMovable=Disabled\n\n[Other]\n2 screens: Width=5\n"
        )

    def test_text_without_the_keys_stays(self) -> None:
        assert without_window_size("") == ""
        assert without_window_size("[MainWindow]\nState=A") == "[MainWindow]\nState=A"
        assert without_window_size("[MainWindow]\n1440x2560 screen: Width=1") == "[MainWindow]\n"

    def test_ini_value(self) -> None:
        text = (
            "# comment\n"
            "[General]\n"
            "fixed=Hack,10\n"
            "no value line\n"
            "[Desktop Entry]\n"
            "DefaultProfile = Side.profile\n"
            "DefaultProfile=Main.profile\n"
        )
        assert ini_value(text, "General", "fixed") == "Hack,10"
        assert ini_value(text, "Desktop Entry", "DefaultProfile") == "Main.profile"
        assert ini_value(text, "General", "font") is None
        assert ini_value(text, "Appearance", "fixed") is None
        assert ini_value("fixed=Hack,10\n", "General", "fixed") is None


class TestCellSize:
    def test_the_answer_alone(self) -> None:
        assert parse_cell_answer(b"\x1b[6;23;10t") == (CellSize(23, 10), b"")

    def test_the_answer_among_other_bytes(self) -> None:
        assert parse_cell_answer(b"ab\x1b[6;23;10tc\xc5\x82") == (CellSize(23, 10), b"abc\xc5\x82")

    def test_the_last_of_two_answers(self) -> None:
        assert parse_cell_answer(b"\x1b[6;23;10tx\x1b[6;27;12t") == (CellSize(27, 12), b"x")

    def test_a_partial_answer_stays(self) -> None:
        assert parse_cell_answer(b"\x1b[6;23;10") == (None, b"\x1b[6;23;10")
        assert parse_cell_answer(b"") == (None, b"")

    def test_a_zero_size_is_no_answer(self) -> None:
        assert parse_cell_answer(b"\x1b[6;0;10t") == (None, b"")

    @pytest.mark.parametrize(
        ("height", "size"), [(23, 13), (27, 15), (28, 16), (32, 18), (15, 8), (46, 26)]
    )
    def test_estimate_from_the_cell_height(self, height: int, size: int) -> None:
        assert estimate_font_size(13, CellSize(23, 10), CellSize(height, 12)) == size

    def test_estimate_rounds_half_up(self) -> None:
        assert estimate_font_size(10, CellSize(4, 2), CellSize(5, 2)) == 13

    def test_estimate_stays_within_the_font_sizes(self) -> None:
        assert estimate_font_size(100, CellSize(10, 5), CellSize(20, 10)) == 100
        assert estimate_font_size(4, CellSize(20, 10), CellSize(10, 5)) == 4

    def test_without_a_cell_size_the_opened_size(self) -> None:
        assert estimate_font_size(13, None, CellSize(30, 14)) == 13
        assert estimate_font_size(13, CellSize(23, 10), None) == 13
