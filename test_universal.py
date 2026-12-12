"""Offline tests for welcome.py + universal.py (v5). No token needed.
Run: python3 test_universal.py  (must print ALL TESTS PASS)
Same scenarios and expected results as js/test_universal.js.
"""
import os
import tempfile
from datetime import datetime, timedelta, timezone

from universal import (EIGHTBALL_ANSWERS, UniversalStore, coinflip,
                       create_poll, eightball, level_for_xp, level_progress,
                       parse_dice, poll_results, roll_dice, vote_poll,
                       xp_for_level)
from welcome import (GuildSettingsStore, build_goodbye_embed_data,
                     build_welcome_embed_data, format_duration, is_valid_color,
                     ordinal, parse_color, render_template)

DB = os.path.join(tempfile.gettempdir(), "test_universal.db")
if os.path.exists(DB):
    os.remove(DB)
settings = GuildSettingsStore(DB)
uni = UniversalStore(DB)
G = "123"
now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)

# --- Template rendering ---
ctx = {"user": "<@42>", "username": "Alice", "server": "Phoenix",
       "member_count": "801"}
assert render_template("Welcome {user} to {server}! #{member_count}", ctx) \
    == "Welcome <@42> to Phoenix! #801"
# Unknown placeholders stay exactly as written
assert render_template("Hi {username} {unknown} {level}", ctx) \
    == "Hi Alice {unknown} {level}"
assert render_template("", ctx) == ""
assert render_template(None, ctx) == ""

# --- Colour + ordinal + duration helpers ---
assert parse_color("#5865F2") == 0x5865F2
assert parse_color("5865f2") == 0x5865F2
assert parse_color("0x99AAB5") == 0x99AAB5
assert parse_color(0x123456) == 0x123456
assert parse_color("not-a-color") == 0x5865F2
assert parse_color(None, 0x99AAB5) == 0x99AAB5
assert is_valid_color("#5865F2") and not is_valid_color("blue")
assert [ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 801, 1000)] == \
    ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "801st", "1,000th"]
assert format_duration(45) == "45 seconds"
assert format_duration(3600) == "1 hour"
assert format_duration(12 * 86400) == "12 days"
assert format_duration(800 * 86400) == "2 years"

# --- Welcome / goodbye embed data ---
welcome = build_welcome_embed_data(
    "Alice", "Phoenix", 801, user_mention="<@42>",
    avatar_url="https://example.com/a.png",
    account_created_at=now - timedelta(days=800),
    joined_at=now, now=now)
assert welcome["title"] == "👋 Welcome, Alice!"
assert welcome["description"] == "Welcome <@42> to Phoenix! You are member #801 🎉"
assert welcome["color"] == 0x5865F2
assert welcome["thumbnail_url"] == "https://example.com/a.png"
assert welcome["image_url"] is None
assert welcome["footer"] == "Phoenix • Member #801"
field_map = {f["name"]: f["value"] for f in welcome["fields"]}
assert field_map["👥 Member"] == "You are the **801st** member"
assert field_map["📅 Account age"] == "2 years"
assert field_map["🕐 Joined"] == "12 Dec 2026"

custom = build_welcome_embed_data(
    "Bob", "Phoenix", 802, message_template="Yo {username}, #{member_count}",
    color="#FF0000", image_url="https://example.com/banner.png", now=now)
assert custom["description"] == "Yo Bob, #802"
assert custom["color"] == 0xFF0000
assert custom["image_url"] == "https://example.com/banner.png"

goodbye = build_goodbye_embed_data(
    "Alice", "Phoenix", 800, avatar_url="https://example.com/a.png",
    joined_at=now - timedelta(days=90), now=now)
assert goodbye["title"] == "👋 Goodbye, Alice"
assert goodbye["description"] == "Alice left Phoenix. We are now 800 members."
assert goodbye["color"] == 0x99AAB5
assert goodbye["footer"] == "Phoenix • 800 members"
g_fields = {f["name"]: f["value"] for f in goodbye["fields"]}
assert g_fields["👥 Members now"] == "**800**"
assert g_fields["🕐 Time in server"] == "3 months"
# No join date known -> no time-in-server field
assert len(build_goodbye_embed_data("Bob", "Phoenix", 799, now=now)["fields"]) == 1

# --- Guild settings store roundtrip + defaults merge ---
assert settings.get_setting(G, "welcome_channel_id") is None
assert settings.get_setting(G, "welcome_channel_id", "fallback") == "fallback"
assert settings.set_setting(G, "welcome_channel_id", "999") == "999"
settings.set_setting(G, "welcome_message", "Hi {user}!")
assert settings.get_setting(G, "welcome_channel_id") == "999"
merged = settings.get_all(G, {"welcome_message": "default",
                              "goodbye_message": "bye default",
                              "dm_welcome": "false"})
assert merged["welcome_channel_id"] == "999"
assert merged["welcome_message"] == "Hi {user}!"      # override wins
assert merged["goodbye_message"] == "bye default"     # default kept
# Clearing an override falls back to the default
assert settings.set_setting(G, "welcome_message", None) is None
assert settings.get_all(G, {"welcome_message": "default"})["welcome_message"] == "default"
# Other guilds are isolated
assert settings.get_setting("other", "welcome_channel_id") is None
try:
    settings.set_setting(G, "not_a_key", "x")
    raise AssertionError("unknown key should raise")
except ValueError:
    pass

# --- Level curve ---
assert [level_for_xp(x) for x in (0, 99, 100, 399, 400, 900, 10000)] == \
    [0, 0, 1, 1, 2, 3, 10]
assert [xp_for_level(l) for l in (0, 1, 2, 3, 10)] == [0, 100, 400, 900, 10000]
prog = level_progress(250)
assert prog["level"] == 1 and prog["into_level"] == 150
assert prog["needed_for_next"] == 150 and prog["pct"] == 50.0

# --- XP cooldown, level-up, rank, top ---
r1 = uni.add_xp(G, "u1", "Alice", amount=20, now=1000.0)
assert r1["gained"] == 20 and r1["xp"] == 20 and r1["level"] == 0
assert r1["leveled_up"] is False and r1["messages"] == 1 and r1["rank"] == 1
# Inside the 60s cooldown: message counts, XP does not
r2 = uni.add_xp(G, "u1", "Alice", amount=20, now=1030.0)
assert r2["gained"] == 0 and r2["xp"] == 20 and r2["messages"] == 2
# After cooldown: XP granted, crossing 100 XP levels up
r3 = uni.add_xp(G, "u1", "Alice", amount=90, now=1061.0)
assert r3["gained"] == 90 and r3["xp"] == 110 and r3["level"] == 1
assert r3["previous_level"] == 0 and r3["leveled_up"] is True
uni.add_xp(G, "u2", "Bob", amount=500, now=1000.0)
uni.add_xp(G, "u3", "Cara", amount=50, now=1000.0)
assert uni.rank_position(G, "u2") == 1
assert uni.rank_position(G, "u1") == 2
assert uni.rank_position(G, "u3") == 3
assert uni.rank_position(G, "nobody") is None
rank = uni.get_rank(G, "u1")
assert rank["level"] == 1 and rank["xp"] == 110 and rank["rank"] == 2
assert rank["total_ranked"] == 3 and rank["messages"] == 3
empty_rank = uni.get_rank(G, "nobody")
assert empty_rank["xp"] == 0 and empty_rank["level"] == 0
assert empty_rank["rank"] is None
top = uni.top_levels(G, 10)
assert [t["username"] for t in top] == ["Bob", "Alice", "Cara"]
assert top[0]["level"] == 2 and top[0]["xp"] == 500

# --- AFK ---
assert uni.get_afk(G, "u1") is None
afk = uni.set_afk(G, "u1", "Alice", "lunch", ts="2026-12-12T12:00:00+00:00")
assert afk["reason"] == "lunch"
assert uni.get_afk(G, "u1")["username"] == "Alice"
uni.set_afk(G, "u1", "Alice", "dinner")  # update replaces
assert uni.get_afk(G, "u1")["reason"] == "dinner"
assert uni.clear_afk(G, "u1") is True
assert uni.get_afk(G, "u1") is None
assert uni.clear_afk(G, "u1") is False

# --- Reminders ---
id1 = uni.add_reminder(G, "c1", "u1", "drink water", due_ts=2000.0, username="Alice")
id2 = uni.add_reminder(G, "c1", "u1", "stretch", due_ts=5000.0, username="Alice")
assert id2 > id1
assert [r["text"] for r in uni.list_due_reminders(now=1999.0)] == []
due = uni.list_due_reminders(now=2000.0)
assert [r["text"] for r in due] == ["drink water"]
assert uni.mark_reminder_done(id1) is True
assert uni.mark_reminder_done(id1) is False  # already done
assert uni.list_due_reminders(now=9999.0)[0]["text"] == "stretch"
assert [r["text"] for r in uni.list_reminders(G, "u1")] == ["stretch"]

# --- Polls: one vote per user, moving votes, percentages ---
poll = create_poll("Best day?", ["Mon", "Fri", "Sat"])
assert poll_results(poll) == {"counts": [0, 0, 0], "total": 0,
                              "percentages": [0.0, 0.0, 0.0]}
vote_poll(poll, "u1", 1)
vote_poll(poll, "u2", 1)
res = vote_poll(poll, "u3", 2)
assert res["counts"] == [0, 2, 1] and res["total"] == 3
assert res["percentages"] == [0.0, 66.7, 33.3]
res = vote_poll(poll, "u3", 1)  # u3 moves their vote
assert res["counts"] == [0, 3, 0] and res["percentages"] == [0.0, 100.0, 0.0]
assert create_poll("Yes or no?")["options"] == ["Yes", "No"]
for bad_options in (["only"], ["a", "b", "c", "d", "e", "f"]):
    try:
        create_poll("Q?", bad_options)
        raise AssertionError("bad poll options should raise")
    except ValueError:
        pass
try:
    vote_poll(poll, "u9", 9)
    raise AssertionError("bad poll vote should raise")
except ValueError:
    pass

# --- Dice parser + rolls ---
assert parse_dice("2d6") == (2, 6)
assert parse_dice("d20") == (1, 20)
assert parse_dice(" 3D8 ") == (3, 8)
for bad in ("", "abc", "2x6", "0d6", "21d6", "1d1", "1d1001", "d"):
    try:
        parse_dice(bad)
        raise AssertionError(f"bad dice {bad!r} should raise")
    except ValueError:
        pass
rolled = roll_dice("2d6", rolls=[3, 5])
assert rolled == {"spec": "2d6", "count": 2, "sides": 6,
                  "rolls": [3, 5], "total": 8}
assert roll_dice("d20", rolls=[20])["total"] == 20

# --- Eightball / coinflip deterministic ---
assert eightball(index=0) == EIGHTBALL_ANSWERS[0]
assert eightball(index=len(EIGHTBALL_ANSWERS)) == EIGHTBALL_ANSWERS[0]
assert coinflip(value=0) == "Heads"
assert coinflip(value=1) == "Tails"

print("ALL TESTS PASS")
print("welcome: template, embed data, settings roundtrip OK")
print("universal: xp cooldown/levels/rank, afk, reminders, poll, dice, fun OK")
