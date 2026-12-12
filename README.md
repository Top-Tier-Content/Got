# got

An interactive shell for git. Run `got`, and every line you type is run as
`git <line>` until you type `exit`, so you never type `git` in front of a
command again.

```text
$ got
got 0.1.0 (git version 2.51.0). Type git commands without "git". "exit" or Ctrl-D to leave.
got (main)> status --short
 M notes.txt
got (main)> add notes.txt && commit -m "Update the notes"
[main 4f2c1d9] Update the notes
 1 file changed, 3 insertions(+)
got (main)> exit
$
```

- **All of git, unchanged.** got runs the git already installed on your
  system with exactly what you typed. Every command, option, alias, hook and
  setting works, including the pager, your editor, `add -p` and `rebase -i`.
- **Tab completion** for subcommands, options, branches, tags, remotes and
  files, taken from your installed git, so it matches your git version and
  your aliases.
- **History** that lasts between sessions: Up/Down to recall, Ctrl-R to
  search. Lines that start with a space aren't saved.
- **Chaining and redirection:** `;`, `&&` and `||` to run several git
  commands from one line, `>` and `>>` to save output to a file, and `<` to
  read input from a file.
- **Only git.** No shell is ever involved. Every command on a line is a git
  command, and pipes (`|`) and background jobs (`&`) are refused.
- **Linux, macOS and Windows.**

## Install

You need **git** and **Python 3.11 or newer**. The recommended installer is
[pipx](https://pipx.pypa.io/):

```bash
pipx install got-shell
```

The package is called `got-shell`; the command it installs is `got`.
Upgrade with `pipx upgrade got-shell` and remove with
`pipx uninstall got-shell`. How to install pipx on each system is on the
[Installation](https://github.com/Top-Tier-Content/Got/wiki/Installation)
page of the wiki.

## Use

```bash
got
```

Then type git commands without `git`. Type `exit` or press Ctrl-D to leave.

| You type | got runs |
|---|---|
| `status` | `git status` |
| `log --oneline -10` | `git log --oneline -10` |
| `fetch && rebase origin/main` | `git fetch`, then `git rebase origin/main` if the fetch succeeded |
| `log --oneline > history.txt` | `git log --oneline`, with its output saved to `history.txt` |
| `git status` | `git status` (a leading `git` is ignored, for habit's sake) |

Run `got --help` for a summary of keys and syntax.

## Documentation

- [Website](https://Top-Tier-Content.github.io/Got/)
- Wiki:
  [Installation](https://github.com/Top-Tier-Content/Got/wiki/Installation),
  [Usage](https://github.com/Top-Tier-Content/Got/wiki/Usage),
  [Chaining and Redirection](https://github.com/Top-Tier-Content/Got/wiki/Chaining-and-Redirection),
  [Security](https://github.com/Top-Tier-Content/Got/wiki/Security),
  [FAQ](https://github.com/Top-Tier-Content/Got/wiki/FAQ)
- [Changelog](https://github.com/Top-Tier-Content/Got/blob/main/CHANGELOG.md)

## Status

got is provided **as-is, with no warranty of any kind**, not even that it
works as described. You use it at your own risk. There is no support:
issues, bug reports, feature requests, security reports and pull requests
are not accepted. You're free to use, study, change, fork and share got under
the terms of the GNU General Public License version 3 or later.

## License

Copyright (C) 2026 Top Tier Content

got is free software: you can redistribute it and/or modify it under the
terms of the GNU General Public License as published by the Free Software
Foundation, either version 3 of the License, or (at your option) any later
version. See [LICENSE](https://github.com/Top-Tier-Content/Got/blob/main/LICENSE)
for the full text, including its disclaimer of warranty.
