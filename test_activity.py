"""Test the activity tracker without Discord or a token.
Simulates an 800-member-style server in miniature: 3 users, 2 channels,
messages over 10 days, reactions, voice and joins/leaves.
Run: python3 test_activity.py  (must print ALL TESTS PASS)
"""
import os
import tempfile
from datetime import datetime, timedelta, timezone

from activity import ActivityStore

DB = os.path.join(tempfile.gettempdir(), "test_activity.db")
if os.path.exists(DB):
    os.remove(DB)

store = ActivityStore(DB)
GUILD = "123"
now = datetime.now(timezone.utc)

# 10 days of messages: Alice 50, Bob 30, Cara 20, across 2 channels.
users = [("u1", "Alice"), ("u2", "Bob"), ("u3", "Cara")]
counts = {"u1": 50, "u2": 30, "u3": 20}
for uid, name in users:
    for i in range(counts[uid]):
        day = now - timedelta(days=i % 10, hours=2)
        store.log_message(GUILD, "c1" if i % 2 == 0 else "c2",
                          "general" if i % 2 == 0 else "memes",
                          uid, name, ts=day.isoformat())

# Reactions + voice + joins/leaves
for i in range(12):
    store.log_reaction(GUILD, "c1", "u1", "Alice", emoji="❤️",
                       ts=(now - timedelta(days=1)).isoformat())
store.log_voice_join(GUILD, "v1", "Voice", "u2", "Bob",
                     ts=(now - timedelta(hours=2)).isoformat())
store.log_voice_leave(GUILD, "u2", ts=(now - timedelta(hours=1)).isoformat())
store.log_member_event(GUILD, "u9", "Newbie", "join",
                       ts=(now - timedelta(days=2)).isoformat())
store.log_member_event(GUILD, "u8", "Leaver", "leave",
                       ts=(now - timedelta(days=3)).isoformat())

ov = store.get_overview(GUILD, 30)
assert ov["messages"] == 100, ov
assert ov["active_members"] == 3, ov
assert ov["reactions"] == 12, ov
assert ov["voice_minutes"] == 60.0, ov
assert ov["joins"] == 1 and ov["leaves"] == 1, ov
assert ov["net_growth"] == 0, ov
assert ov["top_member"] == ("Alice", 50), ov
assert ov["top_channel"][1] == 50, ov  # 50/50 split across 2 channels

top = store.get_top_members(GUILD, 30, 3)
assert [t["username"] for t in top] == ["Alice", "Bob", "Cara"], top
assert top[0]["share_pct"] == 50.0, top

ch = store.get_top_channels(GUILD, 30, 2)
assert len(ch) == 2 and ch[0]["messages"] == 50, ch

heat = store.get_heatmap(GUILD, 30)
assert heat["total"] == 100, heat
assert heat["peak_hour"] is not None, heat

me = store.get_member_stats(GUILD, "u1", 30)
assert me["messages"] == 50 and me["rank"] == 1, me
assert me["reactions_given"] == 12, me

rows = store.export_rows(GUILD, 30)
assert len(rows) == 10 and sum(r["messages"] for r in rows) == 100, rows
assert all(r["active_members"] >= 1 for r in rows), rows

# Voice leave with no open session must not crash
assert store.log_voice_leave(GUILD, "nobody") == 0

print("ALL TESTS PASS")
print(f"overview: {ov['messages']} msgs, {ov['active_members']} active, "
      f"{ov['voice_minutes']} voice min, top={ov['top_member']}")
