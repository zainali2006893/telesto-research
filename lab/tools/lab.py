"""Earnings judgement lab: jobs, packing, scoring and the blind gate. Plain Python, no AI.

The AI runs themselves are done by Claude agents that each read one task file, one case file and at
most one module file, and write one JSON answer (see lab/README.md). This tool prepares what they read,
checks what they wrote, packs it into sealed files and scores it.

Commands
    jobs ARM [--half oct|nov|all] [--runs N]   list runs still to do (and write the module files)
    check ARM                                  check every answer file for that arm
    pack                                       seal all answers into lab/sealed/runs.sealed
    learner-input                              October cases + no-rules calls + outcomes for the learner
    twins-pick                                 choose the cases for the edited-copy test
    grader-jobs                                batches of no-rules traces for the Claude grader
    priors-check                               is Zain's priors file filled in?
    grading-page                               build lab/grading/grade.html (outcomes hidden)
    score [--reveal]                           score everything into lab/sealed/results.sealed
    unseal [--force]                           write the plain results once priors and grades are in

Arms: bare (no module), machine (rules learned from October), priors (Zain's), both (Zain's + machine),
season (how same-industry peers traded so far), and twin_flip / twin_tone / twin_anon (edited copies).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import re
import sys
from pathlib import Path

LAB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from seal import seal, unseal  # noqa: E402

CASES = LAB / "cases"
WORK = LAB / "work"
SEALED = LAB / "sealed"
RUNS = WORK / "runs"
MODULES = WORK / "modules"
TWINS = LAB / "twins"
PRIORS = LAB / "priors" / "zain_priors.md"
GRADES = LAB / "grades"
MIN_PRIORS = 10
ARMS = ["bare", "machine", "priors", "both", "season", "twin_flip", "twin_tone", "twin_anon"]
TWIN_N = 20
SEED = 20261216

FIELDS = ["case_id", "call", "probability_beat", "expected_move_pts", "key_metrics", "what_was_expected",
          "peers_and_season", "management_check", "reasoning", "weakest_link", "wrong_if", "rules_used",
          "rule_notes"]


# ---------- cases and outcomes ----------

def index(lab: Path = LAB) -> list[dict]:
    return list(csv.DictReader((lab / "cases" / "index.csv").open()))


BENCHMARKS = {"spy": "excess", "sector": "excess_sector", "beta": "excess_beta"}


DEFAULT_BENCHMARK = "sector"   # Zain chose the sector ETF on 2026-12-19


def outcomes(lab: Path = LAB, benchmark: str = DEFAULT_BENCHMARK, min_move: float = 1.0) -> dict:
    """Sealed outcomes. With benchmark sector or beta, 'excess' is replaced by that measure and
    cases that moved less than min_move points against it are left out."""
    oc = unseal(lab / "sealed" / "outcomes.sealed")
    if benchmark == "spy":
        return oc
    key = BENCHMARKS[benchmark]
    out = {}
    for cid, o in oc.items():
        if key in o and abs(o[key]) >= min_move:
            out[cid] = dict(o, excess=o[key], excess_spy=o["excess"])
    return out


# ---------- priors ----------

PRIOR_LINE = re.compile(r"^\s*-?\s*(P\d{1,2})\s*:[ \t]*(.*)$")


def read_priors(path: Path = PRIORS) -> list[dict]:
    """Zain's filled-in priors: [{'id': 'P1', 'text': ..., 'season': bool}] (blank slots skipped)."""
    out = []
    if not path.exists():
        return out
    for line in path.read_text().splitlines():
        m = PRIOR_LINE.match(line)
        if m and m.group(2).strip():
            text = m.group(2).strip()
            out.append({"id": m.group(1), "text": text, "season": bool(re.search(r"\(S\)\s*$", text))})
    return out


def priors_ready(path: Path = PRIORS) -> tuple[bool, str]:
    p = read_priors(path)
    if len(p) < MIN_PRIORS:
        return False, f"{len(p)} priors written; the test needs at least {MIN_PRIORS} (file: lab/priors/zain_priors.md)"
    if not re.search(r"Date written:\s*\d{4}-\d{2}-\d{2}", path.read_text()):
        return False, "add the date you wrote them on the 'Date written:' line (YYYY-MM-DD)"
    return True, f"{len(p)} priors ready ({sum(x['season'] for x in p)} marked (S))"


def priors_module(priors: list[dict], drop_season: bool = False) -> str:
    lines = ["# The PM's priors", "Written by the fund's portfolio manager before seeing these cases. "
             "Use them where they apply; cite the id of any prior you use."]
    for p in priors:
        if drop_season and p["season"]:
            continue
        lines.append(f"{p['id']}: {re.sub(r'[(]S[)]\s*$', '', p['text']).strip()}")
    return "\n".join(lines) + "\n"


def machine_module(lab: Path = LAB) -> str | None:
    p = lab / "sealed" / "machine_rules.sealed"
    if not p.exists():
        return None
    text = unseal(p)["rules"]
    head, _, _ = text.partition("## How the no-rules agent went wrong")
    return ("# Rules learned from earlier cases\nLearned from how stocks traded on their results earlier in "
            "this season. Use them where they apply; cite the id of any rule you use.\n\n" + head.strip() + "\n")


def module_for(arm: str, cid: str, lab: Path = LAB) -> Path | None:
    """Write (if needed) and return the module file an arm reads for this case; None for no module."""
    mdir = lab / "work" / "modules"
    mdir.mkdir(parents=True, exist_ok=True)
    if arm in ("bare", "twin_flip", "twin_tone", "twin_anon"):
        return None
    if arm == "season":
        p = mdir / "season" / f"{cid}.md"
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("# Season so far\n" + unseal(lab / "sealed" / "season.sealed")[cid] + "\n")
        return p
    p = mdir / f"{arm}.md"
    if arm == "machine":
        m = machine_module(lab)
        if m is None:
            raise SystemExit("no machine rules yet: run the learner first")
        p.write_text(m)
    elif arm == "priors":
        ok, why = priors_ready(lab / "priors" / "zain_priors.md")
        if not ok:
            raise SystemExit(why)
        p.write_text(priors_module(read_priors(lab / "priors" / "zain_priors.md")))
    elif arm == "both":
        ok, why = priors_ready(lab / "priors" / "zain_priors.md")
        if not ok:
            raise SystemExit(why)
        m = machine_module(lab)
        if m is None:
            raise SystemExit("no machine rules yet: run the learner first")
        p.write_text(priors_module(read_priors(lab / "priors" / "zain_priors.md")) + "\n" + m)
    return p


# ---------- jobs ----------

def case_file(arm: str, cid: str, lab: Path = LAB) -> Path:
    if arm.startswith("twin_"):
        # the agent reads a copy under a neutral name, so the file name can't hint that it was edited
        import hashlib
        src = lab / "twins" / f"{cid}_{arm[5:]}.md"
        dst = lab / "work" / "cases_b" / ("T" + hashlib.sha1(f"{cid}|{arm}".encode()).hexdigest()[:8].upper() + ".md")
        if src.exists() and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(src.read_text())
        return dst
    return lab / "cases" / f"{cid}.md"


def out_file(arm: str, cid: str, run: int, lab: Path = LAB) -> Path:
    if arm.startswith("twin_"):   # neutral name, so the path can't hint that the case was edited
        import hashlib
        return lab / "work" / "out" / ("T" + hashlib.sha1(f"{cid}|{arm}|{run}".encode()).hexdigest()[:8].upper() + ".json")
    return lab / "work" / "runs" / arm / f"{cid}_r{run}.json"


def run_files(arm: str, lab: Path = LAB) -> list[tuple[str, Path]]:
    """(case id, answer file) for every answer an arm has on disk."""
    if arm.startswith("twin_"):
        out = []
        for cid in twin_ids(lab):
            for r in range(1, 6):
                f = out_file(arm, cid, r, lab)
                if f.exists():
                    out.append((cid, f.with_name(f.name)))
        return out
    d = lab / "work" / "runs" / arm
    return [(f.name.split("_r")[0], f) for f in sorted(d.glob("*_r*.json"))] if d.exists() else []


def arm_cases(arm: str, half: str, lab: Path = LAB) -> list[str]:
    if arm.startswith("twin_"):
        return twin_ids(lab)
    return [r["id"] for r in index(lab) if half == "all" or r["half"] == half]


def jobs(arm: str, half: str = "all", runs: int = 3, lab: Path = LAB) -> list[dict]:
    out = []
    for cid in arm_cases(arm, half, lab):
        for r in range(1, runs + 1):
            o = out_file(arm, cid, r, lab)
            if o.exists() and not check_answer(o, cid)[1]:
                continue
            mod = module_for(arm, cid, lab)
            out.append({"arm": arm, "case": cid, "run": r, "case_file": str(case_file(arm, cid, lab)),
                        "module": str(mod) if mod else "", "out": str(o)})
    return out


def agent_prompt(job: dict, lab: Path = LAB) -> str:
    """The exact words one case-runner agent gets."""
    files = [str(lab / "prompts" / "task.md"), job["case_file"]] + ([job["module"]] if job["module"] else [])
    return ("You are running one case in a research experiment. Use only the Read and Write tools: no web "
            "search, no web fetch, no shell, no other files. Read these files in order: " + ", ".join(files) +
            f". Follow the task file. Write only the JSON answer to {job['out']} (create folders as needed "
            "via the Write tool). Then reply with the single word: done.")


def batch_prompt(batch: list[dict], lab: Path = LAB) -> str:
    """One agent, several different cases in a row (same arm, same module, never two versions of one case).
    Used after the 5-hour usage limit made one-agent-per-case too costly (2026-12-16)."""
    mod = batch[0]["module"]
    first = [str(lab / "prompts" / "task.md")] + ([mod] if mod else [])
    lines = [f"{i + 1}) case {j['case_file']} -> answer {j['out']}" for i, j in enumerate(batch)]
    return ("You are running " + str(len(batch)) + " separate cases in a research experiment. Use only the Read and "
            "Write tools: no web search, no web fetch, no shell, no other files. First read " + " and ".join(first) +
            ". Then, for each case below in order: read the case file, make your call on that case alone (the cases "
            "are unrelated; nothing in one tells you anything about another), and write only its JSON answer to its "
            "path, following the task file. Cases:\n" + "\n".join(lines) + "\nThen reply with the single word: done.")


def batches(js: list[dict], size: int = 4) -> list[list[dict]]:
    """Split jobs into batches of different cases (a case id never repeats inside a batch)."""
    out: list[list[dict]] = []
    for j in js:
        for b in out:
            if len(b) < size and all(x["case"] != j["case"] and x["module"] == j["module"] for x in b):
                b.append(j)
                break
        else:
            out.append([j])
    return out


# ---------- answers ----------

def parse_answer(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def check_answer(path: Path, cid: str) -> tuple[dict | None, list[str]]:
    """(answer, problems). An answer with problems is redone."""
    try:
        a = parse_answer(path.read_text())
    except Exception as e:  # unreadable JSON
        return None, [f"not JSON: {e}"]
    probs = []
    if a.get("call") not in ("beat", "lag"):
        probs.append("call must be beat or lag")
    p = a.get("probability_beat")
    if not isinstance(p, (int, float)) or not 0 <= p <= 1:
        probs.append("probability_beat must be 0-1")
    elif (a.get("call") == "beat") != (p >= 0.5) and p != 0.5:
        probs.append("call and probability disagree")
    if not isinstance(a.get("expected_move_pts"), (int, float)):
        probs.append("expected_move_pts must be a number")
    if not isinstance(a.get("reasoning"), list) or len(a["reasoning"]) < 3:
        probs.append("reasoning needs 3+ steps")
    if a.get("case_id") and a["case_id"] != cid:
        probs.append(f"case_id {a['case_id']} is not {cid}")
    return a, probs


def load_runs(arm: str, lab: Path = LAB, packed: dict | None = None) -> dict[str, list[dict]]:
    """{case_id: [answers]} for an arm, from work files, else from the sealed pack."""
    out: dict[str, list[dict]] = {}
    for k, (cid, f) in enumerate(run_files(arm, lab)):
        a, probs = check_answer(f, cid)
        if a is not None and not probs:
            a["_run"] = f"{cid}_r{len(out.get(cid, [])) + 1}"
            out.setdefault(cid, []).append(a)
    if not out:
        if packed is None and (lab / "sealed" / "runs.sealed").exists():
            packed = unseal(lab / "sealed" / "runs.sealed")
        for key, a in (packed or {}).get(arm, {}).items():
            out.setdefault(key.split("_r")[0], []).append(a)
    return out


def pack(lab: Path = LAB) -> dict:
    """Seal every valid answer, plus learner/twin/grader outputs, so they survive in the repo."""
    allruns = {}
    for arm in ARMS:
        runs = load_runs(arm, lab, packed={})
        if runs:
            allruns[arm] = {a["_run"]: a for ans in runs.values() for a in ans}
    gdir = lab / "work" / "grader"
    if gdir.exists():
        allruns["claude_grades"] = {f.stem: json.loads(f.read_text()) for f in sorted(gdir.glob("*.json"))
                                    if _json_ok(f)}
    seal(allruns, lab / "sealed" / "runs.sealed")
    rules = lab / "work" / "machine_rules.md"
    if rules.exists():
        seal({"rules": rules.read_text()}, lab / "sealed" / "machine_rules.sealed")
    return {k: len(v) for k, v in allruns.items()}


def _json_ok(f: Path) -> bool:
    try:
        json.loads(f.read_text())
        return True
    except Exception:
        return False


# ---------- learner, twins, grader inputs ----------

def majority(answers: list[dict]) -> tuple[str, float]:
    """(majority call, mean probability of beat). Ties go to the mean probability."""
    beats = sum(a["call"] == "beat" for a in answers)
    p = sum(float(a["probability_beat"]) for a in answers) / len(answers)
    if beats * 2 == len(answers):
        return ("beat" if p >= 0.5 else "lag"), p
    return ("beat" if beats * 2 > len(answers) else "lag"), p


def learner_input(lab: Path = LAB) -> Path:
    oc = outcomes(lab)
    runs = load_runs("bare", lab)
    rows = [r for r in index(lab) if r["half"] == "oct" and r["id"] in oc]
    parts = ["# October 2026 cases: no-rules agent calls and what happened\n"]
    for r in rows:
        cid = r["id"]
        ans = runs.get(cid)
        if not ans:
            continue
        call, p = majority(ans)
        a = ans[0]
        o = oc[cid]
        text = (lab / "cases" / f"{cid}.md").read_text()
        run_up = "\n".join(l for l in text.splitlines() if l.startswith("- last "))
        parts.append(
            f"## {cid}: {r['name']} ({r['ticker']}), {r['group']}\n"
            f"Released {r['release_ny']} ({r['when']}).\n{run_up}\n"
            f"No-rules agent: majority call {call} (mean probability of beat {p:.2f}, runs {len(ans)}); "
            f"expected move {a['expected_move_pts']:+} pts.\n"
            f"Key metrics it used: {a['key_metrics']}\nWhat it thought was expected: {a['what_was_expected']}\n"
            f"Its reasoning: {' '.join(a['reasoning'])}\n"
            f"WHAT HAPPENED: stock {o['stock_ret']:+.1f}%, its sector ETF {o.get('sector_etf', 'SPY')} "
            f"{o.get('sector_ret', o['spy_ret']):+.1f}%, stock minus sector ETF "
            f"{o['excess']:+.1f} pts -> {'BEAT' if o['excess'] > 0 else 'LAG'}. Agent was "
            f"{'RIGHT' if (o['excess'] > 0) == (call == 'beat') else 'WRONG'}.\n")
    p = lab / "work" / "learner_input.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(parts))
    return p


def twin_ids(lab: Path = LAB) -> list[str]:
    p = lab / "twins" / "picked.json"
    return json.loads(p.read_text())["cases"] if p.exists() else []


def twins_pick(lab: Path = LAB, n: int = TWIN_N, seed: int = SEED) -> list[str]:
    """n November cases, spread across industry groups, half that beat and half that lagged
    (outcomes are used only to balance the pick; nobody sees them)."""
    oc = outcomes(lab)
    rows = [r for r in index(lab) if r["half"] == "nov"]
    rng = random.Random(seed)
    ups = [r for r in rows if oc[r["id"]]["excess"] > 0]
    downs = [r for r in rows if oc[r["id"]]["excess"] < 0]

    def spread(pool, k):
        rng.shuffle(pool)
        pool.sort(key=lambda r: r["group"])
        by = {}
        for r in pool:
            by.setdefault(r["group"], []).append(r)
        picked = []
        while len(picked) < k and any(by.values()):
            for g in sorted(by):
                if by[g] and len(picked) < k:
                    picked.append(by[g].pop(0))
        return picked
    ids = sorted(r["id"] for r in spread(ups, n // 2) + spread(downs, n - n // 2))
    p = lab / "twins" / "picked.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"cases": ids, "note": "balanced on outcome, spread across industries"}, indent=1))
    return ids


def twins_apply(lab: Path = LAB) -> dict:
    """Turn each lab/twins/<ID>_edits.json into <ID>_flip.md, _tone.md and _anon.md.
    Returns, per case, the finds that matched nothing (those edits are reported, not silently skipped)."""
    report = {}
    for cid in twin_ids(lab):
        ef = lab / "twins" / f"{cid}_edits.json"
        if not ef.exists():
            report[cid] = "no edits file"
            continue
        e = parse_answer(ef.read_text())
        base = (lab / "cases" / f"{cid}.md").read_text()
        head, sep, body = base.partition("## This quarter's results press release")
        missing = {}
        for kind in ("flip", "tone", "anon"):
            text_head, text_body = head, body
            miss = []
            for ed in e.get(kind, []):
                f, r = ed.get("find", ""), ed.get("replace", "")
                if not f:
                    continue
                hit = False
                if kind == "anon" and f in text_head and not f.startswith("# Case"):
                    text_head, hit = text_head.replace(f, r), True
                if f in text_body:
                    text_body, hit = text_body.replace(f, r), True
                if not hit:
                    miss.append(f[:80])
            (lab / "twins" / f"{cid}_{kind}.md").write_text(text_head + sep + text_body)
            if miss:
                missing[kind] = miss
        report[cid] = missing or "ok"
    return report


def grader_jobs(lab: Path = LAB, batch: int = 5) -> list[dict]:
    """Batches of no-rules traces (run 1 of every case) for the Claude grader, in random order."""
    runs = load_runs("bare", lab)
    traces = []
    for cid, ans in sorted(runs.items()):
        a = next((x for x in ans if x["_run"].endswith("_r1")), ans[0])
        traces.append((cid, a))
    random.Random(SEED).shuffle(traces)
    gdir = lab / "work" / "grader"
    gdir.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(0, len(traces), batch):
        chunk = traces[i:i + batch]
        name = f"batch{i // batch:03d}"
        tfile = gdir / f"{name}_traces.md"
        tfile.write_text("\n\n".join(f"## Trace {cid}\nCase file: {lab / 'cases' / (cid + '.md')}\n"
                                     + json.dumps({k: a.get(k) for k in FIELDS}, indent=1)
                                     for cid, a in chunk))
        o = gdir / f"{name}.json"
        if o.exists() and _json_ok(o):
            continue
        out.append({"traces": str(tfile), "out": str(o), "ids": [c for c, _ in chunk]})
    return out


# ---------- scoring ----------

def binom_two_sided(k: int, n: int) -> float:
    """Exact two-sided sign test p-value (McNemar on discordant pairs)."""
    if n == 0:
        return 1.0
    k = min(k, n - k)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def arm_table(arm: str, ids: list[str], oc: dict, runs: dict) -> dict:
    rows = []
    for cid in ids:
        if cid not in runs or cid not in oc:
            continue
        call, p = majority(runs[cid])
        up = oc[cid]["excess"] > 0
        moves = [float(a["expected_move_pts"]) for a in runs[cid]]
        rows.append({"id": cid, "call": call, "p": p, "right": (call == "beat") == up, "up": up,
                     "move": sum(moves) / len(moves), "actual": oc[cid]["excess"], "n": len(runs[cid])})
    n = len(rows)
    if not n:
        return {"arm": arm, "n": 0}
    acc = sum(r["right"] for r in rows) / n
    brier = sum((r["p"] - (1 if r["up"] else 0)) ** 2 for r in rows) / n
    se = math.sqrt(acc * (1 - acc) / n)
    med = lambda xs: sorted(xs)[len(xs) // 2]
    return {"arm": arm, "n": n, "accuracy": round(acc, 3), "range95": [round(acc - 1.96 * se, 3), round(acc + 1.96 * se, 3)],
            "brier": round(brier, 3), "share_lag_calls": round(sum(r["call"] == "lag" for r in rows) / n, 3),
            "median_predicted_size": round(med([abs(r["move"]) for r in rows]), 2),
            "median_actual_size": round(med([abs(r["actual"]) for r in rows]), 2), "rows": rows}


def paired(a: dict, b: dict) -> dict:
    ra = {r["id"]: r["right"] for r in a.get("rows", [])}
    rb = {r["id"]: r["right"] for r in b.get("rows", [])}
    both = sorted(set(ra) & set(rb))
    only_a = sum(ra[i] and not rb[i] for i in both)
    only_b = sum(rb[i] and not ra[i] for i in both)
    return {"cases": len(both), f"{a['arm']}_right_only": only_a, f"{b['arm']}_right_only": only_b,
            "accuracy_gap_pts": round(100 * (only_b - only_a) / len(both), 1) if both else None,
            "p_value": round(binom_two_sided(only_a, only_a + only_b), 3)}


def rule_scores(runs: dict, oc: dict) -> list[dict]:
    stats: dict[str, list[int]] = {}
    for cid, ans in runs.items():
        if cid not in oc:  # dropped under this benchmark (move under 1 point)
            continue
        up = oc[cid]["excess"] > 0
        for a in ans:
            for rid in set(a.get("rules_used") or []):
                s = stats.setdefault(str(rid), [0, 0])
                s[0] += 1
                s[1] += int((a["call"] == "beat") == up)
    return sorted(({"rule": k, "calls_citing": v[0], "right": v[1], "hit_rate": round(v[1] / v[0], 3)}
                   for k, v in stats.items()), key=lambda r: (-r["calls_citing"], r["rule"]))


def keep_top(rows: list[dict], score_key: str, frac: float) -> dict:
    rows = sorted(rows, key=lambda r: -r[score_key])
    k = max(1, round(len(rows) * frac))
    kept = rows[:k]
    return {"kept": k, "accuracy": round(sum(r["right"] for r in kept) / k, 3)}


def auc(rows: list[dict], key: str) -> float | None:
    pos = [r[key] for r in rows if r["right"]]
    neg = [r[key] for r in rows if not r["right"]]
    if not pos or not neg:
        return None
    wins = sum((p > q) + 0.5 * (p == q) for p in pos for q in neg)
    return round(wins / (len(pos) * len(neg)), 3)


def zain_grades(lab: Path = LAB) -> dict:
    """{case_id: {'checks': {...}, 'trust': n, 'remember': bool}} from every CSV in lab/grades/."""
    out = {}
    for f in sorted((lab / "grades").glob("*.csv")) if (lab / "grades").exists() else []:
        for r in csv.DictReader(f.open()):
            cid = r.get("case_id")
            if not cid:
                continue
            checks = {k[6:]: r[k] == "pass" for k in r if k.startswith("check_")}
            out[cid] = {"checks": checks, "trust": float(r.get("trust") or 0),
                        "remember": (r.get("remember_outcome") or "").lower() in ("yes", "true", "1")}
    return out


def trace_test(oc: dict, bare: dict, claude: dict, zain: dict) -> dict:
    rows = []
    for cid, ans in bare.items():
        if cid not in oc:
            continue
        a = next((x for x in ans if x.get("_run", "").endswith("_r1")), ans[0])
        up = oc[cid]["excess"] > 0
        r = {"id": cid, "right": (a["call"] == "beat") == up, "confidence": abs(float(a["probability_beat"]) - 0.5)}
        if cid in claude:
            r["claude"] = claude[cid]
        if cid in zain and not zain[cid]["remember"]:
            r["zain"] = zain[cid]["trust"] + sum(zain[cid]["checks"].values())
            r["checks"] = zain[cid]["checks"]
        rows.append(r)
    res = {"traces": len(rows)}
    for key in ("confidence", "claude", "zain"):
        sub = [r for r in rows if key in r]
        if len(sub) < 6:
            res[key] = {"graded": len(sub), "note": "too few graded traces"}
            continue
        res[key] = {"graded": len(sub), "auc": auc(sub, key),
                    "keep_100": keep_top(sub, key, 1.0), "keep_75": keep_top(sub, key, 0.75),
                    "keep_50": keep_top(sub, key, 0.5)}
    checks = {}
    for r in rows:
        for k, v in (r.get("checks") or {}).items():
            c = checks.setdefault(k, {"pass": [0, 0], "fail": [0, 0]})
            c["pass" if v else "fail"][0] += 1
            c["pass" if v else "fail"][1] += int(r["right"])
    res["per_check"] = {k: {s: {"n": v[s][0], "accuracy": round(v[s][1] / v[s][0], 3) if v[s][0] else None}
                            for s in ("pass", "fail")} for k, v in checks.items()}
    return res


def claude_quality(packed_grades: dict) -> dict:
    out = {}
    for _, g in (packed_grades or {}).items():
        for row in g.get("grades", []):
            q = row.get("quality")
            if isinstance(q, (int, float)):
                out[str(row.get("trace"))] = float(q)
    return out


def twin_test(oc: dict, bare: dict, twins: dict, edits: dict) -> dict:
    """Did the call move when one material fact flipped, and stay put when only tone or name changed?"""
    noise = []
    for ans in bare.values():
        ps = [float(a["probability_beat"]) for a in ans]
        if len(ps) > 1:
            m = sum(ps) / len(ps)
            noise.append(sum(abs(p - m) for p in ps) / len(ps))
    out = {"run_to_run_noise_mean_abs_dp": round(sum(noise) / len(noise), 3) if noise else None}
    for kind in ("flip", "tone", "anon"):
        rows = []
        for cid, ans in twins.get(kind, {}).items():
            if cid not in bare:
                continue
            c0, p0 = majority(bare[cid])
            c1, p1 = majority(ans)
            row = {"id": cid, "p_before": round(p0, 3), "p_after": round(p1, 3), "dp": round(p1 - p0, 3),
                   "call_changed": c0 != c1}
            if kind == "flip":
                exp = (edits.get(cid) or {}).get("flip_expected", "")
                sign = 1 if "beat" in exp else -1 if "lag" in exp else 0
                row["expected"] = exp
                row["moved_right_way"] = sign != 0 and (p1 - p0) * sign > 0
                row["call_moved_right_way"] = row["call_changed"] and ((c1 == "beat") == (sign > 0))
            rows.append(row)
        n = len(rows)
        if not n:
            continue
        s = {"cases": n, "call_changed_share": round(sum(r["call_changed"] for r in rows) / n, 3),
             "mean_abs_dp": round(sum(abs(r["dp"]) for r in rows) / n, 3), "rows": rows}
        if kind == "flip":
            s["prob_moved_right_way_share"] = round(sum(r["moved_right_way"] for r in rows) / n, 3)
            s["call_flipped_right_way_share"] = round(sum(r["call_moved_right_way"] for r in rows) / n, 3)
        out[kind] = s
    return out


def score(lab: Path = LAB, benchmark: str = DEFAULT_BENCHMARK) -> dict:
    oc = outcomes(lab, benchmark)
    packed = unseal(lab / "sealed" / "runs.sealed") if (lab / "sealed" / "runs.sealed").exists() else None
    idx = index(lab)
    nov = [r["id"] for r in idx if r["half"] == "nov"]
    octo = [r["id"] for r in idx if r["half"] == "oct"]
    runs = {arm: load_runs(arm, lab, packed) for arm in ARMS}
    nov = [i for i in nov if i in oc]
    octo = [i for i in octo if i in oc]
    res = {"benchmark": benchmark, "cases": {"oct": len(octo), "nov": len(nov),
           "nov_beat_share": round(sum(oc[i]["excess"] > 0 for i in nov) / max(1, len(nov)), 3)}, "arms_nov": {}, "arms_oct": {}, "paired_nov_vs_bare": {}}
    for arm in ("bare", "machine", "priors", "both", "season"):
        t = arm_table(arm, nov, oc, runs[arm])
        if t["n"]:
            res["arms_nov"][arm] = t
    res["arms_oct"]["bare"] = arm_table("bare", octo, oc, runs["bare"])
    for arm, t in res["arms_nov"].items():
        if arm != "bare":
            res["paired_nov_vs_bare"][arm] = paired(res["arms_nov"]["bare"], t)
    if "both" in res["arms_nov"] and "machine" in res["arms_nov"]:
        res["paired_both_vs_machine"] = paired(res["arms_nov"]["machine"], res["arms_nov"]["both"])
    if "priors" in res["arms_nov"] and "machine" in res["arms_nov"]:
        res["paired_priors_vs_machine"] = paired(res["arms_nov"]["machine"], res["arms_nov"]["priors"])
    res["rules"] = {arm: rule_scores(runs[arm], oc) for arm in ("machine", "priors", "both") if runs[arm]}
    claude = claude_quality((packed or {}).get("claude_grades") or _grader_work(lab))
    res["trace_grades"] = trace_test(oc, runs["bare"], claude, zain_grades(lab))
    edits = {}
    for f in (lab / "twins").glob("*_edits.json"):
        try:
            e = json.loads(f.read_text())
            edits[e.get("case_id") or f.name.split("_")[0]] = e
        except Exception:
            pass
    res["twins"] = twin_test(oc, {k: v for k, v in runs["bare"].items() if k in oc}, {k[5:]: runs[k] for k in ("twin_flip", "twin_tone", "twin_anon")}, edits)
    seal(res, lab / "sealed" / ("results.sealed" if benchmark == DEFAULT_BENCHMARK else f"results_{benchmark}.sealed"))
    return res


def _grader_work(lab: Path) -> dict:
    d = lab / "work" / "grader"
    return {f.stem: json.loads(f.read_text()) for f in sorted(d.glob("batch*.json")) if _json_ok(f)} if d.exists() else {}


def summary(res: dict) -> str:
    """Plain-English results (only shown after unseal)."""
    L = [f"# Earnings judgement lab: results (benchmark: {res.get('benchmark', 'spy')})\n", f"Cases: {res['cases']['oct']} October (learning half), "
         f"{res['cases']['nov']} November (test half), half beat and half lagged the market in each.\n",
         "## Test 1: which rules help (November cases)\n",
         "| Arm | Cases | Accuracy | 95% range | Brier (lower is better) | Share of 'lag' calls | Median predicted size | Median actual size |",
         "|---|---|---|---|---|---|---|---|"]
    for arm, t in res["arms_nov"].items():
        L.append(f"| {arm} | {t['n']} | {t['accuracy']:.0%} | {t['range95'][0]:.0%}-{t['range95'][1]:.0%} | "
                 f"{t['brier']} | {t['share_lag_calls']:.0%} | {t['median_predicted_size']} | {t['median_actual_size']} |")
    L.append("\nSame cases, arm vs no rules (a p-value under 0.05 means the gap is unlikely to be luck):\n")
    for arm, p in res["paired_nov_vs_bare"].items():
        L.append(f"- {arm}: {p['accuracy_gap_pts']:+} pts on {p['cases']} cases (p = {p['p_value']})")
    for k in ("paired_priors_vs_machine", "paired_both_vs_machine"):
        if k in res:
            p = res[k]
            L.append(f"- {k.replace('paired_', '').replace('_', ' ')}: {p['accuracy_gap_pts']:+} pts (p = {p['p_value']})")
    for arm, rs in res.get("rules", {}).items():
        L.append(f"\nRules cited in the {arm} arm (hit rate = share of calls citing it that came right):\n")
        for r in rs[:25]:
            L.append(f"- {r['rule']}: cited {r['calls_citing']} times, right {r['hit_rate']:.0%}")
    tg = res["trace_grades"]
    L.append("\n## Test 2: do reasoning grades flag the calls not to trust?\n")
    for key, label in (("zain", "Zain's grade"), ("claude", "Claude grader"), ("confidence", "agent's own confidence")):
        g = tg.get(key, {})
        if "auc" in g:
            L.append(f"- {label}: {g['graded']} traces; keep all {g['keep_100']['accuracy']:.0%}, top 75% "
                     f"{g['keep_75']['accuracy']:.0%}, top 50% {g['keep_50']['accuracy']:.0%}; AUC {g['auc']} (0.5 = no signal)")
        else:
            L.append(f"- {label}: {g.get('note', 'not graded yet')}")
    for k, v in tg.get("per_check", {}).items():
        L.append(f"- check '{k}': passed {v['pass']['n']} (right {v['pass']['accuracy']}), failed {v['fail']['n']} (right {v['fail']['accuracy']})")
    tw = res["twins"]
    L.append("\n## Test 3: edited copies\n")
    L.append(f"Run-to-run noise (same case, same arm): mean change in probability {tw.get('run_to_run_noise_mean_abs_dp')}")
    for kind, label in (("flip", "One material fact flipped (should move)"), ("tone", "Spin stripped (should not move)"),
                        ("anon", "Name hidden (should not move)")):
        s = tw.get(kind)
        if s:
            extra = (f"; probability moved the right way {s['prob_moved_right_way_share']:.0%}, call flipped the right way "
                     f"{s['call_flipped_right_way_share']:.0%}") if kind == "flip" else ""
            L.append(f"- {label}: {s['cases']} cases; call changed {s['call_changed_share']:.0%}; mean probability "
                     f"change {s['mean_abs_dp']}{extra}")
    return "\n".join(L) + "\n"


# ---------- grading page ----------

def grading_page(lab: Path = LAB) -> Path:
    """One self-contained HTML page: each no-rules trace (run 1) in random order with the case header,
    six checks, a trust score, and 'I remember how this stock moved'. Outcomes are not in it."""
    runs = load_runs("bare", lab)
    idx = {r["id"]: r for r in index(lab)}
    items = []
    for cid, ans in runs.items():
        if idx.get(cid, {}).get("half") != "nov":
            continue
        a = next((x for x in ans if x.get("_run", "").endswith("_r1")), ans[0])
        text = (lab / "cases" / f"{cid}.md").read_text()
        head, _, rest = text.partition("## This quarter's results press release")
        release = rest.partition("## Last quarter's results press release")[0]
        items.append({"id": cid, "head": head.strip(), "release": release.strip()[:30000],
                      "trace": {k: a.get(k) for k in FIELDS if k not in ("case_id", "rules_used", "rule_notes")}})
    random.Random(SEED + 1).shuffle(items)
    tpl = (lab / "tools" / "grade_template.html").read_text()
    html = tpl.replace("/*DATA*/null", json.dumps(items).replace("</", "<\\/"))
    out = lab / "grading" / "grade.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    return out


# ---------- command line ----------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd")
    ap.add_argument("arm", nargs="?")
    ap.add_argument("--half", default="all")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--size", type=int, default=4)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--reveal", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--benchmark", choices=list(BENCHMARKS), default=DEFAULT_BENCHMARK)
    a = ap.parse_args(argv)
    if a.cmd == "jobs":
        js = jobs(a.arm, a.half, a.runs)
        print(json.dumps(js) if a.json else f"{len(js)} runs to do for arm {a.arm}")
    elif a.cmd == "prompts":
        for j in jobs(a.arm, a.half, a.runs):
            print(agent_prompt(j))
    elif a.cmd == "batches":
        bdir = WORK / "batches"
        bdir.mkdir(parents=True, exist_ok=True)
        for old in bdir.glob(f"{a.arm}_*.md"):
            old.unlink()
        names = []
        for i, b in enumerate(batches(jobs(a.arm, a.half, a.runs), a.size)):
            f = bdir / f"{a.arm}_{i:03d}.md"
            f.write_text(batch_prompt(b) + "\n")
            names.append(f.stem)
        print(len(names), "batches:", " ".join(names))
    elif a.cmd == "check":
        bad = 0
        for cid, f in run_files(a.arm):
            _, probs = check_answer(f, cid)
            if probs:
                bad += 1
                print(f.name, probs)
        print(f"{bad} answers with problems")
    elif a.cmd == "pack":
        print(pack())
    elif a.cmd == "learner-input":
        print(learner_input())
    elif a.cmd == "twins-pick":
        print(twins_pick())
    elif a.cmd == "twins-apply":
        print(json.dumps(twins_apply(), indent=1))
    elif a.cmd == "grader-jobs":
        print(json.dumps(grader_jobs()))
    elif a.cmd == "priors-check":
        print(priors_ready()[1])
    elif a.cmd == "grading-page":
        print(grading_page())
    elif a.cmd == "score":
        res = score(benchmark=a.benchmark)
        print(summary(res) if a.reveal else "Scored and sealed into lab/sealed/results.sealed (not shown: blind test).")
    elif a.cmd == "unseal":
        ok, why = priors_ready()
        graded = bool(zain_grades())
        if not a.force and not (ok and graded):
            print("Not yet. " + (why if not ok else "No grades file in lab/grades/ yet (download it from the grading page)."))
            return 1
        res = score(benchmark=a.benchmark)
        out = LAB / "results" / "results.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(summary(res))
        rules = SEALED / "machine_rules.sealed"
        if rules.exists():
            (LAB / "results" / "machine_rules.md").write_text(unseal(rules)["rules"])
        print(f"Unsealed: {out}")
    else:
        ap.error(f"unknown command {a.cmd}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
