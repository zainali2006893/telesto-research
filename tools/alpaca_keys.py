#!/usr/bin/env python3
"""Your Alpaca keys, kept in one local file that git never sees.

Set them up once:
    ./pod setup alpaca          (asks for the key ID, the secret and paper/live; the secret isn't shown as you type)

Where they live: .env in the pod folder, readable only by you (chmod 600). .gitignore lists .env, so it is
never committed. Environment variables with the same names win over the file, if you prefer those.

    ALPACA_API_KEY_ID=...
    ALPACA_API_SECRET_KEY=...
    ALPACA_ACCOUNT=paper        (or live: which account the read-only positions copy comes from)

Agents can't read this file (agent_runner denies it) and the app never serves or opens it.
The pod only ever READS from Alpaca: prices, quotes, option prices, your positions. It has no order code at all.
"""
from __future__ import annotations

import getpass
import os
import sys
from pathlib import Path

POD = Path(__file__).resolve().parent.parent
KEY_FILE = ".env"
NAMES = ("ALPACA_API_KEY_ID", "ALPACA_API_SECRET_KEY", "ALPACA_ACCOUNT")


def path(pod: Path = POD) -> Path:
    return Path(pod) / KEY_FILE


def read_file(pod: Path = POD) -> dict[str, str]:
    p = path(pod)
    out: dict[str, str] = {}
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        if k.startswith("export "):
            k = k[len("export "):].strip()
        if k in NAMES:
            out[k] = v.strip().strip('"').strip("'")
    return out


def load(pod: Path = POD, env: dict | None = None) -> dict[str, str]:
    """File first, then environment variables on top. ALPACA_ACCOUNT defaults to paper."""
    env = os.environ if env is None else env
    keys = read_file(pod)
    keys.update({k: env[k] for k in NAMES if env.get(k)})
    acct = keys.get("ALPACA_ACCOUNT", "paper").strip().lower()
    keys["ALPACA_ACCOUNT"] = acct if acct in ("paper", "live") else "paper"
    return keys


def have(keys: dict) -> bool:
    return bool(keys.get("ALPACA_API_KEY_ID") and keys.get("ALPACA_API_SECRET_KEY"))


def headers(keys: dict) -> dict[str, str]:
    return {"APCA-API-KEY-ID": keys["ALPACA_API_KEY_ID"], "APCA-API-SECRET-KEY": keys["ALPACA_API_SECRET_KEY"],
            "Accept": "application/json"}


def gitignored(pod: Path = POD) -> bool:
    gi = Path(pod) / ".gitignore"
    return gi.exists() and any(line.strip() in (".env", "/.env") for line in gi.read_text().splitlines())


def save(pod: Path, key_id: str, secret: str, account: str = "paper") -> Path:
    key_id, secret, account = key_id.strip(), secret.strip(), (account.strip().lower() or "paper")
    if not key_id or not secret:
        raise ValueError("both the key ID and the secret are needed")
    if account not in ("paper", "live"):
        raise ValueError("account must be paper or live")
    if any(c in key_id + secret for c in "\n\r= "):
        raise ValueError("that doesn't look like an Alpaca key (spaces or '=' in it)")
    p = path(pod)
    keep = [l for l in (p.read_text(encoding="utf-8").splitlines() if p.exists() else [])
            if not any(l.strip().startswith(n + "=") or l.strip().startswith("export " + n + "=") for n in NAMES)]
    lines = keep + ["# Alpaca keys for the pod (read-only use). Never commit this file.",
                    f"ALPACA_API_KEY_ID={key_id}", f"ALPACA_API_SECRET_KEY={secret}", f"ALPACA_ACCOUNT={account}"]
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(p, 0o600)
    return p


def setup(pod: Path = POD, ask=input, ask_secret=getpass.getpass, out=print) -> int:
    out("Link Alpaca (read-only). Keys come from alpaca.markets -> your dashboard -> API Keys.\n"
        "Paper keys come from the Paper Trading dashboard, live keys from the live one. Either kind reads market data.")
    if not gitignored(pod):
        out("Stopping: .env is not in .gitignore here, so the keys could end up in git. Run `git pull` first.")
        return 1
    key_id = ask("API key ID: ")
    secret = ask_secret("Secret key (hidden): ")
    account = ask("Which account should the positions copy read, paper or live? [paper]: ") or "paper"
    try:
        p = save(pod, key_id, secret, account)
    except ValueError as ex:
        out(f"Not saved: {ex}.")
        return 1
    out(f"Saved to {p.name} (only you can read it; git ignores it). Next: ./pod refresh, or just open the app.")
    return 0


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["status"]:
        k = load()
        print(f"Alpaca linked: {'yes' if have(k) else 'no'} · positions account: {k['ALPACA_ACCOUNT']} · "
              f"key file: {'present' if path().exists() else 'none'}")
        return 0
    return setup()


if __name__ == "__main__":
    sys.exit(main())
