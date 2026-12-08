import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import os
import sys
import uuid

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication
from winrt.windows.storage import ApplicationData

K, U, A, WTS = (C.WinDLL(n, use_last_error=True) for n in ("kernel32","user32","advapi32","wtsapi32"))
P = C.c_void_p
D = W.DWORD


def api(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = args, result
    return fn


ptr = C.POINTER
close_handle = api(K, "CloseHandle", W.BOOL, P)
get_process = api(K, "GetCurrentProcess", P)
get_token = api(A, "OpenProcessToken", W.BOOL, P, D, ptr(P))
token_info = api(A, "GetTokenInformation", W.BOOL, P, C.c_int, P, D, ptr(D))
power = api(K, "GetSystemPowerStatus", W.BOOL, P)
session_id = api(K, "ProcessIdToSessionId", W.BOOL, D, ptr(D))
console_id = api(K, "WTSGetActiveConsoleSessionId", D)
register = api(WTS, "WTSRegisterSessionNotification", W.BOOL, P, D)
unregister = api(WTS, "WTSUnRegisterSessionNotification", W.BOOL, P)
register_power = api(U, "RegisterPowerSettingNotification", P, P, P, D)
unregister_power = api(U, "UnregisterPowerSettingNotification", W.BOOL, P)
desktop = api(U, "OpenInputDesktop", P, D, W.BOOL, D)
desktop_info = api(U, "GetUserObjectInformationW", W.BOOL, P, C.c_int, P, D, ptr(D))
close_desktop = api(U, "CloseDesktop", W.BOOL, P)
front = api(U, "GetForegroundWindow", P)
process_id = api(U, "GetWindowThreadProcessId", D, P, ptr(D))
open_process = api(K, "OpenProcess", P, D, W.BOOL, D)
process_name = api(K, "QueryFullProcessImageNameW", W.BOOL, P, D, W.LPWSTR, ptr(D))
DISPLAY = uuid.UUID("6fe69556-704a-47a0-8f24-c28d936fda47").bytes_le



class LastInput(C.Structure):
    _fields_ = [("cbSize", D), ("dwTime", D)]


last_input = api(U, "GetLastInputInfo", W.BOOL, ptr(LastInput))
tick_count = api(K, "GetTickCount", D)
wts_query = api(WTS, "WTSQuerySessionInformationW", W.BOOL, P, D, C.c_int, ptr(P), ptr(D))
wts_free = api(WTS, "WTSFreeMemory", None, P)


def unlocked_console(sid):
    # WTSINFOEXW on x64 has DWORD Level + 4 alignment bytes before its union.
    # WTSINFOEX_LEVEL1_W begins with SessionId, SessionState, SessionFlags.
    buffer, size = P(), D()
    if not wts_query(None, sid, 25, C.byref(buffer), C.byref(size)):
        return False
    try:
        if not buffer or size.value < 20:
            return False
        level, _, reported_sid, state, flags = (D * 5).from_address(buffer.value)
        return level == 1 and reported_sid == sid and state == 0 and flags == 1
    finally:
        wts_free(buffer)


def sandboxed():
    token, active, size = P(), D(), D()
    if not get_token(get_process(), 8, C.byref(token)):
        return False
    try:
        return bool(token_info(token, 29, C.byref(active), 4, C.byref(size)) and active.value)
    finally:
        close_handle(token)


class CameraWatch:
    def __init__(self, device_id):
        bundle = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        self.dll = C.CDLL(str(bundle / "camera_watch.dll"))
        self.read = api(self.dll, "watch_state", C.c_int, P)
        self.release = api(self.dll, "watch_close", None, P)
        start = api(self.dll, "watch_start", P, W.LPCWSTR)
        self.handle = start(device_id)

    def state(self):
        return ("waiting", "free", "in_use", "unknown")[self.read(self.handle)]

    def close(self):
        if self.handle:
            self.release(self.handle)
            self.handle = None


class Host(QAbstractNativeEventFilter):
    def __init__(self, window, interrupt):
        super().__init__()
        self.path = Path(ApplicationData.current.local_folder.path) / "Vault" / "journal.sqlite"
        self.hwnd = int(window.winId())
        self.interrupt = interrupt
        self.display_on = False
        self.blocked = set()
        self.sid = D()
        if not session_id(os.getpid(), C.byref(self.sid)) or not register(self.hwnd, 0):
            raise RuntimeError("Windows could not register session notifications.")
        self.handles = []
        QCoreApplication.instance().installNativeEventFilter(self)
        for guid in (DISPLAY,):
            handle = register_power(self.hwnd, C.create_string_buffer(guid), 0)
            if not handle:
                self.close()
                raise RuntimeError("Windows could not register power notifications.")
            self.handles.append(handle)

    def nativeEventFilter(self, event_type, message):
        m = W.MSG.from_address(int(message))
        if m.hWnd == self.hwnd:
            if m.message == 0x11 or (m.message == 0x16 and m.wParam):
                self.blocked.add("logout")
                self.interrupt("Windows is ending the session.")
            elif m.message == 0x16:
                self.blocked.discard("logout")
            elif m.message == 0x2B1:
                if m.wParam in (2,4,6,7,9):
                    self.interrupt("Windows session interrupted.")
            elif m.message == 0x218:
                if m.wParam == 4:
                    self.blocked.add("sleep")
                    self.interrupt("Windows is suspending.")
                elif m.wParam in (7,18):
                    self.blocked.discard("sleep")
                    self.interrupt("Checking the resumed session.")
                elif m.wParam == 0x8013 and m.lParam:
                    address = m.lParam
                    guid = C.string_at(address, 16)
                    if D.from_address(address+16).value == 4:
                        value = D.from_address(address+20).value
                        if guid == DISPLAY:
                            self.display_on = value == 1
                            if not self.display_on:
                                self.interrupt("Display is off or dimmed.")
        return False, 0

    def interactive(self):
        if self.blocked or not self.display_on or self.sid.value != console_id() or not unlocked_console(self.sid.value):
            return False
        handle = desktop(0, False, 1)  # DESKTOP_READOBJECTS, no desktop switching
        if not handle:
            return False
        try:
            name, size = C.create_unicode_buffer(256), D()
            return bool(desktop_info(handle, 2, name, C.sizeof(name), C.byref(size))
                        and name.value.casefold() == "default")
        finally:
            close_desktop(handle)

    def ac(self):
        data = (C.c_ubyte * 12)()
        return bool(power(data) and data[0] == 1)

    def screen_consent(self):
        return True  # The visible Start action consents to the Windows primary display.

    camera_watch = staticmethod(CameraWatch)

    def screen_allowed(self):
        return True

    def enable_login(self):
        # The package installer registers the per-user Startup shortcut.
        pass

    def label(self):
        last = LastInput(C.sizeof(LastInput), 0)
        idle = bool(last_input(C.byref(last)) and ((tick_count() - last.dwTime) & 0xffffffff) >= 300000)
        prefix = "No input for 5+ min · " if idle else ""
        pid = D()
        process_id(front(), C.byref(pid))
        handle = open_process(0x1000, False, pid)
        if handle:
            try:
                buf, size = C.create_unicode_buffer(32768), D(32768)
                if process_name(handle, 0, buf, C.byref(size)):
                    return prefix + Path(buf.value).stem
            finally:
                close_handle(handle)
        return prefix + "Unidentified app"

    def close(self):
        QCoreApplication.instance().removeNativeEventFilter(self)
        unregister(self.hwnd)
        for handle in self.handles:
            unregister_power(handle)
