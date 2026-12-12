# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Top Tier Content
#
# This file is part of got. See the LICENSE file for the full license text.

"""Command history, saved between sessions."""

from __future__ import annotations

import os
from pathlib import Path

from prompt_toolkit.history import FileHistory, History, InMemoryHistory


def history_path() -> Path:
    """Where the history file lives.

    * ``$GOT_HISTFILE`` if set
    * Windows: ``%LOCALAPPDATA%\\got\\history``
    * elsewhere: ``$XDG_STATE_HOME/got/history`` (default ``~/.local/state/got/history``)
    """
    override = os.environ.get("GOT_HISTFILE")
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    else:
        base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "got" / "history"


class GotHistory(FileHistory):
    """File history that skips some lines, like Bash's HISTCONTROL=ignoreboth.

    * Lines that start with a space are not saved. Use this when a command
      contains something private, such as a token in a URL.
    * A line identical to the previous one is not saved again.
    """

    def append_string(self, string: str) -> None:
        if not string.strip() or string.startswith(" "):
            return
        previous = self.get_strings()
        if previous and previous[-1] == string:
            return
        super().append_string(string)


def open_history() -> History:
    """Open the history file, creating it readable by the current user only.

    Falls back to history that lasts only for this session if the file
    can't be created.
    """
    path = history_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            fd = os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
            os.close(fd)
            os.chmod(path, 0o600)  # history can contain URLs with tokens
        else:
            path.touch(exist_ok=True)
    except OSError:
        return InMemoryHistory()
    return GotHistory(str(path))
