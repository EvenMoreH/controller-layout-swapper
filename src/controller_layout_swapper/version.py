"""Installed version and commit of the tool (design.md section 14c)."""

import json
from importlib.metadata import PackageNotFoundError, distribution

DIST_NAME = "controller-layout-swapper"
UNKNOWN = "unknown"


def version_text(version: str, direct_url: str | None) -> str:
    """Return ``controller-layout-swapper <version label>``.

    ``direct_url`` is the text of the package's ``direct_url.json`` (PEP 610), or ``None`` without it.
    """
    return f"{DIST_NAME} {version_label(version, direct_url)}"


def version_label(version: str, direct_url: str | None) -> str:
    """Return ``<version>`` with `` (<commit>)`` or `` (editable)`` when known."""
    suffix = _suffix(direct_url)
    return version if suffix is None else f"{version} ({suffix})"


def installed_label(name: str = DIST_NAME) -> str:
    """Return ``version_label`` for the installed package ``name``; ``unknown`` when it is not installed."""
    try:
        package = distribution(name)
    except PackageNotFoundError:
        return UNKNOWN
    return version_label(package.version, package.read_text("direct_url.json"))


def installed_version(name: str = DIST_NAME) -> str:
    """Return ``version_text`` for the installed package ``name``; ``unknown`` when it is not installed."""
    return f"{DIST_NAME} {installed_label(name)}"


def _suffix(direct_url: str | None) -> str | None:
    """The first 7 characters of ``vcs_info.commit_id``, ``editable``, or ``None``."""
    if direct_url is None:
        return None
    try:
        data: object = json.loads(direct_url)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    vcs_info: object = data.get("vcs_info")
    if isinstance(vcs_info, dict):
        commit: object = vcs_info.get("commit_id")
        if isinstance(commit, str) and commit:
            return commit[:7]
    dir_info: object = data.get("dir_info")
    if isinstance(dir_info, dict) and dir_info.get("editable") is True:
        return "editable"
    return None
