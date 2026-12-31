# Changelog
All notable changes to sshjobs will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

<!--
Releasing (docs/releasing.md): rename "## [Unreleased]" to "## [X.Y.Z] - YYYY-MM-DD", drop its
empty subsections, start a new "## [Unreleased]" from this template above it, and update the
links at the end of the file.
-->

## [Unreleased]
### Added
<!-- new features. -->

### Changed
<!-- for changes in existing functionality -->

### Deprecated
<!-- soon-to-be removed features -->

### Removed
<!-- now removed features -->

### Fixed
<!-- any bug fixes -->

### Security
<!-- vulnerabilities -->

## [0.3.0] - 2026-12-31
### Added
- `sshjobs data --tree` also lists what is in the folders in `data/`, and `--tree 2` stops after two levels. In Python, `Host.data` takes a `depth`.

## [0.2.0] - 2026-12-31
### Added
- The `sshjobs` command: `run`, `submit`, `jobs`, `log`, `wait`, `fetch`, `cancel` and `delete` for jobs, and `push`, `data`, `pull` and `delete-data` for the files in `data/`.
- `Host.pull` copies a file or folder in `data/` back, `Host.data` lists what is there with sizes, and `Host.delete_data` removes it.
- `Host.job_statuses` gives the status of all jobs at once.
- Transfers that take longer than a second show their progress in a terminal.
- `JobFailed` holds the `job` and its `status`.

### Changed
- `run` prints the id of the job when it starts. Ctrl+C while waiting says that the job goes on.
- `submit` and `run` refuse to start a job when uv is missing on the host, and say so.
- `wait` stops with the new `AccessError`, a `ConnectionError`, when SSH refuses the connection, such as for a wrong key. It keeps trying when the connection is only lost.

### Fixed
- `fetch` raises an error when the results arrive damaged, instead of keeping what it could read.
- The log shown while waiting no longer garbles a special character that arrives in two parts.

## [0.1.0] - 2026-12-30
### Added
- `Host` runs Python scripts on another computer over SSH: `run` waits and copies the results back, `submit` returns at once, and `push` keeps large data there for later jobs.
- `Job` follows a job that was started earlier: its status and log, and `wait`, `fetch`, `cancel` and `delete`.

[Unreleased]: https://github.com/cvandijck/sshjobs/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/cvandijck/sshjobs/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/cvandijck/sshjobs/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/cvandijck/sshjobs/releases/tag/v0.1.0
