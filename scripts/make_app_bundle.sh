#!/bin/bash
# Build dist/Dibur.app — a thin launcher bundle around this clone's venv.
#
# Why a bundle: macOS permissions (Microphone / Accessibility) stick to the
# hosting app's identity. The bundle gives Dibur a stable identity, and
# autostart is a plain "Open at Login" item.
#
# The main executable must be a real Mach-O binary — macOS refuses to launch a
# bundle whose executable is a shell script (error -10669) — so a tiny C stub
# exec()s the venv Python. LSUIElement keeps Dibur out of the Dock (menu-bar
# app); the runtime also re-asserts this, since exec() loses the plist value.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"

APP="$ROOT/dist/Dibur.app"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>            <string>Dibur</string>
    <key>CFBundleDisplayName</key>     <string>דיבור</string>
    <key>CFBundleIdentifier</key>      <string>com.yakirnagar.dibur</string>
    <key>CFBundleVersion</key>         <string>1.0</string>
    <key>CFBundleShortVersionString</key> <string>1.0</string>
    <key>CFBundlePackageType</key>     <string>APPL</string>
    <key>CFBundleExecutable</key>      <string>Dibur</string>
    <key>LSUIElement</key>             <true/>
    <key>NSMicrophoneUsageDescription</key>
    <string>דיבור מקליט את קולך כדי לתמלל אותו — הכול נשאר במחשב שלך.</string>
</dict>
</plist>
PLIST

STUB_SRC="$(mktemp -d)/launcher.c"
cat > "$STUB_SRC" <<STUB
#include <unistd.h>
#include <stdio.h>
int main(void) {
    const char *interpreter = "$ROOT/.venv/bin/python";
    const char *entry = "$ROOT/app/main.py";
    execl(interpreter, interpreter, entry, (char *)0);
    perror("execl");
    return 1;
}
STUB
clang -O2 -o "$APP/Contents/MacOS/Dibur" "$STUB_SRC"

# Ad-hoc signature: keeps permission grants stable across rebuilds.
codesign --force --deep --sign - "$APP" 2>/dev/null || true

echo "Built: $APP"
echo
echo "Install:  cp -R '$APP' /Applications/"
echo "First run: grant Microphone when asked; add Dibur under"
echo "  System Settings -> Privacy & Security -> Accessibility"
echo "Autostart: System Settings -> General -> Login Items -> + -> Dibur"
