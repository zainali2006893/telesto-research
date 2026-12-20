"""Sealed files: results Zain must not see before he writes his priors and grades the traces.

A sealed file is ordinary JSON, gzip-compressed and base64-encoded, under a one-line warning.
This is not security (anyone can decode it); it stops an accidental peek, which is all a blind
test needs. lab/tools/lab.py unseal refuses until lab/priors/zain_priors.md holds at least
MIN_PRIORS priors and lab/grades/ holds a grades file, unless --force.
"""
from __future__ import annotations

import base64
import gzip
import json
from pathlib import Path

HEADER = ("SEALED by the earnings judgement lab. Opening this before you have written your priors "
          "and graded the traces spoils the blind test. Use: python3 lab/tools/lab.py unseal\n")


def seal(obj, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = base64.b64encode(gzip.compress(json.dumps(obj, indent=1, sort_keys=True).encode(), mtime=0))
    lines = [blob[i:i + 100].decode() for i in range(0, len(blob), 100)]
    path.write_text(HEADER + "\n".join(lines) + "\n")


def unseal(path: Path):
    text = path.read_text()
    body = text.split("\n", 1)[1] if text.startswith("SEALED") else text
    return json.loads(gzip.decompress(base64.b64decode("".join(body.split()))).decode())
