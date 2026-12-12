# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Top Tier Content
#
# This file is part of got. See the LICENSE file for the full license text.

import pytest

from got_shell.parser import Command, ParseError, Redirect, parse_line, split_words

ENV = {"NAME": "main", "EMPTY": "", "SPACED": "a b"}
HOME = "/home/user"


def parse_all(line, windows=False):
    return parse_line(line, env=ENV, home=HOME, windows=windows)


def parse(line, windows=False):
    """The git arguments of a line that holds exactly one command."""
    commands = parse_all(line, windows=windows)
    assert len(commands) == 1
    assert commands[0].redirects == []
    return commands[0].args


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("status", ["status"]),
        ("  log   --oneline  -5 ", ["log", "--oneline", "-5"]),
        ('commit -m "two words"', ["commit", "-m", "two words"]),
        ("commit -m 'two words'", ["commit", "-m", "two words"]),
        ("commit -m 'it'\\''s'", ["commit", "-m", "it's"]),
        ('commit -m "say \\"hi\\""', ["commit", "-m", 'say "hi"']),
        ("commit -m two\\ words", ["commit", "-m", "two words"]),
        ('commit -m ""', ["commit", "-m", ""]),
        ("log --format='%h %s'", ["log", "--format=%h %s"]),
        ("commit -m fix #12", ["commit", "-m", "fix", "#12"]),
        ("show HEAD~1 HEAD^ stash@{0}", ["show", "HEAD~1", "HEAD^", "stash@{0}"]),
    ],
)
def test_words_and_quotes(line, expected):
    assert parse(line) == expected


def test_leading_git_is_dropped():
    assert parse("git status") == ["status"]
    assert parse("'git' status") == ["git", "status"]


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("checkout $NAME", ["checkout", "main"]),
        ("checkout ${NAME}", ["checkout", "main"]),
        ('commit -m "on $NAME"', ["commit", "-m", "on main"]),
        ("commit -m 'on $NAME'", ["commit", "-m", "on $NAME"]),
        ("commit -m \\$NAME", ["commit", "-m", "$NAME"]),
        ("log $EMPTY -1", ["log", "-1"]),  # empty unquoted variable disappears
        ('log "$EMPTY" -1', ["log", "", "-1"]),
        ("log $UNSET -1", ["log", "-1"]),
        ("commit -m $SPACED", ["commit", "-m", "a b"]),  # values are never split
        ("commit -m cost$", ["commit", "-m", "cost$"]),
    ],
)
def test_variables(line, expected):
    assert parse(line) == expected


def test_tilde():
    assert parse("-C ~ status") == ["-C", HOME, "status"]
    assert parse("-C ~/src status") == ["-C", HOME + "/src", "status"]
    assert parse("show HEAD~2") == ["show", "HEAD~2"]
    assert parse("-C '~' status") == ["-C", "~", "status"]


@pytest.mark.parametrize(
    "line",
    [
        "commit -m $(rm -rf ~)",
        "commit -m `rm -rf ~`",
        'commit -m "$(id)"',
    ],
)
def test_no_command_substitution(line):
    # $( and backticks are plain text; nothing is ever run.
    args = parse(line)
    assert args[0] == "commit"
    assert any("$(" in a or "`" in a for a in args)


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("log | grep fix", "pipes"),
        ("log |grep fix", "pipes"),
        ("log |& cat", "pipes"),
        ("status & ", "background"),
        ("status &", "background"),
        ("log 2>&1", "2>"),
        ("log 2> err.txt", "2>"),
        ("log >&2", ">&"),
        ("log &> out.txt", "&>"),
        ("log &>> out.txt", "&>>"),
        ("apply << EOF", "here-documents"),
        ("apply <<< text", "here-documents"),
        ("log >| out.txt", ">|"),
        ("log <> file", "<>"),
    ],
)
def test_unsupported_operators_are_refused(line, message):
    with pytest.raises(ParseError, match="not supported") as info:
        parse_all(line)
    assert message in str(info.value)


def test_chaining():
    assert parse_all("fetch && status") == [
        Command(["fetch"]),
        Command(["status"], connector="&&"),
    ]
    assert parse_all("fetch ; status || log -1") == [
        Command(["fetch"]),
        Command(["status"], connector=";"),
        Command(["log", "-1"], connector="||"),
    ]
    # No spaces needed around operators, and "git" is dropped in each command.
    assert parse_all("git fetch&&git status;log") == [
        Command(["fetch"]),
        Command(["status"], connector="&&"),
        Command(["log"], connector=";"),
    ]
    # A ; at the end is allowed, as in a shell.
    assert parse_all("status;") == [Command(["status"])]
    assert parse_all("") == []
    assert parse_all("   ") == []


def test_exit_in_a_chain():
    assert parse_all("exit") == [Command([], is_exit=True)]
    assert parse_all("fetch && exit") == [
        Command(["fetch"]),
        Command([], connector="&&", is_exit=True),
    ]
    assert parse_all("'exit'") == [Command(["exit"])]  # quoted: passed to git
    assert parse_all("git exit") == [Command(["exit"])]


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("; status", "no command before ';'"),
        ("&& status", "no command before '&&'"),
        ("status ;; log", "no command before ';'"),
        ("status && && log", "no command before '&&'"),
        ("status &&", "ends with '&&'"),
        ("status ||  ", "ends with '||'"),
        ("log >", "file name is missing after '>'"),
        ("log > ; status", "file name is missing after '>'"),
        ("log >> && status", "file name is missing after '>>'"),
        ("apply <", "file name is missing after '<'"),
        ("log > $UNSET", "file name after '>' is empty"),
        ("log > ''", "file name after '>' is empty"),
        ("> out.txt", "no git command"),
        ("exit > out.txt", "'exit'"),
    ],
)
def test_chaining_and_redirection_mistakes(line, message):
    with pytest.raises(ParseError, match=message):
        parse_all(line)


def test_redirection():
    assert parse_all("log --oneline > out.txt") == [
        Command(["log", "--oneline"], [Redirect(">", "out.txt")])
    ]
    assert parse_all("diff>>changes.patch") == [
        Command(["diff"], [Redirect(">>", "changes.patch")])
    ]
    assert parse_all("apply < fix.patch") == [Command(["apply"], [Redirect("<", "fix.patch")])]
    # Redirections can be anywhere in the command, as in a shell.
    assert parse_all("> out.txt log -1") == [Command(["log", "-1"], [Redirect(">", "out.txt")])]
    assert parse_all('log > "my log.txt"') == [
        Command(["log"], [Redirect(">", "my log.txt")])
    ]
    assert parse_all("log > ~/out.txt") == [
        Command(["log"], [Redirect(">", HOME + "/out.txt")])
    ]
    assert parse_all("log > $NAME.txt") == [Command(["log"], [Redirect(">", "main.txt")])]
    assert parse_all("git > usage.txt") == [Command([], [Redirect(">", "usage.txt")])]
    # A digit that is part of a longer word, or quoted, is an ordinary argument.
    assert parse_all("log -2> out.txt") == [Command(["log", "-2"], [Redirect(">", "out.txt")])]
    assert parse_all("log '2'> out.txt") == [Command(["log", "2"], [Redirect(">", "out.txt")])]


def test_redirection_and_chaining_together():
    assert parse_all("log -1 > a.txt && apply < b.patch ; status") == [
        Command(["log", "-1"], [Redirect(">", "a.txt")]),
        Command(["apply"], [Redirect("<", "b.patch")], connector="&&"),
        Command(["status"], connector=";"),
    ]


def test_redirection_target_patterns(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "one.patch").write_text("x")
    assert parse_all("apply < *.patch") == [Command(["apply"], [Redirect("<", "one.patch")])]
    assert parse_all("log > *.nomatch") == [Command(["log"], [Redirect(">", "*.nomatch")])]
    (tmp_path / "two.patch").write_text("x")
    with pytest.raises(ParseError, match="more than one file"):
        parse_all("apply < *.patch")


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("log --grep='a|b'", ["log", "--grep=a|b"]),
        ('commit -m "this & that; done"', ["commit", "-m", "this & that; done"]),
        ("commit -m a\\|b", ["commit", "-m", "a|b"]),
        ("commit -m a\\;b\\>c", ["commit", "-m", "a;b>c"]),
        ("log --format='%h > %s'", ["log", "--format=%h > %s"]),
        ("commit -m 'a && b || c'", ["commit", "-m", "a && b || c"]),
    ],
)
def test_quoted_operators_are_plain_text(line, expected):
    assert parse(line) == expected


@pytest.mark.parametrize(
    "line",
    ["commit -m 'oops", 'commit -m "oops', "commit -m oops\\", "log ${", "log ${1x}"],
)
def test_incomplete_lines_are_refused(line):
    with pytest.raises(ParseError):
        parse(line)


def test_windows_backslashes_are_literal():
    assert parse("add src\\main.py", windows=True) == ["add", "src\\main.py"]
    assert parse("-C ~\\src status", windows=True) == ["-C", HOME + "\\src", "status"]


def test_globs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ("b.txt", "a.txt", ".hidden.txt", "c.md"):
        (tmp_path / name).write_text("x")
    assert parse("add *.txt") == ["add", "a.txt", "b.txt"]
    assert parse("add '*.txt'") == ["add", "*.txt"]  # quoted: git does the matching
    assert parse("add *.nomatch") == ["add", "*.nomatch"]  # no match: passed through


def test_partial_mode_for_completion():
    words = split_words("commit -m 'unfinished", env=ENV, home=HOME, partial=True)
    assert [w.text for w in words] == ["commit", "-m", "unfinished"]
    # Operators aren't words, and partial mode doesn't refuse unsupported ones.
    words = split_words("log | gr", env=ENV, home=HOME, partial=True)
    assert [w.text for w in words] == ["log", "gr"]
    words = split_words("log 2>&1 && st", env=ENV, home=HOME, partial=True)
    assert [w.text for w in words] == ["log", "2", "1", "st"]
