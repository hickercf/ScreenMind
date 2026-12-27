#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(pwd)"
ART_DIR="$ROOT_DIR/emulator-artifacts"
mkdir -p "$ART_DIR/device-screenshots"

adb wait-for-device
adb reverse tcp:8765 tcp:8765

# Suppress Android system ANR/error dialogs (e.g. "Pixel Launcher isn't responding") that steal window focus in CI.
adb shell settings put global hide_error_dialogs 1 || true
adb shell settings put secure anr_show_background 0 || true
adb shell settings put global window_animation_scale 0 || true
adb shell settings put global transition_animation_scale 0 || true
adb shell settings put global animator_duration_scale 0 || true
sleep 4
adb shell am broadcast -a android.intent.action.CLOSE_SYSTEM_DIALOGS >/dev/null 2>&1 || true

APK_PATH="$(find "$ROOT_DIR/downloaded-apks" -name 'app-debug.apk' | head -n 1)"
if [[ -z "$APK_PATH" || ! -f "$APK_PATH" ]]; then
  echo "ERROR: app-debug.apk not found under $ROOT_DIR/downloaded-apks"
  find "$ROOT_DIR/downloaded-apks" -maxdepth 4 -ls || true
  exit 1
fi

echo "Installing APK: $APK_PATH"
adb install -r "$APK_PATH"
adb logcat -c

# Phase 1: Fresh app launch & UI walkthrough screenshots (Light + Dark modes)
echo "=== Phase 1: Fresh Launch & UI Walkthrough ==="
adb shell am start -W -n cn.weiguang.app/.MainActivity
sleep 5

python3 - "$ART_DIR" <<'PYEOF' || true
import re, subprocess, sys, time, xml.etree.ElementTree as ET
from pathlib import Path

out_dir = Path(sys.argv[1])

def adb(*args):
    return subprocess.run(["adb", *args], capture_output=True, text=True)

def dump_root():
    adb("shell", "uiautomator", "dump", "/sdcard/uidump.xml")
    res = adb("shell", "cat", "/sdcard/uidump.xml")
    if res.returncode != 0 or not res.stdout.strip().startswith("<"):
        return None
    try:
        return ET.fromstring(res.stdout.strip())
    except ET.ParseError:
        return None

def tap_node(node, wait_s=3.0):
    bounds = node.attrib.get("bounds", "")
    m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds)
    if not m:
        return False
    x1, y1, x2, y2 = map(int, m.groups())
    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
    label = (node.attrib.get("text") or node.attrib.get("content-desc") or "").strip()
    print(f"Tapping '{label}' at ({cx}, {cy})")
    adb("shell", "input", "tap", str(cx), str(cy))
    time.sleep(wait_s)
    return True

def dismiss_anr_if_present():
    root = dump_root()
    if root is None:
        return False
    nodes = list(root.iter("node"))
    if any("isn't responding" in (n.attrib.get("text") or "") for n in nodes):
        print("Detected system ANR dialog; dismissing via 'Close app'")
        for n in nodes:
            if (n.attrib.get("text") or "").strip() in ("Close app", "Wait", "OK"):
                tap_node(n, wait_s=2.0)
                adb("shell", "am", "start", "-W", "-n", "cn.weiguang.app/.MainActivity")
                time.sleep(3.0)
                return True
    return False

def snap(name):
    res = subprocess.run(["adb", "exec-out", "screencap", "-p"], capture_output=True)
    if res.returncode == 0 and res.stdout:
        (out_dir / name).write_bytes(res.stdout)
        print(f"Captured {name} ({len(res.stdout)} bytes)")

def find_and_tap(labels, wait_s=3.0, retries=3):
    for attempt in range(retries):
        dismiss_anr_if_present()
        root = dump_root()
        if root is not None:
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
                    if matched and tap_node(node, wait_s=wait_s):
                        return True
        time.sleep(2.0)
    return False

dismiss_anr_if_present()
snap("01-launch.png")

if find_and_tap(["先离线使用"], wait_s=4.0, retries=4):
    snap("02-offline-home.png")
    if find_and_tap(["线索"], wait_s=3.0):
        snap("03-offline-clues.png")
    if find_and_tap(["Cloud"], wait_s=3.0):
        snap("04-offline-cloud.png")
    if find_and_tap(["我的"], wait_s=3.0):
        snap("05-offline-profile.png")
        # Scroll down past PrivacyShieldCard so theme chips ('深色') are visible, then capture Night Sakura mode
        adb("shell", "input", "swipe", "540", "1700", "540", "650", "300")
        time.sleep(1.5)
        if find_and_tap(["深色"], wait_s=3.0, retries=2):
            snap("06-offline-profile-dark.png")
            if find_and_tap(["首页"], wait_s=3.0):
                snap("07-offline-home-dark.png")
else:
    print("Walkthrough: '先离线使用' button not visible after retries")
PYEOF

# Phase 2: Connected instrumented UI tests against local mock backend
# Uninstall the Job-1 APK first because Job 2 uses a fresh runner debug.keystore;
# otherwise connectedDebugAndroidTest fails with INSTALL_FAILED_UPDATE_INCOMPATIBLE.
echo "=== Phase 2: Connected Instrumented UI Tests ==="
adb shell am broadcast -a android.intent.action.CLOSE_SYSTEM_DIALOGS >/dev/null 2>&1 || true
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

# Phase 3: Always collect in-test screenshots (if still present) and logcat before emulator shuts down
echo "=== Phase 3: Collecting Screenshots & Logcat (TEST_RC=$TEST_RC) ==="
for sub in screenshots window-theme workspace-screens; do
  mkdir -p "$ART_DIR/device-screenshots/$sub"
  adb pull "/storage/emulated/0/Android/data/cn.weiguang.app/files/$sub/." "$ART_DIR/device-screenshots/$sub/" >/dev/null 2>&1 || \
    adb pull "/sdcard/Android/data/cn.weiguang.app/files/$sub/." "$ART_DIR/device-screenshots/$sub/" >/dev/null 2>&1 || true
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
