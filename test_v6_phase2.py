"""Offline tests for v6_phase2.py. Run: python3 test_v6_phase2.py"""
import os
import tempfile

from v6_phase2 import (V6Phase2Store, achievement_progress, clean_bio,
                       clean_profile_color, daily_reward, parse_amount_or_all,
                       pick_job, validate_amount)

DB = os.path.join(tempfile.gettempdir(), "test_v6_phase2.db")
if os.path.exists(DB):
    os.remove(DB)
s = V6Phase2Store(DB)
G = "123"
checks = 0


def ok(cond):
    global checks
    checks += 1
    assert cond


def raises(fn):
    global checks
    checks += 1
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("expected ValueError")


ok(validate_amount(50) == 50)
raises(lambda: validate_amount(0))
raises(lambda: validate_amount(-5))
ok(parse_amount_or_all("all", 123) == 123)
raises(lambda: parse_amount_or_all("all", 0))
ok(daily_reward(1) == 250)
ok(daily_reward(2) == 275)
ok(daily_reward(30) == 250 + 7 * 25)
ok(pick_job(0, 100) == ("🍕 Pizza delivery", 100))
raises(lambda: pick_job(0, 9999))
ok(clean_bio(" hi ") == "hi")
raises(lambda: clean_bio("x" * 301))
ok(clean_profile_color("#5865f2") == "#5865F2")
ok(clean_profile_color("") == "")
raises(lambda: clean_profile_color("blue"))
prog = achievement_progress({"net_worth": 150, "bank": 0})
ok(prog[0]["unlocked"] and prog[0]["current"] == 100)
ok(not prog[1]["unlocked"])

# Daily + streak
d1 = s.claim_daily(G, "42", "Alice", today="2026-12-10")
ok(d1["amount"] == 250 and d1["streak"] == 1)
ok(d1["account"]["wallet"] == 250)
raises(lambda: s.claim_daily(G, "42", "Alice", today="2026-12-10"))
d2 = s.claim_daily(G, "42", "Alice", today="2026-12-11")
ok(d2["amount"] == 275 and d2["streak"] == 2)
d3 = s.claim_daily(G, "42", "Alice", today="2026-12-13")
ok(d3["streak"] == 1 and d3["amount"] == 250)  # gap resets streak
ok(s.get_account(G, "42")["wallet"] == 775)

# Work + cooldown
w = s.work(G, "42", "Alice", now=100000, job_index=1, reward=200)
ok(w["job"] == "🎮 Game tester" and w["amount"] == 200)
ok(w["account"]["wallet"] == 975 and w["account"]["work_count"] == 1)
raises(lambda: s.work(G, "42", "Alice", now=100100))
w2 = s.work(G, "42", "Alice", now=100000 + 3600, job_index=0, reward=80)
ok(w2["account"]["wallet"] == 1055)

# Deposit / withdraw / transfer
acct = s.deposit(G, "42", 500)
ok(acct["wallet"] == 555 and acct["bank"] == 500)
acct = s.deposit(G, "42", "all")
ok(acct["wallet"] == 0 and acct["bank"] == 1055)
raises(lambda: s.deposit(G, "42", 1))
acct = s.withdraw(G, "42", 255)
ok(acct["wallet"] == 255 and acct["bank"] == 800)
raises(lambda: s.transfer(G, "42", "42", 10))
raises(lambda: s.transfer(G, "42", "55", 9999))
tr = s.transfer(G, "42", "55", 200, "Alice", "Bob")
ok(tr["sender"]["wallet"] == 55)
ok(tr["receiver"]["wallet"] == 200)
ok(tr["sender"]["transfer_sent_total"] == 200)
board = s.leaderboard(G)
ok(board[0]["user_id"] == "42" and board[0]["net_worth"] == 855)
ok(board[1]["user_id"] == "55")

# Shop
item = s.add_shop_item(G, "VIP Role", 100, "Shiny role", role_id="777",
                       stock=2, created_by="10")
ok(item["stock"] == 2 and item["role_id"] == "777")
free = s.add_shop_item(G, "Sticker", 10)
ok(free["stock"] == -1)
raises(lambda: s.add_shop_item(G, "", 10))
raises(lambda: s.add_shop_item(G, "Bad", 0))
raises(lambda: s.add_shop_item(G, "Bad", 10, stock=0))
ok([i["name"] for i in s.list_shop_items(G)] == ["Sticker", "VIP Role"])
s.add_coins(G, "55", 1000, username="Bob")
buy = s.buy_item(G, "55", item["id"], qty=2, username="Bob")
ok(buy["total"] == 200 and buy["item"]["stock"] == 0)
ok(buy["account"]["wallet"] == 1000)  # 200 transfer + 1000 grant - 200
raises(lambda: s.buy_item(G, "55", item["id"]))
raises(lambda: s.buy_item(G, "42", free["id"], qty=100))  # wallet 55 < 1000
inv = s.list_inventory(G, "55")
ok(len(inv) == 1 and inv[0]["qty"] == 2 and inv[0]["name"] == "VIP Role")
ok(s.remove_shop_item(G, free["id"]) is True)
raises(lambda: s.remove_shop_item(G, free["id"]))
raises(lambda: s.buy_item(G, "55", free["id"]))

# Profile + achievements
profile = s.set_profile(G, "42", bio="Hello server", color="#ff0000")
ok(profile["bio"] == "Hello server" and profile["color"] == "#FF0000")
ok(s.get_profile(G, "99")["bio"] == "")
progress, newly = s.evaluate_achievements(G, "42", "Alice")
ok(any(a["key"] == "first_coins" for a in newly))
progress2, newly2 = s.evaluate_achievements(G, "42", "Alice")
ok(newly2 == [])  # unlocks are recorded once
s.add_coins(G, "42", 20000, username="Alice")
_, newly3 = s.evaluate_achievements(G, "42", "Alice")
ok(any(a["key"] == "rich" for a in newly3))

print(f"ALL TESTS PASS ({checks} checks: economy, shop, profile, achievements)")
