"""Small helper to update QA_AUDIT/STATE.json atomically.

Usage (python qa_state.py <cmd> ...):
  beat [next_step]                  refresh heartbeat (and optionally next_step)
  phase <id> <status> [note]        status: pending|in_progress|done|blocked
  add <list> <json-object>          append to bugs|fixes|tests|events
  set <key> <json-value>            set a top-level key
  git                               refresh branch and last commits
  show                              print phase summary
"""
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime

REPO = r"C:\Users\user\Desktop\satti-seller"
STATE = os.path.join(REPO, "QA_AUDIT", "STATE.json")


def now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def load() -> dict:
    with open(STATE, encoding="utf-8-sig") as f:
        return json.load(f)


def save(st: dict) -> None:
    st["heartbeat"] = now()
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(STATE), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)
    os.replace(tmp, STATE)


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", REPO, *args], capture_output=True, text=True, encoding="utf-8").stdout.strip()


def main() -> None:
    cmd, rest = sys.argv[1], sys.argv[2:]
    st = load()
    if cmd == "beat":
        if rest:
            st["next_step"] = rest[0]
    elif cmd == "phase":
        pid, status = rest[0], rest[1]
        for ph in st["phases"]:
            if ph["id"] == pid:
                ph["status"] = status
                ph["updated"] = now()
                if len(rest) > 2:
                    ph.setdefault("notes", []).append(f"{now()} {rest[2]}")
                break
        else:
            sys.exit(f"unknown phase {pid}")
        st["current_phase"] = pid
    elif cmd == "add":
        if rest[1].lstrip().startswith("{"):
            item = json.loads(rest[1])
        else:  # key=value pairs (PowerShell 5.1 strips quotes from JSON args)
            item = dict(a.split("=", 1) for a in rest[1:])
        item.setdefault("at", now())
        st.setdefault(rest[0], []).append(item)
    elif cmd == "set":
        st[rest[0]] = json.loads(rest[1])
    elif cmd == "git":
        st["branch"] = git("branch", "--show-current")
        st["last_commits"] = git("log", "--oneline", "-5").splitlines()
    elif cmd == "show":
        for ph in st["phases"]:
            print(f'{ph["id"]:<4} {ph["status"]:<12} {ph["name"]}')
        print("next:", st.get("next_step"))
        return
    save(st)


if __name__ == "__main__":
    main()
