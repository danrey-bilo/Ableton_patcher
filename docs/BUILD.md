# Build and release

## Requirements

- Python 3.12 x64
- `pip install cryptography pyinstaller`
- Windows 10/11 x64 (no cross-build possible)

## Build

```powershell
python -m PyInstaller --noconfirm --clean AbletonPatcher.spec
```

The spec is the single source of truth for the build: one file, windowed, icon,
and `uac_admin=True`, which embeds the `requireAdministrator` manifest so the exe
always asks for elevation before `main()` runs. (The equivalent CLI form is
`--onefile --windowed --uac-admin --icon icon.ico`.)

Output: `dist\AbletonPatcher.exe` (~15 MB, one file, no runtime install needed).

Smoke test before publishing:

1. `Undo` in a running instance — the original exe must come back, licence files must vanish.
2. Run `dist\AbletonPatcher.exe` — it must patch, license and report success.
3. Re-run it — it must say the file is already patched and still succeed through verification.
4. Check `%TEMP%\ableton_patcher.log` for clean, English lines.

## Release

```powershell
git tag v1.0.0
git push origin v1.0.0
gh release create v1.0.0 dist/AbletonPatcher.exe `
    --title "Ableton Patcher 1.0.0" --notes-file CHANGELOG.md
```

## Version bumps

- `VERSION` in `app.py` (window title)
- first heading in `CHANGELOG.md`
- release tag

The version is purely cosmetic; `core.py` derives everything from the target
installation at runtime.
