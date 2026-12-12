# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Top Tier Content
#
# This file is part of got. See the LICENSE file for the full license text.

"""The got command: an interactive shell for git."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Iterable

from got_shell import __version__
from got_shell.gitutil import GitRun, current_branch, find_git, git_version, run_git
from got_shell.parser import Command, ParseError, parse_line

# How each redirection opens its file.
_OPEN_MODES = {">": "wb", ">>": "ab", "<": "rb"}

DESCRIPTION = """\
An interactive shell for git. Type git commands without the word "git";
each line is run as "git <line>". Type "exit" or press Ctrl-D to leave.

got passes everything to the git installed on your system, so every git
command, option and alias works exactly as it does on the command line.
Only git can be run: there is no shell, and pipes (|) and background
jobs (&) are not available.
"""

EPILOG = """\
inside got:
  a ; b          run a, then b
  a && b         run b only if a succeeded
  a || b         run b only if a failed
  cmd > file     write cmd's output to file (>> adds to the end of it)
  cmd < file     give cmd the contents of file as its input

  Tab            complete commands, options, branches, tags and files
  Up / Down      move through command history
  Ctrl-R         search command history
  Ctrl-C         cancel the current line, or stop the running git command
                 (and the rest of the line)
  Ctrl-D, exit   leave got

Lines that start with a space are not saved in history.
History file: $GOT_HISTFILE, or ~/.local/state/got/history
(%LOCALAPPDATA%\\got\\history on Windows). Set NO_COLOR to disable colors.
"""


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="got",
        description=DESCRIPTION,
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"got {__version__}")
    return parser


class Shell:
    """Reads lines, turns them into git commands and runs them."""

    def __init__(self, git: str, completer=None):
        self.git = git
        self.completer = completer
        self.last_status = 0

    def handle(self, line: str) -> bool:
        """Run one line. Returns False when the user asked to exit."""
        try:
            commands = parse_line(line)
        except ParseError as err:
            print(f"got: {err}", file=sys.stderr)
            self.last_status = 2
            return True
        if not commands:
            return True

        keep_going = True
        for command in commands:
            # The same rules as a shell: && runs the next command only after
            # a success, || only after a failure, and ; always.
            if command.connector == "&&" and self.last_status != 0:
                continue
            if command.connector == "||" and self.last_status == 0:
                continue
            if command.is_exit:
                keep_going = False
                break
            result = self.run(command)
            self.last_status = result.status
            if result.interrupted:
                break  # Ctrl-C stops the rest of the line too

        if self.completer is not None:
            self.completer.invalidate()
        return keep_going

    def run(self, command: Command) -> GitRun:
        """Run one git command, with its redirections."""
        files = []
        stdin = stdout = None
        try:
            # Files are opened in the order they were typed, like a shell
            # does; if a direction is given twice, the last one is used.
            for redirect in command.redirects:
                try:
                    f = open(redirect.target, _OPEN_MODES[redirect.op])
                except OSError as err:
                    print(f"got: {redirect.target}: {err.strerror or err}", file=sys.stderr)
                    return GitRun(1)
                files.append(f)
                if redirect.op == "<":
                    stdin = f
                else:
                    stdout = f
            return run_git(self.git, command.args, stdin=stdin, stdout=stdout)
        finally:
            for f in files:
                f.close()


def run_interactive(shell: Shell) -> int:
    """The interactive loop, with line editing, history and completion."""
    from prompt_toolkit import PromptSession
    from prompt_toolkit.formatted_text import FormattedText
    from prompt_toolkit.shortcuts import CompleteStyle
    from prompt_toolkit.styles import Style

    from got_shell.completion import GitCompleter
    from got_shell.history import open_history

    use_color = "NO_COLOR" not in os.environ
    completer = GitCompleter(shell.git)
    shell.completer = completer
    session = PromptSession(
        history=open_history(),
        completer=completer,
        complete_while_typing=False,
        complete_style=CompleteStyle.READLINE_LIKE,
        style=Style.from_dict(
            {"name": "bold", "branch": "ansicyan", "status": "ansired"} if use_color else {}
        ),
        include_default_pygments_style=False,
    )

    print(f"got {__version__} ({git_version(shell.git)}). "
          f'Type git commands without "git". "exit" or Ctrl-D to leave.')

    while True:
        parts = [("class:name", "got")]
        branch = current_branch(shell.git)
        if branch:
            parts.append(("class:branch", f" ({branch})"))
        if shell.last_status:
            parts.append(("class:status", f" [{shell.last_status}]"))
        parts.append(("", "> "))
        try:
            line = session.prompt(FormattedText(parts))
        except KeyboardInterrupt:
            continue  # Ctrl-C clears the line, like a normal shell
        except EOFError:
            print()
            break
        if not shell.handle(line):
            break
    return shell.last_status


def run_batch(shell: Shell, lines: Iterable[str]) -> int:
    """Run lines from a pipe or file, without prompts (useful for scripts and tests)."""
    for line in lines:
        if not shell.handle(line.rstrip("\r\n")):
            break
    return shell.last_status


def main(argv: list[str] | None = None) -> int:
    build_arg_parser().parse_args(argv)

    git = find_git()
    if git is None:
        print("got: git was not found. Install git and make sure it is on your PATH.",
              file=sys.stderr)
        return 127

    shell = Shell(git)
    if sys.stdin.isatty() and sys.stdout.isatty():
        return run_interactive(shell)
    return run_batch(shell, sys.stdin)


if __name__ == "__main__":
    sys.exit(main())
