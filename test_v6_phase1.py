"""Offline tests for v6_phase1.py (tickets/giveaways/roles). No token.
Run: python3 test_v6_phase1.py (must print ALL TESTS PASS)
Same scenarios/results as js/test_v6_phase1.js."""
import os
import tempfile

from v6_phase1 import (V6Phase1Store, can_assign_role, can_close_ticket,
                       can_open_ticket, clean_panel_label, clean_panel_title,
                       clean_ticket_subject, format_transcript,
                       is_giveaway_manager, is_ticket_staff, pick_winners,
                       ticket_channel_name, validate_giveaway,
                       validate_max_open_tickets)

DB = os.path.join(tempfile.gettempdir(), "test_v6_phase1.db")
if os.path.exists(DB):
    os.remove(DB)
s = V6Phase1Store(DB)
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


# --- Pure validation ---
ok(validate_max_open_tickets(3) == 3)
raises(lambda: validate_max_open_tickets(0))
raises(lambda: validate_max_open_tickets(11))
ok(clean_ticket_subject("  help me  ") == "help me")
raises(lambda: clean_ticket_subject("x" * 201))
ok(ticket_channel_name(7, "Alice Smith!") == "ticket-0007-alice-smith")
ok(ticket_channel_name(1, "!!!") == "ticket-0001-member")
ok(can_open_ticket(2, 3) and not can_open_ticket(3, 3))
ok(validate_giveaway(" Nitro ", 60, 2) == ("Nitro", 60, 2))
raises(lambda: validate_giveaway("", 60, 1))
raises(lambda: validate_giveaway("x", 0, 1))
raises(lambda: validate_giveaway("x", 43201, 1))
raises(lambda: validate_giveaway("x", 60, 21))
ok(clean_panel_title(" Colours ") == "Colours")
raises(lambda: clean_panel_title(""))
ok(clean_panel_label(None, "Red") == "Red")
raises(lambda: clean_panel_label("x" * 81))
ok(can_assign_role(5, 10) == (True, ""))
ok(can_assign_role(10, 10)[0] is False)
ok(can_assign_role(1, 10, is_everyone=True)[0] is False)
ok(can_assign_role(1, 10, is_managed=True)[0] is False)

entries = [{"user_id": str(i), "username": f"u{i}"} for i in range(1, 6)]
ok([w["user_id"] for w in pick_winners(entries, 2, indices=[3, 0])] == ["4", "1"])
ok([w["user_id"] for w in pick_winners(entries, 2, exclude_ids=["4", "1"], indices=[0, 1])] == ["2", "3"])
ok(len(pick_winners(entries, 99, indices=[0, 1, 2, 3, 4])) == 5)
ok(pick_winners([], 1) == [])
raises(lambda: pick_winners(entries, 1, indices=[9]))

# --- Ticket lifecycle ---
cfg = s.get_ticket_config(G)
ok(cfg["max_open_per_user"] == 3 and cfg["next_number"] == 1)
cfg = s.set_ticket_config(G, category_id="900", support_role_id="901",
                          log_channel_id="902", max_open_per_user=2)
ok(cfg["category_id"] == "900" and cfg["max_open_per_user"] == 2)
raises(lambda: s.set_ticket_config(G, max_open_per_user=99))

t1 = s.create_ticket(G, "42", "Alice", "Need help")
ok(t1["number"] == 1 and t1["status"] == "open")
s.set_ticket_channel(t1["id"], "1001")
ok(s.get_ticket_by_channel("1001")["id"] == t1["id"])
t2 = s.create_ticket(G, "42", "Alice", "Second")
ok(t2["number"] == 2)
raises(lambda: s.create_ticket(G, "42", "Alice", "Third over cap 2"))
ok(s.open_ticket_count(G, "42") == 2)

ok(is_ticket_staff("99", t1, has_manage_messages=True))
ok(is_ticket_staff("99", t1, has_support_role=True))
ok(not is_ticket_staff("42", t1))
ok(can_close_ticket("42", t1) and can_close_ticket("99", t1, True))
ok(not can_close_ticket("77", t1))

claimed = s.claim_ticket(t1["id"], "99", "Mod")
ok(claimed["status"] == "claimed" and claimed["claimed_by"] == "99")
ok(is_ticket_staff("99", claimed))
raises(lambda: s.claim_ticket(t1["id"], "98", "OtherMod"))
ok(s.claim_ticket(t1["id"], "99", "Mod")["status"] == "claimed")

ok(s.add_ticket_participant(t1["id"], "55", "Bob") is True)
ok(s.add_ticket_participant(t1["id"], "55", "Bob") is False)
raises(lambda: s.add_ticket_participant(t1["id"], "42", "Alice"))
ok([p["user_id"] for p in s.list_ticket_participants(t1["id"])] == ["55"])
ok(s.remove_ticket_participant(t1["id"], "55") is True)
ok(s.remove_ticket_participant(t1["id"], "55") is False)
raises(lambda: s.remove_ticket_participant(t1["id"], "42"))

transcript = format_transcript(t1, [
    {"ts": "2026-12-12T10:00:00Z", "author": "Alice", "content": "hello"},
    {"ts": "2026-12-12T10:01:00Z", "author": "Mod", "content": "",
     "attachments": "shot.png"},
])
ok("Ticket #1 - Need help" in transcript and "Alice: hello" in transcript)
ok("[attachments: shot.png]" in transcript)
closed = s.close_ticket(t1["id"], "99", "Solved", transcript)
ok(closed["status"] == "closed" and closed["transcript"] == transcript)
ok(not can_close_ticket("42", closed))
raises(lambda: s.close_ticket(t1["id"], "99"))
raises(lambda: s.claim_ticket(t1["id"], "99"))
ok(s.open_ticket_count(G, "42") == 1)
ok([t["number"] for t in s.list_tickets(G, "closed")] == [1])
ok(len(s.list_tickets(G)) == 2)
raises(lambda: s.list_tickets(G, "bogus"))

# --- Giveaways ---
g = s.create_giveaway(G, "10", "Nitro", 60, 2, host_name="Host",
                      channel_id="2000", now=1_000_000)
ok(g["status"] == "active" and g["ends_ts"] == 1_000_000 + 3600)
s.set_giveaway_message(g["id"], "2000", "3000")
raises(lambda: s.enter_giveaway(g["id"], "10", "Host"))
for uid in ("1", "2", "3", "4"):
    entered, total = s.enter_giveaway(g["id"], uid, f"u{uid}")
    ok(entered is True)
entered, total = s.enter_giveaway(g["id"], "1", "u1")
ok(entered is False and total == 4)
ok(is_giveaway_manager("10", g) and is_giveaway_manager("99", g, True))
ok(not is_giveaway_manager("1", g))
ok([x["id"] for x in s.list_due_giveaways(now=1_000_000 + 3600)] == [g["id"]])
ok(s.list_due_giveaways(now=1_000_000) == [])

g2, winners = s.end_giveaway(g["id"], indices=[2, 0])
ok(g2["status"] == "ended")
ok([w["user_id"] for w in winners] == ["3", "1"])
raises(lambda: s.enter_giveaway(g["id"], "5", "u5"))
raises(lambda: s.end_giveaway(g["id"]))
g2, rerolled, rnd = s.reroll_giveaway(g["id"], indices=[0, 1])
ok(rnd == 2 and [w["user_id"] for w in rerolled] == ["2", "4"])
raises(lambda: s.reroll_giveaway(g["id"], indices=[0]))
ok(len(s.list_giveaway_winners(g["id"])) == 4)

empty = s.create_giveaway(G, "10", "Nothing", 5, 1, now=1_000_000)
_, no_winners = s.end_giveaway(empty["id"])
ok(no_winners == [])
cancel = s.create_giveaway(G, "10", "Later", 5, 1, now=1_000_000)
ok(s.cancel_giveaway(cancel["id"])["status"] == "cancelled")
ok(len(s.list_giveaways(G, "ended")) == 2)
ok(len(s.list_giveaways(G)) == 3)

# --- Role panels ---
panel = s.create_role_panel(G, "Colours", "Pick one", created_by="10",
                            channel_id="4000")
ok(panel["items"] == [])
s.set_role_panel_message(panel["id"], "4000", "5000")
panel = s.add_role_panel_item(panel["id"], "701", label="Red",
                              role_name="Red", emoji="🔴")
panel = s.add_role_panel_item(panel["id"], "702", role_name="Blue",
                              emoji="🔵")
ok([i["label"] for i in panel["items"]] == ["Red", "Blue"])
raises(lambda: s.add_role_panel_item(panel["id"], "701", role_name="Red"))
raises(lambda: s.add_role_panel_item(panel["id"], "703",
                                     role_name="Green", emoji="🔴"))
found = s.find_role_by_message_emoji("5000", "🔵")
ok(found["role_id"] == "702" and found["guild_id"] == G)
ok(s.find_role_by_message_emoji("5000", "🟢") is None)
ok(s.find_role_by_message_emoji("9999", "🔵") is None)
panel = s.remove_role_panel_item(panel["id"], "701")
ok([i["role_id"] for i in panel["items"]] == ["702"])
raises(lambda: s.remove_role_panel_item(panel["id"], "701"))
ok(len(s.list_role_panels(G)) == 1)
ok(s.delete_role_panel(panel["id"]) is True)
ok(s.get_role_panel(panel["id"]) is None)

# Panel cap: 25 items max
big = s.create_role_panel(G, "Big")
for i in range(25):
    s.add_role_panel_item(big["id"], str(1000 + i), role_name=f"R{i}")
raises(lambda: s.add_role_panel_item(big["id"], "9999", role_name="Overflow"))

print(f"ALL TESTS PASS ({checks} checks: tickets, giveaways, role panels)")
