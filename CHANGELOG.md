# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-11

First public release.

### Added
- Interactive shell: each line is run as `git <line>`; `exit` or Ctrl-D leaves.
- Works with any installed git version; all commands, options and aliases pass through unchanged.
- Tab completion for subcommands, options, branches, tags, remotes and files, using the installed git as its source.
- Persistent command history with Up/Down and Ctrl-R search; lines starting with a space aren't saved.
- Prompt shows the current branch and the last failed exit status.
- Quoting, environment variables, `~` and file name patterns, with no shell involved.
- Several git commands on one line with `;`, `&&` and `||`; Ctrl-C stops the rest of the line.
- Redirection of a git command's output to a file (`>`, `>>`) and its input from a file (`<`).
- Only git can be run: every command on a line is a git command, and pipes (`|`) and background jobs (`&`) are refused.
- Non-interactive mode for reading commands from a pipe or file.
- Windows, macOS and Linux support.

[Unreleased]: https://github.com/Top-Tier-Content/Got/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Top-Tier-Content/Got/releases/tag/v0.1.0
