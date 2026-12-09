import os
import plistlib
import sqlite3
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

from cryptography.exceptions import InvalidTag
from monitor import Monitor
from vault import BATTERY_CADENCE, CaptureWriter, Vault, allocation, describe, unseal
from review import period_rows, overview

ROOT = Path(__file__).resolve().parents[1]
WHEN = datetime.fromisoformat("2026-12-05T12:58:00+05:30")
PASS = "a long test passphrase"
IMAGES = {"Screen": {"time": WHEN.isoformat(), "jpeg": "synthetic-screen-evidence"},
          "Camera": {"time": WHEN.isoformat(), "jpeg": "synthetic-camera-evidence"}}


class VaultTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "journal.sqlite"
        self.v = Vault(self.path, PASS, create=True)
        self.addCleanup(self.v.close)

    def add(self, d=0, label="Editor"):
        self.v.record(WHEN + timedelta(seconds=d), 100+d, label, IMAGES)

    def test_reopen_and_password(self):
        self.add()
        with self.assertRaises(InvalidTag):
            Vault(self.path, "another passphrase")
        v2 = Vault(self.path, PASS)
        try:
            ref = v2.hours()[0]["evidence"][0][0]
            self.assertEqual(v2.evidence(ref)["images"], IMAGES)
        finally:
            v2.close()

    def test_nested_encryption_and_no_plaintext(self):
        self.add()
        idx, payload = self.v.db.execute("SELECT id,payload FROM evidence").fetchone()
        raw = self.path.read_bytes()
        for clear in (PASS, "Editor", WHEN.isoformat(), "synthetic-camera-evidence", "synthetic-screen-evidence"):
            self.assertNotIn(clear.encode(), raw)
        inside = unseal(self.v.keys[1], payload, b"oe"+idx)
        self.assertNotIn(b"synthetic-screen-evidence", inside)
        self.assertIn(b"synthetic-screen-evidence", unseal(self.v.keys[0], inside, b"ie"+idx))
        self.assertNotEqual(self.v.keys[0], self.v.keys[1])

    def test_tamper_detection(self):
        self.add()
        idx, blob = self.v.db.execute("SELECT id,payload FROM evidence").fetchone()
        self.v.db.execute("UPDATE evidence SET payload=?", (blob[:-1]+bytes([blob[-1]^1]),))
        with self.assertRaises(InvalidTag):
            self.v.evidence(idx.hex())

    def test_payload_bound_to_row(self):
        self.add()
        self.add(300)
        (one, blob), (two, _) = self.v.db.execute("SELECT id,payload FROM evidence")
        self.v.db.execute("UPDATE evidence SET payload=? WHERE id=?", (blob, two))
        with self.assertRaises(InvalidTag):
            self.v.evidence(two.hex())

    def test_hour_split_and_reference(self):
        self.add()
        self.add(300, "Browser")
        later, earlier = self.v.hours()
        self.assertEqual(earlier["estimated_seconds"], {"Editor": 120})
        self.assertEqual(later["estimated_seconds"], {"Editor": 180})
        self.assertIn("Browser", describe(later))
        self.assertEqual(self.v.evidence(later["evidence"][0][0])["app"], "Browser")

    def test_hour_and_evidence_rollback_together(self):
        self.add()
        self.v.db.execute("CREATE TRIGGER deny_hours BEFORE INSERT ON hours BEGIN SELECT RAISE(ABORT,'disk fault'); END")
        with self.assertRaises(sqlite3.DatabaseError):
            self.add(300)
        self.assertEqual(self.v.db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0], 1)
        self.assertEqual(len(self.v.hours()), 1)
        self.assertEqual(self.v.previous[0], WHEN)

    def test_create_cannot_overwrite(self):
        with self.assertRaises(FileExistsError):
            Vault(self.path, PASS, create=True)
        self.add()

    def test_sqlite_full_preserves_existing_evidence(self):
        self.add()
        pages = self.v.db.execute("PRAGMA page_count").fetchone()[0]
        self.v.db.execute(f"PRAGMA max_page_count={pages}")
        with self.assertRaises(sqlite3.OperationalError) as error:
            self.v.record(WHEN, 200, "Editor", {"Screen":{"png":"A"*1000000}})
        self.assertEqual(error.exception.sqlite_errorcode, sqlite3.SQLITE_FULL)
        self.assertEqual(len(self.v.hours()[0]["evidence"]), 1)


class RecordingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/"journal.sqlite"
        with_vault = Vault(self.path, PASS, create=True)
        with_vault.enable(["Camera","Screen"])
        with_vault.close()
        self.w = CaptureWriter(self.path)
        self.addCleanup(self.w.close)

    def test_record_after_relaunch_without_password(self):
        self.w.cadence = BATTERY_CADENCE
        self.w.record(WHEN, 100, "Editor", IMAGES)
        self.w.record(WHEN+timedelta(minutes=10), 700, "Browser", IMAGES)
        self.assertNotIn(b"synthetic-camera-evidence", self.path.read_bytes())
        with self.assertRaises(InvalidTag):
            Vault(self.path, "wrong password")
        v = Vault(self.path, PASS)
        self.addCleanup(v.close)
        self.assertEqual(v.index_batch(1), 1)
        self.assertEqual(v.index_batch(1), 1)
        self.assertEqual(v.index_batch(), 0)
        after, before = v.hours()
        self.assertEqual(after["estimated_seconds"], {"Editor":480})
        self.assertEqual(before["estimated_seconds"], {"Editor":120})
        self.assertEqual(v.evidence(before["evidence"][0][0])["images"], IMAGES)

    def test_no_gap_after_restart(self):
        self.w.record(WHEN, 100, "Editor", IMAGES)
        other = CaptureWriter(self.path)
        try:
            other.record(WHEN+timedelta(minutes=5), 400, "Browser", IMAGES)
        finally:
            other.close()
        v = Vault(self.path, PASS)
        self.addCleanup(v.close)
        v.index_batch()
        self.assertTrue(all(not h["estimated_seconds"] for h in v.hours()))

    def test_partial_evidence_has_encrypted_reason_and_screen(self):
        self.w.record(WHEN, 1, "Editor", {"Screen":IMAGES["Screen"]}, camera_skip="in_use")
        v = Vault(self.path, PASS)
        self.addCleanup(v.close)
        self.assertEqual(v.index_batch(), 1)
        sample = v.evidence(v.hours()[0]["evidence"][0][0])
        self.assertEqual(sample["camera_skip"], "in_use")
        self.assertEqual(sample["images"], {"Screen":IMAGES["Screen"]})
        self.assertNotIn(b"in_use", self.path.read_bytes())

    def test_camera_only_fallback_and_reservation_persist(self):
        v = Vault(self.path,PASS)
        self.addCleanup(v.close)
        v.enable(["Camera"])
        self.assertFalse(CaptureWriter.camera_reservation(self.path))
        CaptureWriter.camera_reservation(self.path, True)
        w = CaptureWriter(self.path)
        self.addCleanup(w.close)
        self.assertTrue(CaptureWriter.camera_reservation(self.path))
        w.record(WHEN, 100, "Editor", {}, camera_skip="reserved")
        w.record(WHEN+timedelta(minutes=5), 400, "Editor", {}, camera_skip="reserved")
        v.index_batch()
        self.assertEqual(sum(sum(h["estimated_seconds"].values()) for h in v.hours()), 300)
        sample = v.evidence(v.hours()[0]["evidence"][0][0])
        self.assertEqual(sample["images"], {})
        self.assertEqual(sample["camera_skip"], "reserved")
        with self.assertRaises(ValueError):
            w.record(WHEN, 401, "Editor", {"Screen":IMAGES["Screen"]}, camera_skip="reserved")

    def test_persistent_pause(self):
        CaptureWriter.pause(self.path)
        self.assertEqual(CaptureWriter.settings(self.path), 0)
        with self.assertRaises(ValueError):
            CaptureWriter(self.path)
        with self.assertRaises(ValueError):
            self.w.record(WHEN, 5, "Editor", IMAGES)

    def test_incomplete_sample(self):
        with self.assertRaises(ValueError):
            self.w.record(WHEN, 5, "Editor", {"Screen":IMAGES["Screen"]})
        self.assertEqual(self.w.db.execute("SELECT count(*) FROM sealed").fetchone()[0], 0)

    def test_index_failure_is_atomic(self):
        self.w.record(WHEN, 10, "Editor", IMAGES)
        v = Vault(self.path, PASS)
        self.addCleanup(v.close)
        v.db.execute("CREATE TRIGGER deny_merge BEFORE DELETE ON pending BEGIN SELECT RAISE(ABORT,'temporary failure'); END")
        with self.assertRaises(sqlite3.DatabaseError):
            v.index_batch()
        self.assertFalse(v.hours())
        v.db.execute("DROP TRIGGER deny_merge")
        self.assertEqual(v.index_batch(), 1)
        self.assertEqual(len(v.hours()[0]["evidence"]), 1)

    def test_old_journal_upgrade(self):
        v = Vault(self.path, PASS)
        v.record(WHEN, 1, "Existing entry", IMAGES)
        for name in ("recording","sealed","pending"):
            v.db.execute("DROP TABLE "+name)
        v.close()
        self.assertEqual(CaptureWriter.settings(self.path), 0)
        v = Vault(self.path, PASS)
        self.addCleanup(v.close)
        self.assertEqual(v.evidence(v.hours()[0]["evidence"][0][0])["app"], "Existing entry")
        self.assertEqual(CaptureWriter.settings(self.path), 0)

    def test_tampered_sealed_evidence(self):
        self.w.record(WHEN, 5, "Editor", IMAGES)
        v = Vault(self.path, PASS)
        self.addCleanup(v.close)
        v.index_batch()
        idx = v.hours()[0]["evidence"][0][0]
        v.db.execute("UPDATE sealed SET payload=zeroblob(length(payload))")
        with self.assertRaises(InvalidTag):
            v.evidence(idx)


class ReviewTests(unittest.TestCase):
    def test_search_and_coverage(self):
        hour = {"hour":WHEN.isoformat(), "estimated_seconds":{"Editor":300, "Browser":60},
                "evidence":[["1","when","Editor"], ["2","when","Browser"]]}
        previous = dict(hour, hour=(WHEN-timedelta(days=3)).isoformat())
        older = dict(hour, hour=(WHEN-timedelta(days=7)).isoformat())
        rows = [hour, previous, older]
        result = period_rows(rows, "Last 7 days", "eDI", WHEN.date())
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["covered"], 360)
        self.assertEqual(result[0]["evidence"][0][0], "1")
        self.assertIn("10 estimated min", overview(result))
        self.assertEqual(len(period_rows(rows,"Today",today=WHEN.date())),1)
        self.assertEqual(len(period_rows(rows,older["hour"][:10])),1)
        self.assertEqual(period_rows(rows,"All dates","missing"),[])


class TimeTests(unittest.TestCase):
    def test_sleep_and_restarts_not_charged(self):
        prev = (WHEN, 40, "Editor")
        self.assertEqual(allocation(prev, WHEN+timedelta(hours=2), 7240), [])
        self.assertEqual(allocation(None, WHEN, 42), [])
        self.assertEqual(allocation(prev, WHEN+timedelta(minutes=5), 42), [])
        self.assertEqual(allocation(prev, WHEN-timedelta(seconds=2), 42), [])

    def test_timezone_change_has_no_inferred_minutes(self):
        when = datetime.fromisoformat("2026-11-01T01:58:00-04:00")
        later = datetime.fromisoformat("2026-11-01T01:03:00-05:00")
        self.assertEqual(allocation((when, 1, "Editor"), later, 301), [])


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.host, self.clock, self.wall = Mock(), Mock(return_value=10), Mock(return_value=1_765_000_000)  # realistic epoch; Windows astimezone() rejects near-1970 times
        self.host.ac.return_value = self.host.interactive.return_value = True
        self.m = Monitor(self.host, self.clock, self.wall)
        self.m.start()
        self.token = self.m.begin()
        self.vault = Mock()

    def denied(self):
        with self.assertRaises(ValueError):
            self.m.commit(self.token, self.vault, "Editor", IMAGES)
        self.vault.record.assert_not_called()

    def test_screen_locks_mid_frame(self):
        self.host.interactive.return_value = False
        self.denied()

    def test_late_camera_result_after_resume(self):
        self.m.stop()
        self.m.start()
        self.m.begin()
        self.denied()

    def test_ac_removed_during_capture(self):
        self.host.ac.return_value = False
        self.m.commit(self.token, self.vault, "Editor", IMAGES)
        self.vault.record.assert_called_once()

    def test_unavailable_os_state_fails_closed(self):
        self.host.interactive.side_effect = OSError()
        self.denied()

    def test_deadline(self):
        self.clock.return_value += 8
        self.wall.return_value += 8
        self.denied()

    def test_sleep_clock_discontinuity(self):
        self.wall.return_value += 30
        self.denied()

    def test_fresh_commit_only_once(self):
        self.m.commit(self.token, self.vault, "Editor", IMAGES)
        with self.assertRaises(ValueError):
            self.m.commit(self.token, self.vault, "Editor", IMAGES)
        self.vault.record.assert_called_once()

    def test_overdue_timer_after_resume_cannot_start_new_capture(self):
        self.m.stop()
        self.m.start()
        self.wall.return_value += 50
        with self.assertRaises(ValueError):
            self.m.begin()

    def test_start_on_battery(self):
        self.host.ac.return_value = False
        self.m.start()
        self.assertTrue(self.m.running)


class PackageTests(unittest.TestCase):
    def test_windows_isolation(self):
        manifest = ET.parse(ROOT / "packaging/AppxManifest.xml")
        application = manifest.find(".//{*}Application")
        self.assertEqual(application.get("{http://schemas.microsoft.com/appx/manifest/uap/windows10/10}TrustLevel"), "appContainer")
        caps = manifest.find(".//{*}Capabilities")
        self.assertEqual([cap.get("Name") for cap in caps], ["webcam"])

    def test_mac_isolation(self):
        with open(ROOT / "packaging/Hourglass.entitlements", "rb") as f:
            self.assertEqual(plistlib.load(f), {"com.apple.security.app-sandbox": True,
                                                "com.apple.security.device.camera": True})
