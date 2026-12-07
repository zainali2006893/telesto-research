#!/bin/bash
# Double-click me in Finder to start the pod app. Close this window to stop it.
cd "$(dirname "$0")"
PY=python3
[ -x .venv/bin/python ] && PY=.venv/bin/python
exec "$PY" tools/pod_cli.py app
