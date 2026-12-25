"""Offline: Zen Guard in VPN mode (manual + automatic server change) and single-proxy/rotation edge cases.
Never touches the real openhop install: LOCALAPPDATA points at a fresh temporary folder.
usage: python tools\\test_vpn_guard.py [scratch dir]
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import types
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
SRC = Path(__file__).resolve().parent.parent / "src"
base = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="openhop-vpn-guard-"))
fake = base / "fake_localappdata_vpnguard"
(fake / "openhop" / "guard").mkdir(parents=True, exist_ok=True)
for rel in ("app_settings.json", "guard/state.json", "guard/guard.json", "guard/ip_probe.json"):
    (fake / "openhop" / rel).unlink(missing_ok=True)
os.environ["LOCALAPPDATA"] = str(fake)
sys.path.insert(0, str(SRC))

res: list[bool] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    res.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


# ---- fake vpn_detect (no registry / network / VPN apps touched) -----------------------------------------------
VPN = {"id": "norton", "exit": "51.0.0.1", "auto": False, "places": ["Spain", "France", "Italy"], "calls": []}
vpn_mod = types.ModuleType("vpn_detect")
vpn_mod.get_vpn = lambda vid: {"name": {"norton": "Norton VPN", "windscribe": "Windscribe", "wireguard": "WireGuard"}.get(vid, vid)}
vpn_mod.vpn_exit_ip = lambda vid, timeout=6.0: VPN["exit"]
vpn_mod.can_change_server = lambda vid: VPN["auto"] and vid != "norton"
vpn_mod.vpn_bind_address = lambda vid, max_age=2.0: ("127.0.0.1", 2) if VPN["exit"] else None


def change_server(vid, tried):
    VPN["calls"].append(list(tried))
    for place in VPN["places"]:
        if place not in tried:
            return {"ok": True, "place": place, "message": ""}
    return {"ok": False, "place": "", "message": "no places left"}


vpn_mod.change_server = change_server
vpn_mod.launch_app = lambda vid: True
sys.modules["vpn_detect"] = vpn_mod

# ---- fake wg_manager -------------------------------------------------------------------------------------------
WG = {"conf": "a.conf", "confs": ["a.conf", "b.conf", "c.conf"], "exits": {}, "started": 0}
wg_mod = types.ModuleType("wg_manager")
wg_mod.current_conf = lambda: WG["conf"]
wg_mod.record_exit = lambda name, ip: WG["exits"].__setitem__(name, ip)
wg_mod.list_confs = lambda: list(WG["confs"])
wg_mod.set_current = lambda conf: WG.__setitem__("conf", conf)
wg_mod._label = lambda conf: conf
wg_mod.next_conf = lambda tried, is_burnt=lambda ip: False: next(
    (c for c in WG["confs"] if c not in tried and not is_burnt(WG["exits"].get(c, ""))), "")
wg_mod.ensure_running = lambda download_if_missing=False: (WG.__setitem__("started", WG["started"] + 1), (True, "ok"))[1]
sys.modules["wg_manager"] = wg_mod

# ---- fake auto_resume (delivery result is controlled) ---------------------------------------------------------
sent: list[list[str]] = []
AR = {"ok": True}
ar_mod = types.ModuleType("auto_resume")
ar_mod.is_auto_resume_enabled = lambda: True
ar_mod.clear_opencode_free_limit = lambda: 0
ar_mod.resume_active_session = lambda sids=None: (sent.append(list(sids or [])), (AR["ok"], "done" if AR["ok"] else "no CLI"))[1]
sys.modules["auto_resume"] = ar_mod

import zen_guard as g  # noqa: E402
import proxy_chain as pc  # noqa: E402
# Safety: never let an in-process test runner touch the real %LOCALAPPDATA%\openhop settings/state.
if not str(pc.EGRESS_CONFIG_FILE).lower().startswith(str(fake).lower()):
    raise SystemExit(f"test_vpn_guard: refusing to use real config {pc.EGRESS_CONFIG_FILE}")
if not str(g.GUARD_LOG_FILE).lower().startswith(str(fake).lower()):
    raise SystemExit(f"test_vpn_guard: refusing to use real guard log {g.GUARD_LOG_FILE}")

MODE = ["vpn"]
VERDICT = ["works"]
g._egress_mode = lambda: MODE[0]
g._vpn_id = lambda: VPN["id"]
g._turbo_report = lambda *a, **k: None
g._turbo_sync = lambda *a, **k: None
g._usage = lambda *a, **k: None
g._usage_verdict = lambda *a, **k: None
g._save_state = lambda st: None
g._test_ip_first = lambda state, sids: VERDICT[0]
g._wait_for_back = lambda state: False
g.time.sleep = lambda s: None
g._new_state = lambda **kw: {"pending": {}, "resumed": {}, "blacklist": [], "burnt_until": {},
                             "last_ok_hop": time.time(), "last_hop": 0, **kw}

# ---- 1. a VPN wall now reaches auto-resume and delivers 'continue' --------------------------------------------
NOW = time.time()
st = g._new_state(pending={"ses_u1": NOW})
g._dispatch_auto_resume(st)
check("vpn: auto-resume is no longer a no-op", sent == [["ses_u1"]], str(sent))
check("vpn: delivered chat leaves pending", "ses_u1" not in st["pending"] and "ses_u1" in st["resumed"], str(st))

# ---- 2. if OpenCode refuses the request, the chat stays waiting (nothing is lost) -----------------------------
AR["ok"] = False
sent.clear()
st = g._new_state(pending={"ses_u2": NOW})
g._dispatch_auto_resume(st)
check("failed delivery keeps the chat waiting", "ses_u2" in st["pending"] and "ses_u2" not in st["resumed"], str(st))
AR["ok"] = True

# ---- 3. "chats are stopped" rescue works in VPN mode too -------------------------------------------------------
rotated = []
g._maintenance_block = lambda: False
g._stuck_sessions = lambda: ["ses_stuck"]
g._move_limited_chats = lambda st, stuck, now: (stuck, 0)
orig_rotate = g._rotate
g._rotate = lambda st, wb, **kw: rotated.append("rotate")
st = g._new_state()
g._rescue_stuck_at_start(st, None, asked=True)
check("rescue works in vpn mode", rotated == ["rotate"] and "ses_stuck" in st["pending"], str(rotated))
g._rotate = orig_rotate

# ---- 4. manual VPN (Norton): wait for the user, then 'continue' once the IP changes ---------------------------
MODE[0] = "vpn"
VPN.update(id="norton", exit="51.0.0.1", auto=False, calls=[])
sent.clear()
st = g._new_state(pending={"ses_n1": NOW}, last_ok_hop=NOW - 600)
g._vpn_on_wall(st, None, int(NOW), [])
wait = st.get("vpn_wait") or {}
check("manual vpn: wall starts a wait for another server", wait.get("old_ip") == "51.0.0.1" and wait.get("auto") is False, str(wait))
check("manual vpn: used-up exit is blacklisted", "51.0.0.1" in (st.get("blacklist") or []), str(st.get("blacklist")))
check("manual vpn: same IP keeps waiting", g._vpn_wait_check(st) is True)
VPN["exit"] = "52.0.0.2"
check("manual vpn: new IP ends the wait", g._vpn_wait_check(st) is False)
check("manual vpn: 'continue' sent once", sent == [["ses_n1"]], str(sent))
check("manual vpn: hop counted and current IP saved", st.get("hops") == 1 and st.get("current") == "52.0.0.2", str(st))

# ---- 5. automatic CLI VPN (Windscribe): asks for places, advances, then continues ----------------------------
VPN.update(id="windscribe", exit="60.0.0.1", auto=True, places=["Spain", "France", "Italy"], calls=[])
sent.clear()
st = g._new_state(pending={"ses_a1": NOW})
g._rotate_connection(st, None, "vpn", fresh=False, resume=True)
wait = st.get("vpn_wait") or {}
check("auto cli: asks the VPN for the first place", wait.get("auto") is True and wait.get("target") == "Spain"
      and VPN["calls"][-1] == [], str(wait))
check("auto cli: no 'continue' yet", sent == [])
check("auto cli: same IP still waiting", g._vpn_wait_check(st) is True)
st["vpn_wait"]["step_at"] -= 50
check("auto cli: still waiting after step window", g._vpn_wait_check(st) is True)
check("auto cli: tries the next place", VPN["calls"][-1] == ["Spain"] and st["vpn_wait"].get("target") == "France",
      f"{VPN['calls']} {st['vpn_wait']}")
VPN["exit"] = "61.0.0.2"
sent.clear()
check("auto cli: new IP ends the wait", g._vpn_wait_check(st) is False)
check("auto cli: 'continue' sent after the change", sent == [["ses_a1"]], str(sent))

# ---- 6. automatic CLI: a new server that is already used up is skipped without sending 'continue' -----------
VPN.update(id="windscribe", exit="60.0.0.1", auto=True, places=["Spain", "France", "Italy"], calls=[])
sent.clear()
st = g._new_state(pending={"ses_a2": NOW}, burnt_until={"62.0.0.9": time.time() + 3600})
g._vpn_ask_new_server(st, fresh=False)          # -> Spain
st["vpn_wait"]["step_at"] -= 50
VPN["exit"] = "62.0.0.9"                        # Spain is already used up today
check("auto cli: burnt new IP keeps waiting", g._vpn_wait_check(st) is True)
check("auto cli: burnt new IP moves to the next place",
      st["vpn_wait"].get("target") == "France" and sent == [], f"{st['vpn_wait']} {sent}")

# ---- 7. WireGuard files: next file by itself, skipping burnt ones --------------------------------------------
VPN.update(id="wireguard", exit="100.64.0.1", auto=True)
WG.update(conf="a.conf", confs=["a.conf", "b.conf", "c.conf"], exits={"b.conf": "100.64.0.9"}, started=0)
sent.clear()
st = g._new_state(pending={"ses_g1": NOW}, burnt_until={"100.64.0.9": time.time() + 3600})
g._vpn_ask_new_server(st, fresh=False)
wait = st.get("vpn_wait") or {}
check("wireguard: skips burnt file and starts the next", WG["conf"] == "c.conf" and wait.get("target") == "c.conf",
      f"{WG} {wait}")
check("wireguard: current file is marked tried", wait.get("tried") == ["a.conf", "c.conf"], str(wait.get("tried")))
WG["exits"]["c.conf"] = "100.64.0.2"
VPN["exit"] = "100.64.0.2"
check("wireguard: new IP ends the wait", g._vpn_wait_check(st) is False)
check("wireguard: 'continue' sent", sent == [["ses_g1"]], str(sent))

# ---- 8. repeated walls on the same VPN wait keep the tried list (don't retry the same server) ----------------
VPN.update(id="windscribe", exit="70.0.0.1", auto=True, places=["Spain", "France", "Italy"], calls=[])
st = g._new_state(pending={"ses_r1": NOW})
g._vpn_ask_new_server(st, fresh=False)          # Spain
g._vpn_ask_new_server(st, fresh=False)          # another wall before the IP moved -> France, not Spain again
check("repeated wall advances the tried list", st["vpn_wait"].get("tried") == ["Spain", "France"]
      and st["vpn_wait"].get("target") == "France", f"{st['vpn_wait']} {VPN['calls']}")

# ---- 9. a new VPN server whose IP is already used up moves on to the next one (no second test of that IP) ---
MODE[0] = "vpn"
VPN.update(id="windscribe", exit="75.0.0.1", auto=True, places=["Spain", "France", "Italy"], calls=[])
sent.clear()
st = g._new_state(pending={"ses_p1": NOW}, last_ok_hop=NOW, probe_spent=NOW)
g._vpn_on_wall(st, None, int(NOW), [])
check("used-up new server: asks the VPN for the next place instead of retesting",
      st.get("vpn_wait", {}).get("target") == "Spain" and VPN["calls"] and VPN["calls"][-1] == [] and sent == [],
      f"{st.get('vpn_wait')} {VPN['calls']} {sent}")

# ---- 10. custom proxy: "Reconnect proxy" works with a single proxy (fresh tunnel, epoch bumped) --------------
MODE[0] = "custom"
pc.set_egress_config("custom", custom_proxy="127.0.0.1:1080", custom_type="socks5")
ok, msg = pc.rotate_custom_proxy()
check("single custom proxy: rotate reports False", ok is False and "Only one proxy" in msg, f"{ok} {msg}")
epoch_before = pc.get_egress_epoch() if hasattr(pc, "get_egress_epoch") else None
ok, msg = pc.reconnect_custom_proxy()
check("single custom proxy: reconnect reports True", ok is True, f"{ok} {msg}")
sent.clear()
st = g._new_state(pending={"ses_c1": NOW}, last_ok_hop=0)
g._rotate_connection(st, None, "custom", fresh=False, resume=True)
check("single custom proxy: wall reconnects, counts a hop and sends 'continue'",
      st.get("hops") == 1 and st.get("last_ok_hop") and sent == [["ses_c1"]]
      and "ses_c1" not in st["pending"], f"{st} {sent}")

# ---- 11. custom proxy pool with 2 nodes still rotates ---------------------------------------------------------
pc.set_egress_config("custom", custom_proxy="127.0.0.1:1080\n127.0.0.1:1081", custom_type="socks5")
sent.clear()
st = g._new_state(pending={"ses_c2": NOW})
g._rotate_connection(st, None, "custom", fresh=False, resume=True)
check("two-proxy pool: wall rotates and delivers", st.get("hops") == 1 and sent == [["ses_c2"]]
      and st.get("pending") == {}, f"{st} {sent}")

print(f"{sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
