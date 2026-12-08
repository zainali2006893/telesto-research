"""Reads a rules_sheet.md into plain Python data, and flags rules that are too vague.

A rule is one row of the Rules table:
    | Type | Metric | Comparison | Value | Deadline |
    | kill | gross margin | < | 35% | 2027-03-31 |
Types: signpost, kill, upgrade, review.  Comparisons: > >= < <= =
Deadline: YYYY-MM-DD or "any time".

Usage:
    python tools/rules_sheet.py names/CBRS/rules_sheet.md     # prints what it read and any problems
"""
from __future__ import annotations

import datetime as dt
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

TYPES = {"signpost", "kill", "upgrade", "review"}
COMPARISONS = {">", ">=", "<", "<=", "="}
STATUSES = {"radar", "watch", "long", "short", "avoid", "closed"}


def to_number(text: str) -> float | None:
    """'35%' -> 35.0, '$1,234.5m' -> 1234.5, '' -> None."""
    t = (text or "").strip().replace(",", "").replace("$", "").replace("£", "").replace("−", "-")
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*(%|x|m|bn|k|mw|gw)?", t, re.I)
    return float(m.group(1)) if m else None


_UNIT_TAIL = re.compile(r"(?:\s+(?:\$|£|usd|\$bn|\$m|\$k|bn|m|k|%|x|pct|percent|mw|gw))+$")


def norm_metric(name: str) -> str:
    """A metric name in a form that ignores case, units and notes in brackets.
    'Q3-26 revenue $bn' and 'q3-26 revenue' both become 'q3 26 revenue'."""
    t = (name or "").lower().replace("–", "-").replace("—", "-")
    t = re.sub(r"\([^)]*\)", " ", t)
    t = " ".join(t.split())
    t = _UNIT_TAIL.sub("", t)
    return " ".join(re.sub(r"[^a-z0-9%]+", " ", t).split())


def lookup(values: dict, metric: str):
    """Find a rule's metric in a {metric name: value} dict even when the names differ in case, units
    or a note in brackets. Exact name first, then the same name without units, then a unique name that
    starts with yours (so 'run-rate revenue' finds 'run-rate revenue annualised $bn'). None if not found
    or if two different metrics would fit (a guess is worse than 'no data')."""
    if metric in values:
        return values[metric]
    want = norm_metric(metric)
    if not want:
        return None
    normed = {}
    for k in values:
        normed.setdefault(norm_metric(k), []).append(k)
    if len(normed.get(want, [])) == 1:
        return values[normed[want][0]]
    close = [ks[0] for n, ks in normed.items() if len(ks) == 1 and n.startswith(want + " ")]
    return values[close[0]] if len(close) == 1 else None


def compare(actual: float, op: str, target: float) -> bool:
    return {">": actual > target, ">=": actual >= target, "<": actual < target,
            "<=": actual <= target, "=": abs(actual - target) < 1e-9}[op]


@dataclass
class Rule:
    type: str
    metric: str          # lower case, used to look up data
    metric_text: str     # as you wrote it
    comparison: str
    value: float
    value_text: str
    deadline: dt.date | None  # None = any time
    line: int

    def describe(self) -> str:
        when = f"by {self.deadline.isoformat()}" if self.deadline else "at any time"
        return f"{self.type}: {self.metric_text} {self.comparison} {self.value_text} {when}"


# Direction is left out on purpose: older templates pre-filled it with "long".
STARTED_FIELDS = ("entry date", "entry price", "position size (% of book)", "target price",
                  "main catalyst date", "linked call_id", "pair other leg")


@dataclass
class Sheet:
    path: Path
    status: dict = field(default_factory=dict)
    rules: list[Rule] = field(default_factory=list)
    risk: dict = field(default_factory=dict)   # the Risk line table, keys lower case
    problems: list[str] = field(default_factory=list)

    def get(self, key: str, default: str = "") -> str:
        return self.status.get(key.lower(), default).strip()

    @property
    def ticker(self) -> str:
        return self.get("ticker") or self.path.parent.name

    def number(self, key: str) -> float | None:
        return to_number(self.get(key))

    def date(self, key: str) -> dt.date | None:
        try:
            return dt.date.fromisoformat(self.get(key)[:10])
        except ValueError:
            return None

    def entry_date(self) -> dt.date | None:
        return self.date("entry date")

    @property
    def started(self) -> bool:
        """False while the sheet is still the untouched template: status Watch (or blank), no own rules,
        nothing filled in. An unstarted sheet is 'not started', not a problem."""
        if self.get("status").lower() not in ("", "watch", "radar"):
            return True
        if any(self.get(k) for k in STARTED_FIELDS):
            return True
        if self.problems:
            return True  # a half-written rule means you've started
        return any(r.metric != "drawdown from entry" for r in self.rules)

    def risk_number(self, prefix: str, default: float | None = None) -> float | None:
        """First Risk line item whose name starts with prefix, e.g. 'review line' -> 15.0."""
        for k, v in self.risk.items():
            if k.startswith(prefix):
                n = to_number(v)
                if n is not None:
                    return n
        return default


def _tables(text: str):
    """Yield (heading, [(line_no, [cells])]) for each markdown table."""
    text = re.sub(r"(?s)<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), text)
    heading, rows = "", []
    for n, line in enumerate(text.splitlines(), start=1):
        s = line.strip()
        if s.startswith("#"):
            if rows:
                yield heading, rows
                rows = []
            heading = s.lstrip("#").strip().lower()
        elif s.startswith("|"):
            if re.fullmatch(r"\|?[\s:|-]+\|?", s):
                continue
            rows.append((n, [c.strip() for c in s.strip("|").split("|")]))
        elif rows:  # a blank or text line ends the table
            yield heading, rows
            rows = []
    if rows:
        yield heading, rows


def parse(path: str | Path) -> Sheet:
    path = Path(path)
    sheet = Sheet(path=path)
    for heading, rows in _tables(path.read_text(encoding="utf-8")):
        header = [c.lower() for c in rows[0][1]]
        body = rows[1:]
        if heading.startswith("risk") or header[:2] == ["item", "value"]:
            for _, cells in body:
                if len(cells) >= 2:
                    sheet.risk[cells[0].lower()] = cells[1]
        elif heading.startswith("status") or header[:2] == ["field", "value"]:
            for _, cells in body:
                if len(cells) >= 2:
                    sheet.status[cells[0].lower()] = cells[1]
        elif heading.startswith("rules") or header[:2] == ["type", "metric"]:
            for n, cells in body:
                cells = (cells + [""] * 5)[:5]
                if not any(cells[1:]):
                    continue  # empty template row
                typ, metric, op, value, deadline = cells
                problems = []
                if typ.lower() not in TYPES:
                    problems.append(f"type '{typ}' should be one of {sorted(TYPES)}")
                if not metric:
                    problems.append("no metric")
                if op not in COMPARISONS:
                    problems.append(f"comparison '{op}' should be one of > >= < <= =")
                num = to_number(value)
                if num is None:
                    problems.append(f"value '{value}' is not a number")
                d = None
                if deadline.lower() not in ("any time", "anytime", "always"):
                    try:
                        d = dt.date.fromisoformat(deadline)
                    except ValueError:
                        problems.append(f"deadline '{deadline}' should be YYYY-MM-DD or 'any time'")
                if problems:
                    sheet.problems.append(f"line {n}: too vague to check ({'; '.join(problems)})")
                else:
                    sheet.rules.append(Rule(typ.lower(), metric.strip().lower(), metric.strip(), op, num, value, d, n))
    status = sheet.get("status").lower()
    if status and status not in STATUSES:
        sheet.problems.append(f"status '{sheet.get('status')}' should be one of {sorted(STATUSES)}")
    return sheet


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if not argv:
        print(__doc__)
        return 2
    bad = 0
    for p in argv:
        s = parse(p)
        print(f"{s.ticker}: status {s.get('status') or '?'}, {len(s.rules)} rule(s)")
        for r in s.rules:
            print("   ", r.describe())
        for prob in s.problems:
            print("   PROBLEM", prob)
        bad += len(s.problems)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
