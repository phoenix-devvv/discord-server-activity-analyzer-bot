"""Offline tests for v6_phase3.py. Run: python3 test_v6_phase3.py"""
import os, tempfile
from v6_phase3 import (V6Phase3Store, birthday_text, can_manage_tempvoice,
                       days_until_birthday, find_used_invite,
                       is_birthday_today, render_tempvoice_name,
                       starboard_action, validate_birthday,
                       validate_star_threshold, validate_voice_limit)
DB = os.path.join(tempfile.gettempdir(), "test_v6_phase3.db")
if os.path.exists(DB): os.remove(DB)
s = V6Phase3Store(DB); G = "123"; checks = 0
def ok(c):
    global checks; checks += 1; assert c
def raises(fn):
    global checks; checks += 1
    try: fn()
    except ValueError: return
    raise AssertionError("expected ValueError")

ok(validate_star_threshold(3) == 3)
raises(lambda: validate_star_threshold(0))
ok(starboard_action(3, 3, False) == "post")
ok(starboard_action(5, 3, True) == "update")
ok(starboard_action(2, 3, True) == "delete")
ok(starboard_action(1, 3, False) == "none")
ok(validate_birthday(2, 29) == (2, 29, None))
raises(lambda: validate_birthday(2, 30))
raises(lambda: validate_birthday(13, 1))
ok(days_until_birthday(12, 25, "2026-12-12") == 13)
ok(days_until_birthday(1, 1, "2026-12-12") == 20)
ok(is_birthday_today(12, 12, "2026-12-12"))
ok(is_birthday_today(2, 29, "2027-02-28"))  # non-leap celebration
ok(not is_birthday_today(2, 29, "2028-02-28"))  # leap: real day is 29th
ok(birthday_text(12, 25, 2000) == "25 December 2000")
ok(render_tempvoice_name("{user}'s room", "Alice") == "Alice's room")
ok(validate_voice_limit(0) == 0)
raises(lambda: validate_voice_limit(100))
ok(can_manage_tempvoice("42", {"owner_id": "42"}))
ok(not can_manage_tempvoice("43", {"owner_id": "42"}))
ok(can_manage_tempvoice("43", {"owner_id": "42"}, True))
ok(find_used_invite({"a": 1, "b": 2}, {"a": 1, "b": 3}) == "b")
ok(find_used_invite({"a": 1}, {"a": 1, "new": 1}) is None)
ok(find_used_invite({}, {}) is None)

cfg = s.set_starboard_config(G, channel_id="900", threshold=5, emoji="🌟")
ok(cfg["threshold"] == 5 and cfg["emoji"] == "🌟")
s.record_starboard_post(G, "100", "200", "300", "42", 5)
ok(s.get_starboard_post(G, "200")["star_count"] == 5)
s.update_star_count(G, "200", 9)
ok(s.top_starred(G)[0]["star_count"] == 9)
ok(s.delete_starboard_post(G, "200") is True)
ok(s.get_starboard_post(G, "200") is None)

s.set_birthday_config(G, channel_id="901")
s.set_birthday(G, "42", 12, 25, username="Alice")
s.set_birthday(G, "55", 12, 12, 2000, "Bob")
rows = s.list_birthdays(G, today="2026-12-12")
ok([r["user_id"] for r in rows] == ["55", "42"])
ok(rows[0]["days_until"] == 0 and rows[1]["days_until"] == 13)
today = s.birthdays_today("2026-12-12")
ok(len(today) == 1 and today[0]["user_id"] == "55")
s.mark_birthday_announced(G, "55", "2026-12-12")
ok(s.birthdays_today("2026-12-12") == [])
ok(s.remove_birthday(G, "42") is True)
ok(s.remove_birthday(G, "42") is False)

cfg = s.set_tempvoice_config(G, hub_channel_id="700", category_id="701",
                             name_template="{user} zone", default_limit=5)
ok(cfg["default_limit"] == 5)
s.register_tempvoice("800", G, "42")
ok(s.get_tempvoice("800")["owner_id"] == "42")
s.set_tempvoice_locked("800", True)
ok(s.get_tempvoice("800")["locked"] == 1)
s.set_tempvoice_owner("800", "55")
ok(s.get_tempvoice("800")["owner_id"] == "55")
ok(len(s.list_tempvoice(G)) == 1)
ok(s.remove_tempvoice("800") is True)

s.replace_invite_snapshot(G, [{"code": "abc", "uses": 2, "inviter_id": "42"},
                              {"code": "xyz", "uses": 0, "inviter_id": "55"}])
snap = s.get_invite_snapshot(G)
ok(snap["abc"]["uses"] == 2 and snap["xyz"]["inviter_id"] == "55")
ok(s.credit_invite(G, "42", "Alice", member_id="99", code="abc") == 1)
ok(s.credit_invite(G, "42", "Alice", member_id="98", code="abc") == 2)
stats = s.get_invite_stats(G, "42")
ok(stats["invites"] == 2 and stats["net"] == 2)
ok(s.get_invite_stats(G, "99")["invited_by"] == "42")
ok(s.record_member_left(G, "99")["inviter_id"] == "42")
ok(s.record_member_left(G, "99") is None)  # counted once
ok(s.get_invite_stats(G, "42")["net"] == 1)
ok(s.invite_leaderboard(G)[0]["user_id"] == "42")
ok(s.reset_invites(G, "42") == 1)
ok(s.get_invite_stats(G, "42")["invites"] == 0)
print(f"ALL TESTS PASS ({checks} checks: starboard, birthdays, temp voice, invites)")
