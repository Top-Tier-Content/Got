# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Top Tier Content
#
# This file is part of got. See the LICENSE file for the full license text.

"""Tab completion for got.

got doesn't contain a list of git commands or options. It asks the installed
git, so completion always matches the git version on the system:

* subcommands and aliases: ``git --list-cmds=...``
* a subcommand's options: ``git <subcommand> --git-completion-helper``
  (the same source git's own Bash completion uses)
* branches, tags and remotes: ``git for-each-ref`` and ``git remote``
* file names: read from the file system

On a line with several commands (``a && b``), completion works on the
command the cursor is in. After ``>``, ``>>`` or ``<`` it offers file names.

Security: completion only runs git with fixed arguments chosen here. It never
passes on anything from the line being typed, so pressing Tab can't run a
command the user hasn't confirmed with Enter. ``--git-completion-helper`` is
only used with git's built-in commands, never with aliases or external
``git-*`` programs, which could run arbitrary code.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Iterator

from prompt_toolkit.completion import CompleteEvent, Completer, Completion
from prompt_toolkit.document import Document

from got_shell.gitutil import query_git
from got_shell.parser import (
    IS_WINDOWS,
    REDIRECTIONS,
    SHELL_OPERATOR_CHARS,
    Operator,
    Word,
    tokenize,
)

# git's own options that take their value as the next word.
_GLOBAL_OPTIONS_WITH_VALUE = frozenset(
    {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"}
)

# Characters that must be quoted when a completion is inserted.
_NEEDS_QUOTING = frozenset(" \t'\"$`\\*?[#~") | SHELL_OPERATOR_CHARS

QueryFn = Callable[[list[str]], "str | None"]


class GitCompleter(Completer):
    """Completes subcommands, options, refs and paths."""

    def __init__(self, git: str, query: QueryFn | None = None, windows: bool = IS_WINDOWS):
        self._query: QueryFn = query or (lambda args: query_git(git, args))
        self._windows = windows
        self._cache: dict[str, object] = {}

    def invalidate(self) -> None:
        """Forget cached answers (called after every command, since a command
        can add branches, aliases or remotes)."""
        self._cache.clear()

    # --- facts from git -------------------------------------------------

    def _cached(self, key: str, compute: Callable[[], object]):
        if key not in self._cache:
            self._cache[key] = compute()
        return self._cache[key]

    def _words(self, args: list[str]) -> list[str]:
        out = self._query(args)
        return out.split() if out else []

    def common_commands(self) -> list[str]:
        """Everyday commands and aliases (what Tab shows on an empty line)."""
        return self._cached(
            "common",
            lambda: sorted(
                set(self._words(["--list-cmds=list-mainporcelain,others,alias,list-complete,nohelpers"]))
            ),
        )

    def all_commands(self) -> list[str]:
        """Every command, including plumbing, plus aliases."""
        return self._cached(
            "all",
            lambda: sorted(
                set(self._words(["--list-cmds=main,others,alias,nohelpers"]))
                | set(self.common_commands())
            ),
        )

    def builtins_with_helper(self) -> frozenset[str]:
        """Built-in commands that support --git-completion-helper."""
        return self._cached("parseopt", lambda: frozenset(self._words(["--list-cmds=parseopt"])))

    def options_for(self, subcommand: str) -> list[str]:
        """Options (and sub-subcommands) of a built-in subcommand."""
        if subcommand not in self.builtins_with_helper():
            return []
        return self._cached(
            f"opts:{subcommand}",
            lambda: self._words([subcommand, "--git-completion-helper"]),
        )

    def refs(self) -> list[str]:
        """Branches, tags, remote branches and remotes."""

        def compute() -> list[str]:
            names = self._words(["for-each-ref", "--format=%(refname:short)"])
            names += self._words(["remote"])
            names.append("HEAD")
            return sorted(set(names))

        return self._cached("refs", compute)

    # --- completion -------------------------------------------------------

    def get_completions(
        self, document: Document, complete_event: CompleteEvent  # noqa: ARG002
    ) -> Iterator[Completion]:
        text = document.text_before_cursor
        try:
            tokens = tokenize(text, windows=self._windows, partial=True)
        except ValueError:
            return
        tokens = [t for t in tokens if not (isinstance(t, Word) and t.vanished)]

        # Only the command the cursor is in matters: drop everything up to
        # the last ; && || (or the unsupported | and &).
        for index in range(len(tokens) - 1, -1, -1):
            token = tokens[index]
            if isinstance(token, Operator) and token.text not in REDIRECTIONS:
                if token.end == len(text) and token.text in ("|", "&"):
                    return  # probably the first half of || or &&
                tokens = tokens[index + 1 :]
                break

        # Is the cursor in the middle of a word, or after a space/operator?
        if tokens and isinstance(tokens[-1], Word) and tokens[-1].end == len(text):
            current = tokens[-1]
            before = tokens[:-1]
        else:
            current = Word("", len(text), len(text))
            before = tokens

        # Right after > >> <, a file name is expected.
        if before and isinstance(before[-1], Operator):
            yield from self._paths(current.text, current.start - len(text))
            return

        # Leave redirections and their file names out of the git arguments.
        words: list[Word] = []
        skip_next = False
        for token in before:
            if isinstance(token, Operator):
                skip_next = True
            elif skip_next:
                skip_next = False
            else:
                words.append(token)
        before = words

        prefix = current.text
        replace_from = current.start - len(text)  # negative offset for prompt_toolkit
        args = [w.text for w in before]
        if args and args[0] == "git":
            args = args[1:]

        subcommand, after = _find_subcommand(args)

        if subcommand is None:
            if args and args[-1] in _GLOBAL_OPTIONS_WITH_VALUE:
                yield from self._paths(prefix, replace_from)
                return
            if prefix.startswith("-"):
                return
            pool = self.all_commands() if prefix else self.common_commands()
            names = list(pool)
            if not args:
                names.append("exit")
            yield from self._matches(names, prefix, replace_from, "command")
            return

        options = self.options_for(subcommand)
        if prefix.startswith("-"):
            yield from self._matches(
                [o for o in options if o.startswith("-")], prefix, replace_from, "option"
            )
            return

        if not after:
            # e.g. "remote add", "stash pop", "worktree list"
            actions = [o for o in options if not o.startswith("-")]
            yield from self._matches(actions, prefix, replace_from, "subcommand")
        yield from self._matches(self.refs(), prefix, replace_from, "ref")
        yield from self._paths(prefix, replace_from)

    def _matches(
        self, names: Iterable[str], prefix: str, replace_from: int, meta: str
    ) -> Iterator[Completion]:
        for name in names:
            if name.startswith(prefix):
                # An option ending in "=" expects its value right after it,
                # so don't add a space; otherwise end the word with one.
                suffix = "" if name.endswith("=") else " "
                yield Completion(
                    self._quote(name) + suffix,
                    start_position=replace_from,
                    display=name,
                    display_meta=meta,
                )

    def _paths(self, prefix: str, replace_from: int) -> Iterator[Completion]:
        directory, partial_name = os.path.split(prefix)
        try:
            entries = sorted(os.scandir(directory or "."), key=lambda e: e.name)
        except OSError:
            return
        for entry in entries:
            name = entry.name
            if not name.startswith(partial_name):
                continue
            if name.startswith(".") and not partial_name.startswith("."):
                continue
            try:
                is_dir = entry.is_dir()
            except OSError:
                is_dir = False
            full = os.path.join(directory, name) if directory else name
            if is_dir:
                full += "/"
            yield Completion(
                self._quote(full) + ("" if is_dir else " "),
                start_position=replace_from,
                display=name + ("/" if is_dir else ""),
                display_meta="directory" if is_dir else "file",
            )

    def _quote(self, text: str) -> str:
        """Quote ``text`` so got's parser reads it back unchanged."""
        if not text or not (_NEEDS_QUOTING & set(text)):
            return text
        if "'" not in text:
            return f"'{text}'"  # single quotes keep everything literally
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        escaped = escaped.replace("$", "\\$").replace("`", "\\`")
        return f'"{escaped}"'


def _find_subcommand(args: list[str]) -> tuple[str | None, list[str]]:
    """Return git's subcommand in ``args`` and the words after it."""
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in _GLOBAL_OPTIONS_WITH_VALUE:
            i += 2
            continue
        if arg.startswith("-"):
            i += 1
            continue
        return arg, args[i + 1 :]
    return None, []
