import os
import shlex
import subprocess
import sys
from pathlib import Path

from controller_layout_swapper.windows import WINDOW_TITLE

PROFILE = 'name = "P"\nswaps = []\n'


def test_without_a_terminal_the_tool_exits_2_with_a_message(tmp_path: Path) -> None:
    profile = tmp_path / "profile.toml"
    profile.write_text(PROFILE, encoding="utf-8")
    command = [sys.executable, "-m", "controller_layout_swapper", "--profile", str(profile)]
    result = subprocess.run(
        [*command, "--no-notify", "--name", "no-such-pad-7f3c2a"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert (result.returncode, result.stdout, result.stderr) == (
        2,
        "",
        "controller-layout-swapper: standard input and output must be a terminal\n",
    )


FAKE_KONSOLE = """#!/bin/sh
printf '%s\\n' "$@" > {arguments}
printf '%s\\n' "$XDG_STATE_HOME" > {state}
"""


def test_open_window_replaces_itself_with_konsole_and_the_preset(tmp_path: Path) -> None:
    root = tmp_path / "config" / "controller-layout-swapper"
    root.mkdir(parents=True)
    (root / "settings.toml").write_text(
        '[windows."Side screen"]\nfont = "Hack"\nfont_size = 13\ncolumns = 93\nrows = 27\n',
        encoding="utf-8",
    )
    konsole_state = tmp_path / "state" / "controller-layout-swapper" / "konsole"
    konsole_state.mkdir(parents=True)
    state_file = konsole_state / "konsolestaterc"
    state_file.write_text(
        "[MainWindow]\n2 screens: Height=669\n2 screens: Width=1000\nState=AAA\n", encoding="utf-8"
    )
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    arguments, state = tmp_path / "arguments", tmp_path / "konsole-state"
    script = FAKE_KONSOLE.format(
        arguments=shlex.quote(str(arguments)), state=shlex.quote(str(state))
    )
    (fake_bin / "konsole").write_text(script, encoding="utf-8")
    (fake_bin / "konsole").chmod(0o755)
    env = {
        **os.environ,
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "XDG_DATA_HOME": str(tmp_path / "data"),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "PATH": str(fake_bin),
    }
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "controller_layout_swapper",
            "--open-window",
            "Side screen",
            "--no-notify",
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        env=env,
        timeout=10,
        check=False,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert arguments.read_text(encoding="utf-8").splitlines() == [
        "--separate",
        "-qwindowtitle",
        WINDOW_TITLE,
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
        f"XDG_STATE_HOME={tmp_path / 'state'}",
        sys.executable,
        "-m",
        "controller_layout_swapper",
        "--window",
        "Side screen",
        "--window-font",
        "Hack,13",
        "--no-notify",
    ]
    assert state.read_text(encoding="utf-8") == f"{konsole_state}\n"
    assert state_file.read_text(encoding="utf-8") == "[MainWindow]\nState=AAA\n"
