# Architecture

Small, deliberately boring code base: one module with the mechanics, one thin UI
module, no third-party runtime dependencies beyond `cryptography`.

## Modules

| File | Responsibility |
|---|---|
| `core.py` | everything that touches disk, memory or Win32: discovery, HWID scan, patch, licence, verification, process control |
| `app.py` | Tk window, worker thread, queue pump, elevation, single instance |
| `icon.ico` | exe and window icon |

`core.py` has no Tk knowledge, `app.py` has no Win32/`cryptography` knowledge.

## `core.py` map

| Section | Functions |
|---|---|
| types | `PatchError`, `Install` |
| installations | `installations`, `install_from_path`, `custom_paths`, `remember_path`, `_install_from_exe`, `_live_exes`, `_is_modern`, `file_version`, `live_pids`, `is_running`, `data_dirs`, `data_dir`, `unlock_dir` |
| HWID | `scan_hwids`, `find_hwids`, `rank_hwids`, `_is_serial`, `normalize_hwid`, `stored_hwid` |
| patch | `is_patched`, `bak_path`, `wait_writable`, `patch_exe`, `undo` |
| process | `close_live`, `start_live`, `_pid_alive`, `_kill` |
| licence | `_key`, `_sign`, `_serial`, `_group_crc`, `_overall`, `_line`, `license_lines`, `write_license`, `drop_file` |
| verification | `unlock_state`, `wait_unlocked` |
| elevation | `need_admin`, `elevate` |

Constants: `OLD_SIGNKEY` / `NEW_SIGNKEY` (DER public keys as hex),
`DSA_PARAMS` (p, q, g, y, x), `EDITIONS`, `HWID_RE`.

## Data flow

```
app._auto ──> elevated? ──no──> core.elevate() ─┐
   │ yes                                         │ new process
   v                                             │
app._load_installs ──> core.installations() ──> [Install]  (standard folder + saved paths)
app.browse / Path field ──> core.install_from_path() ──> Install, core.remember_path()
app.run ──> thread: app._worker(inst) <─────────┘
              │
              ├─ core.find_hwids() ─────────────> [HWID, ...]
              ├─ core.close_live() ─────────────> PID gone, file released
              ├─ core.patch_exe() ──────────────> exe patched, .bak written
              └─ per HWID:
                    core.write_license() ───────> Unlock.json / Authorize.auz
                    core.start_live()
                    core.wait_unlocked() ───────> IsUnlocked true|false
              └─ done ───────────────────────────> queue ──> app._pump ──> widgets
```

## Threading

Tk is single-threaded, so the worker never touches widgets. It pushes tuples to
`self.q` (`log`, `status`, `hwid`, `busy`, `done`) and `_pump()`
drains the queue from the Tk main loop every 80 ms. `busy` disables both buttons,
which also prevents overlapping runs.

## Error handling

- Expected failures raise `PatchError` and surface as a red status plus a log line.
- Anything else is caught at the worker boundary; the last three traceback frames
  are shown.
- `finally` always clears `busy`, so the window never locks up permanently.
- Every line goes to `%TEMP%\ableton_patcher.log` (UTF-8) for post-mortems.

## Constraints baked into the design

- Elevation is mandatory (`--uac-admin` in the build plus a runtime check and
  re-launch), because `OpenProcess(PROCESS_VM_READ)`, `TerminateProcess` and
  writes under `C:\ProgramData` all need it.
- The exe is patched in place, never rebuilt — the code assumes equal-length keys
  and verifies the write afterwards.
- State that must outlive a run (HWID, backup path) is kept on disk, never in
  memory: an auto-update of Live can happen between two runs.
