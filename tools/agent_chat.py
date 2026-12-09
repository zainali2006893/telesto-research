"""Talk to the conversation agents (A0 Sparring partner, A7 Synthesis coach, A10 Map coach) inside the app, not in Terminal.

Each message you send is one Claude Code turn with your Pro login:
    claude -p "<your message>" --resume <session> --output-format json  (+ the same deny rules as every agent)
The first turn starts the skill ("/a7-synthesis-coach CBRS before"); later turns resume the same session,
so the agent remembers the conversation. Plain Python around it, no AI in this file.

The house rules hold on every turn:
  - the Gatekeeper is asked before a chat starts, and the agent reads only its input bundle
  - your files (notes, thesis, memo, rules sheet, worldview...) are snapshotted and put back if touched
  - raw/ must not change
  - every reply is scanned for trade talk (rule 12) and flagged if any slips through
  - the agent's own log (desk/sparring/<date>.md, agents/coach_notes.md) is checked after each turn
Conversations are saved in runs/chats/<id>.json (private, never in git).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_inputs  # noqa: E402
import agent_runner as ar  # noqa: E402
import check_agent_output  # noqa: E402
import usage  # noqa: E402

POD = Path(__file__).resolve().parent.parent
TURN_TIMEOUT_S = 15 * 60
MAX_MESSAGE = 20_000
# A0 may check a claim on the web; the map coach may fetch a fact when you ask (both skills say: cite the link)
EXTRA_TOOLS = {"A0": ["WebSearch"], "A10": ["WebSearch", "WebFetch"]}
TURN_CAP = 12        # tool steps per reply: one reply never runs away with the 5-hour limit
LONG_CHAT = 24       # messages: past this the app suggests a new conversation (every reply re-reads the whole chat)
MODES = {"A0": ["", "review", "premortem"], "A7": ["", "before", "after"], "A10": ["", "worldview", "news"], "A14": [""]}
_locks: dict[str, threading.Lock] = {}
_guard = threading.Lock()


class ChatError(Exception):
    pass


def chats_dir(pod: Path) -> Path:
    return pod / "runs" / "chats"


def _path(pod: Path, cid: str) -> Path:
    if not re.fullmatch(r"[\w\-]{5,80}", cid or ""):
        raise ChatError("unknown conversation")
    return chats_dir(pod) / f"{cid}.json"


def load(pod: Path, cid: str) -> dict:
    p = _path(pod, cid)
    if not p.exists():
        raise ChatError("unknown conversation")
    return json.loads(p.read_text(encoding="utf-8"))


def _save(pod: Path, chat: dict) -> None:
    p = _path(pod, chat["id"])
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(chat, indent=1), encoding="utf-8")
    tmp.replace(p)


def list_chats(pod: Path, agent: str = "", ticker: str = "", limit: int = 20) -> list[dict]:
    out = []
    for p in sorted(chats_dir(pod).glob("*.json"), reverse=True):
        try:
            c = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if (not agent or c["agent"] == agent) and (not ticker or c.get("ticker", "") == ticker):
            out.append(c)
        if len(out) >= limit:
            break
    return out


TITLE_ASK = ("\n\n(House note, not from Zain: end this first reply with one last line `Title: ` plus 3 to 6 plain words "
             "naming the topic, for the conversation list. It is removed before he sees the reply.)")
TITLE_LINE = re.compile(r"(?im)\n?^[ \t]*\**title\**[ \t]*:[ \t]*(.{2,80}?)[ \t]*$\s*\Z")
TITLE_WORDS = 7


def auto_title(text: str) -> str:
    """A first stand-in title from the first words of your first message."""
    words = re.sub(r"\s+", " ", re.sub(r"[#*`>\[\]_]", "", text or "")).strip().split(" ")
    t = " ".join(words[:TITLE_WORDS]).rstrip(",.;:!?")
    return (t + "…") if len(words) > TITLE_WORDS else t


def take_title(text: str) -> tuple[str, str]:
    """(reply without its Title: line, the title) from the agent's first reply."""
    m = TITLE_LINE.search(text or "")
    if not m:
        return text, ""
    return text[:m.start()].rstrip(), m.group(1).strip().strip("\"'`.").strip()


def title(chat: dict) -> str:
    return (chat.get("title") or "").strip()


def has_you(chat: dict) -> bool:
    return any(m.get("who") == "you" for m in chat.get("messages", []))


def rename(pod: Path, cid: str, new: str) -> dict:
    """Your name for a conversation. Once you name it, nothing ever renames it again."""
    new = re.sub(r"\s+", " ", (new or "")).strip()[:80]
    if not new:
        raise ChatError("type a name first")
    chat = load(pod, cid)
    chat["title"], chat["title_by"] = new, "you"
    _save(pod, chat)
    return chat


def when(chat: dict, today: dt.date | None = None) -> str:
    """Plain date for the conversation list: Today 14:05, Yesterday, 8 Dec."""
    today = today or dt.date.today()
    try:
        t = dt.datetime.fromisoformat(chat.get("started", ""))
    except ValueError:
        return ""
    if t.date() == today:
        return f"Today {t:%H:%M}"
    if t.date() == today - dt.timedelta(days=1):
        return "Yesterday"
    return f"{t.day} {t:%b}" + (f" {t.year}" if t.year != today.year else "")


def label(chat: dict) -> str:
    who = {"A0": "A0 Sparring partner", "A7": "A7 Synthesis coach", "A10": "A10 Map coach",
           "A14": "Behavioural sparring partner"}.get(chat["agent"], chat["agent"])
    return who + (f" · {chat['ticker']}" if chat.get("ticker") else "") + (f" ({chat['mode']})" if chat.get("mode") else "")


def command(chat: dict, prompt: str) -> list[str]:
    agent, ticker = chat["agent"], chat.get("ticker") or None
    cmd = [ar.claude_bin() or "claude", "-p", prompt]
    if chat.get("session_id"):
        cmd += ["--resume", chat["session_id"]]
    cmd += ["--permission-mode", "acceptEdits",
            "--allowedTools", "Bash(python3 tools/*)", *EXTRA_TOOLS.get(agent, []),
            "--disallowedTools", *ar.disallowed(agent, ticker), *ar.ONE_SHOT_OFF,
            "--max-turns", str(TURN_CAP), *ar.lean_rules(), "--output-format", "json"]
    return cmd


def start(pod: Path, agent: str, ticker: str = "", mode: str = "", wait: bool = False,
          now: dt.datetime | None = None, first: str = "") -> dict:
    """Gate check, input bundle, then the agent's opening turn. Returns the new conversation.
    With `first` (your first message), the opening and your message go in ONE call instead of two."""
    first = (first or "").strip()
    if len(first) > MAX_MESSAGE:
        raise ChatError("message too long (20,000 characters max)")
    agent, ticker, mode = agent.upper(), (ticker or "").upper(), (mode or "").lower()
    if agent not in ar.INTERACTIVE:
        raise ChatError(f"{agent} isn't a conversation agent: use its Run button")
    if mode not in MODES[agent]:
        raise ChatError(f"{agent} has no mode '{mode}'")
    if not ar.claude_bin():
        raise ChatError("Claude Code isn't installed or isn't on PATH")
    spec = agent_inputs.SPECS[agent]
    ar.refresh_read_throughs(agent, pod)
    if spec.desk:
        ticker = ""
        ok, msg, _ = agent_inputs.build(agent, None, pod)
    else:
        if not ticker or not (pod / "names" / ticker).is_dir():
            raise ChatError(f"names/{ticker}/ doesn't exist")
        ok, why = ar.gate(agent, ticker, pod)
        if not ok:
            raise ChatError(f"BLOCKED: {why}")
        ok, msg, _ = agent_inputs.build(agent, pod / "names" / ticker, pod)
    if not ok:
        raise ChatError(msg)
    ar.ensure_skills(pod)
    now = now or dt.datetime.now()
    cid = f"{now:%Y-%m-%d-%H%M%S}-{agent}" + (f"-{ticker}" if ticker else "")
    chat = {"id": cid, "agent": agent, "ticker": ticker, "mode": mode, "session_id": None,
            "started": now.isoformat(timespec="seconds"), "status": "idle", "messages": [],
            "title": auto_title(first), "title_by": "auto" if first else ""}
    _save(pod, chat)
    opening = f"/{ar.SKILLS[agent]}" + (f" {ticker}" if ticker else "") + (f" {mode}" if mode else "")
    if first:
        opening += "\n\nZain's first message:\n" + first
    _begin(pod, chat, opening + TITLE_ASK, shown=first or None, wait=wait)
    return load(pod, cid)


def send(pod: Path, cid: str, text: str, wait: bool = False) -> dict:
    text = (text or "").strip()
    if not text:
        raise ChatError("type a message first")
    if len(text) > MAX_MESSAGE:
        raise ChatError("message too long (20,000 characters max)")
    chat = load(pod, cid)
    if chat["status"] == "thinking":
        raise ChatError("the agent is still answering your last message")
    if not chat.get("session_id"):
        raise ChatError("this conversation never started: start a new one")
    if not has_you(chat) and chat.get("title_by") != "you":   # named after your first message
        chat["title"], chat["title_by"] = auto_title(text), "auto"
    _begin(pod, chat, text, shown=text, wait=wait)
    return load(pod, cid)


def _lock(cid: str) -> threading.Lock:
    with _guard:
        return _locks.setdefault(cid, threading.Lock())


def _begin(pod: Path, chat: dict, prompt: str, shown: str | None, wait: bool) -> None:
    lock = _lock(chat["id"])
    if not lock.acquire(blocking=False):
        raise ChatError("the agent is still answering your last message")
    if shown is not None:
        chat["messages"].append({"who": "you", "text": shown, "at": dt.datetime.now().isoformat(timespec="seconds")})
    chat["status"] = "thinking"
    _save(pod, chat)

    def work():
        try:
            _turn(pod, chat, prompt)
        finally:
            lock.release()
    if wait:
        work()
    else:
        threading.Thread(target=work, daemon=True).start()


def parse_reply(out: str) -> tuple[str, str | None, bool]:
    """(text, session_id, is_error) from `claude -p --output-format json` output."""
    for line in reversed(out.strip().splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            j = json.loads(line)
        except ValueError:
            continue
        if isinstance(j, dict) and ("result" in j or j.get("type") == "result"):
            return str(j.get("result") or ""), j.get("session_id"), bool(j.get("is_error"))
    try:
        j = json.loads(out)
        if isinstance(j, dict):
            return str(j.get("result") or ""), j.get("session_id"), bool(j.get("is_error"))
    except ValueError:
        pass
    return out.strip(), None, True


def result_event(out: str) -> dict | None:
    """The "result" JSON object in `claude -p --output-format json` output, for the token log."""
    for line in reversed((out or "").strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                j = json.loads(line)
            except ValueError:
                continue
            if isinstance(j, dict) and ("usage" in j or j.get("type") == "result"):
                return j
    return None


def _turn(pod: Path, chat: dict, prompt: str) -> None:
    agent, ticker = chat["agent"], chat.get("ticker") or None
    notes: list[str] = []
    before, raw_before, t0 = ar.snapshot(pod), ar.raw_state(pod), time.time()
    log_path = ar.output_path(agent, ticker, pod)
    log_before = log_path.read_bytes() if log_path.exists() else None
    text, sid, err = "", None, True
    try:
        proc = subprocess.run(command(chat, prompt), cwd=pod, env=ar.agent_env(), capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=TURN_TIMEOUT_S)
        out = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        if ar.logged_out(out):
            text, err = ar.LOGIN_HINT, True
        else:
            text, sid, err = parse_reply(proc.stdout or out)
            ev = result_event(proc.stdout or "")
            if ev:
                usage.record(pod, "chat", agent, ticker, usage.from_result(ev), note=chat["id"])
                if ev.get("subtype") == "error_max_turns":
                    notes.append(f"It hit the limit of {TURN_CAP} steps for one reply. Send 'go on' to let it finish.")
                    err = not text
            if proc.returncode not in (0, None) and not text:
                text = f"Claude Code stopped with exit code {proc.returncode}."
    except subprocess.TimeoutExpired:
        text = "No answer after 15 minutes, so the turn was stopped. Send your message again."
    except OSError as ex:
        text = f"Couldn't start Claude Code: {ex}"
    finally:
        q = pod / "runs" / "chats" / f"{chat['id']}_quarantine"
        changed = ar.restore(pod, before, q, since=t0)
        raw_after = ar.raw_state(pod)
    if changed:
        notes.append(f"The agent touched {len(changed)} of your files; they were put back: " + ", ".join(changed))
    if raw_after != raw_before:
        notes.append("raw/ changed during this turn: run raw_guard verify")
    talk = check_agent_output.trade_talk(text)
    if talk:
        notes.append("Trade talk in this reply (house rule 12: ignore it): " + "; ".join(talk))
    if log_path.exists() and log_path.read_bytes() != log_before:
        memo = (pod / "names" / ticker / "memo.md") if (agent == "A7" and ticker) else None
        probs = check_agent_output.check(agent, log_path, memo=memo if memo and memo.exists() else None, pod=pod)
        rel = log_path.relative_to(pod).as_posix()
        notes.append(f"Log {rel}: " + ("check PASS" if not probs else "check FAIL: " + "; ".join(probs[:3])))
    chat = load(pod, chat["id"])
    if not any(m.get("who") == "agent" for m in chat["messages"]):   # first reply: take its Title: line
        text, t = take_title(text)
        if t and chat.get("title_by") != "you":
            chat["title"], chat["title_by"] = t, "agent"
    if sid:
        chat["session_id"] = sid
    chat["messages"].append({"who": "agent", "text": text or "(no reply)", "error": err,
                             "notes": notes, "at": dt.datetime.now().isoformat(timespec="seconds")})
    if len(chat["messages"]) >= LONG_CHAT and not chat.get("long_hint"):
        chat["long_hint"] = True
        chat["messages"][-1]["notes"].append(
            "This conversation is getting long: every reply re-reads all of it, so each one costs more of your "
            "limit. For a new topic, press New conversation.")
    chat["status"] = "idle"
    _save(pod, chat)


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["list", "show"])
    ap.add_argument("id", nargs="?")
    ap.add_argument("--pod", default=str(POD))
    a = ap.parse_args(argv)
    pod = Path(a.pod)
    if a.cmd == "list":
        for c in list_chats(pod):
            print(f"{c['id']}  {title(c) or label(c)}  {len(c['messages'])} message(s)")
        return 0
    c = load(pod, a.id or "")
    print(label(c))
    for m in c["messages"]:
        print(f"\n[{m['who']}] {m['text']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
