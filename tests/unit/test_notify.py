from controller_layout_swapper.notify import DesktopNotifier, notification_command


def test_notification_command_for_on_and_off() -> None:
    assert notification_command(True, "One-hand (right)") == [
        "notify-send",
        "--app-name=Controller Layout Swapper",
        "--expire-time=2000",
        "--transient",
        "Profile ON: One-hand (right)",
    ]
    assert notification_command(False, "One-hand (right)")[-1] == "Profile OFF: One-hand (right)"


def test_desktop_notifier_starts_the_program_and_reports_nothing() -> None:
    notifier = DesktopNotifier(program="true")
    try:
        assert notifier.master_changed(True, "P") is None
    finally:
        notifier.close()


def test_desktop_notifier_reports_a_missing_program() -> None:
    notifier = DesktopNotifier(program="controller-layout-swapper-missing-program")
    try:
        assert notifier.master_changed(True, "P") == (
            "controller-layout-swapper-missing-program not found"
        )
    finally:
        notifier.close()
