import os
import sys
sys.dont_write_bytecode = True
os.environ["QT_MEDIA_BACKEND"] = "ffmpeg"
os.environ["QT_LOGGING_RULES"] = "*.debug=false"
if sys.platform == "darwin":
    os.umask(0o077)

import base64
import time
from datetime import datetime

from cryptography.exceptions import InvalidTag
from PySide6.QtCore import Qt, QTimer, QCameraPermission, QLockFile
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QLineEdit, QCheckBox, QListWidget, QComboBox, QStackedWidget,
    QSystemTrayIcon, QMenu, QMessageBox, QScrollArea)
from vault import CADENCE, BATTERY_CADENCE, CaptureWriter, Vault, describe
from review import period_rows, overview
from monitor import Monitor
from capture import Burst
from camera_policy import REASONS

if sys.platform == "darwin":
    from mac_host import Host, sandboxed
elif sys.platform == "win32":
    from win_host import Host, sandboxed
else:
    raise SystemExit("Hourglass requires a macOS or Windows desktop.")


def icon(live=False):
    surface = QPixmap(48, 48)
    surface.fill(Qt.GlobalColor.transparent)
    pen = QPainter(surface)
    pen.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen.setPen(Qt.PenStyle.NoPen)
    pen.setBrush(QColor("#cf443e" if live else "#285864"))
    pen.drawEllipse(3, 3, 42, 42)
    pen.setBrush(QColor("white"))
    pen.drawRect(16, 15, 5, 18)
    pen.drawRect(27, 15, 5, 18)
    pen.end()
    return QIcon(surface)


def label(text=""):
    item = QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setWordWrap(True)
    return item


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Hourglass")
        self.setWindowIcon(icon())
        self.resize(790, 680)
        self.vault = self.burst = self.host = self.filelock = None
        self.rows, self.all_rows = [], []
        self.writer = None
        self.armed = 0
        self.camera_reserved = False
        self.epoch = 0
        self.last_check = None
        self.status = label("Capture is off.")
        self.status.setObjectName("status")
        self.pages = QStackedWidget()
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.addWidget(self.status)
        layout.addWidget(self.pages)
        self.setCentralWidget(root)

        login = QWidget()
        form = QVBoxLayout(login)
        self.title = label("Unlock journal")
        self.title.setObjectName("title")
        form.addWidget(self.title)
        self.password, self.confirm = QLineEdit(), QLineEdit()
        for field, hint in [(self.password, "Passphrase"), (self.confirm, "Confirm new passphrase")]:
            field.setPlaceholderText(hint)
            field.setEchoMode(QLineEdit.EchoMode.Password)
            field.setMaxLength(1024)
            form.addWidget(field)
            field.returnPressed.connect(self.unlock)
        self.unlock_btn = QPushButton("Unlock")
        self.unlock_btn.clicked.connect(self.unlock)
        form.addWidget(self.unlock_btn)
        form.addStretch()
        self.pages.addWidget(login)

        journal = QWidget()
        pane = QVBoxLayout(journal)
        controls = QHBoxLayout()
        self.screen, self.camera = QCheckBox("Primary screen"), QCheckBox("Camera")
        self.screen.setChecked(True)
        controls.addWidget(self.screen)
        controls.addWidget(self.camera)
        start = QPushButton("Enable automatic sampling")
        start.clicked.connect(self.request_start)
        controls.addWidget(start)
        pause = QPushButton("Finish review")
        pause.clicked.connect(self.finish_review)
        controls.addWidget(pause)
        stop = QPushButton("Pause sampling")
        stop.clicked.connect(self.pause_capture)
        controls.addWidget(stop)
        pane.addLayout(controls)
        self.interview_box = QCheckBox("Interview mode · keep the camera free")
        self.interview_box.toggled.connect(self.set_interview_mode)
        pane.addWidget(self.interview_box)
        pane.addWidget(label("Automatic sampling resumes after sign-in and unlock. Use the tray menu to pause it."))
        filters = QHBoxLayout()
        self.period = QComboBox()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by app name")
        filters.addWidget(self.period)
        filters.addWidget(self.search, 1)
        pane.addLayout(filters)
        self.totals = label()
        pane.addWidget(self.totals)
        pane.addWidget(label("Hourly journal"))
        self.hours = QComboBox()
        pane.addWidget(self.hours)
        self.summary = label()
        pane.addWidget(self.summary)
        self.samples = QListWidget()
        self.samples.setMaximumHeight(130)
        pane.addWidget(self.samples)
        self.images = [label(), label()]
        self.actual_size = QCheckBox("View at full resolution")
        self.actual_size.toggled.connect(lambda _: self.show_sample(self.samples.currentRow()))
        pane.addWidget(self.actual_size)
        scroll = QScrollArea()
        gallery = QWidget()
        column = QVBoxLayout(gallery)
        self.captions = []
        for pic in self.images:
            caption = label()
            self.captions.append(caption)
            column.addWidget(caption)
            column.addWidget(pic)
        column.addStretch()
        scroll.setWidget(gallery)
        scroll.setWidgetResizable(True)
        pane.addWidget(scroll, 1)
        self.pages.addWidget(journal)
        self.period.currentIndexChanged.connect(self.filter_history)
        self.search.textChanged.connect(self.filter_history)
        self.hours.currentIndexChanged.connect(self.show_hour)
        self.samples.currentRowChanged.connect(self.show_sample)
        self.tray = QSystemTrayIcon(icon(), self)
        menu = QMenu(self)
        menu.addAction("Review my time…", self.open_journal)
        self.interview_action = menu.addAction("Interview mode · keep the camera free")
        self.interview_action.setCheckable(True)
        self.interview_action.toggled.connect(self.set_interview_mode)
        menu.addAction("Pause until I enable sampling again", self.pause_capture)
        menu.addAction("Quit until next launch", QApplication.instance().quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.tray_clicked)
        self.has_tray = QSystemTrayIcon.isSystemTrayAvailable()
        if self.has_tray:
            self.tray.show()
        self.guard = QTimer(self)
        self.guard.setInterval(4000)
        self.guard.timeout.connect(self.check_session)
        self.cadence = QTimer(self)
        self.cadence.setSingleShot(True)
        self.cadence.timeout.connect(self.begin)
        self.first = QTimer(self)
        self.first.setSingleShot(True)
        self.first.timeout.connect(self.begin)
        self.wait_session = QTimer(self)
        self.wait_session.setInterval(5000)
        self.wait_session.timeout.connect(self.try_resume)
        self.host = Host(self, self.interrupted)
        self.monitor = Monitor(self.host)
        self.host.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.filelock = QLockFile(str(self.host.path.parent / "session.lock"))
        self.filelock.setStaleLockTime(0)
        if not self.filelock.tryLock(0):
            raise RuntimeError("The journal is already open in another process.")
        self.armed = CaptureWriter.settings(self.host.path)
        self.camera_reserved = CaptureWriter.camera_reservation(self.host.path)
        self.sync_interview_controls()
        self.lock("Capture is off.")
        self.screen.setChecked(bool(self.armed & 1) if self.armed else True)
        self.camera.setChecked(bool(self.armed & 2))

    def sync_interview_controls(self):
        for control in (self.interview_action, self.interview_box):
            control.blockSignals(True)
            control.setChecked(self.camera_reserved)
            control.setEnabled(self.host.path.exists())
            control.blockSignals(False)

    def set_interview_mode(self, enabled):
        # Stop a pending camera before any potentially blocking preference write.
        self.camera_reserved = True
        if enabled and self.burst:
            self.burst.skip_camera("reserved")
        try:
            CaptureWriter.camera_reservation(self.host.path, enabled)
            self.camera_reserved = enabled
        except Exception:
            self.status.setText("Camera reserved this session. Could not save the preference.")
            self.tray.setToolTip(self.status.text())
        self.sync_interview_controls()

    @staticmethod
    def camera_permitted():
        return QApplication.instance().checkPermission(QCameraPermission()) == Qt.PermissionStatus.Granted

    def initial_display(self):
        if self.armed:
            self.wait_session.start(5000)
            self.try_resume()
            if self.monitor.running or self.wait_session.isActive():
                if not self.has_tray:
                    self.showMinimized()
                return
        self.show()

    def interrupted(self, reason):
        self.lock(reason)
        if self.armed:
            self.wait_session.start(5000)

    def retry_later(self, reason):
        self.lock(reason + " Retrying in one minute.")
        if self.armed:
            self.wait_session.start(60000)

    def finish_review(self):
        self.lock("Journal locked.")
        if self.armed:
            self.wait_session.start(5000)
            self.try_resume()

    def pause_capture(self):
        self.armed = 0
        self.lock("Sampling paused until you explicitly enable it.")
        try:
            CaptureWriter.pause(self.host.path)
        except Exception:
            self.status.setText("Paused this session. Could not save pause for the next login.")
            self.tray.setToolTip(self.status.text())
            self.showNormal()

    def tray_clicked(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.open_journal()

    def open_journal(self):
        self.lock("Capture paused for review. Enter your passphrase.")
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def clear_journal(self):
        self.all_rows.clear()
        self.rows.clear()
        self.period.clear()
        self.search.clear()
        self.totals.clear()
        self.hours.clear()
        self.samples.clear()
        self.summary.clear()
        for widget in self.images + self.captions:
            widget.clear()

    def lock(self, message):
        self.epoch += 1
        if hasattr(self, "monitor"):
            self.monitor.stop()
        self.wait_session.stop()
        self.first.stop()
        self.cadence.stop()
        self.guard.stop()
        if self.burst:
            self.burst.cancel()
            self.burst = None
        if self.writer:
            self.writer.close()
            self.writer = None
        if self.vault:
            self.vault.close()
            self.vault = None
        self.password.clear()
        self.confirm.clear()
        self.clear_journal()
        self.pages.setCurrentIndex(0)
        self.tray.setIcon(icon())
        self.tray.setToolTip("Hourglass · " + message)
        self.setWindowTitle("Hourglass · capture off")
        self.status.setText(message)
        creating = bool(self.host and not self.host.path.exists())
        self.confirm.setVisible(creating)
        self.title.setText("Create encrypted journal" if creating else "Unlock journal")
        self.unlock_btn.setText("Create journal" if creating else "Unlock")

    def unlock(self):
        if self.vault or not self.host:
            return
        creating = not self.host.path.exists()
        secret = self.password.text()
        confirm = self.confirm.text()
        self.password.clear()
        self.confirm.clear()
        try:
            if not self.host.interactive():
                raise ValueError("Unlock the local session and turn on its display.")
            if creating and secret != confirm:
                raise ValueError("The two passphrases differ.")
            self.vault = Vault(self.host.path, secret, create=creating)
            self.sync_interview_controls()
            if not self.host.interactive():
                return self.lock("Session changed during unlock.")
            self.status.setText("Preparing your hourly journal…")
            self.last_check = time.time()
            self.guard.start()
            self.load_history(self.epoch)
        except InvalidTag:
            self.lock("Incorrect passphrase or damaged vault.")
        except ValueError as error:
            self.lock(str(error))
        except Exception:
            self.lock("Unable to open the encrypted journal. Check free space and vault integrity.")

    def load_history(self, epoch):
        if epoch != self.epoch or not self.vault:
            return
        try:
            if not self.host.interactive():
                return self.interrupted("Session interrupted.")
            if self.vault.index_batch():
                QTimer.singleShot(0, lambda: self.load_history(epoch))
                return
            self.all_rows = self.vault.hours()
            days = sorted({h["hour"][:10] for h in self.all_rows}, reverse=True)
            self.period.blockSignals(True)
            self.period.clear()
            self.period.addItems(["Today", "Last 7 days", "All dates"] + days)
            self.period.setCurrentIndex(0 if not days or days[0] == datetime.now().date().isoformat() else 2)
            self.period.blockSignals(False)
            self.filter_history()
            if self.vault:
                self.pages.setCurrentIndex(1)
                self.status.setText("Reviewing your time · capture paused")
        except Exception:
            self.lock("Could not authenticate the journal or prepare its summaries.")

    def filter_history(self, *_):
        if not self.vault or not self.period.currentText():
            return
        self.rows = period_rows(self.all_rows, self.period.currentText(), self.search.text())
        self.totals.setText(overview(self.rows))
        self.hours.blockSignals(True)
        self.hours.clear()
        self.hours.addItems([datetime.fromisoformat(h["hour"]).strftime("%a %d %b %Y · %H:%M %z") for h in self.rows])
        self.hours.blockSignals(False)
        self.show_hour(self.hours.currentIndex())

    def show_hour(self, index):
        self.samples.clear()
        if not 0 <= index < len(self.rows):
            self.summary.setText("No observations match this view.")
            self.show_sample(-1)
            return
        hour = self.rows[index]
        start = datetime.fromisoformat(hour["hour"]).timestamp()
        elapsed = min(3600, max(0, time.time() - start))
        inferred = hour["covered"]
        gap = max(0, elapsed - inferred) / 60
        self.summary.setText(describe(hour) + f"\n{gap:.1f} minutes without a time estimate.")
        for _, stamp, app in hour["evidence"]:
            self.samples.addItem(datetime.fromisoformat(stamp).strftime("%H:%M:%S") + "    " + app)
        if self.samples.count():
            self.samples.setCurrentRow(0)

    def show_sample(self, index):
        for widget in self.images + self.captions:
            widget.clear()
        if index < 0 or not self.vault:
            return
        try:
            entry = self.rows[self.hours.currentIndex()]["evidence"][index]
            sample = self.vault.evidence(entry[0])
            reason = sample.get("camera_skip")
            if reason:
                self.captions[len(sample["images"])].setText("Camera skipped · " + REASONS[reason])
            if sample.get("screen_skipped"):
                self.captions[len(sample["images"]) + int(bool(reason))].setText("Screen skipped · display or permission unavailable")
            for pos, (kind, frame) in enumerate(sample["images"].items()):
                pix = QPixmap()
                codec = "png" if "png" in frame else "jpeg"
                if not pix.loadFromData(base64.b64decode(frame[codec], validate=True), codec.upper()):
                    raise ValueError("Damaged evidence")
                self.captions[pos].setText(kind + " · " + datetime.fromisoformat(frame["time"]).strftime("%H:%M:%S %z"))
                self.images[pos].setPixmap(pix if self.actual_size.isChecked() else pix.scaledToWidth(min(pix.width(), 640),
                                             Qt.TransformationMode.SmoothTransformation))
        except Exception:
            self.lock("Evidence could not be authenticated or decoded.")

    def request_start(self):
        if not self.vault:
            return
        self.sources = [name for name, box in [("Screen", self.screen), ("Camera", self.camera)] if box.isChecked()]
        if not self.sources:
            return self.status.setText("Select a source to begin.")
        if not self.monitor.eligible():
            return self.status.setText("Unlock the local display to begin.")
        if "Screen" in self.sources and not self.host.screen_consent():
            return self.status.setText("Allow screen recording in system settings, then reopen Hourglass.")
        permission = QCameraPermission()
        app = QApplication.instance()
        if "Camera" in self.sources and not self.camera_reserved and app.checkPermission(permission) == Qt.PermissionStatus.Undetermined:
            epoch = self.epoch
            app.requestPermission(permission, self, lambda *_: self.start_if_allowed(epoch))
        else:
            self.start_if_allowed(self.epoch)

    def start_if_allowed(self, epoch):
        if epoch != self.epoch or not self.vault or self.monitor.running:
            return
        try:
            self.host.enable_login()
            self.vault.enable(self.sources)
            self.armed = CaptureWriter.settings(self.host.path)
        except Exception as error:
            self.status.setText(f"Could not enable automatic sampling. {error}")
            return
        self.finish_review()

    def try_resume(self):
        if not self.armed or self.vault or self.monitor.running or not self.monitor.eligible():
            return
        try:
            self.writer = CaptureWriter(self.host.path)
            self.sources = self.writer.sources
            self.monitor.start()
        except Exception:
            return self.retry_later("Unable to resume recording.")
        self.wait_session.stop()
        self.setWindowTitle("Hourglass · sampling")
        self.tray.setToolTip("Hourglass · sampling · click to review")
        self.tray.setIcon(icon(True))
        if self.has_tray and sys.platform == "darwin":
            self.hide()
        else:
            self.showMinimized()
        self.first.start(1800)
        self.last_check = time.time()
        self.guard.start()

    def begin(self):
        if not self.monitor.running:
            return
        try:
            token = self.monitor.begin()
            self.sample_label = self.host.label()
            self.burst = Burst(self, token, self.sources)
            self.burst.start()
        except Exception:
            if not self.monitor.eligible() or not self.monitor.recent():
                self.interrupted("Waiting for the active session.")
            else:
                self.retry_later("Sample interrupted.")

    def complete(self, burst):
        if self.burst is not burst:
            return
        self.monitor.commit(burst.token, self.writer, self.sample_label, burst.frames, burst.camera_skip, burst.screen_skipped)
        burst.cancel()
        self.burst = None
        try:
            plugged_in = self.host.ac()
        except Exception:
            plugged_in = False
        self.writer.cadence = CADENCE if plugged_in else BATTERY_CADENCE
        self.cadence.start(1000 * self.writer.cadence)
        self.tray.setToolTip(f"Hourglass · sampling every {self.writer.cadence//60} min · click to review")

    def check_session(self):
        now = time.time()
        try:
            if (self.last_check is None or not 0 <= now - self.last_check < 18 or
                not self.host.interactive() or (self.monitor.running and not self.monitor.recent())):
                self.interrupted("Waiting for an active local session.")
            elif self.monitor.running:
                self.monitor.heartbeat()
        except Exception:
            self.interrupted("Session state unavailable. Capture paused.")
        self.last_check = now

    def changeEvent(self, event):
        from PySide6.QtCore import QEvent
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and getattr(self, "monitor", None):
            if self.isMinimized() and self.vault:
                self.finish_review()
            elif not self.isMinimized() and self.monitor.running:
                self.lock("Capture stopped. Unlock to review.")

    def showEvent(self, event):
        super().showEvent(event)
        if getattr(self, "monitor", None) and self.monitor.running and not self.isMinimized():
            self.lock("Capture stopped. Unlock to review.")

    def closeEvent(self, event):
        if self.armed:
            event.ignore()
            if self.has_tray:
                self.hide()
            else:
                self.showMinimized()
            self.finish_review()
        else:
            self.lock("Journal closed.")
            event.accept()
            QApplication.instance().quit()

    def shutdown(self):
        self.lock("Capture stopped.")
        self.host.close()
        self.tray.hide()
        if self.filelock:
            self.filelock.unlock()


def main():
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Hourglass")
    app.setOrganizationName("HourglassLocal")
    app.setQuitOnLastWindowClosed(False)
    if not sandboxed():
        QMessageBox.critical(None, "Hourglass", "Open the sandboxed app built by the included platform script.")
        return 1
    app.setStyleSheet("QLabel#title { font-size: 24px; font-weight: 600; } "
                      "QLabel#status { font-weight: 600; } QPushButton { padding: 5px 12px; }")
    try:
        window = Window()
    except Exception as error:
        QMessageBox.critical(None, "Hourglass cannot start", str(error))
        return 1
    app.aboutToQuit.connect(window.shutdown)
    window.initial_display()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
