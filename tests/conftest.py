# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Top Tier Content
#
# This file is part of got. See the LICENSE file for the full license text.

"""Shared test setup: run every test in an isolated git environment.

The tests must give the same results on every machine, whatever the person
running them has in their own git setup (global config, aliases, signing,
hooks templates, a default branch name, ...). So for every test:

* git's user and system config files are replaced by an empty file,
* HOME and the XDG directories point to a fresh, empty directory,
* git environment variables inherited from the caller are removed (for
  example GIT_DIR, which is set when the tests run inside a git hook).

This is the same approach git's own test suite uses.
"""

import os

import pytest


@pytest.fixture(autouse=True)
def isolated_git(tmp_path_factory, monkeypatch):
    home = tmp_path_factory.mktemp("home")
    empty_config = home / "empty-gitconfig"
    empty_config.write_text("")

    for name in list(os.environ):
        if name.startswith("GIT_") or name.startswith("GOT_"):
            monkeypatch.delenv(name)

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(home / ".local" / "state"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty_config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_AUTHOR_NAME", "Test")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "test@example.com")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "Test")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "test@example.com")
    monkeypatch.setenv("GIT_PAGER", "cat")
    return home
