"""Offline tests for v6_phase6.py. Run: python3 test_v6_phase6.py"""
import os, tempfile
from v6_phase1 import V6Phase1Store
from v6_phase2 import V6Phase2Store
from v6_phase6 import (build_dashboard_bundle, catalog_counts,
                       command_catalog, evaluate_setup, guild_counts,
                       search_commands, setup_guide)
checks = 0
def ok(c):
    global checks; checks += 1; assert c
def raises(fn):
    global checks; checks += 1
    try: fn()
    except ValueError: return
    raise AssertionError("expected ValueError")

counts = catalog_counts()
ok(counts == {"actions": 150, "top_level": 78, "v5_top_level": 62,
              "v6_groups": 16, "v6_subcommands": 88})
ok(counts["top_level"] < 100)
catalog = command_catalog()
ok(len({c["invocation"] for c in catalog}) == 150)  # no duplicates
ok(search_commands("ticket close")[0]["invocation"] == "/ticket close")
ok(search_commands("/giveaway")[0]["group"] == "giveaway")
ok(all(c["group"] == "economy" for c in search_commands("coins", 7)))
ok(search_commands("hangman")[0]["invocation"] == "/game hangman")
ok(search_commands("zzzqqq") == [])
ok(len(search_commands("")) == 15)

setup = evaluate_setup({"welcome": True, "tickets": True})
ok(setup["done"] == 2 and setup["total"] == 12)
ok(setup["pct"] == 17)
ok(setup["next"][0]["key"] == "suggestions")
ok(evaluate_setup({})["pct"] == 0)
full = evaluate_setup({item["key"]: True for item in setup["items"]})
ok(full["pct"] == 100 and full["next"] == [])
ok("Getting started" in setup_guide())
ok("Tickets" in setup_guide("tickets"))
raises(lambda: setup_guide("nope"))

DB = os.path.join(tempfile.gettempdir(), "test_v6_phase6.db")
if os.path.exists(DB): os.remove(DB)
# Fresh DB: all counts 0, no crash on missing tables
ok(all(v == 0 for v in guild_counts(DB, "123").values()))
p1 = V6Phase1Store(DB); p2 = V6Phase2Store(DB)
t = p1.create_ticket("123", "42", "Alice", "help")
p1.create_giveaway("123", "10", "Nitro", 60, 1)
p2.add_coins("123", "42", 500, username="Alice")
counts = guild_counts(DB, "123")
ok(counts["tickets_open"] == 1 and counts["tickets_total"] == 1)
ok(counts["giveaways_active"] == 1)
ok(counts["coins_in_circulation"] == 500)
ok(counts["economy_accounts"] == 1)
ok(guild_counts(DB, "999")["tickets_open"] == 0)

bundle = build_dashboard_bundle({"overview": {"messages": 5}}, "123",
                                counts, setup, generated_at="2026-12-12T00:00:00Z")
ok(bundle["overview"]["messages"] == 5)  # base preserved
ok(bundle["universal_bot"]["version"] == "6.0.0")
ok(bundle["universal_bot"]["commands"]["actions"] == 150)
ok(bundle["universal_bot"]["counts"]["tickets_open"] == 1)
ok(bundle["universal_bot"]["setup"]["pct"] == 17)
print(f"ALL TESTS PASS ({checks} checks: catalog/search, setup, dashboard bundle)")
