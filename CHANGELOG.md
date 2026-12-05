# Changelog

All notable changes to this project. Versions follow SemVer.

## 1.0.0 — 2026-12-05

First public release.

### Added
- Automatic discovery of installed Ableton Live builds (newest first, multi-build selector).
- HWID extraction from the Live process memory with licence-serial filtering and candidate ranking.
- In-place signing-key patch with a per-file-version backup (`.bak`).
- Self-signed licence generation (`Unlock.json` for 12.3+, `Authorize.auz` drop for older builds).
- Post-launch verification through Live's `IsUnlocked?` log line, with automatic retry on the next HWID candidate.
- One-click `Undo` (restores the exe, removes all licence files).
- English dark UI, threaded worker, run log in `%TEMP%`, single-instance mutex, automatic UAC re-launch.
- Documentation: mechanics, architecture, build guide, Russian README.

### Fixed during development
- Live not closing from a windowed build → native `TerminateProcess` first, `taskkill` last.
- Sharing violation when patching a just-killed Live → wait for the file to become writable.
- Wrong HWID picked (licence serials match the HWID pattern) → checksum-based serial filter.
- Live auto-update reverting the patch → per-version backup naming and re-patch on every run.
