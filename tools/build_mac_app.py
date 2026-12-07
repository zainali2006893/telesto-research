#!/usr/bin/env python3
"""Build standalone macOS 'Telesto Research.app' wrapper around tools/pod_app.py.

Uses only macOS built-in tools (swiftc, sips, iconutil). No Xcode project or Node required.
Usage:
    python3 tools/build_mac_app.py
"""
from __future__ import annotations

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


def build(pod: Path = POD) -> Path:
    if sys.platform != "darwin":
        raise SystemExit("macOS only")
    swiftc = shutil.which("swiftc")
    if not swiftc:
        raise SystemExit("swiftc not found")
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
    icon_xml = "  <key>CFBundleIconFile</key><string>AppIcon</string>\n" if has_icon else ""
    plist = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0"><dict>\n'
        '  <key>CFBundleName</key><string>Telesto Research</string>\n'
        '  <key>CFBundleIdentifier</key><string>local.telesto.research</string>\n'
        '  <key>CFBundleExecutable</key><string>TelestoResearch</string>\n'
        '  <key>CFBundlePackageType</key><string>APPL</string>\n'
        '  <key>CFBundleShortVersionString</key><string>1.0</string>\n'
        '  <key>LSMinimumSystemVersion</key><string>13.0</string>\n'
        f'{icon_xml}'
        f'  <key>PodRoot</key><string>{pod.resolve()}</string>\n'
        '</dict></plist>\n'
    )
    (contents / "Info.plist").write_text(plist, encoding="utf-8")
    import os
    env = {**os.environ, "CLANG_MODULE_CACHE_PATH": "/tmp/telesto_clang_cache"}
    subprocess.run(
        [swiftc, str(src), "-O", "-module-cache-path", "/tmp/telesto_swift_cache",
         "-framework", "AppKit", "-framework", "WebKit",
         "-o", str(macos / "TelestoResearch")],
        check=True, env=env,
    )
    return app


if __name__ == "__main__":
    out = build()
    print(f"Built {out}")
