# Changelog

All notable changes to **King Cat Desktop Pet** are documented in this file.

## [1.0.1] - 2026-12-24
### Fixed
- Fixed Windows click-through mode failing to clear `WS_EX_TRANSPARENT` when toggled off at runtime by switching to native 64-bit-safe Win32 `SetWindowLongW` + `SetWindowPos`.
- Fixed `UnicodeEncodeError` under English Windows `cp1252` locale in `tools/verify_assets.py`, `build_exe.py`, and GitHub Actions `windows-latest` CI/Release workflows.

## [1.0.0] - 2026-12-24
### Added
- 2D hand-painted gouache skeletal puppet rig (13 transparent parts, 50 Hz active / 25 Hz calm idle) with independent 4-beat feline walking gait, smooth standing-to-sitting transition, blinking, cursor gaze tracking, and silky 2.5D turnaround.
- Lifelike autonomous micro-behaviors: waking stretch, post-landing head shake, paw-licking groom, circadian sleepiness, and curled-up breathing sleep with floating `z Z`.
- Interactive desktop companionship: gentle head petting with warm purr audio & floating hearts, dried fish treat feeding with soft crunch SFX, bouncy yarn ball toy, and manual window-titlebar perching.
- Focus-first Windows integration: automatic hide & mute during fullscreen video/games/presentations, click-through observe mode, remembered position, single-instance guard, and optional Windows autostart.
- Standalone `KingCatPet.exe` PyInstaller packaging with multi-resolution `assets/king_cat.ico` plus GitHub Actions CI & Windows Release workflows.
