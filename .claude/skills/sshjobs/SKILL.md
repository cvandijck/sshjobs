---
name: sshjobs
description: "sshjobs architecture: where each concern lives and how the parts depend on each other. USE FOR: adding a module or feature; finding the file that owns a piece of behavior; checking a package boundary."
---

# sshjobs

Run Python scripts on another computer over SSH

Keep this file in step with the code: a pull request that adds or moves a module that owns a concern updates the table below (see "Docs" in `docs/agents/pull-requests.md`).

## Where things live

All paths are under `src/sshjobs/` unless noted.

| Concern | File |
|---|---|
| Version, from git tags through setuptools-scm (`_version.py` is generated) | `__init__.py` |
| Starting jobs, sending files and following jobs over SSH (`Host`, `Job`), and the errors they raise | `host.py` |
| The `sshjobs` command: its arguments, output and exit codes | `__main__.py` |
| Showing how far a transfer is, and sizes in words | `progress.py` |
| The script that checks a new setup | `jobs/check.py` (repository root) |
| Release notes from `CHANGELOG.md`, the release gate | `scripts/changelog_section.py` |

## Package boundaries

- sshjobs has no dependencies: it needs only Python and the `ssh` command.
- Job scripts, `jobs/check.py` included, don't import sshjobs, so they also run by hand.
- What runs on the host has to work in the bash 3.2 and BSD tools of macOS as well as on Linux.

## Checks

`make test` runs the suite without slow tests, `make test-quiet` the same with short output, `make test-all` with them, and `make pre-commit` runs Ruff, ty and the file hooks.
