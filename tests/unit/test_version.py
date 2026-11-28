import json
from importlib.metadata import version

import pytest

from controller_layout_swapper.version import (
    DIST_NAME,
    installed_label,
    installed_version,
    version_label,
    version_text,
)

COMMIT = "ff23b7cd7ab5e72cd5928c179260975a59f26cd2"


def test_a_git_install_shows_the_commit() -> None:
    direct_url = json.dumps(
        {"url": "https://github.com/a/b.git", "vcs_info": {"vcs": "git", "commit_id": COMMIT}}
    )
    assert version_text("0.2.0", direct_url) == "controller-layout-swapper 0.2.0 (ff23b7c)"


def test_an_editable_install_is_marked() -> None:
    direct_url = json.dumps({"url": "file:///home/u/repo", "dir_info": {"editable": True}})
    assert version_text("0.2.0", direct_url) == "controller-layout-swapper 0.2.0 (editable)"


def test_without_the_file_only_the_version_is_shown() -> None:
    assert version_text("0.2.0", None) == "controller-layout-swapper 0.2.0"


@pytest.mark.parametrize(
    "direct_url",
    [
        "{",
        "[]",
        '"text"',
        '{"url": "https://example.org/x.whl", "archive_info": {}}',
        '{"vcs_info": "git"}',
        '{"vcs_info": {"commit_id": 5}}',
        '{"vcs_info": {"commit_id": ""}}',
        '{"dir_info": {"editable": false}}',
        '{"dir_info": {"editable": "yes"}}',
    ],
)
def test_other_content_shows_only_the_version(direct_url: str) -> None:
    assert version_text("0.2.0", direct_url) == "controller-layout-swapper 0.2.0"


def test_installed_version_reads_the_development_install() -> None:
    assert installed_version() == f"{DIST_NAME} {version(DIST_NAME)} (editable)"


def test_installed_version_of_a_missing_package_is_unknown() -> None:
    assert installed_version("controller-layout-swapper-missing-7f3c") == (
        "controller-layout-swapper unknown"
    )


def test_version_label_is_the_version_with_the_suffix() -> None:
    direct_url = json.dumps({"vcs_info": {"vcs": "git", "commit_id": COMMIT}})
    assert version_label("0.2.0", direct_url) == "0.2.0 (ff23b7c)"
    assert version_label("0.2.0", None) == "0.2.0"


def test_installed_label_reads_the_development_install() -> None:
    assert installed_label() == f"{version(DIST_NAME)} (editable)"
    assert installed_label("controller-layout-swapper-missing-7f3c") == "unknown"
