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

# ---------- advanced v2 ----------
# Health: 5 components, score is their sum, grade matches score
health = store.get_health(GUILD, 30, total_members=800)
assert set(health["components"]) == {"activity", "active_ratio", "growth", "diversity", "engagement"}, health
assert health["score"] == round(sum(health["components"].values())), health
assert health["grade"] in "ABCDF" and 0 <= health["score"] <= 100, health
assert health["active_ratio_pct"] == 0.4, health  # 3 of 800

# Trend: daily series fills 30 days, sums to 100, forecast is non-negative
trend = store.get_trend(GUILD, 30)
assert len(trend["daily"]) == 30, trend
assert sum(d["messages"] for d in trend["daily"]) == 100, trend
assert len(trend["moving_average"]) == 30, trend
assert trend["forecast_next_7_days"] >= 0, trend
assert trend["peak_day"]["messages"] >= trend["quietest_day"]["messages"], trend

# Streaks: Alice/Bob/Cara each posted on all 10 simulated days
streaks = store.get_streaks(GUILD, 30, 3)
assert len(streaks) == 3 and streaks[0]["longest_streak"] == 10, streaks
assert all(s["active_days"] == 10 for s in streaks), streaks

# Engagement: 12 reactions / 100 messages, per-member ratios
eng = store.get_engagement(GUILD, 30, total_members=800)
assert eng["reactions_per_message"] == 0.12, eng
assert eng["messages_per_active_member"] == 33.3, eng
assert eng["active_ratio_pct"] == 0.4, eng

# Voice / reactions leaderboards + top emojis
voice_top = store.get_voice_top(GUILD, 30, 10)
assert voice_top[0]["username"] == "Bob" and voice_top[0]["voice_minutes"] == 60.0, voice_top
react_top = store.get_reactions_top(GUILD, 30, 10)
assert react_top["members"][0] == {"user_id": "u1", "username": "Alice", "reactions": 12}, react_top
assert react_top["emojis"][0] == {"emoji": "❤️", "count": 12}, react_top

# Dead channels: with a guild channel list, the unseen channel is dead;
# the two 50/50 channels are not
dead = store.get_dead_channels(GUILD, 30, all_channels=[
    {"id": "c1", "name": "general"}, {"id": "c2", "name": "memes"},
    {"id": "c3", "name": "announcements"}])
assert [d["channel_name"] for d in dead] == ["announcements"], dead
assert dead[0]["messages"] == 0, dead

# Inactive members: 3 active of a 5-member list
inactive = store.get_inactive_members(GUILD, 30, members=[
    {"id": "u1", "username": "Alice"}, {"id": "u2", "username": "Bob"},
    {"id": "u3", "username": "Cara"}, {"id": "u4", "username": "Dan"},
    {"id": "u5", "username": "Eve"}])
assert inactive["inactive_members"] == 2 and inactive["inactive_pct"] == 40.0, inactive
assert [m["username"] for m in inactive["sample"]] == ["Dan", "Eve"], inactive

# Retention: Newbie joined and never posted -> 0%
ret = store.get_retention(GUILD, 30)
assert ret["joins"] == 1 and ret["retained"] == 0 and ret["retention_pct"] == 0.0, ret

# Segments: Alice 50 + Bob 30 = regular, Cara 20 = regular, silent = 800-3
seg = store.get_segments(GUILD, 30, total_members=800)
assert seg["regular"] == 3 and seg["power"] == 0 and seg["casual"] == 0, seg
assert seg["silent"] == 797 and seg["active"] == 3, seg

# Dashboard bundle: all sections present and consistent
bundle = store.get_dashboard_bundle(GUILD, 30, total_members=800)
assert bundle["overview"]["messages"] == 100, bundle["overview"]
assert len(bundle["daily"]) == 10 and len(bundle["members"]) == 3, bundle
assert bundle["health"]["score"] == health["score"], bundle["health"]
assert bundle["segments"]["silent"] == 797, bundle["segments"]

# Second guild: retention with a joiner who posts 2 hours later
store.log_member_event("456", "n1", "NewPoster", "join",
                       ts=(now - timedelta(days=1)).isoformat())
store.log_message("456", "c1", "general", "n1", "NewPoster",
                  ts=(now - timedelta(hours=22)).isoformat())
ret2 = store.get_retention("456", 30)
assert ret2["retained"] == 1 and ret2["retention_pct"] == 100.0, ret2
assert ret2["median_hours_to_first_post"] == 2.0, ret2

print("ALL TESTS PASS")
print(f"overview: {ov['messages']} msgs, {ov['active_members']} active, "
      f"{ov['voice_minutes']} voice min, top={ov['top_member']}")
print(f"health: {health['score']}/100 grade {health['grade']}, "
      f"trend forecast next 7d ~{trend['forecast_next_7_days']} msgs")
