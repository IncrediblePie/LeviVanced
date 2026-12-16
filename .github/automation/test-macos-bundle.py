#!/usr/bin/env python3
"""Install a DMG into a temporary directory and smoke-test its actual payload."""

import argparse
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile
import time


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=90, **kwargs).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dmg", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="levivanced-macos-smoke-") as scratch:
        root = Path(scratch)
        mount = root / "mounted"
        run("hdiutil", "attach", str(args.dmg.resolve()), "-mountpoint", str(mount), "-readonly", "-nobrowse")
        try:
            run("ditto", str(mount / "LeviLauncher.app"), str(root / "LeviLauncher.app"))
            if not (mount / "Applications").is_symlink():
                raise ValueError("DMG is missing its drag-to-Applications link")
        finally:
            run("hdiutil", "detach", str(mount))
        app = root / "LeviLauncher.app"
        binary = app / "Contents/MacOS/LeviLauncher"
        run("codesign", "--verify", "--deep", "--strict", str(app))
        arch = run("lipo", "-archs", str(binary)).strip()
        if arch != "arm64":
            raise ValueError(f"Unexpected macOS architecture: {arch}")
        info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
        if info["LSMinimumSystemVersion"] != "14.6":
            raise ValueError("Unexpected minimum macOS version")
        env = dict(os.environ, APPDATA=str(root / "roaming"), LOCALAPPDATA=str(root / "local"), CI="true")
        version = json.loads(run(str(binary), "version", "--json", env=env))
        if info["CFBundleShortVersionString"] not in json.dumps(version):
            raise ValueError("Bundle version differs from its executable")
        if version.get("repo") != "https://github.com/IncrediblePie/LeviVanced":
            raise ValueError("Packaged executable is not the fork build")
        json.loads(run(str(binary), "instance", "list", "--json", env=env))
        help_text = run(str(binary), "help", env=env)
        if "install" not in help_text or "self-update" not in help_text:
            raise ValueError("CLI help is incomplete")
        print(f"DMG install, signature, arm64 payload, version, instance listing and CLI help passed: {version}")

        # Requiring a WebKit navigation event detects an unusable/blank GUI,
        # rather than merely checking that its process survives for a while.
        log_file = root / "gui.log"
        with log_file.open("w", encoding="utf-8") as output:
            proc = subprocess.Popen([str(binary), "--debug"], env=env, stdout=output, stderr=output)
            try:
                deadline = time.monotonic() + 45
                loaded = False
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        raise ValueError(f"GUI exited early ({proc.returncode}): {log_file.read_text()}")
                    if "[startup] main webview loaded" in log_file.read_text(encoding="utf-8", errors="replace"):
                        loaded = True
                        break
                    time.sleep(0.5)
                if not loaded:
                    raise ValueError(f"GUI did not load its webview: {log_file.read_text()}")
                time.sleep(3)
                if proc.poll() is not None:
                    raise ValueError("GUI exited after initial navigation")
                print("GUI loaded its main WebKit view and remained running")
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=10)
                reports = Path("bin/macos-smoke")
                reports.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(log_file, reports / "gui.log")
                (reports / "version.json").write_text(json.dumps(version, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
