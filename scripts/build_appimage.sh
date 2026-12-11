#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

VERSION="${VERSION:-1.1.2}"
APPDIR="$ROOT/build/AppDir"
PYINSTALLER_DIR="$ROOT/dist/fotobuch-studio"
APPIMAGE="$ROOT/dist/Fotobuch-Studio-${VERSION}-x86_64.AppImage"
TOOL="$ROOT/desktop/tools/appimagetool"

if [ ! -x "$TOOL" ]; then
  echo "appimagetool fehlt: $TOOL" >&2
  echo "Lade es mit: mkdir -p desktop/tools && curl -L -o desktop/tools/appimagetool https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage && chmod +x desktop/tools/appimagetool" >&2
  exit 1
fi

echo "== Frontend bauen =="
(cd frontend && pnpm build)

echo "== PyInstaller-Bundle bauen =="
.venv/bin/pyinstaller --noconfirm --clean desktop/fotobuch-studio.spec

if [ ! -x "$PYINSTALLER_DIR/fotobuch-studio" ]; then
  echo "PyInstaller-Ausgabe fehlt: $PYINSTALLER_DIR/fotobuch-studio" >&2
  exit 1
fi

echo "== AppDir zusammensetzen =="
rm -rf "$APPDIR"
mkdir -p \
  "$APPDIR/usr/lib/fotobuch-studio" \
  "$APPDIR/usr/bin" \
  "$APPDIR/usr/share/applications" \
  "$APPDIR/usr/share/icons/hicolor/256x256/apps"

cp -a "$PYINSTALLER_DIR/." "$APPDIR/usr/lib/fotobuch-studio/"
ln -s ../lib/fotobuch-studio/fotobuch-studio "$APPDIR/usr/bin/fotobuch-studio"

cp desktop/AppRun "$APPDIR/AppRun"
chmod +x "$APPDIR/AppRun"
cp desktop/fotobuch-studio.desktop "$APPDIR/fotobuch-studio.desktop"
cp desktop/fotobuch-studio.desktop "$APPDIR/usr/share/applications/fotobuch-studio.desktop"

magick -background none desktop/fotobuch-studio.svg -resize 256x256 -depth 8 "$APPDIR/fotobuch-studio.png"
cp "$APPDIR/fotobuch-studio.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/fotobuch-studio.png"
ln -sf fotobuch-studio.png "$APPDIR/.DirIcon"

echo "== AppImage bauen =="
rm -f "$APPIMAGE"
ARCH=x86_64 "$TOOL" --no-appstream "$APPDIR" "$APPIMAGE"
chmod +x "$APPIMAGE"

echo
echo "Fertig: $APPIMAGE"
ls -lh "$APPIMAGE"
