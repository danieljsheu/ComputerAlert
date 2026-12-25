"""The only file that talks to Windows.

It asks for the same basic facts Task Manager shows: which windows are open,
which program each belongs to, and when the mouse or keyboard was last used.
No hooks, no injection, no reading another program's memory. Games listed
by plain name, like Siege, are recognised from Windows' process list and never
opened. For javaw.exe and unlisted full-screen programs, Windows is asked for the
program's folder, which needs a brief, limited, query-only handle.
"""

import ctypes
import json
import os
import re
import winreg
import winsound
from ctypes import wintypes
from pathlib import Path

from .classify import Rules, Window

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

DWMWA_CLOAKED = 14
CLOAKED_BY_SHELL = 2
ERROR_ALREADY_EXISTS = 183
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
MONITOR_DEFAULTTONEAREST = 2
MOD_NOREPEAT = 0x4000
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TH32CS_SNAPPROCESS = 0x2
VK_ESCAPE = 0x1B
WM_HOTKEY = 0x0312
ESCAPE_HOTKEY_ID = 1
INVALID_HANDLE = ctypes.c_void_p(-1).value
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

SHELL_CLASSES = {
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "NotifyIconOverflowWindow",
    "TopLevelWindowForOverflowXamlIsland",
    "XamlExplorerHostIslandWindow",
    "ForegroundStaging",
}


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def _declare(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments


_declare(user32, "GetLastInputInfo", wintypes.BOOL, ctypes.POINTER(LASTINPUTINFO))
_declare(user32, "GetForegroundWindow", wintypes.HWND)
_declare(user32, "EnumWindows", wintypes.BOOL, WNDENUMPROC, wintypes.LPARAM)
_declare(user32, "IsWindowVisible", wintypes.BOOL, wintypes.HWND)
_declare(user32, "IsIconic", wintypes.BOOL, wintypes.HWND)
_declare(
    user32, "GetClassNameW", ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int
)
_declare(
    user32, "GetWindowTextW", ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int
)
_declare(
    user32,
    "GetWindowThreadProcessId",
    wintypes.DWORD,
    wintypes.HWND,
    ctypes.POINTER(wintypes.DWORD),
)
_declare(
    user32,
    "FindWindowExW",
    wintypes.HWND,
    wintypes.HWND,
    wintypes.HWND,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
)
_declare(
    user32,
    "GetWindowRect",
    wintypes.BOOL,
    wintypes.HWND,
    ctypes.POINTER(wintypes.RECT),
)
_declare(
    user32, "MonitorFromWindow", wintypes.HMONITOR, wintypes.HWND, wintypes.DWORD
)
_declare(
    user32,
    "GetMonitorInfoW",
    wintypes.BOOL,
    wintypes.HMONITOR,
    ctypes.POINTER(MONITORINFO),
)
_declare(
    user32,
    "RegisterHotKey",
    wintypes.BOOL,
    wintypes.HWND,
    ctypes.c_int,
    wintypes.UINT,
    wintypes.UINT,
)
_declare(user32, "UnregisterHotKey", wintypes.BOOL, wintypes.HWND, ctypes.c_int)
_declare(user32, "GetAsyncKeyState", wintypes.SHORT, ctypes.c_int)
_declare(kernel32, "GetTickCount", wintypes.DWORD)
_declare(
    kernel32,
    "CreateMutexW",
    wintypes.HANDLE,
    ctypes.c_void_p,
    wintypes.BOOL,
    wintypes.LPCWSTR,
)
_declare(kernel32, "SetThreadExecutionState", wintypes.DWORD, wintypes.DWORD)
_declare(
    kernel32, "OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD
)
_declare(kernel32, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
_declare(
    kernel32,
    "QueryFullProcessImageNameW",
    wintypes.BOOL,
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
)
_declare(
    kernel32,
    "CreateToolhelp32Snapshot",
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.DWORD,
)
for _name in ("Process32FirstW", "Process32NextW"):
    _declare(
        kernel32,
        _name,
        wintypes.BOOL,
        wintypes.HANDLE,
        ctypes.POINTER(PROCESSENTRY32W),
    )
_declare(
    dwmapi,
    "DwmGetWindowAttribute",
    ctypes.c_long,
    wintypes.HWND,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
)


def idle_seconds() -> float:
    """Seconds since the last mouse or keyboard input, from Windows itself."""
    info = LASTINPUTINFO(cbSize=ctypes.sizeof(LASTINPUTINFO))
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    return elapsed_ms(info.dwTime, kernel32.GetTickCount()) / 1000


def elapsed_ms(then: int, now: int) -> int:
    """Time between two Windows tick counts, which wrap around every 49 days."""
    difference = (now - then) & 0xFFFFFFFF
    # Some input arrives stamped slightly in the future. That's "just now".
    return 0 if difference > 0x7FFFFFFF else difference


def _process_names() -> dict[int, str]:
    """Every running program's name, without opening any of them."""
    names: dict[int, str] = {}
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == INVALID_HANDLE:
        return names
    entry = PROCESSENTRY32W(dwSize=ctypes.sizeof(PROCESSENTRY32W))
    more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
    while more:
        names[entry.th32ProcessID] = entry.szExeFile
        more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    kernel32.CloseHandle(snapshot)
    return names


def _process_path(pid: int) -> str:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    buffer = ctypes.create_unicode_buffer(1024)
    size = wintypes.DWORD(len(buffer))
    ok = kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size))
    kernel32.CloseHandle(handle)
    return buffer.value if ok else ""


def _text(function, hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(512)
    function(hwnd, buffer, len(buffer))
    return buffer.value


def _pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _cloaked(hwnd: int) -> int:
    """Not zero if hidden without being minimised, and by what."""
    value = wintypes.DWORD()
    dwmapi.DwmGetWindowAttribute(
        hwnd, DWMWA_CLOAKED, ctypes.byref(value), ctypes.sizeof(value)
    )
    return value.value


def _fills_monitor(hwnd: int) -> bool:
    rect = wintypes.RECT()
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return False
    screen = info.rcMonitor
    return (
        rect.left <= screen.left
        and rect.top <= screen.top
        and rect.right >= screen.right
        and rect.bottom >= screen.bottom
    )


class WindowReader:
    """Lists open windows, looking up only as much about each as needed."""

    def __init__(self) -> None:
        self._names: dict[int, str] = {}
        self._hosted: dict[int, tuple[int, str]] = {}  # window -> Store app

    def read(self, rules: Rules) -> list[Window]:
        handles: dict[int, int] = {}  # window -> how it's cloaked

        @WNDENUMPROC
        def collect(hwnd, _):
            if user32.IsWindowVisible(hwnd):
                cloaked = _cloaked(hwnd)
                # Keep windows on other virtual desktops: they're still open.
                if cloaked in (0, CLOAKED_BY_SHELL):
                    handles[hwnd] = cloaked
            return True

        user32.EnumWindows(collect, 0)
        front = user32.GetForegroundWindow()

        pids = {hwnd: _pid(hwnd) for hwnd in handles}
        if not set(pids.values()) <= self._names.keys():
            self._names = _process_names()
        in_use = set(pids.values())
        self._names = {p: n for p, n in self._names.items() if p in in_use}
        self._hosted = {h: app for h, app in self._hosted.items() if h in handles}

        own = os.getpid()
        return [
            self._describe(hwnd, pid, hwnd == front, bool(handles[hwnd]), rules)
            for hwnd, pid in pids.items()
            if pid != own
        ]

    def _describe(
        self, hwnd: int, pid: int, foreground: bool, elsewhere: bool, rules: Rules
    ) -> Window:
        exe = self._names.get(pid, "")
        if exe.lower() == "applicationframehost.exe":
            pid, exe = self._store_app(hwnd, pid, exe)

        minimized = elsewhere or bool(user32.IsIconic(hwnd))
        shell = foreground and _text(user32.GetClassNameW, hwnd) in SHELL_CLASSES
        if rules.is_listed_game(exe):
            return Window(pid, exe, foreground=foreground, minimized=minimized)

        fullscreen = foreground and _fills_monitor(hwnd)
        details = rules.needs_details(exe)
        return Window(
            pid=pid,
            exe=exe,
            title=_text(user32.GetWindowTextW, hwnd) if foreground or details else "",
            path=_process_path(pid) if fullscreen or details else "",
            foreground=foreground,
            minimized=minimized,
            fullscreen=fullscreen,
            shell=shell,
        )


    def _store_app(self, hwnd: int, pid: int, exe: str) -> tuple[int, str]:
        """Store apps sit inside a host window; find the real program.

        Remembered, because Windows takes the app out of its host when minimised.
        """
        if hwnd not in self._hosted:
            child = user32.FindWindowExW(hwnd, None, "Windows.UI.Core.CoreWindow", None)
            if not child:
                return pid, exe
            real = _pid(child)
            self._hosted[hwnd] = (real, _process_names().get(real, exe))
        return self._hosted[hwnd]


def find_game_folders() -> list[str]:
    """Where Steam, Epic and Ubisoft Connect install games on this PC."""
    folders: list[str] = []

    steam = _read_registry(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath")
    if steam:
        try:
            text = Path(steam, "steamapps", "libraryfolders.vdf").read_text("utf-8")
        except (OSError, UnicodeDecodeError):
            text = ""
        libraries = re.findall(r'"path"\s+"(.+?)"', text) or [steam]
        folders += [
            str(Path(lib.replace("\\\\", "\\"), "steamapps", "common"))
            for lib in libraries
        ]

    manifests = Path(
        os.environ.get("PROGRAMDATA", r"C:\ProgramData"),
        "Epic/EpicGamesLauncher/Data/Manifests",
    )
    for item in manifests.glob("*.item"):
        try:
            location = json.loads(item.read_text("utf-8")).get("InstallLocation")
        except (OSError, ValueError):
            continue
        if location:
            folders.append(location)

    installs = r"SOFTWARE\WOW6432Node\Ubisoft\Launcher\Installs"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, installs) as key:
            names = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except OSError:
        names = []
    for name in names:
        location = _read_registry(
            winreg.HKEY_LOCAL_MACHINE, f"{installs}\\{name}", "InstallDir"
        )
        if location:
            folders.append(location)
    return folders


def _read_registry(root: int, key_path: str, name: str) -> str:
    try:
        with winreg.OpenKey(root, key_path) as key:
            return str(winreg.QueryValueEx(key, name)[0])
    except OSError:
        return ""


def set_start_with_windows(command: str | None) -> None:
    """Add the app to this user's startup programs, or remove it with None."""
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if command:
            winreg.SetValueEx(key, "comp-alert", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "comp-alert")
            except FileNotFoundError:
                pass


def keep_awake(on: bool) -> None:
    kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))


def play_chime(sound: Path) -> None:
    """Play a WAV in the background, never the Windows default sound."""
    flags = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
    try:
        winsound.PlaySound(str(sound), flags)
    except RuntimeError:
        pass  # A missing sound shouldn't get in the way of the break.


def claim_single_instance() -> bool:
    """True for the first copy of the app. Windows forgets the claim on exit."""
    kernel32.CreateMutexW(None, False, "Local\\comp-alert")
    return ctypes.get_last_error() != ERROR_ALREADY_EXISTS


def grab_escape() -> bool:
    """Ask Windows to send us Escape while the overlay is up. Not a hook."""
    return bool(
        user32.RegisterHotKey(None, ESCAPE_HOTKEY_ID, MOD_NOREPEAT, VK_ESCAPE)
    )


def release_escape() -> None:
    user32.UnregisterHotKey(None, ESCAPE_HOTKEY_ID)


def escape_was_pressed() -> bool:
    """Backup for when another program already owns the Escape shortcut.

    True if Escape is down or was pressed since the last call.
    """
    return bool(user32.GetAsyncKeyState(VK_ESCAPE) & 0x8001)


def is_escape_message(message_address: int) -> bool:
    message = wintypes.MSG.from_address(message_address)
    return message.message == WM_HOTKEY and message.wParam == ESCAPE_HOTKEY_ID
