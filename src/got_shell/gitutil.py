# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Top Tier Content
#
# This file is part of got. See the LICENSE file for the full license text.

"""Helpers for running git."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from typing import IO


def find_git() -> str | None:
    """Return the full path of the git executable on PATH, or None."""
    return shutil.which("git")


@dataclass(frozen=True)
class GitRun:
    """The result of running git: its exit status, and whether Ctrl-C was pressed."""

    status: int
    interrupted: bool = False


def run_git(
    git: str,
    args: Sequence[str],
    *,
    stdin: IO[bytes] | None = None,
    stdout: IO[bytes] | None = None,
) -> GitRun:
    """Run git with ``args``, attached to the real terminal.

    git is started directly, never through a shell, so the arguments are
    passed exactly as given. Unless ``stdin`` or ``stdout`` is given (an
    open file, for redirection), git's input and output are the terminal
    itself, so colors, the pager, editors and interactive prompts behave
    exactly as they do when git is run from a normal shell.
    """
    interrupted = False

    def on_ctrl_c(signum, frame) -> None:  # noqa: ARG001
        nonlocal interrupted
        interrupted = True

    # While git runs, Ctrl-C should reach git (and its pager) but not stop
    # got. A Python-level handler does that: the terminal still sends the
    # signal to git, and handlers (unlike "ignore") are reset to the default
    # in the child process, so git reacts to Ctrl-C normally. The handler
    # also notes the Ctrl-C, so the rest of a chained line isn't run.
    previous = signal.signal(signal.SIGINT, on_ctrl_c)
    try:
        process = subprocess.Popen([git, *args], stdin=stdin, stdout=stdout)
    except OSError as err:
        signal.signal(signal.SIGINT, previous)
        print(f"got: could not run git: {err}", file=sys.stderr)
        return GitRun(127)
    try:
        while True:
            try:
                status = process.wait()
                # Python reports "killed by signal N" as -N; shells report
                # 128+N (for example 130 after Ctrl-C). Use the shell form.
                status = 128 - status if status < 0 else status
                return GitRun(status, interrupted)
            except KeyboardInterrupt:  # pragma: no cover - defensive
                interrupted = True
                continue
    finally:
        signal.signal(signal.SIGINT, previous)


def query_git(git: str, args: Sequence[str], timeout: float = 3.0) -> str | None:
    """Run a read-only git command in the background and return its output.

    Used for the prompt and tab completion. These calls only ever use fixed
    arguments chosen by got, never anything the user typed. Returns None if
    the command fails or takes too long.
    """
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"  # don't take locks a user command might need
    env["GIT_TERMINAL_PROMPT"] = "0"  # never ask for credentials in the background
    try:
        result = subprocess.run(
            [git, *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            timeout=timeout,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout


def git_version(git: str) -> str:
    """Return git's version text, such as "git version 2.47.1"."""
    out = query_git(git, ["--version"])
    return out.strip() if out else "git (version unknown)"


def current_branch(git: str) -> str | None:
    """Return the current branch, a short commit id if detached, or None."""
    out = query_git(git, ["symbolic-ref", "--short", "-q", "HEAD"], timeout=1.0)
    if out and out.strip():
        return out.strip()
    out = query_git(git, ["rev-parse", "--short", "-q", "HEAD"], timeout=1.0)
    if out and out.strip():
        return out.strip()
    return None
