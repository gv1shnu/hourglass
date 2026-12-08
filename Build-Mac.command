#!/bin/sh
set -eu
cd "$(dirname "$0")"
[ "$(uname -s)" = Darwin ] || { echo 'Run on macOS.'; exit 1; }
arch=$(uname -m)
work="build/macos-$arch"
output="dist/macos-$arch"
python3.12 -m venv "$work/env"
PY="$work/env/bin/python"
"$PY" -m pip --disable-pip-version-check install --no-index --find-links wheels --only-binary=:all: -r requirements.txt
"$PY" -m unittest discover -s tests -v
"$PY" -m PyInstaller --noconfirm --clean --distpath "$output" --workpath "$work/pyinstaller" --specpath "$work" --onedir --windowed --name Hourglass --osx-bundle-identifier local.hourglass.journal --exclude-module win_host main.py
app="$output/Hourglass.app"
plist="$app/Contents/Info.plist"
/usr/libexec/PlistBuddy -c 'Add :NSCameraUsageDescription string Hourglass takes one camera still per sample when you select Camera.' "$plist" || /usr/libexec/PlistBuddy -c 'Set :NSCameraUsageDescription Hourglass takes one camera still per sample when you select Camera.' "$plist"
/usr/bin/codesign --force --sign - --entitlements packaging/Hourglass.entitlements "$app"
/usr/bin/codesign --verify --deep --strict "$app"
echo "Built $app. Open this bundle to create your journal."
