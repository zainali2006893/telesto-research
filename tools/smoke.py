"""Smoke test on your real data: `./pod check`. Plain Python, no AI, no tokens, no network.

It copies the pod to a temporary folder, then on the copy it:
  * draws the whole app (every tab) and each company's valuation, credit, peers and price-implied blocks,
  * builds every helper's input bundle for every company (the step before a run; no helper is started),
  * runs the mechanical builders (ledger, connections, competition, metrics check, Monitor, read-throughs...),
and reports what crashed, what was slow (over a second), tabs that came out empty, and text that should never
show (a Python error, "None%", "nan", "1 messages", a template still saying "rename me", a {placeholder}).
Then it deletes the copy. Your real files are never touched; only the report is saved, in runs/smoke/.

    ./pod check                 everything
    ./pod check --names CBRS    one company (plus the app pages)
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import re
from html import unescape
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

POD = Path(__file__).resolve().parent.parent
SLOW = 1.0          # seconds: a block slower than this is listed
SLOW_PAGE = 2.0     # the whole app page redraws every tab at once on each refresh
SLOW_FIRST = 6.0    # the first draw when the app opens reads everything fresh
SKIP = {".git", ".venv", "runs", "__pycache__", "node_modules", ".pytest_cache", "Telesto Research.app"}
CLI = [  # mechanical builders that read only files already on disk
    ("Metrics check", ["tools/metrics_check.py", "all", "--save"]),
    ("Evidence ledger", ["tools/ledger.py", "build"]),
    ("Connections", ["tools/connections.py", "build"]),
    ("Competition", ["tools/competition.py", "build"]),
    ("Read-throughs", ["tools/read_throughs.py", "build"]),
    ("What changed", ["tools/changes.py", "all"]),
    ("Guidance ledgers", ["tools/guidance.py", "all"]),
    ("Valuation logs", ["tools/valuation.py", "all", "--record"]),
    ("Monitor", ["tools/monitor.py", "--save"]),
]
SUSPECT = [
    (re.compile(r"Traceback \(most recent call last\)"), "a Python error shown on the page"),
    (re.compile(r"\bNone%|\$None\b|>None<"), "an empty value printed as None"),
    (re.compile(r"(?<![\w-])(?:nan|NaN|inf)%?(?![\w-])"), "a number that isn't a number (nan or inf)"),
    (re.compile(r"\b1 messages\b"), "'1 messages'"),
    (re.compile(r"\(rename me\)"), "a starter template shown as if it were real"),
    (re.compile(r"\{[a-z_]{3,30}\}"), "a {placeholder} that was never filled in"),
]


class NoNetwork(Exception):
    pass


_REAL = (socket.socket.connect, socket.create_connection)


def _block_network(on: bool = True):
    def refuse(*a, **k):
        raise NoNetwork("the smoke test never uses the network")
    socket.socket.connect, socket.create_connection = ((refuse, refuse) if on else _REAL)  # type: ignore[assignment]


def copy_pod(pod: Path) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="telesto_check_"))
    dst = tmp / "pod"

    def ignore(d, names):
        return [n for n in names if n in SKIP or n.endswith(".lock")]
    shutil.copytree(pod, dst, ignore=ignore, symlinks=True)
    (dst / "runs").mkdir(exist_ok=True)
    return dst


def visible_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|textarea|pre|code)\b.*?</\1>", " ", html)
    # Quote-aware, so an onclick with "=>" in it is not mistaken for the end of the tag; then &#x27; -> '.
    html = re.sub(r"""(?s)<[a-zA-Z/!](?:"[^"]*"|'[^']*'|[^'">])*>""", " ", html)
    return re.sub(r"\s+", " ", unescape(html))


def suspects(where: str, html: str) -> list[dict]:
    text = visible_text(html)
    out = []
    for pat, what in SUSPECT:
        m = pat.search(text)
        if m:
            a = max(0, m.start() - 60)
            out.append({"where": where, "what": what, "near": text[a:m.end() + 60].strip()})
    return out


def empty_tabs(html: str) -> list[str]:
    out = []
    for m in re.finditer(r'(?s)<section class="page" id="([^"]+)">(.*?)</section>', html):
        if len(visible_text(m.group(2)).strip()) < 40:
            out.append(m.group(1))
    return out


class Report:
    def __init__(self):
        self.done: list[tuple[str, float]] = []
        self.crashed: list[dict] = []
        self.slow: list[tuple[str, float]] = []
        self.odd: list[dict] = []
        self.empty: list[str] = []

    def time(self, label: str, fn, slow: float = SLOW, scan: bool = True):
        t0 = time.time()
        try:
            out = fn()
        except Exception as ex:
            tb = traceback.extract_tb(ex.__traceback__)
            at = next((f"{Path(f.filename).name}:{f.lineno}" for f in reversed(tb) if "/tools/" in f.filename), "")
            self.crashed.append({"where": label, "error": f"{type(ex).__name__}: {str(ex)[:200]}", "at": at})
            return None
        secs = time.time() - t0
        self.done.append((label, secs))
        if secs > slow:
            self.slow.append((label, secs))
        if scan and isinstance(out, str):
            self.odd += suspects(label, out)
        return out

    def ok(self) -> bool:
        return not (self.crashed or self.odd or self.empty)

    def markdown(self, started: dt.datetime, names: list[str]) -> str:
        L = [f"# Smoke test {started:%Y-%m-%d %H:%M}", "",
             f"{len(self.done)} checks passed on a copy of your pod ({len(names)} companies: {', '.join(names) or 'none'}). "
             f"{len(self.crashed)} crashed, {len(self.slow)} slow, {len(self.empty)} empty tab(s), "
             f"{len(self.odd)} odd bit(s) of text.", ""]
        if self.crashed:
            L += ["## Crashed", ""] + [f"- **{c['where']}**: {c['error']}" + (f" ({c['at']})" if c["at"] else "")
                                       for c in self.crashed] + [""]
        if self.empty:
            L += ["## Empty tabs", ""] + [f"- {t}" for t in self.empty] + [""]
        if self.odd:
            L += ["## Text that shouldn't show", ""] + [f"- **{o['where']}**: {o['what']}: \"…{o['near']}…\"" for o in self.odd] + [""]
        if self.slow:
            L += ["## Slow (seconds)", ""] + [f"- {lbl}: {s:.1f}" for lbl, s in sorted(self.slow, key=lambda x: -x[1])] + [""]
        if self.ok():
            L += ["Nothing crashed, no tab was empty and no odd text showed."]
        return "\n".join(L) + "\n"


def run(pod: Path = POD, names: list[str] | None = None, keep: bool = False, say=print) -> tuple[Report, str]:
    started = dt.datetime.now()
    r = Report()
    say("Copying your pod to a temporary folder (your files are not touched)…")
    copy = copy_pod(pod)
    old_env = dict(os.environ)
    try:
        _block_network()
        os.environ.update({"HTTPS_PROXY": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9",
                           "https_proxy": "http://127.0.0.1:9", "http_proxy": "http://127.0.0.1:9"})
        all_names = sorted(p.name for p in (copy / "names").glob("*") if p.is_dir() and not p.name.startswith("."))
        todo = [n for n in all_names if not names or n.upper() in names]

        say("Mechanical builders…")
        for label, args in CLI:
            if not (copy / args[0]).exists():
                continue

            def cli(args=args):
                p = subprocess.run([sys.executable, *args], cwd=copy, capture_output=True, text=True, timeout=600)
                if p.returncode not in (0, 1):
                    raise RuntimeError((p.stderr or p.stdout).strip().splitlines()[-1][:200] if (p.stderr or p.stdout).strip() else f"exit {p.returncode}")
                if "Traceback (most recent call last)" in (p.stderr or ""):
                    raise RuntimeError(p.stderr.strip().splitlines()[-1][:200])
                return ""
            r.time(label, cli, slow=60)

        import importlib
        import pod_app
        importlib.reload(pod_app)
        say("Drawing every tab…")
        # The app draws everything once when it opens, then redraws on every refresh, reusing what hasn't changed.
        page = r.time("Whole app page, first draw (app opening)", lambda: pod_app.page(copy), slow=SLOW_FIRST) or ""
        r.time("Whole app page, redraw (each refresh)", lambda: pod_app.page(copy), slow=SLOW_PAGE, scan=False)
        r.empty = empty_tabs(page) if page else []

        import calls_page
        import daily_run
        import review_queue
        import tasks
        import themes
        r.time("Tasks tab", lambda: tasks.render(copy))
        r.time("Calls tab", lambda: calls_page.render(copy))
        r.time("Themes", lambda: themes.render(copy))
        r.time("Review queue", lambda: str(len(review_queue.items(copy))), scan=False)
        r.time("Data as of line", lambda: daily_run.freshness_html(copy))

        import agent_inputs
        import comps
        import credit
        import pie
        import valuation
        per_name = [a for a, s in agent_inputs.SPECS.items() if not s.desk]
        for t in todo:
            say(f"{t}…")
            nd = copy / "names" / t
            r.time(f"{t} what the price assumes", lambda: pie.html_block(copy, nd, None, valuation.yours(nd)))
            r.time(f"{t} your valuation", lambda: valuation.html_block(copy, nd))
            r.time(f"{t} credit", lambda: credit.html_block(copy, nd))
            r.time(f"{t} against peers", lambda: comps.html_block(copy, t))
            for a in per_name:
                def bundle(a=a):
                    ok, msg, _ = agent_inputs.build(a, nd, copy)
                    return ""
                r.time(f"{t} {agent_inputs.SPECS[a].name} input bundle", bundle, slow=5, scan=False)
        for a, s in agent_inputs.SPECS.items():
            if s.desk:
                r.time(f"Desk {s.name} input bundle", lambda a=a: (agent_inputs.build(a, None, copy), "")[1], slow=5,
                       scan=False)
    finally:
        _block_network(False)
        os.environ.clear()
        os.environ.update(old_env)
        if not keep:
            shutil.rmtree(copy.parent, ignore_errors=True)
    md = r.markdown(started, todo)
    out = pod / "runs" / "smoke"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{started:%Y-%m-%d_%H%M}.md").write_text(md, encoding="utf-8")
    return r, md


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod", default=str(POD))
    ap.add_argument("--names", nargs="*", help="only these companies")
    ap.add_argument("--keep", action="store_true", help="keep the temporary copy (for debugging)")
    a = ap.parse_args(argv)
    r, md = run(Path(a.pod), [n.upper() for n in a.names] if a.names else None, a.keep)
    print()
    print(md)
    print("Saved in runs/smoke/.")
    return 0 if r.ok() else 1


if __name__ == "__main__":
    sys.exit(main())
