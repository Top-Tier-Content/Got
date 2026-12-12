# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Top Tier Content
#
# This file is part of got. See the LICENSE file for the full license text.

"""Turn a line typed at the got prompt into git commands.

The line is never handed to a shell. got splits it into words itself, using
rules close to a POSIX shell's, and passes the words to git directly. Only
these features are supported, and none of them can run a program other
than git:

* whitespace separates words
* 'single quotes' keep text exactly as typed
* "double quotes" keep spaces, but still expand $VARIABLES
* a backslash escapes the next character (outside quotes, on non-Windows only)
* $NAME and ${NAME} expand to the value of an environment variable
* a leading ~ expands to your home directory
* unquoted * ? [ are expanded as file name patterns when they match files
* ; && || run several git commands, one after another
* > >> < send a git command's output to a file, or its input from a file

Pipes (|) and background jobs (&) are refused, because they would mean
running something other than git, or running git out of sight. Command
substitution is not supported: $( and backticks are ordinary characters.
"""

from __future__ import annotations

import glob
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field

IS_WINDOWS = os.name == "nt"

EXIT_WORD = "exit"

# Characters that start an operator when they aren't quoted.
SHELL_OPERATOR_CHARS = frozenset("|&;<>")

SEPARATORS = frozenset({";", "&&", "||"})
REDIRECTIONS = frozenset({">", ">>", "<"})

# Operators made of more than one character, longest first.
_LONG_OPERATORS = ("&>>", "<<<", "&&", "||", ">>", "<<", "<>", ">|", ">&", "<&", "&>", "|&")

_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_DIGITS_RE = re.compile(r"[0-9]+")
_GLOB_CHARS = frozenset("*?[")


class ParseError(ValueError):
    """The line can't be turned into git commands."""


@dataclass
class Word:
    """One word of the line, after quotes and variables were processed."""

    text: str
    start: int  # index in the line where the word begins
    end: int  # index just past the end of the word
    quoted: bool = False  # some part was quoted or escaped
    expanded: bool = False  # some part came from $VAR or ~
    vanished: bool = False  # made only of variables that expanded to nothing


@dataclass
class Operator:
    """An unquoted operator such as ; && || > >> <."""

    text: str
    start: int
    end: int


Token = Word | Operator


@dataclass
class Redirect:
    """A redirection: ``op`` is ">", ">>" or "<"; ``target`` is the file name."""

    op: str
    target: str


@dataclass
class Command:
    """One git command of a line.

    ``connector`` is the operator that came before it: None for the first
    command, otherwise ";", "&&" or "||".
    """

    args: list[str]
    redirects: list[Redirect] = field(default_factory=list)
    connector: str | None = None
    is_exit: bool = False


def tokenize(
    line: str,
    *,
    env: Mapping[str, str] | None = None,
    home: str | None = None,
    windows: bool = IS_WINDOWS,
    partial: bool = False,
) -> list[Token]:
    """Split ``line`` into words and operators.

    With ``partial=True`` (used for tab completion) the line may end inside
    a quote, and unsupported operators are returned instead of raising an
    error.
    """
    if env is None:
        env = os.environ
    if home is None:
        home = os.path.expanduser("~")

    tokens: list[Token] = []
    n = len(line)
    i = 0

    buf: list[str] = []
    start: int | None = None
    has_text = False
    quoted = False
    expanded = False

    def finish(end: int) -> None:
        nonlocal buf, start, has_text, quoted, expanded
        if start is not None:
            # A word made only of variables that expanded to nothing
            # disappears, as it does in a shell. It is kept (marked
            # "vanished") so that "> $UNSET" can be reported as an error.
            # A quoted empty string ("") is a real, empty word.
            vanished = not (has_text or quoted)
            tokens.append(Word("".join(buf), start, end, quoted, expanded, vanished))
        buf, start, has_text, quoted, expanded = [], None, False, False, False

    while i < n:
        c = line[i]

        if c in " \t":
            finish(i)
            i += 1
            continue

        if c in SHELL_OPERATOR_CHARS:
            if (
                c in "<>"
                and not partial
                and start is not None
                and not quoted
                and not expanded
                and _DIGITS_RE.fullmatch("".join(buf))
            ):
                raise ParseError(
                    f"'{''.join(buf)}{c}' is not supported. Only standard output can be "
                    "redirected, with > or >>; error messages always go to the screen."
                )
            finish(i)
            op = _read_operator(line, i)
            if not partial:
                _check_operator(op)
            tokens.append(Operator(op, i, i + len(op)))
            i += len(op)
            continue

        if start is None:
            start = i

        if c == "'":
            close = line.find("'", i + 1)
            if close == -1:
                if not partial:
                    raise ParseError("unterminated single quote (')")
                buf.append(line[i + 1 :])
                quoted = has_text = True
                i = n
                break
            buf.append(line[i + 1 : close])
            quoted = has_text = True
            i = close + 1
            continue

        if c == '"':
            quoted = has_text = True
            i += 1
            closed = False
            while i < n:
                c = line[i]
                if c == '"':
                    closed = True
                    i += 1
                    break
                if c == "\\" and i + 1 < n and line[i + 1] in '"\\$`':
                    buf.append(line[i + 1])
                    i += 2
                    continue
                if c == "$":
                    value, i = _expand_variable(line, i, env, partial)
                    buf.append(value)
                    expanded = True
                    continue
                buf.append(c)
                i += 1
            if not closed and not partial:
                raise ParseError('unterminated double quote (")')
            continue

        if c == "\\" and not windows:
            if i + 1 < n:
                buf.append(line[i + 1])
                i += 2
            elif partial:
                i += 1
            else:
                raise ParseError("the line ends with a backslash")
            quoted = has_text = True
            continue

        if c == "$":
            value, i = _expand_variable(line, i, env, partial)
            if value:
                buf.append(value)
                has_text = True
            expanded = True
            continue

        if c == "~" and i == start and _tilde_ends(line, i + 1, windows):
            buf.append(home)
            has_text = expanded = True
            i += 1
            continue

        buf.append(c)
        has_text = True
        i += 1

    finish(n)
    return tokens


def _read_operator(line: str, i: int) -> str:
    """Return the operator that starts at ``line[i]``."""
    for op in _LONG_OPERATORS:
        if line.startswith(op, i):
            return op
    return line[i]


def _check_operator(op: str) -> None:
    """Raise ParseError for operators got doesn't support."""
    if op in SEPARATORS or op in REDIRECTIONS:
        return
    if op in ("|", "|&"):
        raise ParseError(
            "pipes (|) are not supported. got only runs git, so git's output can't "
            "be sent to another program. Use > to save it to a file instead. To pass "
            "'|' to git, put it in quotes."
        )
    if op == "&":
        raise ParseError(
            "'&' (running a command in the background) is not supported. "
            "Use && or ; to run commands one after another. To pass '&' to git, "
            "put it in quotes."
        )
    if op in ("<<", "<<<"):
        raise ParseError(f"'{op}' (here-documents) is not supported. Use < to read from a file.")
    raise ParseError(
        f"'{op}' is not supported. The redirections got supports are > (write a file), "
        ">> (add to a file) and < (read a file)."
    )


def _tilde_ends(line: str, i: int, windows: bool) -> bool:
    """True if a ~ at i-1 stands alone (end of word, a slash, or an operator)."""
    if i >= len(line):
        return True
    nxt = line[i]
    return nxt in " \t/" or nxt in SHELL_OPERATOR_CHARS or (windows and nxt == "\\")


def _expand_variable(
    line: str, i: int, env: Mapping[str, str], partial: bool
) -> tuple[str, int]:
    """Expand the $NAME or ${NAME} at ``line[i]``.

    Returns the value and the index just after the variable. A $ that isn't
    followed by a name (for example "$(" or a lone "$") is kept as is.
    """
    n = len(line)
    if i + 1 < n and line[i + 1] == "{":
        close = line.find("}", i + 2)
        if close == -1:
            if partial:
                return line[i:], n
            raise ParseError("unterminated ${")
        name = line[i + 2 : close]
        if not _NAME_RE.fullmatch(name):
            if partial:
                return line[i : close + 1], close + 1
            raise ParseError(f"bad variable name: ${{{name}}}")
        return env.get(name, ""), close + 1

    match = _NAME_RE.match(line, i + 1)
    if match:
        return env.get(match.group(), ""), match.end()
    return "$", i + 1


def split_words(
    line: str,
    *,
    env: Mapping[str, str] | None = None,
    home: str | None = None,
    windows: bool = IS_WINDOWS,
    partial: bool = False,
) -> list[Word]:
    """Return only the words of ``line`` (no operators, no vanished words)."""
    tokens = tokenize(line, env=env, home=home, windows=windows, partial=partial)
    return [t for t in tokens if isinstance(t, Word) and not t.vanished]


def expand_globs(words: list[Word]) -> list[str]:
    """Return the word texts, with unquoted file patterns expanded.

    Like a POSIX shell: a pattern that matches nothing is passed on
    unchanged, which lets git apply its own pathspec matching to it.
    """
    args: list[str] = []
    for word in words:
        if _is_pattern(word):
            matches = sorted(glob.glob(word.text))
            if matches:
                args.extend(matches)
                continue
        args.append(word.text)
    return args


def _is_pattern(word: Word) -> bool:
    return not word.quoted and not word.expanded and bool(_GLOB_CHARS & set(word.text))


def parse_line(
    line: str,
    *,
    env: Mapping[str, str] | None = None,
    home: str | None = None,
    windows: bool = IS_WINDOWS,
) -> list[Command]:
    """Turn a got command line into the git commands to run, in order.

    An empty line gives an empty list. In each command, a leading unquoted
    "git" is dropped, so typing "git status" out of habit works the same as
    "status".
    """
    tokens = tokenize(line, env=env, home=home, windows=windows)

    commands: list[Command] = []
    words: list[Word] = []
    redirects: list[Redirect] = []
    connector: str | None = None
    has_content = False

    i = 0
    while i < len(tokens):
        token = tokens[i]
        if isinstance(token, Word):
            words.append(token)
            has_content = True
        elif token.text in SEPARATORS:
            if not has_content:
                raise ParseError(f"there is no command before '{token.text}'")
            commands.append(_build_command(words, redirects, connector))
            words, redirects, has_content = [], [], False
            connector = token.text
        else:  # a redirection: the next token must be the file name
            target = tokens[i + 1] if i + 1 < len(tokens) else None
            if not isinstance(target, Word):
                raise ParseError(f"a file name is missing after '{token.text}'")
            redirects.append(Redirect(token.text, _redirect_target(target, token.text)))
            has_content = True
            i += 1
        i += 1

    if has_content:
        commands.append(_build_command(words, redirects, connector))
    elif connector in ("&&", "||"):
        raise ParseError(f"the line ends with '{connector}'; a command must follow it")
    return commands


def _redirect_target(word: Word, op: str) -> str:
    if word.vanished or word.text == "":
        raise ParseError(f"the file name after '{op}' is empty")
    if _is_pattern(word):
        matches = sorted(glob.glob(word.text))
        if len(matches) > 1:
            raise ParseError(
                f"'{word.text}' after '{op}' matches more than one file; "
                "a redirection needs exactly one file name"
            )
        if matches:
            return matches[0]
    return word.text


def _build_command(
    words: list[Word], redirects: list[Redirect], connector: str | None
) -> Command:
    words = [w for w in words if not w.vanished]

    if len(words) == 1 and words[0].text == EXIT_WORD and not words[0].quoted:
        if redirects:
            raise ParseError("'exit' can't be used with a redirection")
        return Command([], connector=connector, is_exit=True)

    if not words and redirects:
        raise ParseError(
            f"there is no git command for the redirection '{redirects[0].op}'"
        )

    if words and words[0].text == "git" and not words[0].quoted:
        words = words[1:]
    return Command(expand_globs(words), redirects, connector)
