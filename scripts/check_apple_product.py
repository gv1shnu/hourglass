"""Check the actual app and embedded broadcast extension before publishing a build."""
import argparse
import plistlib
from pathlib import Path


def info(bundle):
    with (bundle / "Info.plist").open("rb") as handle:
        return plistlib.load(handle)


def verify(app, family):
    extensions = list((app / "PlugIns").glob("*.appex"))
    if len(extensions) != 1:
        raise ValueError("Expected exactly one embedded broadcast extension")
    host, extension = info(app), info(extensions[0])
    for target in (host, extension):
        if target["UIDeviceFamily"] != [family]:
            raise ValueError(f"Incorrect device family in {target['CFBundleIdentifier']}")
    if extension["CFBundleIdentifier"] != host["CFBundleIdentifier"] + ".broadcast":
        raise ValueError("Broadcast extension identifier does not match the picker")
    group = "group." + host["CFBundleIdentifier"]
    if any(target.get("HourglassGroup") != group for target in (host, extension)):
        raise ValueError("App Group configuration mismatch")
    if extension["NSExtension"]["NSExtensionPointIdentifier"] != "com.apple.broadcast-services-upload":
        raise ValueError("Incorrect broadcast extension point")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("app", type=Path)
    parser.add_argument("family", choices=[1, 2], type=int)
    args = parser.parse_args()
    verify(args.app, args.family)
