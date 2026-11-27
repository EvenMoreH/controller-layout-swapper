from controller_layout_swapper.__main__ import main


def test_main_returns_exit_code_zero() -> None:
    assert main() == 0
