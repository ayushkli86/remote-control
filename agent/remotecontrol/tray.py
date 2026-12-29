"""Host tray icon (Windows): state, pause, open log, restart, stop.

The state mapping is pure and tested on any OS. The tray itself uses ctypes
with Shell_NotifyIcon from the Python standard library: tkinter has no tray
support and no new package is allowed.
"""
from __future__ import annotations

import sys
import threading

from . import __version__

# Stock Windows icons (LoadIconW with an IDI_* resource id).
ICON_STOPPED = 32513  # IDI_ERROR
ICON_RUNNING = 32512  # IDI_APPLICATION
ICON_CONNECTED = 32516  # IDI_INFORMATION
ICON_PAUSED = 32515  # IDI_WARNING


def host_state(running: bool, paused: bool, clients: int) -> str:
    """Map the live host flags to one tray state name."""
    if not running:
        return "stopped"
    if paused:
        return "paused"
    return "connected" if clients > 0 else "running"


def icon_for_state(state: str) -> int:
    """Stock icon id for a tray state name."""
    return {
        "stopped": ICON_STOPPED,
        "paused": ICON_PAUSED,
        "connected": ICON_CONNECTED,
    }.get(state, ICON_RUNNING)


def tooltip_for_state(state: str, clients: int = 0) -> str:
    """Short tray tooltip with the installed app version and live state."""
    if state == "stopped":
        detail = "stopped"
    elif state == "paused":
        detail = "paused"
    elif state == "connected":
        noun = "client" if clients == 1 else "clients"
        detail = f"connected ({clients} {noun})"
    else:
        detail = "running"
    return f"RemoteControl {__version__}: {detail}"


def host_clients(host) -> int:
    """Number of connected clients (0 or 1) for a Host object."""
    return 1 if getattr(host, "client_addr", None) is not None else 0


def host_state_of(host, running: bool = True, clients: int | None = None) -> str:
    """Tray state for a live Host object."""
    if clients is None:
        clients = host_clients(host)
    return host_state(running, bool(getattr(host, "paused", False)), clients)


class WinTray:
    """A small tray icon thread for the host on Windows."""

    WM_APP = 0x8000
    WM_TRAY = WM_APP + 1
    WM_CLOSE = 0x0010
    WM_DESTROY = 0x0002
    WM_TIMER = 0x0113
    WM_RBUTTONUP = 0x0205
    WM_LBUTTONDBLCLK = 0x0203
    NIM_ADD = 0
    NIM_MODIFY = 1
    NIM_DELETE = 2
    NIF_MESSAGE = 0x01
    NIF_ICON = 0x02
    NIF_TIP = 0x04
    MF_STRING = 0x0000
    MF_SEPARATOR = 0x0800
    MF_GRAYED = 0x0001
    TPM_RIGHTBUTTON = 0x0002
    TPM_NONOTIFY = 0x0080
    TPM_RETURNCMD = 0x0100
    ID_PAUSE = 1
    ID_LOG = 2
    ID_RESTART = 3
    ID_STOP = 4

    def __init__(self, host, on_pause, on_log, on_restart, on_stop):
        self.host = host
        self.on_pause = on_pause
        self.on_log = on_log
        self.on_restart = on_restart
        self.on_stop = on_stop
        self._hwnd = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._state = "stopped"
        self._icon = 0

    # -- public -------------------------------------------------------------
    def start(self) -> bool:
        if sys.platform != "win32":
            return False
        self._thread = threading.Thread(target=self._run, daemon=True, name="rc-tray")
        self._thread.start()
        self._ready.wait(3.0)
        return self._hwnd is not None

    def stop(self) -> None:
        hwnd = self._hwnd
        if hwnd is not None:
            try:
                import ctypes

                ctypes.windll.user32.PostMessageW(hwnd, self.WM_CLOSE, 0, 0)
            except Exception:
                pass
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        self._thread = None

    # -- tray state ---------------------------------------------------------
    def _current_state(self) -> str:
        return host_state_of(self.host)

    def _refresh_icon(self) -> None:
        state = self._current_state()
        if state == self._state and self._icon:
            return
        self._state = state
        clients = host_clients(self.host)
        self._icon = self._add_icon(icon_for_state(state), tooltip_for_state(state, clients))

    # -- win32 --------------------------------------------------------------
    def _run(self) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        shell32 = ctypes.windll.shell32
        user32.DefWindowProcW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        user32.DefWindowProcW.restype = ctypes.c_ssize_t

        WNDPROC = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        )

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [
                ("style", wintypes.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", ctypes.c_void_p),
                ("hbrBackground", ctypes.c_void_p),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
            ]

        class NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("hWnd", wintypes.HWND),
                ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT),
                ("hIcon", wintypes.HICON),
                ("szTip", wintypes.WCHAR * 128),
                ("dwState", wintypes.DWORD),
                ("dwStateMask", wintypes.DWORD),
                ("szInfo", wintypes.WCHAR * 256),
                ("uVersion", wintypes.UINT),
                ("szInfoTitle", wintypes.WCHAR * 64),
                ("dwInfoFlags", wintypes.DWORD),
                ("guidItem", ctypes.c_byte * 16),
                ("hBalloonIcon", wintypes.HICON),
            ]

        class POINT(ctypes.Structure):
            _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

        self._POINT = POINT

        class MSG(ctypes.Structure):
            _fields_ = [
                ("hwnd", wintypes.HWND),
                ("message", wintypes.UINT),
                ("wParam", wintypes.WPARAM),
                ("lParam", wintypes.LPARAM),
                ("time", wintypes.DWORD),
                ("pt", POINT),
                ("lPrivate", wintypes.DWORD),
            ]

        self._ct = ctypes
        self._wintypes = wintypes
        self._user32 = user32
        self._shell32 = shell32
        self._NID = NOTIFYICONDATAW
        self._nid = None

        hinstance = kernel32.GetModuleHandleW(None)
        class_name = "RemoteControlTrayWindow"
        self._proc_ref = WNDPROC(self._proc)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._proc_ref
        wc.hInstance = hinstance
        wc.lpszClassName = class_name
        user32.RegisterClassW(ctypes.byref(wc))
        user32.CreateWindowExW.restype = wintypes.HWND
        hwnd = user32.CreateWindowExW(
            0, class_name, "RemoteControl tray", 0, 0, 0, 0, 0, None, None, hinstance, None
        )
        if not hwnd:
            self._ready.set()
            return
        self._hwnd = hwnd
        self._nid = NOTIFYICONDATAW()
        self._nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        self._nid.hWnd = hwnd
        self._nid.uID = 1
        self._nid.uFlags = self.NIF_MESSAGE | self.NIF_ICON | self.NIF_TIP
        self._nid.uCallbackMessage = self.WM_TRAY
        self._refresh_icon()
        user32.SetTimer(hwnd, 1, 1000, None)
        self._ready.set()

        msg = MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        # Cleanup: remove the icon.
        try:
            if self._nid is not None:
                shell32.Shell_NotifyIconW(self.NIM_DELETE, ctypes.byref(self._nid))
        except Exception:
            pass
        self._hwnd = None
        self._nid = None

    def _add_icon(self, icon_id: int, tip: str) -> int:
        ctypes = self._ct
        user32 = self._user32
        user32.LoadIconW.restype = self._wintypes.HICON
        user32.LoadIconW.argtypes = [self._wintypes.HINSTANCE, ctypes.c_void_p]
        hicon = user32.LoadIconW(None, ctypes.c_void_p(icon_id))
        nid = self._nid
        if nid is None:
            return 0
        adding = nid.hIcon == 0
        nid.hIcon = hicon
        nid.szTip = tip[:127]
        nid.uFlags = self.NIF_MESSAGE | self.NIF_ICON | self.NIF_TIP
        self._shell32.Shell_NotifyIconW(
            self.NIM_ADD if adding else self.NIM_MODIFY, ctypes.byref(nid)
        )
        return icon_id

    def _proc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == self.WM_TRAY:
                if lparam == self.WM_RBUTTONUP:
                    self._show_menu(hwnd)
                    return 0
                if lparam == self.WM_LBUTTONDBLCLK:
                    self._call(self.on_log)
                    return 0
            elif msg == self.WM_TIMER:
                self._refresh_icon()
                return 0
            elif msg == self.WM_CLOSE:
                self._user32.DestroyWindow(hwnd)
                return 0
            elif msg == self.WM_DESTROY:
                self._user32.PostQuitMessage(0)
                return 0
        except Exception:
            pass
        return self._user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _call(self, fn) -> None:
        try:
            if fn is not None:
                fn()
        except Exception:
            pass

    def _show_menu(self, hwnd) -> None:
        ctypes = self._ct
        user32 = self._user32
        state = self._current_state()
        clients = host_clients(self.host)
        menu = user32.CreatePopupMenu()
        if not menu:
            return
        try:
            user32.AppendMenuW(menu, self.MF_STRING | self.MF_GRAYED, 0, f"State: {state}, clients: {clients}")
            update = getattr(self.host, "update_message", None)
            if update:
                user32.AppendMenuW(menu, self.MF_STRING | self.MF_GRAYED, 0, str(update)[:80])
            pause_label = "Resume control" if bool(getattr(self.host, "paused", False)) else "Pause control"
            user32.AppendMenuW(menu, self.MF_STRING, self.ID_PAUSE, pause_label)
            user32.AppendMenuW(menu, self.MF_STRING, self.ID_LOG, "Open host.log")
            user32.AppendMenuW(menu, self.MF_SEPARATOR, 0, None)
            user32.AppendMenuW(menu, self.MF_STRING, self.ID_RESTART, "Restart host")
            user32.AppendMenuW(menu, self.MF_STRING, self.ID_STOP, "Stop host")
            pt = self._POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(hwnd)
            cmd = user32.TrackPopupMenu(
                menu,
                self.TPM_RIGHTBUTTON | self.TPM_RETURNCMD | self.TPM_NONOTIFY,
                pt.x,
                pt.y,
                0,
                hwnd,
                None,
            )
            user32.PostMessageW(hwnd, 0, 0, 0)
            if cmd:
                self._handle_command(cmd)
        finally:
            user32.DestroyMenu(menu)

    def _handle_command(self, cmd: int) -> None:
        if cmd == self.ID_PAUSE:
            self._call(self.on_pause)
            self._refresh_icon()
        elif cmd == self.ID_LOG:
            self._call(self.on_log)
        elif cmd == self.ID_RESTART:
            self._call(self.on_restart)
        elif cmd == self.ID_STOP:
            self._call(self.on_stop)
