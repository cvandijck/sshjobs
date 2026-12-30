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

## [0.1.0] - 2026-12-30
### Added
- `Host` runs Python scripts on another computer over SSH: `run` waits and copies the results back, `submit` returns at once, and `push` keeps large data there for later jobs.
- `Job` follows a job that was started earlier: its status and log, and `wait`, `fetch`, `cancel` and `delete`.

[Unreleased]: https://github.com/cvandijck/sshjobs/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/cvandijck/sshjobs/releases/tag/v0.1.0
