#!/bin/bash
# Сборка ProfileHub.app и ProfileHub.dmg в папку dist/
set -euo pipefail
cd "$(dirname "$0")"
# PY и DMG_NAME можно задать снаружи (так делает сборка на GitHub)
PY="${PY:-.venv/bin/python}"
DMG_NAME="${DMG_NAME:-ProfileHub.dmg}"
[ -x "$PY" ] || command -v "$PY" >/dev/null || { /opt/homebrew/bin/python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt; }
$PY -m pytest -q tests/test_core.py
rm -rf build dist ProfileHub.spec
$PY -m PyInstaller --noconfirm --windowed --name ProfileHub \
  --icon app/resources/icon.icns \
  --add-data "app/resources:app/resources" \
  --osx-bundle-identifier com.profilehub.app \
  --exclude-module tkinter \
  main.py
# Русская локализация системных меню и версия
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $($PY -c 'from app.config import APP_VERSION;print(APP_VERSION)')" dist/ProfileHub.app/Contents/Info.plist
/usr/libexec/PlistBuddy -c "Add :CFBundleDevelopmentRegion string ru" dist/ProfileHub.app/Contents/Info.plist 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :LSMinimumSystemVersion string 12.0" dist/ProfileHub.app/Contents/Info.plist 2>/dev/null || true
codesign --force --deep --sign - dist/ProfileHub.app   # локальная подпись, без сертификата Apple
# DMG с ярлыком «Программы»
STAGE=$(mktemp -d)
cp -R dist/ProfileHub.app "$STAGE/"
ln -s /Applications "$STAGE/Программы"
hdiutil create -volname ProfileHub -srcfolder "$STAGE" -ov -format UDZO "dist/$DMG_NAME" >/dev/null
rm -rf "$STAGE" dist/ProfileHub build ProfileHub.spec
echo "Готово: dist/ProfileHub.app и dist/$DMG_NAME"
