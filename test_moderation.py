"""Offline tests for moderation.py + antinuke.py (v4). No token needed.
Run: python3 test_moderation.py  (must print ALL TESTS PASS)
Same scenarios and expected results as js/test_moderation.js.
"""
import os
import tempfile
from datetime import datetime, timedelta, timezone

from antinuke import AntiNukeStore, DEFAULT_THRESHOLDS, normalize_action_mode
from moderation import ModerationStore, check_message, escalation_for

DB = os.path.join(tempfile.gettempdir(), "test_moderation.db")
if os.path.exists(DB):
    os.remove(DB)
mod = ModerationStore(DB)
nuke = AntiNukeStore(DB)
G = "123"
now = datetime.now(timezone.utc)

# --- Warnings CRUD ---
assert mod.warn(G, "u1", "Alice", "m1", "Mod", "spam") == 1
assert mod.warn(G, "u1", "Alice", "m1", "Mod", "caps") == 2
assert mod.warning_count(G, "u1") == 2
warnings = mod.list_warnings(G, "u1")
assert len(warnings) == 2 and warnings[0]["reason"] == "caps", warnings
assert mod.clear_warnings(G, "u1") == 2
assert mod.warning_count(G, "u1") == 0
assert mod.clear_warnings(G, "u1") == 0

# --- Mod action log ---
mod.log_action(G, "warn", "u1", "Alice", "m1", "Mod", "spam")
mod.log_action(G, "kick", "u2", "Bob", "m1", "Mod", "rule 2")
actions = mod.list_mod_actions(G, 10)
assert [a["action"] for a in actions] == ["kick", "warn"], actions

# --- AutoMod checks ---
clean = check_message("hello everyone, how is the server today?", [1000.0], {})
assert clean == [], clean

spam_ts = [1000.0 + i * 0.5 for i in range(7)]  # 7 msgs in 3s
kinds = [v["kind"] for v in check_message("hi", spam_ts, {})]
assert kinds == ["spam"], kinds
# 5 msgs is not spam (limit is >5)
assert check_message("hi", [1000.0 + i for i in range(5)], {}) == []
# 7 msgs spread over a minute is not spam
assert check_message("hi", [1000.0 + i * 10 for i in range(7)], {}) == []

invite = check_message("join discord.gg/abc123 now", [1000.0], {})
assert [v["kind"] for v in invite] == ["invite"], invite
invite2 = check_message("see discord.com/invite/xyz", [1000.0], {})
assert [v["kind"] for v in invite2] == ["invite"], invite2

caps = check_message("THIS IS ALL CAPS AND IT IS VERY LOUD INDEED", [1000.0], {})
assert [v["kind"] for v in caps] == ["caps"], caps
# Short caps message passes (length <= 20)
assert check_message("HELLO THERE", [1000.0], {}) == []

mentions = check_message("<@1> <@2> <@3> <@4> <@5> <@6> look", [1000.0], {})
assert [v["kind"] for v in mentions] == ["mention_spam"], mentions
assert check_message("<@1> <@2> hi", [1000.0], {}) == []

blocked = check_message("this has BadWord in it", [1000.0],
                        {"blocked_words": ["badword"]})
assert [v["kind"] for v in blocked] == ["blocked_word"], blocked
assert blocked[0]["detail"] == "badword", blocked
# Empty blocked list = nothing blocked
assert check_message("badword", [1000.0], {"blocked_words": []}) == []

# --- Escalation thresholds ---
assert escalation_for(0) == "warn"
assert escalation_for(1) == "warn"
assert escalation_for(2) == "timeout_10m"
assert escalation_for(3) == "timeout_60m"
assert escalation_for(4) == "kick"
assert escalation_for(5) == "ban"
assert escalation_for(99) == "ban"

# --- Anti-nuke thresholds ---
assert DEFAULT_THRESHOLDS["channel_delete"] == 3
assert DEFAULT_THRESHOLDS["ban"] == 5
assert normalize_action_mode("alert") == "alert"
assert normalize_action_mode("BAN") == "ban"
assert normalize_action_mode("destroy") == "alert"
assert normalize_action_mode(None) == "alert"

base = now
r1 = nuke.record_event(G, "bad1", "channel_delete", "c1", "general", ts=base.isoformat())
r2 = nuke.record_event(G, "bad1", "channel_delete", "c2", "memes",
                       ts=(base + timedelta(seconds=10)).isoformat())
assert r1["triggered"] is False and r1["count"] == 1, r1
assert r2["triggered"] is False and r2["count"] == 2, r2
r3 = nuke.record_event(G, "bad1", "channel_delete", "c3", "announce",
                       ts=(base + timedelta(seconds=20)).isoformat())
assert r3["triggered"] is True and r3["count"] == 3 and r3["threshold"] == 3, r3

# Different actor does not share the count
r_other = nuke.record_event(G, "other", "channel_delete", "c4", "x",
                            ts=(base + timedelta(seconds=25)).isoformat())
assert r_other["triggered"] is False and r_other["count"] == 1, r_other

# Window expiry: events 10 minutes ago do not count towards now
old = base - timedelta(minutes=10)
for i in range(2):
    nuke.record_event(G, "slow", "role_delete", f"r{i}", "role",
                      ts=(old + timedelta(seconds=i * 5)).isoformat())
r_slow = nuke.record_event(G, "slow", "role_delete", "r9", "role", ts=base.isoformat())
assert r_slow["triggered"] is False and r_slow["count"] == 1, r_slow

# Whitelist + owner exemption: never trigger, even past threshold
nuke.whitelist_add(G, "trusted1", "Trusted", "owner")
assert nuke.is_whitelisted(G, "trusted1") is True
for i in range(5):
    r = nuke.record_event(G, "trusted1", "channel_delete", f"c{i}", "ch",
                          ts=(base + timedelta(seconds=i)).isoformat())
    assert r["triggered"] is False and r["exempt"] is True, r
for i in range(5):
    r = nuke.record_event(G, "owner1", "ban", f"u{i}", "user",
                          ts=(base + timedelta(seconds=i)).isoformat(),
                          owner_id="owner1")
    assert r["triggered"] is False and r["exempt"] is True, r
# Trusted IDs from config also exempt
r_cfg = nuke.record_event(G, "cfgtrusted", "channel_delete", "c1", "ch",
                          ts=base.isoformat(), extra_trusted_ids=["cfgtrusted"])
assert r_cfg["exempt"] is True and r_cfg["triggered"] is False, r_cfg

# Whitelist remove
assert nuke.whitelist_remove(G, "trusted1") is True
assert nuke.is_whitelisted(G, "trusted1") is False
assert nuke.whitelist_remove(G, "trusted1") is False
assert nuke.whitelist_list(G) == []

# evaluate() without recording: bad1 already at threshold, one more triggers
ev = nuke.evaluate(G, "bad1", "channel_delete", window_seconds=60,
                   now=base + timedelta(seconds=30))
assert ev["triggered"] is True and ev["count"] == 4, ev
ev_safe = nuke.evaluate(G, "newactor", "channel_delete", window_seconds=60, now=base)
assert ev_safe["triggered"] is False and ev_safe["count"] == 1, ev_safe

# Recent events log, newest first, triggered flag stored
recent = nuke.recent_events(G, 5)
assert len(recent) == 5, recent
assert any(e["triggered"] == 1 for e in nuke.recent_events(G, 50)), recent

print("ALL TESTS PASS")
print("moderation: warnings CRUD, mod log, automod (spam/invite/caps/mentions/blocked), escalation OK")
print("anti-nuke: thresholds, window expiry, whitelist/owner exemption, evaluate OK")
