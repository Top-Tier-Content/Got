# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Top Tier Content
#
# This file is part of got. See the LICENSE file for the full license text.

"""End-to-end tests: run got with lines on standard input."""

import os
import shutil
import subprocess
import sys

import pytest

from got_shell import __version__

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


# A git command that always fails. It's a built-in command, so no installed
# git extension or alias can replace it.
FAILING = "rev-parse --verify --quiet refs/got-test/no-such-ref"


def run_got(lines, cwd, extra_env=None):
    # conftest.py has already isolated the environment from the user's git setup.
    env = dict(os.environ)
    env.update(extra_env or {})
    return subprocess.run(
        [sys.executable, "-m", "got_shell"],
        input="\n".join(lines) + "\n",
        cwd=cwd, env=env, capture_output=True, text=True, timeout=60,
    )


def test_version():
    result = subprocess.run(
        [sys.executable, "-m", "got_shell", "--version"], capture_output=True, text=True
    )
    assert result.stdout.strip() == f"got {__version__}"


def test_runs_git_commands(tmp_path):
    (tmp_path / "a.txt").write_text("hello\n")
    result = run_got(
        [
            "init -q -b main",
            "add a.txt",
            'commit -q -m "first commit"',
            "git log --format=%s",  # a leading "git" is accepted too
        ],
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "first commit"


def test_exit_stops_reading(tmp_path):
    result = run_got(["version", "exit", "this-is-not-run"], tmp_path)
    assert result.returncode == 0
    assert "git version" in result.stdout
    assert "this-is-not-run" not in result.stderr


def test_exit_status_is_the_last_git_status(tmp_path):
    result = run_got([FAILING], tmp_path)
    assert result.returncode != 0


def test_injection_attempts_run_nothing(tmp_path):
    # Try to run a program that exists on every machine running these tests
    # (this Python) through shell syntax. Every part of a chain is run as
    # "git <part>", and git has no command named after a full path, so the
    # program never runs, whatever git extensions or aliases are installed.
    marker = tmp_path / "pwned"
    target = str(marker).replace("\\", "/")
    program = f"'{sys.executable}' -c \"open('{target}', 'w').close()\""
    result = run_got(
        [
            "init -q",
            f"status; {program}",
            f"status && {program}",
            f"{FAILING} || {program}",
            f"status | {program}",
            f"status & {program}",
            f"status $({program})",
            f"status `{program}`",
        ],
        tmp_path,
    )
    assert not marker.exists()
    assert result.stderr.count("is not a git command") == 3
    assert result.stderr.count("not supported") == 2


def test_chaining(tmp_path):
    result = run_got(
        ["init -q -b main && commit -q --allow-empty -m one && log --format=%s"], tmp_path
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "one"


def test_and_or_and_semicolon(tmp_path):
    result = run_got(
        [
            f"{FAILING} && init -q first",   # skipped: the first command failed
            f"{FAILING} || init -q second",  # runs: the first command failed
            f"{FAILING} ; init -q third",    # runs: ; doesn't care
            "version || init -q fourth",        # skipped: the first command succeeded
            f"{FAILING} && init -q fifth || init -q sixth",  # like a shell: sixth runs
        ],
        tmp_path,
    )
    made = sorted(p.name for p in tmp_path.iterdir())
    assert made == ["second", "sixth", "third"]
    assert result.returncode == 0


def test_exit_in_a_chain(tmp_path):
    result = run_got(["version && exit", "init -q not-run"], tmp_path)
    assert result.returncode == 0
    assert not (tmp_path / "not-run").exists()
    result = run_got([f"{FAILING} && exit", "init -q was-run"], tmp_path)
    assert (tmp_path / "was-run").exists()


def test_redirection(tmp_path):
    (tmp_path / "in.txt").write_bytes(b"some content\n")
    result = run_got(
        [
            "init -q -b main",
            'commit -q --allow-empty -m "first"',
            "log --format=%s > out.txt",
            "log --format=%s >> out.txt",
            "log --format=%s>>out.txt",
            "hash-object --stdin < in.txt > hash.txt",
            "hash-object in.txt",
        ],
        tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "out.txt").read_text().splitlines() == ["first"] * 3
    # hash-object reads the same content from the file and from standard input.
    assert (tmp_path / "hash.txt").read_text().strip() == result.stdout.strip()
    # > replaces the file's content.
    run_got(["log --format=%s > out.txt"], tmp_path)
    assert (tmp_path / "out.txt").read_text().splitlines() == ["first"]


def test_redirection_errors(tmp_path):
    result = run_got(
        [
            "init -q",
            "log > no-such-dir/out.txt || init -q ran-after-failure",
            "apply < missing.patch",
        ],
        tmp_path,
    )
    assert "got: no-such-dir/out.txt:" in result.stderr
    assert "got: missing.patch:" in result.stderr
    assert (tmp_path / "ran-after-failure").exists()
    assert result.returncode == 1


def test_syntax_errors_run_nothing(tmp_path):
    result = run_got(["init -q first && ", "init -q second ; ; status"], tmp_path)
    assert result.returncode == 2
    assert list(tmp_path.iterdir()) == []
    assert "got:" in result.stderr


def test_variables_reach_git(tmp_path):
    result = run_got(
        ["init -q -b main", 'commit -q --allow-empty -m "$GOT_TEST_MSG"', "log --format=%s"],
        tmp_path,
        extra_env={"GOT_TEST_MSG": "from a variable"},
    )
    assert result.stdout.strip() == "from a variable"
