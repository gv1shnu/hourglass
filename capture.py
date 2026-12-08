import base64
import time
from datetime import datetime

from PySide6.QtCore import QObject, QTimer, QBuffer, QIODevice, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QCamera, QMediaDevices, QMediaCaptureSession, QScreenCapture, QVideoSink


class Burst(QObject):
    """Capture selected sources independently. The camera always yields on uncertainty."""
    def __init__(self, owner, token, sources):
        super().__init__(owner)
        self.owner, self.token, self.sources = owner, token, tuple(sources)
        self.devices, self.sessions, self.frames = {}, {}, {}
        self.finished = False
        self.camera_skip = None
        self.screen_skipped = False
        self.watch = self.camera_device = None
        self.camera_started = 0.0
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(lambda: self.source_error("Screen"))
        self.camera_timer = QTimer(self)
        self.camera_timer.setInterval(100)
        self.camera_timer.timeout.connect(self.poll_camera)

    def start(self):
        if not self.owner.monitor.valid(self.token):
            return self.fail("Capture conditions changed.")
        self.timeout.start(7000)
        if "Screen" in self.sources:
            try:
                if self.owner.host.screen_allowed():
                    self.open_source("Screen")
                else:
                    self.source_error("Screen")
            except Exception:
                self.source_error("Screen")
        if "Camera" not in self.sources or self.finished:
            return
        if self.owner.camera_reserved:
            return self.skip_camera("reserved")
        if not self.owner.camera_permitted():
            return self.skip_camera("permission")
        try:
            self.camera_device = QMediaDevices.defaultVideoInput()
            if self.camera_device.isNull():
                return self.skip_camera("unavailable")
            device_id = bytes(self.camera_device.id()).decode("utf8")
            if not device_id:
                return self.skip_camera("unknown")
            self.watch = self.owner.host.camera_watch(device_id)
            self.camera_started = time.monotonic()
            self.camera_timer.start()
            self.poll_camera()
        except Exception:
            self.skip_camera("unknown")

    def poll_camera(self):
        if self.finished or self.camera_skip or "Camera" in self.frames:
            return
        if not self.owner.monitor.valid(self.token):
            return self.fail("Capture conditions changed.")
        if self.owner.camera_reserved:
            return self.skip_camera("reserved")
        try:
            state = self.watch.state()
            elapsed = time.monotonic() - self.camera_started
            if state == "waiting" and elapsed < 0.8:
                return
            if state != "free":
                return self.skip_camera("in_use" if state == "in_use" else "unknown")
            if elapsed >= 3:
                return self.skip_camera("timeout")
            if "Camera" not in self.devices:
                self.open_source("Camera")
        except Exception:
            self.skip_camera("unavailable")

    def open_source(self, kind):
        session = QMediaCaptureSession(self)
        self.sessions[kind] = session
        sink = QVideoSink(session)
        session.setVideoSink(sink)
        if kind == "Camera":
            source = QCamera(self.camera_device, session)
            session.setCamera(source)
        else:
            screen = QGuiApplication.primaryScreen()
            if screen is None:
                return self.source_error("Screen")
            source = QScreenCapture(session)
            source.setScreen(screen)
            session.setScreenCapture(source)
        self.devices[kind] = source
        sink.videoFrameChanged.connect(lambda frame: self.receive(kind, frame), Qt.ConnectionType.QueuedConnection)
        source.errorOccurred.connect(lambda *_: self.source_error(kind), Qt.ConnectionType.QueuedConnection)
        if not self.owner.monitor.valid(self.token):
            return self.fail("Capture conditions changed.")
        if kind == "Camera":
            if self.owner.camera_reserved:
                return self.skip_camera("reserved")
            state = self.watch.state()
            if state != "free":
                return self.skip_camera("in_use" if state == "in_use" else "unknown")
        source.start()

    def source_error(self, kind):
        if self.finished or kind in self.frames or (kind == "Camera" and self.camera_skip) or (kind == "Screen" and self.screen_skipped):
            return
        if kind == "Camera":
            self.skip_camera("unavailable")
        else:
            if "Screen" not in self.sources:
                return
            self.screen_skipped = True
            source = self.devices.pop("Screen", None)
            if source is not None:
                source.stop()
            self.maybe_complete()

    def release_camera(self):
        self.camera_timer.stop()
        source = self.devices.pop("Camera", None)
        session = self.sessions.pop("Camera", None)
        if source is not None:
            source.stop()
        if session is not None:
            session.setCamera(None)
            session.deleteLater()
        if self.watch is not None:
            self.watch.close()
            self.watch = None
        self.camera_device = None

    def skip_camera(self, reason):
        if self.finished or "Camera" not in self.sources:
            return
        self.camera_skip = reason
        self.frames.pop("Camera", None)
        self.release_camera()
        self.maybe_complete()

    def maybe_complete(self):
        if len(self.frames) + int(self.camera_skip is not None) + int(self.screen_skipped) == len(self.sources):
            try:
                self.owner.complete(self)
            except Exception:
                self.fail("Encrypted write failed or the session changed.")

    def receive(self, kind, frame):
        if self.finished or kind in self.frames or (kind == "Camera" and self.camera_skip) or (kind == "Screen" and self.screen_skipped):
            return
        try:
            if not self.owner.monitor.valid(self.token):
                return self.fail("Interrupted frame discarded.")
            if kind == "Camera":
                self.poll_camera()
                if self.finished or self.camera_skip:
                    return
            if not frame.isValid():
                return
            image = frame.toImage()
            if image.isNull():
                return
            stamp = datetime.now().astimezone().isoformat()
            if kind == "Camera":
                self.release_camera()
            else:
                self.devices[kind].stop()
            buffer = QBuffer()
            if not buffer.open(QIODevice.OpenModeFlag.WriteOnly) or not image.save(buffer, "PNG"):
                raise ValueError("Unable to encode an evidence image.")
            self.frames[kind] = {"time": stamp, "png": base64.b64encode(bytes(buffer.data())).decode("ascii")}
            self.maybe_complete()
        except Exception:
            self.source_error(kind)

    def fail(self, reason):
        if not self.finished:
            if not self.owner.monitor.eligible() or not self.owner.monitor.recent():
                self.owner.interrupted(reason)
            else:
                self.owner.retry_later(reason)

    def cancel(self):
        self.finished = True
        self.timeout.stop()
        self.release_camera()
        for source in self.devices.values():
            source.stop()
        self.frames.clear()
        self.deleteLater()
