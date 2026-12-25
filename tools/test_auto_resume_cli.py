"""Offline: routing 'continue' to the OpenCode CLI whose own database holds the chat.

Two OpenCode installs (official Desktop and another channel) each keep their own chat database
(opencode.db, opencode-stable.db, ...).  Handing a session id to the other install's CLI makes it create
a brand-new chat named 'continue' instead of continuing the old one.  Fake databases only; nothing here
starts a real CLI or touches the real %LOCALAPPDATA%.

usage: python tools\\test_auto_resume_cli.py
"""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
SRC = Path(__file__).resolve().parent.parent / "src"
base = Path(tempfile.mkdtemp(prefix="openhop-arc-test-"))
fake = base / "fake_localappdata"
(fake / "openhop" / "guard").mkdir(parents=True, exist_ok=True)
os.environ["LOCALAPPDATA"] = str(fake)
sys.path.insert(0, str(SRC))
import auto_resume as ar  # noqa: E402

assert str(ar.GUARD_DIR).startswith(str(fake)), ar.GUARD_DIR
ar.CONTINUE_DIR = base / "continue"
res = []


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def make_db(name, sessions, messages=()):
    """sessions: [(id, directory)], messages: [(session_id, type, time_created, seq)]"""
    db = base / name
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE session_v2 (id TEXT PRIMARY KEY, directory TEXT, title TEXT, "
                "time_archived INTEGER, time_updated INTEGER)")
    con.execute("CREATE TABLE session_message (session_id TEXT, type TEXT, time_created INTEGER, seq INTEGER)")
    for sid, directory in sessions:
        con.execute("INSERT INTO session_v2 VALUES (?,?,?,NULL,1)", (sid, directory, sid))
    con.executemany("INSERT INTO session_message VALUES (?,?,?,?)", messages)
    con.commit()
    con.close()
    return db


# ---- two OpenCode installs, each with its own chat database -------------------------------------------
DB_A = make_db("opencode-stable.db", [("ses_a1", "C:\\work\\a")],
               [("ses_a1", "user", 1000, 1)])
DB_B = make_db("opencode.db", [("ses_b1", "C:\\work\\b")],
               [("ses_b1", "user", 1000, 1)])
CLI_A, CLI_B = "cli-official.exe", "cli-stable.exe"
ALL_DBS = [DB_B, DB_A]   # most recently used first, like the real helper

ar._all_chat_dbs = lambda: list(ALL_DBS)
ar.find_opencode_clis = lambda: [CLI_A, CLI_B]
ar._cli_db_path = lambda cli: {CLI_A: DB_B, CLI_B: DB_A}.get(cli)
ar._resume_cli = lambda: (CLI_A, "")

check("session in first CLI's database -> that CLI", ar._cli_for_session("ses_b1") == (CLI_A, ""))
check("session in second CLI's database -> that CLI", ar._cli_for_session("ses_a1") == (CLI_B, ""))
unknown = ar._cli_for_session("ses_missing")
check("unknown session is skipped, never sent to a CLI", unknown[0] is None and "database" in unknown[1])

# CLI that can't name its database (older build / test double): only trust sessions openhop can see
ar._cli_db_path = lambda cli: None
ar.find_opencode_clis = lambda: [CLI_A]
check("fallback trusts a mapped CLI when its DB can't be queried", ar._cli_for_session("ses_a1") == (CLI_A, ""))
check("fallback still refuses unknown/chats from no known database", ar._cli_for_session("ses_missing")[0] is None)
ar.find_opencode_clis = lambda: []
check("no CLI listed -> _resume_cli fallback, still validated against databases",
      ar._cli_for_session("ses_b1") == (CLI_A, ""))
check("no CLI listed -> unknown session refused", ar._cli_for_session("ses_missing")[0] is None)
ar.find_opencode_clis = lambda: [CLI_A, CLI_B]
ar._cli_db_path = lambda cli: {CLI_A: DB_B, CLI_B: DB_A}.get(cli)

# ---- helpers search every chat database, not only the most recent one --------------------------------
check("_session_directory finds a chat in the older database", ar._session_directory("ses_a1") == "C:\\work\\a")
check("continue_arrived sees a new user message in the older database", ar.continue_arrived("ses_a1", 500) is True)
check("continue_arrived sees no message before it in the older database", ar.continue_arrived("ses_a1", 2000) is False)
check("continue_arrived still None for an unknown chat", ar.continue_arrived("ses_missing", 0) is None)

# ---- resume_sessions runs 'continue' on the right CLI per chat ---------------------------------------
calls = []


class FakeProc:
    returncode = 0

    def poll(self):
        return 0

    def wait(self, timeout=None):
        return 0


def fake_popen(cmd, **kwargs):
    calls.append(list(cmd))
    return FakeProc()


ar.subprocess.Popen = fake_popen
ar._verify = lambda jobs: None
ar._save_result = lambda sid, ok, reason="": None
ar._stop_stale_continue = lambda cli, sid: None
ar._session_directory = lambda sid: str(base)
sent, notes = ar.resume_sessions(["ses_a1", "ses_b1", "ses_missing"])
check("resume_sessions dispatched two known chats", sent == 2, f"sent={sent} notes={notes}")
check("chat A went to CLI B (its database's CLI)",
      [CLI_B, "run", "--session", "ses_a1", "continue"] in calls, str(calls))
check("chat B went to CLI A (its database's CLI)",
      [CLI_A, "run", "--session", "ses_b1", "continue"] in calls, str(calls))
check("unknown chat launched nothing", len(calls) == 2 and all("ses_missing" not in c for c in calls), str(calls))
check("notes mention the skipped chat", any("ses_missing"[:12] in n for n in notes), str(notes))

# ---- resume_active_session (no explicit list) also follows the chat's own CLI -------------------------
calls.clear()
ar.get_latest_session_info = lambda: ("ses_a1", str(base), "Chat A")
ar.clear_opencode_free_limit = lambda: 0
ar.is_auto_resume_enabled = lambda: True
ok, msg = ar.resume_active_session()
check("resume_active_session dispatched to the owning CLI",
      ok and calls == [[CLI_B, "run", "--session", "ses_a1", "continue"]], f"ok={ok} calls={calls} msg={msg}")

print(f"{sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
