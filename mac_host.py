import ctypes as C
import os
from pathlib import Path

import AVFoundation
import AppKit
import Quartz
from ServiceManagement import SMAppService, SMAppServiceStatusEnabled
from Foundation import NSDistributedNotificationCenter, NSOperationQueue
from PySide6.QtCore import QStandardPaths

P = C.c_void_p
CF = C.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
IO = C.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
SEC = C.CDLL("/System/Library/Frameworks/Security.framework/Security")


def api(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = args, result
    return fn


release = api(CF, "CFRelease", None, P)
cf_string = api(CF, "CFStringCreateWithCString", P, P, C.c_char_p, C.c_uint32)
equals = api(CF, "CFEqual", C.c_ubyte, P, P)
power_info = api(IO, "IOPSCopyPowerSourcesInfo", P)
power_source = api(IO, "IOPSGetProvidingPowerSourceType", P, P)
task_self = api(SEC, "SecTaskCreateFromSelf", P, P)
entitlement = api(SEC, "SecTaskCopyValueForEntitlement", P, P, P, P)


def sandboxed():
    task = task_self(None)
    if not task:
        return False
    def enabled(name):
        key = cf_string(None, name.encode(), 0x08000100)
        value = entitlement(task, key, None)
        release(key)
        if not value:
            return False
        try:
            return bool(equals(value, P.in_dll(CF, "kCFBooleanTrue")))
        finally:
            release(value)
    try:
        return (enabled("com.apple.security.app-sandbox") and
                not any(enabled("com.apple.security." + k) for k in (
                    "network.client", "network.server", "files.user-selected.read-write")))
    finally:
        release(task)


class CameraWatch:
    def __init__(self, device_id):
        self.device = AVFoundation.AVCaptureDevice.deviceWithUniqueID_(device_id)

    def state(self):
        if not self.device or not self.device.isConnected() or self.device.isSuspended():
            return "unknown"
        return "in_use" if self.device.isInUseByAnotherApplication() else "free"

    def close(self):
        self.device = None


class Host:
    def __init__(self, window, interrupt):
        self.workspace = AppKit.NSWorkspace.sharedWorkspace()
        self.observers = []
        ws = self.workspace.notificationCenter()
        distributed = NSDistributedNotificationCenter.defaultCenter()
        self.blocked = set()
        def hook(center, name, boundary, active):
            def changed(_):
                if active:
                    self.blocked.discard(boundary)
                else:
                    self.blocked.add(boundary)
                    interrupt("Session interrupted.")
            token = center.addObserverForName_object_queue_usingBlock_(
                name, None, NSOperationQueue.mainQueue(), changed)
            self.observers.append((center, token))

        for center, boundary, off, on in (
            (ws, "sleep", AppKit.NSWorkspaceWillSleepNotification, AppKit.NSWorkspaceDidWakeNotification),
            (ws, "display", AppKit.NSWorkspaceScreensDidSleepNotification, AppKit.NSWorkspaceScreensDidWakeNotification),
            (ws, "user", AppKit.NSWorkspaceSessionDidResignActiveNotification, AppKit.NSWorkspaceSessionDidBecomeActiveNotification),
            (distributed, "lock", "com.apple.screenIsLocked", "com.apple.screenIsUnlocked"),
            (distributed, "saver", "com.apple.screensaver.didstart", "com.apple.screensaver.didstop")):
            hook(center, off, boundary, False)
            hook(center, on, boundary, True)
        hook(ws, AppKit.NSWorkspaceWillPowerOffNotification, "logout", False)
        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        self.path = Path(base) / "Vault" / "journal.sqlite"

    def interactive(self):
        state = Quartz.CGSessionCopyCurrentDictionary()
        return bool(not self.blocked and state and state.get("kCGSSessionOnConsoleKey") and
                    state.get("kCGSessionLoginDoneKey") and state.get("kCGSSessionUserIDKey") == os.getuid() and
                    not state.get("CGSSessionScreenIsLocked") and
                    not Quartz.CGDisplayIsAsleep(Quartz.CGMainDisplayID()))

    def ac(self):
        info = power_info()
        if not info:
            return False
        expected = cf_string(None, b"AC Power", 0x08000100)
        try:
            source = power_source(info)
            return bool(source and equals(source, expected))
        finally:
            release(expected)
            release(info)

    def screen_consent(self):
        return bool(Quartz.CGPreflightScreenCaptureAccess() or Quartz.CGRequestScreenCaptureAccess())

    camera_watch = staticmethod(CameraWatch)

    def screen_allowed(self):
        return bool(Quartz.CGPreflightScreenCaptureAccess())

    def enable_login(self):
        service = SMAppService.mainAppService()
        if service.status() != SMAppServiceStatusEnabled:
            service.registerAndReturnError_(None)
        if service.status() != SMAppServiceStatusEnabled:
            raise ValueError("Allow Hourglass in System Settings → General → Login Items, then start again.")

    def label(self):
        app = self.workspace.frontmostApplication()
        name = (app.localizedName() if app else None) or "Unidentified app"
        idle = Quartz.CGEventSourceSecondsSinceLastEventType(
            Quartz.kCGEventSourceStateCombinedSessionState, Quartz.kCGAnyInputEventType)
        return ("No input for 5+ min · " if idle >= 300 else "") + name

    def close(self):
        for center, token in self.observers:
            center.removeObserver_(token)
