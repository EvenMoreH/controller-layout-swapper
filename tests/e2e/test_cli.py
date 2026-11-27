import subprocess
import sys
from pathlib import Path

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
