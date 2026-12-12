"""Offline tests for v6_phase5.py. Run: python3 test_v6_phase5.py"""
import os, tempfile
from v6_phase5 import (V6Phase5Store, calculate, choose_option, color_info,
                       discord_timestamp_formats, parse_timestamp)
DB = os.path.join(tempfile.gettempdir(), "test_v6_phase5.db")
if os.path.exists(DB): os.remove(DB)
s = V6Phase5Store(DB); G = "123"; checks = 0
def ok(c):
    global checks; checks += 1; assert c
def raises(fn):
    global checks; checks += 1
    try: fn()
    except ValueError: return
    raise AssertionError("expected ValueError")

ok(calculate("2+3*4") == 14)
ok(calculate("(2+3)*4") == 20)
ok(calculate("10 % 3") == 1)
ok(calculate("-5 + 2.5") == -2.5)
ok(calculate("100 / 4") == 25)
ok(calculate("2 * (3 + 4) - 5") == 9)
raises(lambda: calculate("1/0"))
raises(lambda: calculate("2 +"))
raises(lambda: calculate("__import__('os')"))
raises(lambda: calculate("(2+3"))
raises(lambda: calculate("2 3"))
ok(parse_timestamp("1798156800") == 1798156800)
ok(parse_timestamp("1798156800000") == 1798156800)
ok(parse_timestamp("2026-12-25") == 1798156800)
raises(lambda: parse_timestamp("next friday"))
fmt = discord_timestamp_formats(1798156800)
ok(fmt["relative"] == "<t:1798156800:R>" and fmt["long"] == "<t:1798156800:F>")
info = color_info("#5865F2")
ok(info["r"] == 88 and info["g"] == 101 and info["b"] == 242)
ok(info["text_on_it"] == "#FFFFFF")
ok(color_info("#FFFFFF")["text_on_it"] == "#000000")
raises(lambda: color_info("blurple"))
ok(choose_option(["a", "b", "c"], index=1) == "b")
raises(lambda: choose_option(["only"]))

cfg = s.get_automod_config(G)
ok(cfg["configured"] is False and cfg["spam_limit"] == 5)
cfg = s.set_automod_config(G, spam_limit=3, mention_limit=4,
                           block_invites=False, exempt_role_id="777")
ok(cfg["configured"] is True and cfg["spam_limit"] == 3)
ok(cfg["block_invites"] == 0 and cfg["exempt_role_id"] == "777")
raises(lambda: s.set_automod_config(G, spam_limit=1))
raises(lambda: s.set_automod_config(G, caps_percent=101))
cfg = s.add_blocked_word(G, "BadWord")
ok(cfg["blocked_words"] == ["badword"])
raises(lambda: s.add_blocked_word(G, "badword"))
check = s.automod_check_config(G)
ok(check["spam_limit"] == 3 and check["blocked_words"] == ["badword"])
ok(check["caps_ratio"] == 0.7 and check["block_invites"] is False)
cfg = s.remove_blocked_word(G, "badword")
ok(cfg["blocked_words"] == [])
raises(lambda: s.remove_blocked_word(G, "badword"))

s.set_level_reward(G, 5, "501")
s.set_level_reward(G, 10, "502")
s.set_level_reward(G, 5, "503")  # overwrite same level
rewards = s.list_level_rewards(G)
ok([(r["level"], r["role_id"]) for r in rewards] == [(5, "503"), (10, "502")])
ok([r["level"] for r in s.rewards_up_to(G, 7)] == [5])
ok([r["level"] for r in s.rewards_up_to(G, 10)] == [5, 10])
ok(s.rewards_up_to(G, 1) == [])
raises(lambda: s.set_level_reward(G, 0, "1"))
ok(s.remove_level_reward(G, 10) is True)
raises(lambda: s.remove_level_reward(G, 10))

t1 = s.add_todo(G, "42", "Finish bot")
t2 = s.add_todo(G, "42", "Upload v6")
ok(t1["id"] != t2["id"])
ok([t["text"] for t in s.list_todos(G, "42")] == ["Finish bot", "Upload v6"])
ok(s.complete_todo(G, "42", t1["id"]) is True)
ok([t["text"] for t in s.list_todos(G, "42")] == ["Upload v6"])
ok(len(s.list_todos(G, "42", include_done=True)) == 2)
raises(lambda: s.complete_todo(G, "42", t1["id"]))
raises(lambda: s.complete_todo(G, "55", t2["id"]))  # not their todo
ok(s.remove_todo(G, "42", t2["id"]) is True)
raises(lambda: s.add_todo(G, "42", ""))
print(f"ALL TESTS PASS ({checks} checks: calc, timestamp, colour, automod, rewards, todos)")
