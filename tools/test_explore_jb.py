"""Offline: a JB replaces the whole AGENTS.md, the user's own file is kept as AGENTS.md.old and comes back on removal.

Run: python tools\\test_explore_jb.py <scratch dir>   (fake LOCALAPPDATA, no network, temp project folders)
"""
import os
import sys
import tempfile
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
os.environ["LOCALAPPDATA"] = str(Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()) / "fake_lad_jb")
sys.path.insert(0, str(SRC))
import explore  # noqa: E402

res = []


def check(name, ok, detail=""):
    res.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


ITEMS = {
    "x_JBaaaaaaaa": {"kind": "jb", "slug": "estricto", "title": "Estricto", "handle": "a", "text": "# JB uno\n- regla 1"},
    "x_JBbbbbbbbb": {"kind": "jb", "slug": "duro", "title": "Duro", "handle": "b", "text": "# JB dos\n- regla 2"},
}


def fake_call(method, path, body=None, auth=False, timeout=15.0):
    if path.startswith("/item"):
        iid = path.split("id=")[-1]
        return {"ok": True, "item": {"id": iid, **ITEMS[iid]}}
    return {"ok": True}


explore._call = fake_call
proj = Path(tempfile.mkdtemp())
explore.project_dir = lambda raw: proj
agents = proj / "AGENTS.md"
read = lambda p: p.read_text(encoding="utf-8")  # noqa: E731

# 1. With the user's own AGENTS.md: replaced whole, the original kept as .old, back on removal.
agents.write_text("mis reglas\n", encoding="utf-8")
r = explore.install("x_JBaaaaaaaa", "project", str(proj))
check("install: AGENTS.md is the JB, whole", r["ok"] and read(agents) == "# JB uno\n- regla 1\n", read(agents))
check("install: the user's file is AGENTS.md.old", read(proj / "AGENTS.md.old") == "mis reglas\n")
r = explore.uninstall("x_JBaaaaaaaa", "project", str(proj))
check("remove: the user's AGENTS.md is back, no .old left",
      r["ok"] and read(agents) == "mis reglas\n" and not (proj / "AGENTS.md.old").exists(), r.get("message"))

# 2. An AGENTS.md.old the user already had is never touched: the backup goes to .old-2.
(proj / "AGENTS.md.old").write_text("viejo del usuario\n", encoding="utf-8")
explore.install("x_JBaaaaaaaa", "project", str(proj))
check("existing .old untouched, backup in .old-2",
      read(proj / "AGENTS.md.old") == "viejo del usuario\n" and read(proj / "AGENTS.md.old-2") == "mis reglas\n")

# 3. Swapping JBs keeps the user's original backup, not the first JB.
explore.install("x_JBbbbbbbbb", "project", str(proj))
recs = [v for v in explore._read_installed().values() if v.get("kind") == "jb"]
check("swap: only the new JB is recorded, same backup",
      len(recs) == 1 and recs[0]["title"] == "Duro" and recs[0]["backup"].endswith("AGENTS.md.old-2"), str(recs))
check("swap: AGENTS.md is the second JB", read(agents) == "# JB dos\n- regla 2\n")

# 4. Edits on top of the JB are kept as .jb-edited on removal; the original still comes back.
agents.write_text("# JB dos\n- regla 2\n- mi cambio\n", encoding="utf-8")
r = explore.uninstall("x_JBbbbbbbbb", "project", str(proj))
check("remove after edits: edits kept in .jb-edited, original back",
      read(proj / "AGENTS.md.jb-edited").endswith("- mi cambio\n") and read(agents) == "mis reglas\n", r.get("message"))

# 5. No AGENTS.md before: removing leaves none.
proj2 = Path(tempfile.mkdtemp())
explore.project_dir = lambda raw: proj2
explore.install("x_JBaaaaaaaa", "project", str(proj2))
explore.uninstall("x_JBaaaaaaaa", "project", str(proj2))
check("no AGENTS.md before -> none after", not (proj2 / "AGENTS.md").exists() and not list(proj2.iterdir()),
      str(list(proj2.iterdir())))

print(f"{sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
