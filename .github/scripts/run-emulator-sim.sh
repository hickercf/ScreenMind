#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(pwd)"
ART_DIR="$ROOT_DIR/emulator-artifacts"
mkdir -p "$ART_DIR/device-screenshots"

adb wait-for-device
adb reverse tcp:8765 tcp:8765

APK_PATH="$(find "$ROOT_DIR/downloaded-apks" -name 'app-debug.apk' | head -n 1)"
if [[ -z "$APK_PATH" || ! -f "$APK_PATH" ]]; then
  echo "ERROR: app-debug.apk not found under $ROOT_DIR/downloaded-apks"
  find "$ROOT_DIR/downloaded-apks" -maxdepth 4 -ls || true
  exit 1
fi

echo "Installing APK: $APK_PATH"
adb install -r "$APK_PATH"
adb logcat -c

# Phase 1: Fresh app launch & UI walkthrough screenshots
echo "=== Phase 1: Fresh Launch & UI Walkthrough ==="
adb shell am start -W -n cn.weiguang.app/.MainActivity
sleep 5
adb exec-out screencap -p > "$ART_DIR/01-launch.png"
echo "Captured 01-launch.png"

python3 - "$ART_DIR" <<'PYEOF' || true
import re, subprocess, sys, time, xml.etree.ElementTree as ET
from pathlib import Path

out_dir = Path(sys.argv[1])

def adb(*args):
    return subprocess.run(["adb", *args], capture_output=True, text=True)

def snap(name):
    res = subprocess.run(["adb", "exec-out", "screencap", "-p"], capture_output=True)
    if res.returncode == 0 and res.stdout:
        (out_dir / name).write_bytes(res.stdout)
        print(f"Captured {name} ({len(res.stdout)} bytes)")

def find_and_tap(labels, wait_s=3.0):
    adb("shell", "uiautomator", "dump", "/sdcard/uidump.xml")
    res = adb("shell", "cat", "/sdcard/uidump.xml")
    if res.returncode != 0 or not res.stdout.strip().startswith("<"):
        return False
    try:
        root = ET.fromstring(res.stdout.strip())
    except ET.ParseError:
        return False
    # Prefer exact label match (e.g. bottom-nav tab '线索') before substring match
    nodes = list(root.iter("node"))
    for exact in (True, False):
        for node in nodes:
            text = (node.attrib.get("text") or "").strip()
            desc = (node.attrib.get("content-desc") or "").strip()
            matched = (
                any(lbl == text or lbl == desc for lbl in labels)
                if exact
                else any(lbl in text or lbl in desc for lbl in labels)
            )
            if matched:
                bounds = node.attrib.get("bounds", "")
                m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds)
                if m:
                    x1, y1, x2, y2 = map(int, m.groups())
                    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
                    print(f"Tapping '{text or desc}' (exact={exact}) at ({cx}, {cy})")
                    adb("shell", "input", "tap", str(cx), str(cy))
                    time.sleep(wait_s)
                    return True
    return False

if find_and_tap(["先离线使用"], wait_s=4.0):
    snap("02-offline-home.png")
    if find_and_tap(["线索"], wait_s=3.0):
        snap("03-offline-clues.png")
    if find_and_tap(["Cloud"], wait_s=3.0):
        snap("04-offline-cloud.png")
    if find_and_tap(["我的"], wait_s=3.0):
        snap("05-offline-profile.png")
else:
    print("Walkthrough: '先离线使用' button not visible on initial screen")
PYEOF

# Phase 2: Connected instrumented UI tests against local mock backend
# Uninstall the Job-1 APK first because Job 2 uses a fresh runner debug.keystore;
# otherwise connectedDebugAndroidTest fails with INSTALL_FAILED_UPDATE_INCOMPATIBLE.
echo "=== Phase 2: Connected Instrumented UI Tests ==="
adb uninstall cn.weiguang.app || true
adb uninstall cn.weiguang.app.test || true
adb reverse tcp:8765 tcp:8765
adb logcat -c
chmod +x "$ROOT_DIR/Mobile Client/gradlew"

set +e
(
  cd "$ROOT_DIR/Mobile Client"
  ./gradlew :app:connectedDebugAndroidTest \
    -Pandroid.testInstrumentationRunnerArguments.class=cn.weiguang.app.DeviceFlowTest,cn.weiguang.app.AgentFlowTest,cn.weiguang.app.WindowThemeTest,cn.weiguang.app.WorkspaceSurfaceTest \
    --stacktrace
)
TEST_RC=$?
set -e

# Phase 3: Always collect in-test screenshots and logcat before emulator shuts down
echo "=== Phase 3: Collecting Screenshots & Logcat (TEST_RC=$TEST_RC) ==="
adb shell ls -la /storage/emulated/0/Android/data/cn.weiguang.app/files/ || true
for sub in screenshots window-theme workspace-screens; do
  mkdir -p "$ART_DIR/device-screenshots/$sub"
  adb pull "/storage/emulated/0/Android/data/cn.weiguang.app/files/$sub/." "$ART_DIR/device-screenshots/$sub/" || \
    adb pull "/sdcard/Android/data/cn.weiguang.app/files/$sub/." "$ART_DIR/device-screenshots/$sub/" || true
  rmdir "$ART_DIR/device-screenshots/$sub" 2>/dev/null || true
done
adb logcat -d -s AndroidRuntime:E > "$ART_DIR/logcat-fatal.txt" || true
adb logcat -d "*:E" > "$ART_DIR/logcat-errors.txt" || true

echo "=== Captured PNG Screenshots ==="
find "$ART_DIR" -name '*.png' -ls || true
echo "=== AndroidRuntime:E Logcat ==="
cat "$ART_DIR/logcat-fatal.txt" || true

if grep -q "FATAL EXCEPTION" "$ART_DIR/logcat-fatal.txt"; then
  echo "ERROR: Detected FATAL EXCEPTION in AndroidRuntime logcat!"
  exit 1
fi

exit "$TEST_RC"
