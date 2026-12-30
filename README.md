<div align="center">

<img src="docs/banner.png" alt="Ableton Patcher" width="100%">

# Ableton Patcher

**One launch. Live is activated.**

Automatic offline activation of Ableton Live 12 for Windows — no keygen clicking,
no manual file juggling, no dialogs.

[![Release](https://img.shields.io/github/v/release/danrey-bilo/Ableton_patcher?style=flat-square&color=f5b544&label=release)](https://github.com/danrey-bilo/Ableton_patcher/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/danrey-bilo/Ableton_patcher/total?style=flat-square&color=7bd88f)](https://github.com/danrey-bilo/Ableton_patcher/releases)
![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011%20x64-0078d4?style=flat-square)
![Python](https://img.shields.io/badge/python-3.12-3776ab?style=flat-square&logo=python&logoColor=white)
[![License](https://img.shields.io/badge/license-MIT-8a8a8a?style=flat-square)](LICENSE)

[**Download**](https://github.com/danrey-bilo/Ableton_patcher/releases/latest) ·
[How it works](docs/HOW-IT-WORKS.md) ·
[Architecture](docs/ARCHITECTURE.md) ·
[Build](docs/BUILD.md) ·
[**Русский**](docs/README.ru.md)

</div>

---

<div align="center">
<img src="docs/screenshot.png" alt="Ableton Patcher window" width="520">
</div>

## What it does

A single `AbletonPatcher.exe`. Double-click, confirm the UAC prompt, wait a few
seconds — Live is patched, licensed for this machine and started again.

| | |
|---|---|
| **Finds Live itself** | Scans `C:\ProgramData\Ableton` for every installed build and picks the newest one; **Browse...** or the **Path** field points it at any other folder or exe |
| **Reads the real HWID** | Extracts it from the Live process memory and filters out licence serials |
| **Patches the engine** | Swaps the embedded Ableton public key for the Team R2R key, in place, size-preserving |
| **Writes the licence** | Signs a full licence (`Unlock.json`) with the R2R private key for your HWID |
| **Verifies the result** | Reads Live's own licensing log and retries with the next HWID candidate if rejected |
| **Undo in one click** | `Undo` restores the original executable and deletes every licence file |
| **No internet, no account** | Everything is computed locally |

## Quick start

1. Download `AbletonPatcher.exe` from [**Releases**](https://github.com/danrey-bilo/Ableton_patcher/releases/latest).
2. Run it and accept the UAC prompt (admin rights are mandatory — the patch writes into `C:\ProgramData`).
3. Wait for **“Done. Ableton is activated.”**
4. Live opens activated. Done.

> If the HWID field ends up wrong (or is empty), close the window, open Live →
> *Authorize offline* dialog, copy the 24 hex characters into the field and press
> **ACTIVATE** again.

> Live installed somewhere else? Press **Browse...** and pick the `Live 12 Suite`
> folder (the one that contains `Program`), or paste the folder or `.exe` path into
> the **Path** field, then press **ACTIVATE**. The path is remembered for the next run.

## Requirements

| | |
|---|---|
| OS | Windows 10 / 11, x64 |
| Rights | Administrator |
| Target | Ableton Live 12.3+ (`Lite`, `Intro`, `Standard`, `Suite`) |
| Older builds | Live ≤ 12.2 uses the `Authorize.auz` drop fallback |
| Internet | not required |

## Before you start

- **Close Live** or let the patcher close it — it does that on its own, including a forced stop.
- **Live auto-updates replace the exe and revert the patch.** Just run the patcher
  again after an update; a backup is kept per file version, so the original is never lost.
- Backups `*.bak` live next to the exe and are not deleted automatically.
- The licence is written for every build folder of the same major version, so a
  downgrade or a second install stays activated.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Ableton Live not found` | Press **Browse...** and pick the `Live 12 Suite` folder, or paste the path to `Ableton Live 12 Suite.exe` into **Path** |
| `Original key not found` | Unsupported build — undo with `Undo`, update Live, run again |
| `Could not close Ableton Live` | Close Live manually, then press **ACTIVATE** |
| `Activation not confirmed` | Paste your HWID from the Live *Authorize offline* dialog |
| Windows SmartScreen warning | *More info* → *Run anyway* (unsigned build) |
| Nothing happens on start | The single-instance mutex is set — close other windows of the app |
| Details needed? | Run log: `%TEMP%\ableton_patcher.log` |

## How it works

Live verifies licence signatures with an embedded DSA public key. The patcher
replaces exactly that key with the Team R2R public key, whose private key is
compiled into this tool, then signs a licence for the local HWID. Live 12.3+
consumes `%APPDATA%\Ableton\Live <build>\Unlock\Unlock.json` at startup; the
patcher waits for the `IsUnlocked?=true` line in `Preferences\Log.txt` to prove it
worked.

Full mechanics, the licence format, the HWID heuristics and the safety measures
are described in [**docs/HOW-IT-WORKS.md**](docs/HOW-IT-WORKS.md). The module
layout and threading model are in [**docs/ARCHITECTURE.md**](docs/ARCHITECTURE.md).

## Project layout

```
app.py                 Tk GUI, threaded worker, elevation, single instance
core.py                install detection, HWID scan, patch, licence, verification
icon.ico               window / exe icon
docs/                  mechanics, architecture, build guide, Russian README
AbletonPatcher.spec    PyInstaller build definition
```

## Build from source

```powershell
pip install cryptography pyinstaller
python -m PyInstaller --noconfirm --clean AbletonPatcher.spec
```

The result lands in `dist\AbletonPatcher.exe`. Details and the release checklist:
[docs/BUILD.md](docs/BUILD.md).

## Credits

- Crack mechanics and signing keys: **Team R2R**
- Original patcher script: [`devilAPI/abletonPatcher`](https://github.com/devilAPI/abletonPatcher)
- This automation, GUI and verification: **danrey-bilo**

## Disclaimer

For study and personal use. Ableton Live and its trademarks belong to Ableton AG.
The tool modifies a local installation only — no files are redistributed.

## License

[MIT](LICENSE)
