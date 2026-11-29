from datetime import datetime
from pathlib import Path

import pytest

from controller_layout_swapper.config import ProfileInvalid, ProfileNotFound, ProfileUnreadable
from controller_layout_swapper.controls import Button, Trigger
from controller_layout_swapper.profile import (
    DEFAULT_BOOSTER,
    DEFAULT_PROFILE_TEXT,
    DEFAULT_SPEED,
    BoosterSettings,
    ButtonSwap,
    MissingKey,
    Profile,
    SpeedSettings,
    StickSpeed,
    TriggerAsButton,
    TriggerButtonSwap,
    parse_profile,
)
from controller_layout_swapper.profile_dir import (
    BrokenProfileFile,
    ConfigDir,
    FileProfileStore,
    ProfileFile,
    SettingsInvalid,
    config_dir,
    create_profile,
    describe_settings_error,
    list_profiles,
    prepare_profiles,
    profile_file_name,
    profile_slug,
    read_default,
    read_launcher,
    rename_profile,
    trash_dir,
    trash_profile,
    write_default,
    write_launcher,
)
from controller_layout_swapper.profile_edit import ProfileState, SwapState, with_name

NOW = datetime(2026, 11, 27, 22, 40, 5)


X_SWAP = SwapState("X", ButtonSwap(Button.A, Button.B), enabled=True, origin=0)


def profile_text(name: str, comment: str = "") -> str:
    return f'name = "{name}"{comment}\nenabled = true\nswaps = []\n'


def config(tmp_path: Path) -> ConfigDir:
    directory = ConfigDir(tmp_path / "config")
    directory.profiles.mkdir(parents=True)
    return directory


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def names(directory: Path) -> list[str]:
    return sorted(entry.name for entry in directory.iterdir())


class TestPaths:
    def test_config_dir_uses_xdg_config_home(self) -> None:
        directory = config_dir({"XDG_CONFIG_HOME": "/cfg", "HOME": "/home/u"})
        assert directory == ConfigDir(Path("/cfg/controller-layout-swapper"))
        assert directory.profiles == Path("/cfg/controller-layout-swapper/profiles")
        assert directory.settings == Path("/cfg/controller-layout-swapper/settings.toml")

    @pytest.mark.parametrize(
        "env", [{"HOME": "/home/u"}, {"XDG_CONFIG_HOME": "", "HOME": "/home/u"}]
    )
    def test_config_dir_falls_back_to_home(self, env: dict[str, str]) -> None:
        assert config_dir(env) == ConfigDir(Path("/home/u/.config/controller-layout-swapper"))

    def test_trash_dir_uses_xdg_data_home(self) -> None:
        assert trash_dir({"XDG_DATA_HOME": "/data", "HOME": "/home/u"}) == Path("/data/Trash")

    @pytest.mark.parametrize("env", [{"HOME": "/home/u"}, {"XDG_DATA_HOME": "", "HOME": "/home/u"}])
    def test_trash_dir_falls_back_to_home(self, env: dict[str, str]) -> None:
        assert trash_dir(env) == Path("/home/u/.local/share/Trash")


class TestPrepareProfiles:
    def test_moves_the_earlier_profile_file_and_makes_it_the_default(self, tmp_path: Path) -> None:
        directory = ConfigDir(tmp_path / "config")
        write(directory.root / "profile.toml", profile_text("Mine", "  # kept"))
        assert prepare_profiles(directory) is None
        assert not (directory.root / "profile.toml").exists()
        moved = directory.profiles / "profile.toml"
        assert moved.read_text(encoding="utf-8") == profile_text("Mine", "  # kept")
        assert read_default(directory) == moved

    def test_writes_the_default_profile_without_an_earlier_file(self, tmp_path: Path) -> None:
        directory = ConfigDir(tmp_path / "config")
        assert prepare_profiles(directory) is None
        written = directory.profiles / "one-hand-right.toml"
        assert written.read_text(encoding="utf-8") == DEFAULT_PROFILE_TEXT
        assert read_default(directory) == written

    def test_keeps_a_set_default(self, tmp_path: Path) -> None:
        directory = ConfigDir(tmp_path / "config")
        write(directory.settings, 'default_profile = "other.toml"\n')
        assert prepare_profiles(directory) is None
        assert read_default(directory) == directory.profiles / "other.toml"

    def test_changes_nothing_when_profiles_exist(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        write(directory.profiles / "a.toml", profile_text("A"))
        write(directory.root / "profile.toml", profile_text("Old"))
        assert prepare_profiles(directory) is None
        assert names(directory.profiles) == ["a.toml"]
        assert (directory.root / "profile.toml").exists()
        assert not directory.settings.exists()

    def test_reports_a_directory_that_cannot_be_created(self, tmp_path: Path) -> None:
        directory = ConfigDir(write(tmp_path / "file", "x"))
        assert prepare_profiles(directory) == ProfileUnreadable(
            directory.profiles, "Not a directory"
        )

    def test_reports_invalid_settings(self, tmp_path: Path) -> None:
        directory = ConfigDir(tmp_path / "config")
        write(directory.settings, "default_profile = [\n")
        result = prepare_profiles(directory)
        assert isinstance(result, SettingsInvalid)
        assert result.path == directory.settings


class TestListProfiles:
    def test_lists_toml_files_sorted_by_file_name(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        write(directory.profiles / "b.toml", profile_text("Bee"))
        write(directory.profiles / "a.toml", profile_text("Zed"))
        write(directory.profiles / "broken.toml", "swaps = []\n")
        write(directory.profiles / "notes.txt", "x")
        write(directory.profiles / ".hidden.toml", profile_text("Hidden"))
        (directory.profiles / "dir.toml").mkdir()
        assert list_profiles(directory.profiles) == (
            ProfileFile(directory.profiles / "a.toml", "Zed"),
            ProfileFile(directory.profiles / "b.toml", "Bee"),
            BrokenProfileFile(
                directory.profiles / "broken.toml",
                f"{directory.profiles / 'broken.toml'}: name: required key is missing",
            ),
        )

    def test_a_missing_directory_has_no_profiles(self, tmp_path: Path) -> None:
        assert list_profiles(tmp_path / "missing") == ()


class TestDefault:
    def test_missing_settings_or_key_is_unset(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        assert read_default(directory) is None
        write(directory.settings, "# nothing\n")
        assert read_default(directory) is None

    @pytest.mark.parametrize(
        ("text", "reason"),
        [
            ("default_profile = 3\n", "default_profile: expected string"),
            (
                'default_profile = "../x.toml"\n',
                "default_profile: must be a file name in profiles/",
            ),
            ('default_profile = ""\n', "default_profile: must be a file name in profiles/"),
        ],
    )
    def test_invalid_values(self, tmp_path: Path, text: str, reason: str) -> None:
        directory = config(tmp_path)
        write(directory.settings, text)
        assert read_default(directory) == SettingsInvalid(directory.settings, reason)

    def test_invalid_toml(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        write(directory.settings, "default_profile = [\n")
        result = read_default(directory)
        assert isinstance(result, SettingsInvalid)
        assert result.reason.startswith("invalid TOML: ")

    def test_write_creates_the_settings_file(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        assert write_default(directory, directory.profiles / "a.toml") is None
        assert directory.settings.read_text(encoding="utf-8") == 'default_profile = "a.toml"\n'
        assert read_default(directory) == directory.profiles / "a.toml"

    def test_write_keeps_other_content_and_removes_the_key(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        write(directory.settings, '# settings\ndefault_profile = "a.toml"  # here\nother = 1\n')
        assert write_default(directory, directory.profiles / "b.toml") is None
        assert directory.settings.read_text(encoding="utf-8") == (
            '# settings\ndefault_profile = "b.toml"  # here\nother = 1\n'
        )
        assert write_default(directory, None) is None
        assert directory.settings.read_text(encoding="utf-8") == "# settings\nother = 1\n"

    def test_write_reports_invalid_settings_and_keeps_the_file(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        write(directory.settings, "default_profile = [\n")
        result = write_default(directory, directory.profiles / "a.toml")
        assert isinstance(result, SettingsInvalid)
        assert directory.settings.read_text(encoding="utf-8") == "default_profile = [\n"

    def test_describe_settings_error(self) -> None:
        error = SettingsInvalid(Path("/c/settings.toml"), "default_profile: expected string")
        assert (
            describe_settings_error(error) == "/c/settings.toml: default_profile: expected string"
        )


class TestLauncherSetting:
    def test_missing_settings_or_key_is_on(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        assert read_launcher(directory) is True
        write(directory.settings, 'default_profile = "a.toml"\n')
        assert read_launcher(directory) is True

    @pytest.mark.parametrize(("text", "value"), [("true", True), ("false", False)])
    def test_reads_a_boolean(self, tmp_path: Path, text: str, value: bool) -> None:
        directory = config(tmp_path)
        write(directory.settings, f"launcher = {text}\n")
        assert read_launcher(directory) is value

    def test_another_type_is_invalid(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        write(directory.settings, 'launcher = "no"\n')
        assert read_launcher(directory) == SettingsInvalid(
            directory.settings, "launcher: expected boolean"
        )

    def test_invalid_toml(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        write(directory.settings, "launcher = [\n")
        result = read_launcher(directory)
        assert isinstance(result, SettingsInvalid)
        assert result.reason.startswith("invalid TOML: ")

    def test_write_creates_the_file_and_its_directory(self, tmp_path: Path) -> None:
        directory = ConfigDir(tmp_path / "home" / "config")
        assert write_launcher(directory, enabled=False) is None
        assert directory.settings.read_text(encoding="utf-8") == "launcher = false\n"
        assert read_launcher(directory) is False

    def test_write_keeps_other_content_and_comments(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        write(
            directory.settings, '# settings\ndefault_profile = "a.toml"\nlauncher = "x"  # menu\n'
        )
        assert write_launcher(directory, enabled=False) is None
        assert directory.settings.read_text(encoding="utf-8") == (
            '# settings\ndefault_profile = "a.toml"\nlauncher = false  # menu\n'
        )
        assert write_launcher(directory, enabled=True) is None
        assert directory.settings.read_text(encoding="utf-8") == (
            '# settings\ndefault_profile = "a.toml"\nlauncher = true  # menu\n'
        )

    def test_write_reports_invalid_toml_and_keeps_the_file(self, tmp_path: Path) -> None:
        directory = config(tmp_path)
        write(directory.settings, "launcher = [\n")
        result = write_launcher(directory, enabled=False)
        assert isinstance(result, SettingsInvalid)
        assert result.reason.startswith("invalid TOML: ")
        assert directory.settings.read_text(encoding="utf-8") == "launcher = [\n"

    def test_write_reports_a_directory_that_cannot_be_created(self, tmp_path: Path) -> None:
        parent = tmp_path / "read-only"
        parent.mkdir(mode=0o500)
        directory = ConfigDir(parent / "config")
        try:
            assert write_launcher(directory, enabled=False) == ProfileUnreadable(
                directory.settings, "Permission denied"
            )
        finally:
            parent.chmod(0o700)

    def test_unreadable_settings_are_invalid(self, tmp_path: Path) -> None:
        blocker = write(tmp_path / "blocker", "")
        directory = ConfigDir(blocker / "config")
        expected = SettingsInvalid(directory.settings, "Not a directory")
        assert read_launcher(directory) == expected
        assert write_launcher(directory, enabled=False) == expected


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("SnowRunner", "snowrunner"),
        ("SnowRunner kamera", "snowrunner-kamera"),
        ("  Łódź / Gałka!  ", "lodz-galka"),
        ("Straße Æon Øre", "strasse-aeon-ore"),
        ("The Ascent 2", "the-ascent-2"),
        ("???", "profile"),
        ("", "profile"),
    ],
)
def test_profile_slug(name: str, slug: str) -> None:
    assert profile_slug(name) == slug


@pytest.mark.parametrize(
    ("name", "taken", "current", "file"),
    [
        ("Snow Runner", set(), None, "snow-runner.toml"),
        ("Snow Runner", {"snow-runner.toml"}, None, "snow-runner-2.toml"),
        ("Snow Runner", {"snow-runner.toml", "snow-runner-2.toml"}, None, "snow-runner-3.toml"),
        ("Snow Runner", {"snow-runner.toml"}, "snow-runner.toml", "snow-runner.toml"),
        ("snow runner", {"snow-runner.toml", "a.toml"}, "a.toml", "snow-runner-2.toml"),
        ("Zażółć", {"other.toml"}, None, "zazolc.toml"),
    ],
)
def test_profile_file_name_is_the_first_free_candidate(
    name: str, taken: set[str], current: str | None, file: str
) -> None:
    assert profile_file_name(name, taken, current) == file


class TestCreateProfile:
    def test_writes_a_new_file_named_after_the_profile(self, tmp_path: Path) -> None:
        assert create_profile(tmp_path, "The Ascent", "text") == tmp_path / "the-ascent.toml"
        assert (tmp_path / "the-ascent.toml").read_text(encoding="utf-8") == "text"

    def test_adds_a_free_suffix(self, tmp_path: Path) -> None:
        write(tmp_path / "a.toml", "first")
        write(tmp_path / "a-2.toml", "second")
        assert create_profile(tmp_path, "A", "third") == tmp_path / "a-3.toml"
        assert (tmp_path / "a.toml").read_text(encoding="utf-8") == "first"
        assert (tmp_path / "a-3.toml").read_text(encoding="utf-8") == "third"

    def test_reports_a_missing_directory(self, tmp_path: Path) -> None:
        path = tmp_path / "missing" / "a.toml"
        assert create_profile(tmp_path / "missing", "A", "x") == ProfileUnreadable(
            path, "No such file or directory"
        )


def test_with_name_sets_the_name_and_keeps_comments() -> None:
    assert with_name(profile_text("Old", "  # name"), 'New "one"') == profile_text(
        'New \\"one\\"', "  # name"
    )


def test_with_name_returns_the_error_of_an_invalid_profile() -> None:
    assert with_name("swaps = []\n", "X") == MissingKey("name")


class TestRenameProfile:
    def test_writes_the_name_and_moves_the_file(self, tmp_path: Path) -> None:
        path = write(tmp_path / "old.toml", profile_text("Old", "  # name"))
        assert rename_profile(path, "New Name") == tmp_path / "new-name.toml"
        assert names(tmp_path) == ["new-name.toml"]
        text = (tmp_path / "new-name.toml").read_text(encoding="utf-8")
        assert text == profile_text("New Name", "  # name")

    def test_keeps_the_file_when_the_slug_is_the_same(self, tmp_path: Path) -> None:
        path = write(tmp_path / "snowrunner.toml", profile_text("snowrunner"))
        assert rename_profile(path, "SnowRunner") == path
        assert path.read_text(encoding="utf-8") == profile_text("SnowRunner")

    def test_keeps_a_suffixed_file_when_renamed_to_the_same_name(self, tmp_path: Path) -> None:
        write(tmp_path / "a.toml", profile_text("A"))
        path = write(tmp_path / "a-2.toml", profile_text("Other"))
        assert rename_profile(path, "A") == path
        assert names(tmp_path) == ["a-2.toml", "a.toml"]

    def test_adds_a_free_suffix(self, tmp_path: Path) -> None:
        write(tmp_path / "a.toml", profile_text("A"))
        path = write(tmp_path / "b.toml", profile_text("B"))
        assert rename_profile(path, "A") == tmp_path / "a-2.toml"
        assert names(tmp_path) == ["a-2.toml", "a.toml"]

    def test_reports_errors_and_keeps_the_file(self, tmp_path: Path) -> None:
        path = write(tmp_path / "bad.toml", "swaps = []\n")
        assert rename_profile(path, "X") == ProfileInvalid(path, MissingKey("name"))
        assert names(tmp_path) == ["bad.toml"]
        missing = tmp_path / "missing.toml"
        assert rename_profile(missing, "X") == ProfileNotFound(missing)


class TestTrashProfile:
    def test_moves_the_file_into_the_trash_with_an_info_file(self, tmp_path: Path) -> None:
        path = write(tmp_path / "profiles" / "my profile.toml", "x")
        trash = tmp_path / "Trash"
        assert trash_profile(path, trash, NOW) is None
        assert not path.exists()
        assert (trash / "files" / "my profile.toml").read_text(encoding="utf-8") == "x"
        info = (trash / "info" / "my profile.toml.trashinfo").read_text(encoding="utf-8")
        assert info == (
            "[Trash Info]\n"
            f"Path={tmp_path.as_posix().replace(' ', '%20')}/profiles/my%20profile.toml\n"
            "DeletionDate=2026-11-27T22:40:05\n"
        )

    def test_uses_a_free_name_in_the_trash(self, tmp_path: Path) -> None:
        trash = tmp_path / "Trash"
        write(trash / "files" / "a.toml", "old")
        write(trash / "info" / "a.toml.trashinfo", "old")
        path = write(tmp_path / "a.toml", "new")
        assert trash_profile(path, trash, NOW) is None
        assert (trash / "files" / "a.2.toml").read_text(encoding="utf-8") == "new"
        assert (trash / "info" / "a.2.toml.trashinfo").exists()
        assert (trash / "files" / "a.toml").read_text(encoding="utf-8") == "old"

    def test_reports_a_missing_file(self, tmp_path: Path) -> None:
        path = tmp_path / "missing.toml"
        assert trash_profile(path, tmp_path / "Trash", NOW) == ProfileNotFound(path)

    def test_reports_a_trash_that_cannot_be_created_and_keeps_the_file(
        self, tmp_path: Path
    ) -> None:
        path = write(tmp_path / "a.toml", "x")
        trash = write(tmp_path / "Trash", "not a directory")
        assert trash_profile(path, trash, NOW) == ProfileUnreadable(path, "Not a directory")
        assert path.read_text(encoding="utf-8") == "x"


class TestFileProfileStore:
    def store(self, tmp_path: Path) -> tuple[FileProfileStore, ConfigDir]:
        directory = config(tmp_path)
        return FileProfileStore(directory, tmp_path / "Trash", lambda: NOW), directory

    def test_entries_default_and_load(self, tmp_path: Path) -> None:
        store, directory = self.store(tmp_path)
        a = write(directory.profiles / "a.toml", profile_text("A"))
        assert store.entries() == (ProfileFile(a, "A"),)
        assert store.default() is None
        assert store.set_default(a) is None
        assert store.default() == a
        loaded = store.load(a)
        assert isinstance(loaded, Profile)
        assert loaded.name == "A"
        assert store.load(directory.profiles / "x.toml") == (
            f"{directory.profiles / 'x.toml'}: file not found"
        )

    def test_default_is_unset_with_invalid_settings(self, tmp_path: Path) -> None:
        store, directory = self.store(tmp_path)
        write(directory.settings, "default_profile = 3\n")
        assert store.default() is None
        assert store.set_default(directory.profiles / "a.toml") == (
            f"{directory.settings}: default_profile: expected string"
        )

    def test_save_writes_the_state(self, tmp_path: Path) -> None:
        store, directory = self.store(tmp_path)
        a = write(directory.profiles / "a.toml", profile_text("A"))
        speed = SpeedSettings(enabled=True, left=StickSpeed(0.5, 0.1), right=StickSpeed(1.0, 0.0))
        booster = BoosterSettings(enabled=True, lt=1.0, rt=0.45)
        assert (
            store.save(
                a,
                ProfileState(on_load=False, base=(), swaps=(), speed=speed, booster=booster),
            )
            is None
        )
        loaded = parse_profile(a.read_text(encoding="utf-8"))
        assert isinstance(loaded, Profile)
        assert (loaded.enabled, loaded.speed, loaded.booster) == (False, speed, booster)
        assert store.save(
            a,
            ProfileState(
                on_load=False, base=("X",), swaps=(X_SWAP,), speed=speed, booster=DEFAULT_BOOSTER
            ),
        ) == (f"{a}: swaps differ from the loaded profile")

    def test_create_copies_the_source_with_the_name_and_state(self, tmp_path: Path) -> None:
        store, directory = self.store(tmp_path)
        a = write(directory.profiles / "a.toml", profile_text("A", "  # copied comment"))
        speed = SpeedSettings(enabled=True, left=StickSpeed(0.5, 0.1), right=StickSpeed(1.0, 0.0))
        created = store.create(
            "Copy",
            a,
            ProfileState(on_load=False, base=(), swaps=(), speed=speed, booster=DEFAULT_BOOSTER),
        )
        assert created == directory.profiles / "copy.toml"
        text = created.read_text(encoding="utf-8")
        assert 'name = "Copy"  # copied comment\n' in text
        loaded = parse_profile(text)
        assert isinstance(loaded, Profile)
        assert (loaded.enabled, loaded.speed) == (False, speed)
        assert a.read_text(encoding="utf-8") == profile_text("A", "  # copied comment")

    def test_create_reports_a_source_that_differs_or_is_missing(self, tmp_path: Path) -> None:
        store, directory = self.store(tmp_path)
        a = write(directory.profiles / "a.toml", profile_text("A"))
        state = ProfileState(
            on_load=True, base=("X",), swaps=(X_SWAP,), speed=DEFAULT_SPEED, booster=DEFAULT_BOOSTER
        )
        assert store.create("Copy", a, state) == f"{a}: swaps differ from the loaded profile"
        missing = directory.profiles / "missing.toml"
        assert store.create("Copy", missing, None) == f"{missing}: file not found"
        assert names(directory.profiles) == ["a.toml"]

    EDITED_SOURCE = (
        'name = "Edit"\nenabled = true\n\n'
        "# bumpers swap\n"
        '[[swaps]]\nlabel = "Bumpers"   # shoulders\npair = ["lb", "rb"]\nenabled = true\n\n'
        '[[swaps]]\nlabel = "Face"\npair = ["a", "b"]\nenabled = false\n\n'
        "[speed]\nenabled = false\n"
    )
    EDITED_STATE = ProfileState(
        on_load=True,
        base=("Bumpers", "Face"),
        swaps=(
            SwapState("Shoulders", ButtonSwap(Button.LB, Button.RB), enabled=False, origin=0),
            SwapState(
                "LB / RT", TriggerButtonSwap(Trigger.RT, Button.LB), enabled=True, origin=None
            ),
        ),
        speed=DEFAULT_SPEED,
        booster=DEFAULT_BOOSTER,
    )
    EDITED_TEXT = (
        'name = "Edit"\nenabled = true\n\n'
        "# bumpers swap\n"
        '[[swaps]]\nlabel = "Shoulders"   # shoulders\npair = ["lb", "rb"]\nenabled = false\n\n'
        '[[swaps]]\nlabel = "LB / RT"\npair = ["lb", "rt"]\nenabled = true\n\n'
        "[speed]\nenabled = false\n"
    )

    def test_save_writes_an_edited_swap_list_into_the_file(self, tmp_path: Path) -> None:
        store, directory = self.store(tmp_path)
        path = write(directory.profiles / "edit.toml", self.EDITED_SOURCE)
        assert store.save(path, self.EDITED_STATE) is None
        text = path.read_text(encoding="utf-8")
        assert text.startswith(self.EDITED_TEXT)
        loaded = store.load(path)
        assert isinstance(loaded, Profile)
        assert [(entry.label, entry.enabled) for entry in loaded.swaps] == [
            ("Shoulders", False),
            ("LB / RT", True),
        ]
        assert (
            store.save(path, self.EDITED_STATE) == f"{path}: swaps differ from the loaded profile"
        )

    def test_save_writes_an_added_entry_and_a_changed_threshold(self, tmp_path: Path) -> None:
        store, directory = self.store(tmp_path)
        source = (
            'name = "Race"\nenabled = true\n\n'
            '[[swaps]]\nlabel = "LT button"\nas_button = "lt"\nthreshold = 0.1\n'
        )
        path = write(directory.profiles / "race.toml", source)
        state = ProfileState(
            on_load=True,
            base=("LT button",),
            swaps=(
                SwapState("LT button", TriggerAsButton(Trigger.LT, 0.3), enabled=False, origin=0),
                SwapState("RT button", TriggerAsButton(Trigger.RT, 0.1), enabled=True, origin=None),
            ),
            speed=DEFAULT_SPEED,
            booster=DEFAULT_BOOSTER,
        )
        assert store.save(path, state) is None
        loaded = store.load(path)
        assert isinstance(loaded, Profile)
        assert [(entry.label, entry.swap, entry.enabled) for entry in loaded.swaps] == [
            ("LT button", TriggerAsButton(Trigger.LT, 0.3), False),
            ("RT button", TriggerAsButton(Trigger.RT, 0.1), True),
        ]

    def test_create_copies_an_edited_swap_list(self, tmp_path: Path) -> None:
        store, directory = self.store(tmp_path)
        source = write(directory.profiles / "edit.toml", self.EDITED_SOURCE)
        created = store.create("Copy", source, self.EDITED_STATE)
        assert created == directory.profiles / "copy.toml"
        assert created.read_text(encoding="utf-8").startswith(
            self.EDITED_TEXT.replace('name = "Edit"', 'name = "Copy"')
        )
        assert source.read_text(encoding="utf-8") == self.EDITED_SOURCE

    def test_create_without_a_source_uses_the_default_profile(self, tmp_path: Path) -> None:
        store, _ = self.store(tmp_path)
        created = store.create("Fresh", None, None)
        assert isinstance(created, Path)
        loaded = parse_profile(created.read_text(encoding="utf-8"))
        assert isinstance(loaded, Profile)
        assert loaded.name == "Fresh"
        assert loaded.speed == DEFAULT_SPEED

    def test_rename_moves_the_default(self, tmp_path: Path) -> None:
        store, directory = self.store(tmp_path)
        a = write(directory.profiles / "a.toml", profile_text("A"))
        b = write(directory.profiles / "b.toml", profile_text("B"))
        assert store.set_default(a) is None
        assert store.rename(b, "Bee") == directory.profiles / "bee.toml"
        assert store.default() == a
        assert store.rename(a, "Ay") == directory.profiles / "ay.toml"
        assert store.default() == directory.profiles / "ay.toml"

    def test_delete_moves_to_the_trash_and_clears_the_default(self, tmp_path: Path) -> None:
        store, directory = self.store(tmp_path)
        a = write(directory.profiles / "a.toml", profile_text("A"))
        b = write(directory.profiles / "b.toml", profile_text("B"))
        assert store.set_default(a) is None
        assert store.delete(b) is None
        assert store.default() == a
        assert store.delete(a) is None
        assert store.default() is None
        assert names(tmp_path / "Trash" / "files") == ["a.toml", "b.toml"]
        assert store.delete(a) == f"{a}: file not found"
