#!/bin/sh
set -eu
cd "$(dirname "$0")"
case "${1-}" in
  ios) project=HourglassiPhone; family=1 ;;
  ipados) project=HourglassiPad; family=2 ;;
  *) echo 'Usage: mobile/build.sh ios|ipados [simulator|archive]' >&2; exit 2 ;;
esac
platform=$1
mode=${2:-simulator}
case "$mode" in
  simulator|archive) ;;
  *) echo 'Choose simulator or archive.' >&2; exit 2 ;;
esac
xcodegen generate --spec "$platform.yml"
out="../dist/$platform"
derived="../build/$platform/$mode"
mkdir -p "$out"
set -- -project "$project.xcodeproj" -scheme "$project" -derivedDataPath "$derived"
if [ "$mode" = archive ]; then
  : "${HG_TEAM:?Set HG_TEAM to your Apple development team}"
  : "${HG_APP_ID:?Set HG_APP_ID to your registered app bundle identifier}"
  xcodebuild "$@" -configuration Release -destination 'generic/platform=iOS' \
    -archivePath "$out/$project.xcarchive" DEVELOPMENT_TEAM="$HG_TEAM" HG_BASE_ID="$HG_APP_ID" archive
  app="$out/$project.xcarchive/Products/Applications/Hourglass.app"
else
  xcodebuild "$@" -configuration Debug -destination 'generic/platform=iOS Simulator' CODE_SIGNING_ALLOWED=NO build
  app="$derived/Build/Products/Debug-iphonesimulator/Hourglass.app"
fi
python3 ../scripts/check_apple_product.py "$app" "$family"
if [ "$mode" = simulator ]; then
  ditto -c -k --keepParent "$app" "$out/$project-Simulator.zip"
fi
