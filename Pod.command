#!/bin/bash
# Double-click me in Finder to start the pod app. Close this window to stop it.
cd "$(dirname "$0")" && exec python3 tools/pod_cli.py app
