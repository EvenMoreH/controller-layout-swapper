import builtins
import io
from collections.abc import Sequence
from pathlib import Path

import pytest

from controller_layout_swapper.update import (
    RECEIPT_FILE,
    OtherInstall,
    TerminalIO,
    UvTool,
    find_uv,
    home_relative,
    installation,
    is_uv_tool,
    restart_command,
    update_and_restart,
    upgrade_command,
)
from controller_layout_swapper.version import installed_label

PYTHON = "/t/bin/python"


def executable(path: Path, mode: int = 0o755) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n", encoding="utf-8")
    path.chmod(mode)
    return path


class Replaced(Exception):
    """The fake process replacement: the real one does not return."""


class FakeIO:
    def __init__(
        self, *, status: int = 0, start_again: bool = True, replace_error: bool = False
    ) -> None:
        self.status = status
        self.start_again = start_again
        self.replace_error = replace_error
        self.log: list[str] = []

    def run(self, command: Sequence[str]) -> int:
        self.log.append("run " + " ".join(command))
        return self.status

    def say(self, line: str) -> None:
        self.log.append(f"say {line}")

    def wait(self) -> bool:
        self.log.append("wait")
        return self.start_again

    def replace(self, command: Sequence[str]) -> OSError:
        self.log.append("replace " + " ".join(command))
        if self.replace_error:
            return FileNotFoundError(2, "No such file or directory")
        raise Replaced


class TestIsUvTool:
    def test_an_environment_with_the_receipt(self, tmp_path: Path) -> None:
        (tmp_path / RECEIPT_FILE).write_text("[tool]\n", encoding="utf-8")
        assert is_uv_tool(tmp_path) is True

    def test_an_environment_without_the_receipt(self, tmp_path: Path) -> None:
        assert is_uv_tool(tmp_path) is False


class TestHomeRelative:
    @pytest.mark.parametrize(
        ("path", "shown"),
        [
            ("/home/user/repo/.venv", "~/repo/.venv"),
            ("/home/user", "~"),
            ("/opt/tool", "/opt/tool"),
            ("/home/userx/.venv", "/home/userx/.venv"),
        ],
    )
    def test_the_home_directory_is_shown_as_tilde(self, path: str, shown: str) -> None:
        assert home_relative(Path(path), Path("/home/user")) == shown


class TestInstallation:
    def test_a_uv_tool_environment_gives_the_installed_label(self, tmp_path: Path) -> None:
        (tmp_path / RECEIPT_FILE).write_text("[tool]\n", encoding="utf-8")
        assert installation(tmp_path, Path("/nowhere")) == UvTool(installed_label())

    def test_another_environment_gives_its_path(self, tmp_path: Path) -> None:
        prefix = tmp_path / ".venv"
        prefix.mkdir()
        assert installation(prefix, tmp_path) == OtherInstall("~/.venv")


class TestFindUv:
    def env(self, tmp_path: Path, **extra: str) -> dict[str, str]:
        return {
            "PATH": f"{tmp_path / 'empty'}:{tmp_path / 'bin'}",
            "HOME": str(tmp_path / "home"),
            **extra,
        }

    def test_uv_on_path_comes_first(self, tmp_path: Path) -> None:
        uv = executable(tmp_path / "bin" / "uv")
        executable(tmp_path / "home" / ".local" / "bin" / "uv")
        assert find_uv(self.env(tmp_path)) == uv

    def test_then_xdg_bin_home(self, tmp_path: Path) -> None:
        uv = executable(tmp_path / "xdg" / "uv")
        executable(tmp_path / "home" / ".local" / "bin" / "uv")
        assert find_uv(self.env(tmp_path, XDG_BIN_HOME=str(tmp_path / "xdg"))) == uv

    def test_then_the_local_bin_of_home(self, tmp_path: Path) -> None:
        uv = executable(tmp_path / "home" / ".local" / "bin" / "uv")
        executable(tmp_path / "home" / ".cargo" / "bin" / "uv")
        assert find_uv(self.env(tmp_path, XDG_BIN_HOME="")) == uv

    def test_then_the_cargo_bin_of_home(self, tmp_path: Path) -> None:
        uv = executable(tmp_path / "home" / ".cargo" / "bin" / "uv")
        assert find_uv(self.env(tmp_path)) == uv

    def test_a_file_that_is_not_executable_is_skipped(self, tmp_path: Path) -> None:
        executable(tmp_path / "bin" / "uv", mode=0o644)
        uv = executable(tmp_path / "home" / ".cargo" / "bin" / "uv")
        assert find_uv(self.env(tmp_path)) == uv

    def test_a_directory_named_uv_is_skipped(self, tmp_path: Path) -> None:
        (tmp_path / "bin" / "uv").mkdir(parents=True)
        assert find_uv(self.env(tmp_path)) is None

    def test_none_found(self, tmp_path: Path) -> None:
        assert find_uv({"HOME": str(tmp_path / "home")}) is None


def test_upgrade_command() -> None:
    assert upgrade_command(Path("/u/uv")) == [
        "/u/uv",
        "tool",
        "upgrade",
        "controller-layout-swapper",
    ]


def test_restart_command_keeps_the_arguments() -> None:
    assert restart_command(PYTHON, ["--name", "8bitdo"]) == [
        PYTHON,
        "-m",
        "controller_layout_swapper",
        "--name",
        "8bitdo",
    ]


class TestUpdateAndRestart:
    def env(self, tmp_path: Path) -> dict[str, str]:
        executable(tmp_path / "bin" / "uv")
        return {"PATH": str(tmp_path / "bin"), "HOME": str(tmp_path / "home")}

    def test_runs_uv_then_starts_again_after_enter(self, tmp_path: Path) -> None:
        fake = FakeIO()
        with pytest.raises(Replaced):
            update_and_restart(self.env(tmp_path), PYTHON, ["--no-notify"], fake)
        assert fake.log == [
            "say Updating with uv tool upgrade controller-layout-swapper",
            f"run {tmp_path / 'bin' / 'uv'} tool upgrade controller-layout-swapper",
            "say Press Enter to start the tool again.",
            "wait",
            f"replace {PYTHON} -m controller_layout_swapper --no-notify",
        ]

    def test_a_failed_upgrade_shows_its_status_and_starts_again(self, tmp_path: Path) -> None:
        fake = FakeIO(status=2)
        with pytest.raises(Replaced):
            update_and_restart(self.env(tmp_path), PYTHON, [], fake)
        assert fake.log[2:] == [
            "say uv tool upgrade ended with status 2",
            "say Press Enter to start the tool again.",
            "wait",
            f"replace {PYTHON} -m controller_layout_swapper",
        ]

    def test_without_uv_the_tool_starts_again(self, tmp_path: Path) -> None:
        fake = FakeIO()
        with pytest.raises(Replaced):
            update_and_restart({"HOME": str(tmp_path / "home")}, PYTHON, [], fake)
        assert fake.log == [
            "say Updating with uv tool upgrade controller-layout-swapper",
            "say uv not found in PATH, $XDG_BIN_HOME, ~/.local/bin or ~/.cargo/bin",
            "say Press Enter to start the tool again.",
            "wait",
            f"replace {PYTHON} -m controller_layout_swapper",
        ]

    def test_ctrl_c_at_the_prompt_ends_with_0(self, tmp_path: Path) -> None:
        fake = FakeIO(start_again=False)
        assert update_and_restart(self.env(tmp_path), PYTHON, [], fake) == 0
        assert fake.log[-1] == "wait"

    def test_a_failed_replacement_ends_with_1(self, tmp_path: Path) -> None:
        fake = FakeIO(replace_error=True)
        assert update_and_restart(self.env(tmp_path), PYTHON, [], fake) == 1
        assert fake.log[-1] == "say Cannot start the tool again: No such file or directory"


class TestTerminalIO:
    def test_run_returns_the_exit_status(self) -> None:
        assert TerminalIO().run(["true"]) == 0
        assert TerminalIO().run(["sh", "-c", "exit 3"]) == 3

    def test_run_returns_127_when_the_program_cannot_start(self, tmp_path: Path) -> None:
        program = executable(tmp_path / "uv", mode=0o644)
        assert TerminalIO().run([str(program)]) == 127

    def test_run_returns_130_after_ctrl_c(self) -> None:
        assert TerminalIO().run(["sh", "-c", "kill -INT $PPID; sleep 0.5"]) == 130

    def test_say_prints_the_line(self, capsys: pytest.CaptureFixture[str]) -> None:
        TerminalIO().say("text")
        assert capsys.readouterr().out == "text\n"

    @pytest.mark.parametrize("typed", ["\n", ""])
    def test_wait_starts_again_after_enter_or_the_end_of_input(
        self, typed: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("sys.stdin", io.StringIO(typed))
        assert TerminalIO().wait() is True

    def test_wait_does_not_start_again_after_ctrl_c(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def interrupted(prompt: object = "") -> str:
            raise KeyboardInterrupt

        monkeypatch.setattr(builtins, "input", interrupted)
        assert TerminalIO().wait() is False

    def test_replace_returns_the_error_of_a_missing_program(self, tmp_path: Path) -> None:
        error = TerminalIO().replace([str(tmp_path / "missing")])
        assert isinstance(error, FileNotFoundError)
