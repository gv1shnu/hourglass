"""Exercise the production capture callbacks with deterministic Qt devices and OS reports."""
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch


def load_capture():
    class Object:
        def __init__(self, parent):
            pass
        def deleteLater(self):
            pass

    modules = {name: MagicMock() for name in (
        "PySide6", "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtMultimedia")}
    modules["PySide6.QtCore"].QObject = Object
    spec = importlib.util.spec_from_file_location("capture_under_test",
                                                 Path(__file__).resolve().parents[1]/"capture.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module


class CameraPriorityTests(unittest.TestCase):
    def setUp(self):
        self.capture = load_capture()
        self.owner = MagicMock()
        self.owner.camera_reserved = False
        self.owner.camera_permitted.return_value = True
        self.owner.monitor.valid.return_value = True
        self.owner.monitor.eligible.return_value = True
        self.owner.monitor.recent.return_value = True
        self.device = self.capture.QMediaDevices.defaultVideoInput.return_value
        self.device.isNull.return_value = False
        self.device.id.return_value = b"camera-1"
        self.watch = self.owner.host.camera_watch.return_value
        self.watch.state.return_value = "free"
        self.frame = MagicMock()
        self.frame.toImage.return_value.isNull.return_value = False
        self.frame.toImage.return_value.width.return_value = 320
        self.results = []
        def complete(burst):
            self.results.append((set(burst.frames), burst.camera_skip))
            burst.cancel()
        self.owner.complete.side_effect = complete

    def burst(self, *sources):
        burst = self.capture.Burst(self.owner, 1, sources)
        burst.start()
        return burst

    def test_busy_then_free_at_next_scheduled_sample(self):
        self.watch.state.return_value = "in_use"
        b = self.burst("Screen","Camera")
        self.capture.QCamera.assert_not_called()
        b.receive("Screen", self.frame)
        self.assertEqual(self.results, [({"Screen"}, "in_use")])
        self.watch.state.return_value = "free"
        b = self.burst("Screen","Camera")
        b.receive("Camera", self.frame)
        b.receive("Screen", self.frame)
        self.assertEqual(self.results[-1], ({"Screen","Camera"}, None))
        self.owner.lock.assert_not_called()

    def test_full_frame_saved_as_png_without_resizing(self):
        self.frame.toImage.return_value.width.return_value = 3840
        b = self.burst("Screen")
        b.receive("Screen", self.frame)
        img = self.frame.toImage.return_value
        img.scaledToWidth.assert_not_called()
        self.assertEqual(img.save.call_args.args[1:], ("PNG",))

    def test_interview_mode_never_enumerates_devices(self):
        self.owner.camera_reserved = True
        self.burst("Camera")
        self.capture.QMediaDevices.defaultVideoInput.assert_not_called()
        self.owner.host.camera_watch.assert_not_called()
        self.capture.QCamera.assert_not_called()
        self.capture.QScreenCapture.assert_not_called()
        self.assertEqual(self.results, [(set(), "reserved")])

    def test_contender_while_warming_up_releases_and_skips_late_frame(self):
        b = self.burst("Screen","Camera")
        camera = self.capture.QCamera.return_value
        camera.start.assert_called_once()
        self.watch.state.return_value = "in_use"
        b.poll_camera()
        camera.stop.assert_called_once()
        b.receive("Camera", self.frame)
        b.receive("Screen", self.frame)
        self.assertEqual(self.results, [({"Screen"}, "in_use")])

    def test_interview_mode_drops_pending_camera_image(self):
        b = self.burst("Screen","Camera")
        b.receive("Camera", self.frame)
        self.assertIn("Camera", b.frames)
        b.skip_camera("reserved")
        b.receive("Screen", self.frame)
        self.assertEqual(self.results, [({"Screen"}, "reserved")])

    def test_denial_and_disconnection_do_not_enable_screen(self):
        self.owner.camera_permitted.return_value = False
        self.burst("Camera")
        self.owner.camera_permitted.return_value = True
        self.device.isNull.return_value = True
        self.burst("Camera")
        self.capture.QCamera.assert_not_called()
        self.capture.QScreenCapture.assert_not_called()
        self.assertEqual(self.results, [(set(),"permission"),(set(),"unavailable")])

    def test_unknown_status_or_failed_observer(self):
        self.watch.state.return_value = "unknown"
        self.burst("Camera")
        self.owner.host.camera_watch.side_effect = OSError()
        self.burst("Camera")
        self.capture.QCamera.assert_not_called()
        self.assertEqual(self.results, [(set(),"unknown"),(set(),"unknown")])

    def test_timeout_and_driver_error_keep_screen(self):
        b = self.burst("Screen","Camera")
        b.camera_started -= 4
        b.poll_camera()
        b.receive("Screen",self.frame)
        b = self.burst("Screen","Camera")
        b.source_error("Camera")
        b.receive("Screen",self.frame)
        self.assertEqual(self.results, [({"Screen"},"timeout"),({"Screen"},"unavailable")])
        self.owner.lock.assert_not_called()

    def test_both_sources_skipped_still_completes(self):
        self.owner.host.screen_allowed.return_value = False
        self.watch.state.return_value = "in_use"
        burst = self.burst("Screen", "Camera")
        self.assertTrue(burst.screen_skipped)
        self.assertEqual(self.results, [(set(), "in_use")])
        self.capture.QScreenCapture.assert_not_called()
        self.owner.lock.assert_not_called()

    def test_screen_error_then_next_sample_recovers(self):
        burst = self.burst("Screen")
        burst.source_error("Screen")
        burst.receive("Screen", self.frame)
        next_burst = self.burst("Screen")
        next_burst.receive("Screen", self.frame)
        self.assertEqual(self.results, [(set(), None), ({"Screen"}, None)])

    def test_session_lock_still_overrides_fallback(self):
        b = self.burst("Screen","Camera")
        self.owner.monitor.valid.return_value = False
        self.owner.monitor.eligible.return_value = False
        b.poll_camera()
        self.owner.interrupted.assert_called_once()
        self.assertEqual(self.results, [])
