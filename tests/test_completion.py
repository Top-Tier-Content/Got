# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Top Tier Content
#
# This file is part of got. See the LICENSE file for the full license text.

import shutil
import subprocess

import pytest
from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.document import Document

from got_shell.completion import GitCompleter

FAKE_ANSWERS = {
    "--list-cmds=list-mainporcelain,others,alias,list-complete,nohelpers": (
        "add\ncommit\nlog\nremote\nst\n"
    ),
    "--list-cmds=main,others,alias,nohelpers": "add\ncat-file\ncommit\nlog\nremote\nst\nboom\n",
    "--list-cmds=parseopt": "add commit log remote",
    "commit --git-completion-helper": "--message= --amend --all --no-verify",
    "remote --git-completion-helper": "--verbose add rename remove",
    "for-each-ref --format=%(refname:short)": "main\nfeature/x\nv1.0\norigin/main\n",
    "remote": "origin\n",
}


class FakeGit:
    def __init__(self):
        self.calls = []

    def __call__(self, args):
        key = " ".join(args)
        self.calls.append(key)
        return FAKE_ANSWERS.get(key)


def complete(completer, text):
    doc = Document(text, len(text))
    event = CompleteEvent(completion_requested=True)
    return [c.text for c in completer.get_completions(doc, event)]


@pytest.fixture
def fake():
    return FakeGit()


@pytest.fixture
def completer(fake, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "readme.md").write_text("x")
    (tmp_path / "my file.txt").write_text("x")
    (tmp_path / "src").mkdir()
    return GitCompleter("git", query=fake, windows=False)


def test_subcommands(completer):
    assert complete(completer, "") == ["add ", "commit ", "log ", "remote ", "st ", "exit "]
    assert complete(completer, "c") == ["cat-file ", "commit "]
    assert complete(completer, "git co") == ["commit "]


def test_options(completer):
    assert complete(completer, "commit --a") == ["--amend ", "--all "]
    assert complete(completer, "commit --mess") == ["--message="]  # no space after "="


def test_sub_subcommands_refs_and_paths(completer):
    assert complete(completer, "remote a") == ["add "]
    assert complete(completer, "checkout ma") == ["main "]
    assert complete(completer, "checkout feature/") == ["feature/x "]
    assert complete(completer, "add re") == ["readme.md "]
    assert complete(completer, "add s") == ["src/"]
    assert complete(completer, "add my") == ["'my file.txt' "]


def test_after_chaining_operators(completer):
    # After ; && || a new git command starts.
    assert complete(completer, "status && c") == ["cat-file ", "commit "]
    assert complete(completer, "status&&c") == ["cat-file ", "commit "]
    assert complete(completer, "fetch; commit --a") == ["--amend ", "--all "]
    assert complete(completer, "log || git co") == ["commit "]
    assert "exit " in complete(completer, "fetch && ")
    # A single | or & at the cursor is probably the start of || or &&.
    assert complete(completer, "status &") == []
    assert complete(completer, "status |") == []


def test_after_redirections(completer):
    # After > >> < only file names are offered.
    assert complete(completer, "log > re") == ["readme.md "]
    assert complete(completer, "log >re") == ["readme.md "]
    assert complete(completer, "log >> s") == ["src/"]
    assert complete(completer, "apply < my") == ["'my file.txt' "]
    assert complete(completer, "log > ") == ["'my file.txt' ", "readme.md ", "src/"]
    # A redirection and its file name don't count as git arguments.
    assert complete(completer, "> out.txt commit --a") == ["--amend ", "--all "]
    assert complete(completer, "log > out.txt --on") == []  # log has no fake options


def test_never_runs_user_text(completer, fake):
    # Global options and aliases typed on the line must never reach git
    # during completion.
    complete(completer, "-c core.pager=evil commit --a")
    complete(completer, "boom --")
    complete(completer, "st --")
    assert all("evil" not in call for call in fake.calls)
    assert "boom --git-completion-helper" not in fake.calls
    assert "st --git-completion-helper" not in fake.calls


def test_cache_and_invalidate(completer, fake):
    complete(completer, "checkout m")
    complete(completer, "checkout m")
    assert fake.calls.count("for-each-ref --format=%(refname:short)") == 1
    completer.invalidate()
    complete(completer, "checkout m")
    assert fake.calls.count("for-each-ref --format=%(refname:short)") == 2


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_against_real_git(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q", "-b", "trunk"], check=True)
    real = GitCompleter(shutil.which("git"))
    assert "commit " in complete(real, "comm")
    assert "--amend " in complete(real, "commit --am")
    assert "trunk " not in complete(real, "checkout tr")  # no commits yet, so no ref
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
         "commit", "-q", "--allow-empty", "-m", "x"],
        check=True,
    )
    real.invalidate()
    assert "trunk " in complete(real, "checkout tr")
