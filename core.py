"""Engine of Ableton AutoCracker: install discovery, HWID reading, patching,
licence generation and activation verification.

How the crack works
-------------------
Ableton Live ships with an embedded DSA public key (``OLD_SIGNKEY``) and uses it
to verify the signatures on the licence file. The key is replaced inside the
executable with the Team R2R public key (``NEW_SIGNKEY``), whose private key
(``DSA_PARAMS['x']``) is used here to sign a licence for this machine's HWID.

Live 12.3+ reads the licence from ``Unlock.json`` on startup (verified: the
``Licensing: ... IsUnlocked?=true`` log line appears right after boot). Older
builds read ``Authorize.auz``, which must be dropped into the Live window; for
those the file is additionally pushed via ``WM_DROPFILES``.

The executable itself is never rewritten structurally: the 460-byte DER encoded
public key blob is replaced in place, so the file keeps its size, signature and
resources. A copy of the original named ``<exe>.<FileVersion>.bak`` is kept so
the change can be reverted with :func:`undo` and so a Live auto-update (which
replaces the exe and drops the patch) can be undone later.

Everything here runs elevated: ``OpenProcess`` with ``PROCESS_VM_READ``,
writing into ``C:\\ProgramData`` and terminating Live all require admin rights.
"""

import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from random import randint

from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.asymmetric import dsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.hashes import SHA1

OLD_SIGNKEY = (
    "3330383230314237333038323031324230363037324138363438434533383034303133303832303131453032383138313030"
    "4343454441393938434243363636463044323836313133333230454130344342374431424236364345384243323230364331"
    "3039333545343531343145343738463036393635433131414642413039443430434639433231453643453542313244394144"
    "3338453243384242443045344446464141364237323931443246423033323033463934354335414546323142374543323838"
    "3134373132353144324231363344364444374539414245313344413938363933314646423436384537353243444641423038"
    "3038453641423634373044423734384437464446384330384345334143464238334636463233383735433532323739454339"
    "3835323030443032313530303830443742333841314132443841384332414136384343413644434131373843363743363036"
    "3335303238313830303532394431443946373637443735423745364435393838444438373445323942314531314635413638"
    "4138314432334539343531303543464646353636374632354534453243353237363133413032303038334437463345333634"
    "3038413946344238344438433845424236413444304138324139323631323835383331344342433946433846323536414235"
    "3131353142344246394333364637353242424241353534394642333234344233343539424346453243324132464342313032"
    "3735343335424141363235314636434235393935364246384539463630333434434445324233334137433343333138423933"
    "4542454145424633354246364242303338313835303030323831383130303931383644393245373443353037303433433937"
    "4438454136394638314436313132454643343439313638374635333431463932443641424134464337363445304346424143"
    "4439433644364435333537384231464138383832313746463644424337434335383039344138324344344331413842383642"
    "4535373435373941463936463734303536443334374134413135314532333944344344323839414635423839414443374141"
    "3338373246444541444538363533453945374144393736373844354330343239314438424134423137373534393036353644"
    "363243374433354232413642363044463144373131393142313442453537433238454436"
)

NEW_SIGNKEY = (
    "3330383230314237333038323031324330363037324138363438434533383034303133303832303131463032383138313030"
    "4241423541313039373046303833453236364131323532383937444141433144363733373437313245373944334446314243"
    "3843303841333439334336414139413246463333424534353133443842363736374142364141453241463643433931303739"
    "3736464137354645453133344538423742453033443738434336344530383943383435323037443330364136303335463137"
    "3243354237353032373546303042443343413233333142384135394435344645373933393338353444443838344238443333"
    "3444353533423338424335453838364330413244443045344543333246374438384445314137433944463543343234454537"
    "4231434536443032313530304333374245393045334638453634453033413432434138443638414435433833454234374433"
    "4139303238313831303041333343383733374634324532353136413135323535343445363131443731323935383035434544"
    "3934443236304435373737444239373646363732314635323437393135384532343737454642304541364646333044333444"
    "3135423233363639463039363744323941324337343632383845453432433844393146453444424537394137334545383833"
    "3132353141333536363836343835384535383941444344343143333836334541313138464242434446333442443634454630"
    "4537414532304230303139323730394138333436433831364235344135314438303441364530364643453144413442303433"
    "4332423532373044344534343136323230333831383430303032383138303333464431324644343539464536433543314243"
    "3039393145393135463842463439393937373136424445354333424446394130393642444342463741343235454636413439"
    "3536383343433834463344414641423741314435434639463337374644413834433034324534374537433630383239384336"
    "3931374133434141423430423343363236323535394645363939303931433542423641433844453031463041394638383743"
    "3733394646413341314138353830303046383541313831314543333341323139303036333334314538433230414241303638"
    "423930333833463843413237443330414138394144463430444539434537333544454442"
)

DSA_PARAMS = {
    "p": "0xbab5a10970f083e266a1252897daac1d67374712e79d3df1bc8c08a3493c6aa9a2ff33be4513d8b6767ab6aae2af6cc910"
         "7976fa75fee134e8b7be03d78cc64e089c845207d306a6035f172c5b750275f00bd3ca2331b8a59d54fe79393854dd884b8"
         "d334d553b38bc5e886c0a2dd0e4ec32f7d88de1a7c9df5c424ee7b1ce6d",
    "q": "0xc37be90e3f8e64e03a42ca8d68ad5c83eb47d3a9",
    "g": "0xa33c8737f42e2516a1525544e611d71295805ced94d260d5777db976f6721f52479158e2477efb0ea6ff30d34d15b2366"
         "9f0967d29a2c746288ee42c8d91fe4dbe79a73ee8831251a3566864858e589adcd41c3863ea118fbbcdf34bd64ef0e7ae2"
         "0b00192709a8346c816b54a51d804a6e06fce1da4b043c2b5270d4e441622",
    "y": "0x33fd12fd459fe6c5c1bc0991e915f8bf49997716bde5c3bdf9a096bdcbf7a425ef6a495683cc84f3dafab7a1d5cf9f37"
         "7fda84c042e47e7c608298c6917a3caab40b3c6262559fe699091c5bb6ac8de01f0a9f887c739ffa3a1a858000f85a1811"
         "ec33a2190063341e8c20aba068b90383f8ca27d30aa89adf40de9ce735dedb",
    "x": "0xc369ea757b46484d1df3819cc4183f6f9a9bcf3c",
}

EDITIONS = {"Lite": 4, "Intro": 3, "Standard": 0, "Suite": 2}
PROC_NAME = "Ableton Live"

HWID_RE = re.compile(r"[0-9A-F]{4}(?:-[0-9A-F]{4}){5}")
HWID_FLAT_RE = re.compile(r"[0-9A-Fa-f]{24}")


class PatchError(Exception):
    """Recoverable, user-facing failure (shown in the GUI instead of a traceback)."""


@dataclass
class Install:
    """One Ableton Live installation found on disk.

    ``version`` is the major version, ``build`` the full ``a.b.c`` file version,
    ``modern`` tells whether the build reads ``Unlock.json`` (Live 12.3+).
    """

    exe: str
    folder: str
    version: int
    edition: str
    modern: bool
    build: str = ""

    @property
    def label(self) -> str:
        """Human readable line for the build selector of the GUI."""
        return "Live %s %s  ·  %s" % (self.build or self.version, self.edition, self.folder)


# ------------------------------------------------------------ installations

def _is_modern(exe: str) -> bool:
    """Live 12.3+ keeps the licence in Unlock.json (the licensing module ships next to it)."""
    root = os.path.abspath(os.path.join(os.path.dirname(exe), "..", "Resources", "Python"))
    return os.path.isfile(os.path.join(root, "abl.live", "abl", "live", "licensing", "types.pyc"))


DEFAULT_BASE = r"C:\ProgramData\Ableton"
CONFIG_DIR = os.path.join(os.environ.get("APPDATA", ""), "AbletonPatcher")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")


def _live_exes(folder: str) -> list[str]:
    """Live executables directly inside ``folder`` (installers/uninstallers excluded)."""
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    return [os.path.join(folder, n) for n in names
            if n.lower().endswith(".exe") and "live" in n.lower() and "install" not in n.lower()]


def _install_from_exe(exe: str, name: str = "") -> Install:
    """Build an :class:`Install` from an executable path.

    ``name`` is the folder the build was found in (``Live 12 Suite``); the
    executable name is used when the folder name does not name the edition.
    """
    label = name or os.path.basename(exe)
    m = (re.match(r"Live\s+(\d+)\s*(Lite|Intro|Standard|Suite)?", label, re.I)
         or re.search(r"Live\s+(\d+)\s*(Lite|Intro|Standard|Suite)?", os.path.basename(exe), re.I))
    version = int(m.group(1)) if m else 12
    edition = (m.group(2).capitalize() if m and m.group(2) else "Suite")
    if edition not in EDITIONS:
        edition = "Suite"
    build = file_version(exe) or ""
    if build:
        try:
            version = int(build.split(".")[0])
        except ValueError:
            pass
    folder = name or os.path.basename(os.path.dirname(os.path.dirname(exe)))
    return Install(exe, folder, version, edition, _is_modern(exe), build)


def install_from_path(path: str) -> Install | None:
    """Resolve a user-selected path to a Live installation.

    Accepts the Live executable itself, its ``Program`` folder, the
    ``Live 12 Suite`` folder that contains ``Program``, or a parent folder such
    as ``C:\\ProgramData\\Ableton``. Returns ``None`` when no Live executable is
    found at ``path``.
    """
    path = os.path.abspath(os.path.expanduser((path or "").strip().strip('"')))
    if os.path.isfile(path):
        return _install_from_exe(path) if path.lower().endswith(".exe") else None
    if not os.path.isdir(path):
        return None
    exes = _live_exes(path) or _live_exes(os.path.join(path, "Program"))
    if not exes:
        try:
            entries = sorted(os.listdir(path))
        except OSError:
            entries = []
        for entry in entries:
            if entry.startswith("."):
                continue
            sub = os.path.join(path, entry)
            exes = _live_exes(os.path.join(sub, "Program")) or _live_exes(sub)
            if exes:
                break
    if not exes:
        return None
    exe = exes[0]
    parent = os.path.basename(os.path.dirname(exe))
    name = (os.path.basename(os.path.dirname(os.path.dirname(exe)))
            if parent.lower() == "program" else parent)
    return _install_from_exe(exe, name)


def custom_paths() -> list[str]:
    """Install paths the user picked manually (kept in ``%APPDATA%``)."""
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        paths = data.get("install_paths") if isinstance(data, dict) else None
    except (OSError, ValueError):
        return []
    return [p for p in paths if isinstance(p, str) and p] if isinstance(paths, list) else []


def remember_path(path: str):
    """Persist a manually selected install path (newest first, no duplicates)."""
    path = os.path.abspath(path)
    paths = [p for p in custom_paths() if os.path.normcase(p) != os.path.normcase(path)]
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump({"install_paths": [path] + paths}, f, indent=2)
    except OSError:
        pass


def installations(extra: list[str] | None = None) -> list[Install]:
    """Enumerate Live installations: the standard folder plus manually picked paths.

    ``C:\\ProgramData\\Ableton`` is scanned for every ``Live N Edition`` build;
    paths remembered from the GUI (or passed in ``extra``) are resolved with
    :func:`install_from_path`. Newest build first, duplicates skipped.
    """
    out: list[Install] = []
    seen: set[str] = set()

    def add(inst: Install):
        key = os.path.normcase(os.path.abspath(inst.exe))
        if key not in seen:
            seen.add(key)
            out.append(inst)

    if os.path.isdir(DEFAULT_BASE):
        for entry in os.listdir(DEFAULT_BASE):
            if entry.startswith(".") or "Live" not in entry:
                continue
            program = os.path.join(DEFAULT_BASE, entry, "Program")
            if not os.path.isdir(program):
                continue
            for exe in _live_exes(program):
                add(_install_from_exe(exe, entry))
    for p in (custom_paths() if extra is None else extra):
        inst = install_from_path(p)
        if inst:
            add(inst)
    out.sort(key=lambda i: (i.version, [int(x) for x in i.build.split(".")] if i.build else [0]),
             reverse=True)
    return out


def _tasklist() -> str:
    """Raw CSV output of ``tasklist`` (no console window flashes)."""
    try:
        r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"],
                           capture_output=True, text=True, creationflags=0x08000000)
        return r.stdout
    except OSError:
        return ""


def live_pids() -> list[int]:
    """PIDs of every running ``Ableton Live*`` process."""
    pids = []
    for line in _tasklist().splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) >= 2 and parts[0].lower().startswith(PROC_NAME.lower()):
            try:
                pids.append(int(parts[1]))
            except ValueError:
                pass
    return pids


def is_running() -> bool:
    """True while any Live process exists."""
    return bool(live_pids())


def _pid_alive(pid: int) -> bool:
    """Check a PID directly - far more reliable than grepping tasklist."""
    handle = _k32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    code = wt.DWORD()
    ok = _k32.GetExitCodeProcess(handle, ctypes.byref(code))
    _k32.CloseHandle(handle)
    return not ok or code.value == 259  # STILL_ACTIVE


def _kill(pid: int) -> bool:
    """``TerminateProcess`` on a PID (needs admin rights)."""
    handle = _k32.OpenProcess(0x0001, False, pid)  # PROCESS_TERMINATE
    if not handle:
        return False
    ok = _k32.TerminateProcess(handle, 1)
    _k32.CloseHandle(handle)
    return bool(ok)


def file_version(exe: str) -> str | None:
    """``a.b.c`` from the FileVersion resource, resolved via the translation table."""
    try:
        ver = ctypes.WinDLL("version")
    except OSError:
        return None
    size = ver.GetFileVersionInfoSizeW(exe, None)
    if not size:
        return None
    buf = ctypes.create_string_buffer(size)
    if not ver.GetFileVersionInfoW(exe, 0, size, buf):
        return None

    ptr = ctypes.c_void_p()
    ln = wt.UINT()
    if not ver.VerQueryValueW(buf, "\\VarFileInfo\\Translation", ctypes.byref(ptr),
                              ctypes.byref(ln)) or ln.value < 4:
        return None
    lang, cp = ctypes.cast(ptr, ctypes.POINTER(wt.WORD * 2)).contents
    sub = "\\StringFileInfo\\%04x%04x\\FileVersion" % (lang, cp)
    if not ver.VerQueryValueW(buf, sub, ctypes.byref(ptr), ctypes.byref(ln)) or not ln.value:
        return None
    raw = ctypes.wstring_at(ptr)
    nums = [int(n) for n in re.findall(r"\d+", raw)[:3]]
    while len(nums) < 3:
        nums.append(0)
    return ".".join(str(n) for n in nums)


def _live_dirs() -> list[str]:
    """All per-user Live data folders, most recently used first."""
    base = os.path.join(os.environ.get("APPDATA", ""), "Ableton")
    if not os.path.isdir(base):
        return []
    dirs = [os.path.join(base, d) for d in os.listdir(base)
            if d.startswith("Live") and os.path.isdir(os.path.join(base, d))]
    dirs.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return dirs


def data_dirs(version: int, exe: str | None = None) -> list[str]:
    """Data folders of this major version, the exact build first.

    Live creates ``%APPDATA%\\Ableton\\Live <a.b.c>`` and may keep several build
    folders around; writing the licence into all of them makes the result
    survive an upgrade or a downgrade.
    """
    all_dirs = _live_dirs()
    exact = None
    if exe:
        fv = file_version(exe)
        if fv:
            exact = r"Live\s+%s(\.\d+)*$" % re.escape(fv)
    cands = [d for d in all_dirs if re.match(r"Live\s+%d(\.\d+)*$" % version, d)]
    if exact:
        hit = [d for d in cands if re.match(exact, d)]
        cands = hit + [d for d in cands if d not in hit]
    else:
        cands.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    if cands:
        return cands
    base = os.path.join(os.environ.get("APPDATA", ""), "Ableton")
    name = "Live %d" % version
    if exe:
        fv = file_version(exe)
        if fv:
            name = "Live %s" % fv
    return [os.path.join(base, name)]


def data_dir(version: int, exe: str | None = None) -> str:
    """Most relevant data folder of the version (used for the log checks)."""
    return data_dirs(version, exe)[0]


def unlock_dir(version: int, exe: str | None = None) -> str:
    """``Unlock`` subfolder where Live picks up licence files."""
    return os.path.join(data_dir(version, exe), "Unlock")


# -------------------------------------------------------------------- HWID

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)


class _MBI(ctypes.Structure):
    """Win32 ``MEMORY_BASIC_INFORMATION`` (x64 layout)."""

    _fields_ = [
        ("BaseAddress", ctypes.c_void_p),
        ("AllocationBase", ctypes.c_void_p),
        ("AllocationProtect", wt.DWORD),
        ("__pad", wt.DWORD),
        ("RegionSize", ctypes.c_size_t),
        ("State", wt.DWORD),
        ("Protect", wt.DWORD),
        ("Type", wt.DWORD),
    ]


MEM_COMMIT = 0x1000
MEM_PRIVATE = 0x20000
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
READABLE = 0x02 | 0x04 | 0x08 | 0x20 | 0x40 | 0x80

_k32.OpenProcess.restype = wt.HANDLE
_k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_k32.VirtualQueryEx.restype = ctypes.c_size_t
_k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(_MBI), ctypes.c_size_t]
_k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                   ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
_k32.CloseHandle.argtypes = [wt.HANDLE]
_k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
_k32.GetExitCodeProcess.restype = wt.BOOL
_k32.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
_k32.TerminateProcess.restype = wt.BOOL


def _is_serial(v: str) -> bool:
    """Whether a value looks like a licence serial (first group ``0x3xxx`` plus a valid checksum).

    Live keeps generated licence serials in memory next to the HWID; both match
    the HWID pattern, so serials must be filtered out of the candidates.
    """
    try:
        g = [int(x, 16) for x in v.split("-")]
    except ValueError:
        return False
    if len(g) != 6 or not 0x3000 <= g[0] <= 0x3FFF:
        return False
    return _overall(g[:5]) == g[5]


def scan_hwids(pid: int, chunk: int = 1 << 20) -> dict[str, int]:
    """Read the whole private memory of a process and count HWID-looking strings.

    Only committed, private, readable regions are walked; the largest regions
    are read in 1 MiB chunks. Reading a 140 MB process takes a few seconds,
    hence the timeout handling in :func:`find_hwids`.
    """
    handle = _k32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
    if not handle:
        return {}
    hits: dict[str, int] = {}
    try:
        addr, limit = 0x10000, 0x7FFFFFFF0000
        buf = ctypes.create_string_buffer(chunk)
        mbi = _MBI()
        while addr < limit:
            if not _k32.VirtualQueryEx(handle, ctypes.c_void_p(addr), ctypes.byref(mbi),
                                       ctypes.sizeof(mbi)):
                break
            size = mbi.RegionSize or 0x1000
            if (mbi.State == MEM_COMMIT and mbi.Type == MEM_PRIVATE
                    and mbi.Protect & READABLE and size <= 0x40000000):
                pos = 0
                while pos < size:
                    want = min(chunk, size - pos)
                    got = ctypes.c_size_t(0)
                    if _k32.ReadProcessMemory(handle, ctypes.c_void_p(mbi.BaseAddress + pos),
                                              buf, want, ctypes.byref(got)) and got.value:
                        text = buf.raw[:got.value].decode("latin-1")
                        for m in HWID_RE.finditer(text.upper()):
                            hits[m.group(0)] = hits.get(m.group(0), 0) + 1
                    pos += want
            addr = (mbi.BaseAddress or 0) + size
    finally:
        _k32.CloseHandle(handle)
    return hits


def scan_hwid(pid: int) -> str | None:
    """Best HWID candidate of one process, if any."""
    cands = rank_hwids(scan_hwids(pid))
    return cands[0] if cands else None


def rank_hwids(hits: dict[str, int], preferred: str | None = None) -> list[str]:
    """Drop serials, order by frequency; a preferred value is moved to the front.

    The real HWID shows up exactly once and has no valid serial checksum, while
    serials repeat and pass the checksum - the filter is therefore the opposite
    of intuition and was derived from memory dumps of a licensed Live.
    """
    real = {k: v for k, v in hits.items() if not _is_serial(k)} or hits
    order = sorted(real.items(), key=lambda kv: (-kv[1], kv[0]))
    out = [k for k, _ in order]
    if preferred and preferred in out:
        out.remove(preferred)
        out.insert(0, preferred)
    return out[:3]


def find_hwids(timeout: float = 120.0, preferred: str | None = None) -> list[str]:
    """Poll running Live processes until HWID candidates appear.

    Returns up to three candidates (best first) or an empty list after the
    timeout. Polling is needed because the HWID only lands in memory once the
    start screen of Live is up.
    """
    end = time.time() + timeout
    while time.time() < end:
        for pid in live_pids():
            cands = rank_hwids(scan_hwids(pid), preferred)
            if cands:
                return cands
        time.sleep(1.5)
    return []


def normalize_hwid(raw: str) -> str:
    """Uppercase, de-space and dash-group a HWID; also accepts 24 flat hex chars."""
    raw = (raw or "").strip().upper().replace(" ", "")
    if HWID_FLAT_RE.fullmatch(raw):
        raw = "-".join(raw[i:i + 4] for i in range(0, 24, 4))
    if not HWID_RE.fullmatch(raw):
        raise PatchError("HWID must be 24 hex chars, e.g. 2104-6918-87CC-A975-E5D6-11CB")
    return raw


def stored_hwid(version: int, exe: str | None = None) -> str | None:
    """HWID of a previously written Unlock.json, used as the preferred candidate."""
    p = os.path.join(unlock_dir(version, exe), "Unlock.json")
    try:
        data = json.load(open(p, encoding="utf-8"))
        prods = data.get("products") or []
        if prods:
            return prods[0].get("challenge_code")
    except (OSError, ValueError):
        pass
    return None


# ------------------------------------------------------------------- patch

def is_patched(exe: str) -> bool:
    """Whether the R2R public key is already present in the executable."""
    try:
        with open(exe, "rb") as f:
            return bytes.fromhex(NEW_SIGNKEY) in f.read()
    except OSError:
        return False


def bak_path(exe: str) -> str:
    """Backup name for this exact build - a Live update must not overwrite it."""
    fv = file_version(exe)
    return "%s.%s.bak" % (exe, fv) if fv else exe + ".bak"


def wait_writable(path: str, timeout: float = 40.0, log=print):
    """Wait until a shutting-down Live releases the executable.

    Terminating a process does not free its image section instantly, and writing
    the exe in that window fails with a sharing violation. Opening it ``rb+`` is
    the cheapest reliable probe.
    """
    end = time.time() + timeout
    warned = False
    while time.time() < end:
        try:
            with open(path, "rb+"):
                pass
            return True
        except OSError:
            if not warned:
                log("Waiting for the executable to be released...")
                warned = True
            time.sleep(1)
    raise PatchError("The executable is still locked by another process.")


def patch_exe(exe: str, log=print) -> bool:
    """Replace the embedded Live public key with the Team R2R key.

    Returns ``True`` when the file was changed, ``False`` when it was already
    patched. The original is saved once per build before the first change.
    """
    bak = bak_path(exe)
    wait_writable(exe, log=log)
    if not os.path.exists(bak):
        log("Creating a backup of the executable...")
        shutil.copy2(exe, bak)
    with open(exe, "rb") as f:
        data = f.read()
    old, new = bytes.fromhex(OLD_SIGNKEY), bytes.fromhex(NEW_SIGNKEY)
    if new in data:
        log("File is already patched.")
        return False
    if old not in data:
        raise PatchError("Original key not found (different build or patched another way).")
    log("Replacing the embedded signing key...")
    with open(exe, "wb") as f:
        f.write(data.replace(old, new))
    with open(exe, "rb") as f:
        check = f.read()
    if old in check or new not in check:
        raise PatchError("Could not write the patch.")
    return True


def undo(exe: str, version: int, log=print):
    """Restore the original executable and delete every licence file.

    Deletes both ``Unlock.json`` and ``Authorize.auz`` for all build folders of
    the version so that no stale licence survives the revert.
    """
    bak = bak_path(exe)
    if not os.path.exists(bak):
        raise PatchError("No backup found - cannot revert.")
    wait_writable(exe, log=log)
    log("Restoring the original file...")
    shutil.copy2(bak, exe)
    for d in data_dirs(version, exe):
        for name in ("Unlock.json", "Authorize.auz"):
            p = os.path.join(d, "Unlock", name)
            if os.path.exists(p):
                os.remove(p)
                log("Removed %s." % name)


# ----------------------------------------------------------------- process

def close_live(log=print, timeout: float = 30.0):
    """Close Live politely, then force it: ``WM_CLOSE`` -> 5 s -> ``TerminateProcess``.

    ``taskkill`` alone was unreliable from a windowed (PyInstaller) parent, so
    the native calls are used first; ``taskkill`` stays as the last resort.
    Liveness is tracked by PID, not by tasklist output.
    """
    pids = live_pids()
    if not pids:
        return False
    log("Closing Ableton...")
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    u32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    u32.PostMessageW.restype = wt.BOOL
    u32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    u32.IsWindowVisible.argtypes = [wt.HWND]
    u32.IsWindowVisible.restype = wt.BOOL
    cb_t = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    u32.EnumWindows.argtypes = [cb_t, wt.LPARAM]
    WM_CLOSE = 0x0010

    for pid in pids:
        def cb(h, _):
            p = wt.DWORD()
            u32.GetWindowThreadProcessId(h, ctypes.byref(p))
            if p.value == pid and u32.IsWindowVisible(h):
                u32.PostMessageW(wt.HWND(h), WM_CLOSE, 0, 0)
            return True
        u32.EnumWindows(cb_t(cb), 0)

    def any_alive() -> bool:
        return any(_pid_alive(p) for p in pids)

    for wait in (5.0, 45.0):
        if any_alive():
            end = time.time() + wait
            while time.time() < end and any_alive():
                time.sleep(0.5)
        if not any_alive():
            return True
        log("Still running - terminating.")
        for p in pids:
            _kill(p)
        if any_alive():
            subprocess.run(["taskkill", "/IM", PROC_NAME + ".exe", "/F", "/T"],
                           capture_output=True, creationflags=0x08000000)
    if any_alive():
        raise PatchError("Could not close Ableton Live.")
    return True


def start_live(exe: str):
    """Launch Live detached from the patcher (its own working directory)."""
    subprocess.Popen([exe], cwd=os.path.dirname(exe))


# ------------------------------------------------------------------- keys

def _key():
    """Team R2R DSA private key rebuilt from the raw ``DSA_PARAMS``."""
    p, q, g, y, x = (int(DSA_PARAMS[k], 16) for k in ("p", "q", "g", "y", "x"))
    params = dsa.DSAParameterNumbers(p, q, g)
    pub = dsa.DSAPublicNumbers(y, params)
    return dsa.DSAPrivateNumbers(x, pub).private_key(backend=default_backend())


def _sign(k, msg: str) -> str:
    """DSA/SHA-1 sign ``msg`` and return ``r`` and ``s`` as 40 uppercase hex chars each."""
    r, s = decode_dss_signature(k.sign(msg.encode(), SHA1()))
    return "{:040X}{:040X}".format(r, s)


def _group_crc(i: int, n: int) -> int:
    """Spread a 12-bit check value over the low nibble of one serial group."""
    c = (n >> 4 & 0xf) ^ (n >> 5 & 0x8) ^ (n >> 9 & 0x7) ^ (n >> 11 & 0xe) ^ (n >> 15 & 0x1) ^ i
    return n & 0xfff0 | c


def _overall(groups) -> int:
    """CRC-16/ARC style checksum over the first five serial groups."""
    r = 0
    for i in range(20):
        g, d = divmod(i, 4)
        r ^= (groups[g] >> (d * 8) & 0xff) << 8
        for _ in range(8):
            r <<= 1
            if r & 0x10000:
                r ^= 0x8005
    return r & 0xffff


def _serial() -> str:
    """Random, checksum-valid licence serial with the ``0x3xxx`` prefix."""
    g = [randint(0x3000, 0x3fff)] + [randint(0, 0xffff) for _ in range(4)]
    g = [_group_crc(i, g[i]) for i in range(5)]
    return "{:04X}-{:04X}-{:04X}-{:04X}-{:04X}-{:04X}".format(*g, _overall(g))


def _line(k, id1: int, id2: int, hwid: str) -> str:
    """One signed licence line: ``serial,id1,id2,Standard,<signature>``.

    The signature covers ``serial,id1,id2,Standard,hwid``; ``id1`` is the
    feature/edition code and ``id2`` the build shift (``version << 4``).
    """
    serial = _serial()
    msg = "{},{:02X},{:02X},Standard,{}".format(serial, id1, id2, hwid)
    return "{},{:02X},{:02X},Standard,{}".format(serial, id1, id2, _sign(k, msg))


def license_lines(hwid: str, edition: str, version: int) -> list[str]:
    """Build the complete licence: one edition line plus 449 feature grants.

    The edition line carries the edition code and the major version, the rest
    grants feature ids ``0x40..0xFF`` and ``0x8000..0x80FF``.
    """
    k = _key()
    out = [_line(k, EDITIONS.get(edition, 2), version << 4, hwid)]
    for i in range(0x40, 0x100):
        out.append(_line(k, i, 0x10, hwid))
    for i in range(0x8000, 0x8100):
        out.append(_line(k, i, 0x10, hwid))
    return out


def write_license(inst: Install, hwid: str, log=print) -> list[str]:
    """Write the licence to every data folder of this version (live one first).

    Newer builds get ``Unlock.json`` (read at startup), older ones only
    ``Authorize.auz`` (needs a drop into the window).
    """
    lines = license_lines(hwid, inst.edition, inst.version)
    payload = None
    if inst.modern:
        payload = {
            "version": "1.0",
            "products": [{
                "license_id": None,
                "license_type": "regular",
                "challenge_code": hwid,
                "response": lines,
            }],
            "trial_license_id": None,
        }
    for i, d in enumerate(data_dirs(inst.version, inst.exe)):
        u = os.path.join(d, "Unlock")
        os.makedirs(u, exist_ok=True)
        with open(os.path.join(u, "Authorize.auz"), "w", newline="\n", encoding="utf-8") as f:
            f.write("\n".join(lines))
        if payload:
            with open(os.path.join(u, "Unlock.json"), "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
        if i == 0:
            log("Licence written: %s (%d keys)." % (
                "Unlock.json" if payload else "Authorize.auz", len(lines)))
    return lines


def drop_file(pid: int, path: str):
    """Push a file into a Live window via ``WM_DROPFILES`` (pre-12.3 fallback).

    A ``DROPFILES`` block plus the wide path is allocated inside the target
    process; the message is sent with ``SendMessageTimeoutW`` so a busy UI
    thread cannot block the patcher forever.
    """
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    _k32.VirtualAllocEx.restype = ctypes.c_void_p
    _k32.VirtualAllocEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, wt.DWORD]
    _k32.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                        ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    u32.SendMessageTimeoutW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT, wt.UINT,
                                        ctypes.POINTER(ctypes.c_size_t)]
    u32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]

    class DROPFILES(ctypes.Structure):
        _fields_ = [("pFiles", wt.DWORD), ("pt", wt.POINT), ("fNC", wt.BOOL), ("fWide", wt.BOOL)]

    h = _k32.OpenProcess(0x1F0FFF, False, pid)
    if not h:
        return False
    targets = []
    cb_t = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def cb(hwnd, _):
        p = wt.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        cls = ctypes.create_unicode_buffer(128)
        u32.GetClassNameW(hwnd, cls, 128)
        if p.value == pid and u32.IsWindowVisible(hwnd) and "Window" in cls.value:
            targets.append(hwnd)
        return True
    u32.EnumWindows(cb_t(cb), 0)

    blob = bytes(DROPFILES(pFiles=ctypes.sizeof(DROPFILES), pt=wt.POINT(0, 0), fNC=0, fWide=1))
    blob += path.encode("utf-16-le") + b"\x00\x00"
    addr = _k32.VirtualAllocEx(h, None, len(blob), 0x3000, 0x04)
    written = ctypes.c_size_t()
    if not addr or not _k32.WriteProcessMemory(h, addr, blob, len(blob), ctypes.byref(written)):
        _k32.CloseHandle(h)
        return False
    res = ctypes.c_size_t()
    ok = False
    for hwnd in targets:
        if u32.SendMessageTimeoutW(hwnd, 0x0233, wt.WPARAM(addr), 0, 0x2, 5000, ctypes.byref(res)):
            ok = True
        time.sleep(0.5)
    _k32.CloseHandle(h)
    return ok


def unlock_state(version: int, exe: str, since: str) -> bool | None:
    """Last ``IsUnlocked?=`` from the Live log, if it is newer than ``since``.

    ``None`` means "no new verdict yet" and keeps :func:`wait_unlocked`
    polling; ``True``/``False`` is the actual answer of Live.
    """
    path = os.path.join(data_dir(version, exe), "Preferences", "Log.txt")
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 300000))
            tail = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    lines = [l for l in tail.splitlines() if "IsUnlocked?=" in l]
    if not lines:
        return None
    last = lines[-1]
    if last[:19] < since:
        return None
    return "IsUnlocked?=true" in last


def wait_unlocked(version: int, exe: str, since: str, timeout: float = 30.0):
    """Poll ``unlock_state`` until Live passes a verdict or the timeout hits."""
    end = time.time() + timeout
    while time.time() < end:
        state = unlock_state(version, exe, since)
        if state is not None:
            return state
        time.sleep(1.5)
    return None


def need_admin() -> bool:
    """True when the current process is not elevated."""
    try:
        return not ctypes.windll.shell32.IsUserAnAdmin()
    except OSError:
        return True


def elevate():
    """Relaunch this program elevated through the UAC prompt."""
    target = sys.executable
    if target.lower().endswith("python.exe"):
        params = '"%s" %s' % (os.path.abspath(sys.argv[0]), " ".join(sys.argv[1:]))
    else:
        params = " ".join(sys.argv[1:])
    ctypes.windll.shell32.ShellExecuteW(None, "runas", target, params, None, 1)
