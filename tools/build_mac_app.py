#!/usr/bin/env python3
"""OPTIONAL: build 'Telesto Research.app', a small Mac window around the same local app (tools/pod_app.py).

What it is: a Dock app that starts the pod's app server in the background, shows it in its own window
(not a browser tab), and stops the server when you quit. Same pages, same files, same rules: nothing new
can trade, and the server still only listens on 127.0.0.1.
Thin on purpose: the .app holds no copy of the pod. It runs tools/pod_app.py from your pod folder
(~/Documents/pod), so `git pull` updates what you see; rebuild only when assets/mac/TelestoApp.swift changes
(the changelog says so). If the app is already running from Terminal (./pod), the window shows that one instead
of starting a second server. The server's messages go to runs/mac_app.log.
Needs: Apple's free Command Line Tools (for `swiftc`; you have them if git works). Without `swiftc` it builds a
plain launcher instead: the same app icon, but the pages open in your browser.
Output: "Telesto Research.app" in the pod folder (gitignored). Drag it to the Dock, or use --applications to
put a copy in ~/Applications too. Re-run after moving the pod.
You never need it: `./pod` (or double-clicking Pod.command) does the same in your browser.

Usage:
    python3 tools/build_mac_app.py [--applications]     (or ./pod mac)
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

POD = Path(__file__).resolve().parent.parent


def build_icns(png: Path, out_icns: Path) -> bool:
    if not png.exists() or not shutil.which("sips") or not shutil.which("iconutil"):
        return False
    try:
        with tempfile.TemporaryDirectory() as tmp:
            iset = Path(tmp) / "AppIcon.iconset"
            iset.mkdir()
            for px, name in ((16, "icon_16x16.png"), (32, "icon_16x16@2x.png"),
                             (32, "icon_32x32.png"), (64, "icon_32x32@2x.png"),
                             (128, "icon_128x128.png"), (256, "icon_128x128@2x.png"),
                             (256, "icon_256x256.png"), (512, "icon_256x256@2x.png"),
                             (512, "icon_512x512.png"), (1024, "icon_512x512@2x.png")):
                subprocess.run(["sips", "-s", "format", "png", "-z", str(px), str(px), str(png), "--out", str(iset / name)],
                               check=True, capture_output=True)
            subprocess.run(["iconutil", "-c", "icns", str(iset), "-o", str(out_icns)],
                           check=True, capture_output=True)
        return True
    except subprocess.SubprocessError:
        return False


def info_plist(pod: Path, has_icon: bool, executable: str = "TelestoResearch") -> str:
    icon_xml = "  <key>CFBundleIconFile</key><string>AppIcon</string>\n" if has_icon else ""
    root = str(pod.resolve()).replace("&", "&amp;").replace("<", "&lt;")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0"><dict>\n'
        '  <key>CFBundleName</key><string>Telesto Research</string>\n'
        '  <key>CFBundleIdentifier</key><string>local.telesto.research</string>\n'
        f'  <key>CFBundleExecutable</key><string>{executable}</string>\n'
        '  <key>CFBundlePackageType</key><string>APPL</string>\n'
        '  <key>CFBundleShortVersionString</key><string>1.1</string>\n'
        '  <key>LSMinimumSystemVersion</key><string>13.0</string>\n'
        '  <key>NSHighResolutionCapable</key><true/>\n'
        # the window loads http://127.0.0.1 only: allow plain http to this computer and nothing else
        '  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>\n'
        f'{icon_xml}'
        f'  <key>PodRoot</key><string>{root}</string>\n'
        '</dict></plist>\n'
    )


def launcher_script(pod: Path) -> str:
    """Used when swiftc is missing: start the same app server from the pod folder and open it in the browser."""
    root = str(pod.resolve()).replace("'", "'\\''")
    return ("#!/bin/bash\n"
            "# Telesto Research launcher (no Swift compiler on this Mac): runs the app from the pod folder.\n"
            f"cd '{root}' || exit 1\n"
            'export PATH="$HOME/.local/bin:$HOME/.claude/local:$HOME/.npm-global/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"\n'
            "PY=/usr/bin/python3\n"
            "[ -x .venv/bin/python ] && PY=.venv/bin/python\n"
            "if curl -s -m 1 http://127.0.0.1:8765/api/stamp >/dev/null; then open http://127.0.0.1:8765/; exit 0; fi\n"
            "mkdir -p runs\n"
            'exec "$PY" tools/pod_cli.py app >> runs/mac_app.log 2>&1\n')


def build(pod: Path = POD, applications: bool = False) -> Path:
    if sys.platform != "darwin":
        raise SystemExit("This builds a Mac app, so it only runs on a Mac. Use ./pod instead.")
    swiftc = shutil.which("swiftc")
    src = pod / "assets" / "mac" / "TelestoApp.swift"
    app = pod / "Telesto Research.app"
    contents = app / "Contents"
    macos = contents / "MacOS"
    res = contents / "Resources"
    if app.exists():
        shutil.rmtree(app)
    macos.mkdir(parents=True)
    res.mkdir(parents=True)

    has_icon = build_icns(pod / "assets" / "brand" / "mark.png", res / "AppIcon.icns")
    if not swiftc:
        exe = macos / "TelestoLauncher"
        exe.write_text(launcher_script(pod), encoding="utf-8")
        exe.chmod(0o755)
        (contents / "Info.plist").write_text(info_plist(pod, has_icon, "TelestoLauncher"), encoding="utf-8")
        print("swiftc isn't installed, so this is the simple launcher: it opens the app in your browser. For the "
              "app's own window, run  xcode-select --install  and build again.")
        return _copy_to_applications(app) if applications else app
    (contents / "Info.plist").write_text(info_plist(pod, has_icon), encoding="utf-8")
    env = {**os.environ, "CLANG_MODULE_CACHE_PATH": "/tmp/telesto_clang_cache"}
    subprocess.run(
        [swiftc, str(src), "-O", "-module-cache-path", "/tmp/telesto_swift_cache",
         "-framework", "AppKit", "-framework", "WebKit",
         "-o", str(macos / "TelestoResearch")],
        check=True, env=env,
    )
    return _copy_to_applications(app) if applications else app


def _copy_to_applications(app: Path) -> Path:
    dest_dir = Path.home() / "Applications"
    dest_dir.mkdir(exist_ok=True)
    dest = dest_dir / app.name
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(app, dest, symlinks=True)
    return dest


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    out = build(applications="--applications" in args)
    print(f"Built {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
