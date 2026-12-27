#!/bin/bash
# Builds "dist/Study Helper.app" and dist/StudyHelper.dmg (not notarized).
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/python -m pip install -q -r requirements.txt -r requirements-build.txt

mkdir -p build/icon.iconset
QT_QPA_PLATFORM=offscreen .venv/bin/python assets/make_icon.py build/icon.png
for size in 16 32 128 256 512; do
  sips -z $size $size build/icon.png --out build/icon.iconset/icon_${size}x${size}.png >/dev/null
  double=$((size * 2))
  sips -z $double $double build/icon.png --out build/icon.iconset/icon_${size}x${size}@2x.png >/dev/null
done
iconutil -c icns build/icon.iconset -o build/icon.icns

.venv/bin/pyinstaller --noconfirm study_helper.spec

stage=$(mktemp -d)
cp -R "dist/Study Helper.app" "$stage/"
ln -s /Applications "$stage/Applications"
hdiutil create -quiet -volname "Study Helper" -srcfolder "$stage" -ov -format UDZO dist/StudyHelper.dmg
rm -rf "$stage"
echo "Done: dist/StudyHelper.dmg"
