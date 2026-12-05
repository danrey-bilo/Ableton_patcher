"""Ableton AutoCracker - minimal GUI, one launch does the whole job.

Flow: the window elevates itself, finds Live, reads the HWID out of Ableton's
process memory, closes Live, patches the executable, writes the licence, starts
Live again and verifies through Live's own log that the licence was accepted.
All real work lives in :mod:`core`; this module is only the thin Tk front end.

The worker runs in a thread and talks to the UI through ``self.q`` (``log``,
``status``, ``hwid``, ``installs``, ``busy``, ``done``) so that Tk never gets
touched from a non-UI thread.
"""

import ctypes
import os
import queue
import sys
import threading
import time
import traceback

import core
import tkinter as tk
from tkinter import ttk

BG = "#171717"
PANEL = "#212121"
FG = "#e8e8e8"
DIM = "#8a8a8a"
ACCENT = "#f5b544"
GREEN = "#7bd88f"
RED = "#ff6b6b"

VERSION = "1.0"
LOG_PATH = os.path.join(os.environ.get("TEMP", "."), "ableton_patcher.log")


class App(tk.Tk):
    """Dark single-window UI: status, HWID, build selector, log, action buttons."""

    def __init__(self):
        super().__init__()
        self.title("Ableton Patcher %s" % VERSION)
        self.configure(bg=BG)
        self.resizable(False, False)
        self.geometry("480x560+%d+%d" % (
            (self.winfo_screenwidth() - 480) // 2,
            (self.winfo_screenheight() - 560) // 3,
        ))
        try:
            self.iconbitmap(os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(__file__)), "icon.ico"))
        except Exception:
            pass

        self.q: queue.Queue = queue.Queue()
        self.installs: list[core.Install] = []
        self.busy = False

        self._build()
        self.after(80, self._pump)
        self.after(300, self._auto)

    # ------------------------------------------------------------- layout
    def _build(self):
        """Create every widget once; sizes are fixed because the window is not resizable."""
        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=22, pady=(20, 0))
        tk.Label(head, text="ABLETON PATCHER", bg=BG, fg=ACCENT,
                 font=("Segoe UI Semibold", 17)).pack(anchor="w")
        tk.Label(head, text="Automatic Live activation - Team R2R key",
                 bg=BG, fg=DIM, font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 0))

        tk.Frame(self, bg="#2e2e2e", height=1).pack(fill="x", padx=22, pady=14)

        self.status = tk.Label(self, text="Starting...", bg=BG, fg=FG,
                               font=("Segoe UI Semibold", 12), anchor="w", justify="left")
        self.status.pack(fill="x", padx=22)

        row = tk.Frame(self, bg=BG)
        row.pack(fill="x", padx=22, pady=(12, 0))
        tk.Label(row, text="HWID", bg=BG, fg=DIM, font=("Consolas", 9)).pack(side="left")
        self.hwid = tk.Entry(row, bg=PANEL, fg=ACCENT, insertbackground=ACCENT,
                             relief="flat", font=("Consolas", 10), bd=0)
        self.hwid.pack(side="left", fill="x", expand=True, padx=(10, 0), ipady=5)

        sel = tk.Frame(self, bg=BG)
        sel.pack(fill="x", padx=22, pady=(10, 0))
        tk.Label(sel, text="Build", bg=BG, fg=DIM, font=("Consolas", 9)).pack(side="left")
        self.install_box = ttk.Combobox(sel, state="readonly", font=("Segoe UI", 9))
        self.install_box.pack(side="left", fill="x", expand=True, padx=(8, 0))

        self.log = tk.Text(self, bg=PANEL, fg=FG, relief="flat", font=("Consolas", 9),
                           height=11, wrap="word", bd=0, state="disabled")
        self.log.pack(fill="both", expand=True, padx=22, pady=14)
        self.log.tag_config("ok", foreground=GREEN)
        self.log.tag_config("err", foreground=RED)

        bottom = tk.Frame(self, bg=BG)
        bottom.pack(fill="x", padx=22)
        self.launch = tk.BooleanVar(value=True)
        tk.Checkbutton(bottom, text="Start Ableton after activation", variable=self.launch,
                       bg=BG, fg=DIM, selectcolor=PANEL, activebackground=BG,
                       activeforeground=FG, font=("Segoe UI", 9), bd=0,
                       highlightthickness=0).pack(anchor="w")

        btns = tk.Frame(self, bg=BG)
        btns.pack(fill="x", padx=22, pady=(10, 20))
        self.go_btn = tk.Button(btns, text="ACTIVATE", command=self.run,
                                bg=ACCENT, fg="#1a1a1a", relief="flat", bd=0,
                                activebackground="#ffc85e", activeforeground="#1a1a1a",
                                font=("Segoe UI Semibold", 11), cursor="hand2", height=2)
        self.go_btn.pack(side="left", fill="x", expand=True)
        self.undo_btn = tk.Button(btns, text="Undo", command=self.undo,
                                  bg=PANEL, fg=FG, relief="flat", bd=0,
                                  activebackground="#2e2e2e", activeforeground=FG,
                                  font=("Segoe UI", 10), cursor="hand2", height=2, width=9)
        self.undo_btn.pack(side="left", padx=(8, 0))

    # ------------------------------------------------------------ helpers
    def _pump(self):
        """Drain the worker queue into the widgets every 80 ms (main-thread only)."""
        try:
            while True:
                kind, text = self.q.get_nowait()
                if kind == "log":
                    self.log.configure(state="normal")
                    tag = "err" if text.startswith("!") else None
                    self.log.insert("end", text.lstrip("!") + "\n", tag)
                    self.log.see("end")
                    self.log.configure(state="disabled")
                elif kind == "status":
                    self.status.configure(text=text, fg=FG)
                elif kind == "hwid":
                    self.hwid.delete(0, "end")
                    self.hwid.insert(0, text)
                elif kind == "installs":
                    self.installs = text
                    self.install_box["values"] = [i.label for i in text]
                    if text:
                        self.install_box.current(0)
                elif kind == "busy":
                    self.busy = text
                    state = "disabled" if text else "normal"
                    self.go_btn.configure(state=state, text="WORKING..." if text else "ACTIVATE")
                    self.undo_btn.configure(state=state)
                elif kind == "done":
                    self.status.configure(text=text[0], fg=text[1])
        except queue.Empty:
            pass
        self.after(80, self._pump)

    def log_line(self, text: str):
        """Append to the on-screen log and to ``%TEMP%\\ableton_patcher.log``.

        A leading ``!`` marks errors (red on screen) - the log file keeps it, so
        the run can be reviewed afterwards.
        """
        self.q.put(("log", text))
        try:
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + text + "\n")
        except OSError:
            pass

    def status_set(self, text: str):
        self.q.put(("status", text))

    def _fail(self, title: str, text: str):
        """Show a red final status and log the reason."""
        self.q.put(("done", (title, RED)))
        if text:
            self.log_line("!" + text)

    # ------------------------------------------------------------- start
    def _auto(self):
        """Startup hook: re-elevate when needed, otherwise start the work immediately."""
        admin = not core.need_admin()
        LOG_PATH and open(LOG_PATH, "w", encoding="utf-8").write(
            "admin=%s frozen=%s\n" % (admin, getattr(sys, "frozen", False)))
        if not admin:
            self.q.put(("log", "!Administrator rights required."))
            self.q.put(("log", "Relaunching with UAC..."))
            self.update()
            time.sleep(0.5)
            core.elevate()
            self.destroy()
            return
        self.run()

    def run(self):
        """Reset the log, lock the controls and start the activation worker."""
        if self.busy:
            return
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("---- activate ----\n")
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.q.put(("busy", True))
        self.sel_index = self.install_box.current()
        threading.Thread(target=self._worker, args=(self.sel_index,), daemon=True).start()

    # ------------------------------------------------------------ worker
    def _worker(self, idx: int):
        """Full activation pipeline, run off the UI thread.

        Steps: pick the installation, obtain HWID candidates (memory scan, then
        the manual field, then a previous licence), close Live, patch, then for
        every candidate write the licence, start Live and wait for the
        ``IsUnlocked`` verdict; a rejected HWID is followed by the next one.
        """
        try:
            self.status_set("Looking for Ableton installations...")
            insts = core.installations()
            self.q.put(("installs", insts))
            if not insts:
                self._fail("Ableton Live not found.",
                           "No Live installation in C:\\ProgramData\\Ableton.")
                return
            inst = insts[idx] if 0 <= idx < len(insts) else insts[0]
            self.log_line("Build: %s" % inst.label)
            self.log_line("Exe: %s" % inst.exe)

            manual = self.hwid.get().strip()
            stored = core.stored_hwid(inst.version, inst.exe) or ""
            if stored:
                self.log_line("Previous HWID: %s" % stored)

            if core.is_running():
                self.status_set("Reading HWID from Ableton...")
            else:
                self.status_set("Starting Ableton to read the HWID...")
                self.log_line("Ableton is closed - starting it to read the HWID.")
                core.start_live(inst.exe)
                time.sleep(4)

            found = core.find_hwids(120.0, preferred=core.normalize_hwid(manual) if manual else
                                    (stored or None))
            if found:
                self.q.put(("hwid", found[0]))
                self.log_line("HWID candidates: %s" % ", ".join(found))
            elif manual or stored:
                found = [core.normalize_hwid(manual or stored)]
                self.log_line("HWID not read from memory, using %s." % found[0])
            else:
                self._fail("HWID not found.",
                           "Start Ableton manually, paste the HWID into the field and press again.")
                return

            found = [core.normalize_hwid(h) for h in found]

            if core.is_running():
                self.status_set("Closing Ableton...")
                core.close_live(self.log_line)

            self.status_set("Patching the executable...")
            patched = core.patch_exe(inst.exe, self.log_line)

            ok = False
            for attempt, hwid in enumerate(found, 1):
                self.status_set("Writing the licence (%d/%d)..." % (attempt, len(found)))
                self.log_line("Trying HWID %s" % hwid)
                core.write_license(inst, hwid, self.log_line)
                if not self.launch.get():
                    ok = True
                    break
                since = time.strftime("%Y-%m-%dT%H:%M:%S")
                self.status_set("Starting Ableton and verifying...")
                core.start_live(inst.exe)
                if not inst.modern:
                    pid = None
                    for _ in range(40):
                        pids = core.live_pids()
                        if pids:
                            pid = pids[0]
                            break
                        time.sleep(0.5)
                    if pid:
                        time.sleep(7)
                        core.drop_file(pid, os.path.join(core.unlock_dir(inst.version, inst.exe),
                                                         "Authorize.auz"))
                state = core.wait_unlocked(inst.version, inst.exe, since, 40.0)
                if state:
                    self.log_line("Live reports the licence as valid.")
                    ok = True
                    break
                self.log_line("!Live did not accept this HWID.")
                if attempt < len(found):
                    core.close_live(self.log_line)

            if not ok:
                self._fail("Activation not confirmed.",
                           "Live did not confirm the licence. Check the HWID field and run again.")
                return

            self.log_line("Ableton is activated.")
            self.q.put(("done", ("Done. Ableton is activated." if patched
                                 else "Done. Ableton was already activated.", GREEN)))
        except core.PatchError as e:
            self._fail("Error.", str(e))
        except Exception:
            self._fail("Failure.", traceback.format_exc(limit=3))
        finally:
            self.q.put(("busy", False))

    # -------------------------------------------------------------- undo
    def undo(self):
        """Revert the patch in the background."""
        if self.busy:
            return
        self.q.put(("busy", True))
        threading.Thread(target=self._undo_worker, daemon=True).start()

    def _undo_worker(self):
        """Close Live, restore the backup and delete the licence files."""
        try:
            insts = core.installations()
            self.q.put(("installs", insts))
            if not insts:
                self._fail("Ableton not found.", "")
                return
            inst = insts[0]
            if core.is_running():
                core.close_live(self.log_line)
            core.undo(inst.exe, inst.version, self.log_line)
            self.q.put(("done", ("Patch reverted.", GREEN)))
        except Exception as e:
            self._fail("Undo failed.", str(e))
        finally:
            self.q.put(("busy", False))


def single_instance() -> bool:
    """Create the named mutex; ``False`` when another instance already holds it."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    handle = k32.CreateMutexW(None, False, "AbletonPatcherInstance")
    already = ctypes.get_last_error() == 183
    return not already and bool(handle)


def main():
    """Enable DPI awareness, enforce a single instance and open the window."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    if not single_instance():
        ctypes.windll.user32.MessageBoxW(None, "Ableton Patcher is already running.", "Ableton Patcher", 0x40)
        return
    App().mainloop()


if __name__ == "__main__":
    main()
