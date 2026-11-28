from pathlib import Path

from controller_layout_swapper.virtual_pad import UinputAccess, uinput_access


def test_a_missing_device_node_is_missing(tmp_path: Path) -> None:
    assert uinput_access(tmp_path / "uinput") is UinputAccess.MISSING


def test_a_node_that_cannot_be_opened_for_writing_has_no_access(tmp_path: Path) -> None:
    node = tmp_path / "uinput"
    node.write_bytes(b"")
    node.chmod(0o400)
    assert uinput_access(node) is UinputAccess.NO_ACCESS


def test_a_node_that_opens_for_reading_and_writing_is_ok(tmp_path: Path) -> None:
    node = tmp_path / "uinput"
    node.write_bytes(b"")
    node.chmod(0o600)
    assert uinput_access(node) is UinputAccess.OK
