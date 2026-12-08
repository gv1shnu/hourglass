import plistlib
import tempfile
import unittest
from pathlib import Path

from scripts.check_apple_product import verify


class AppleProductTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = Path(temp.name) / "Hourglass.app"
        self.ext = self.app / "PlugIns" / "HourglassBroadcast.appex"
        self.ext.mkdir(parents=True)

    def product(self, family):
        host = {"CFBundleIdentifier": "local.test", "UIDeviceFamily": [family],
                "HourglassGroup": "group.local.test"}
        ext = dict(host, CFBundleIdentifier="local.test.broadcast",
                   NSExtension={"NSExtensionPointIdentifier": "com.apple.broadcast-services-upload"})
        for target, data in ((self.app, host), (self.ext, ext)):
            (target / "Info.plist").write_bytes(plistlib.dumps(data))
        return ext

    def test_both_families_build_separately(self):
        for family in (1, 2):
            self.product(family)
            verify(self.app, family)
            with self.assertRaisesRegex(ValueError, "device family"):
                verify(self.app, 3-family)

    def test_extension_cannot_use_other_journal(self):
        ext = self.product(2)
        ext["HourglassGroup"] = "group.other"
        (self.ext / "Info.plist").write_bytes(plistlib.dumps(ext))
        with self.assertRaisesRegex(ValueError, "Group"):
            verify(self.app, 2)
