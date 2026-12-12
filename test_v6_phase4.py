"""Offline tests for v6_phase4.py. Run: python3 test_v6_phase4.py"""
import os, tempfile
from v6_phase4 import (V6Phase4Store, guess_number, hangman_display,
                       hangman_guess, new_guess_game, new_hangman,
                       pick_fact, pick_joke, pick_rps, pick_trivia,
                       rps_result, slots_spin, trivia_answer)
DB = os.path.join(tempfile.gettempdir(), "test_v6_phase4.db")
if os.path.exists(DB): os.remove(DB)
s = V6Phase4Store(DB); G = "123"; checks = 0
def ok(c):
    global checks; checks += 1; assert c
def raises(fn):
    global checks; checks += 1
    try: fn()
    except ValueError: return
    raise AssertionError("expected ValueError")

ok(rps_result("rock", "scissors") == "win")
ok(rps_result("rock", "paper") == "lose")
ok(rps_result("paper", "paper") == "draw")
raises(lambda: rps_result("spock", "rock"))
ok(pick_rps(0) == "rock" and pick_rps(2) == "scissors")
spin = slots_spin([6, 6, 6])
ok(spin["kind"] == "triple" and spin["payout"] == 777)
spin = slots_spin([0, 0, 1])
ok(spin["kind"] == "pair" and spin["payout"] == 10)
spin = slots_spin([0, 1, 2])
ok(spin["kind"] == "none" and spin["payout"] == 0)
raises(lambda: slots_spin([0, 1]))
q = pick_trivia(0)
ok(q["question"].startswith("What is the capital") and q["correct"] == 1)
ok(trivia_answer(0, 1) and not trivia_answer(0, 0))

game = new_guess_game(42)
r = guess_number(game, 10)
ok(r["result"] == "low" and r["game"]["attempts"] == 1)
r = guess_number(r["game"], 90)
ok(r["result"] == "high")
r = guess_number(r["game"], 42)
ok(r["result"] == "correct" and r["points"] == 80)
raises(lambda: guess_number(r["game"], 42))
raises(lambda: guess_number(new_guess_game(5), 101))
game = new_guess_game(100)
for i in range(10):
    r = guess_number(game, 1)
    game = r["game"]
ok(r["result"] == "out" and game["done"])

h = new_hangman(word="discord")
ok(hangman_display(h) == "_ _ _ _ _ _ _")
r = hangman_guess(h, "d")
ok(r["result"] == "hit" and r["display"].startswith("d"))
r2 = hangman_guess(r["game"], "d")
ok(r2["result"] == "repeat")
r3 = hangman_guess(r["game"], "z")
ok(r3["result"] == "miss" and r3["game"]["wrong"] == 1)
game = new_hangman(word="abca")
for letter in "abc":
    r = hangman_guess(game, letter); game = r["game"]
ok(r["result"] == "won" and r["points"] == 100)
game = new_hangman(word="xyz")
for letter in "abcdef":
    r = hangman_guess(game, letter); game = r["game"]
ok(r["result"] == "lost" and game["wrong"] == 6)
raises(lambda: hangman_guess(new_hangman(word="abc"), "ab"))
ok("cache" in pick_joke(0))
ok("Honey" in pick_fact(0))

s.record_result(G, "42", "rps", "win", 30, "Alice")
s.record_result(G, "42", "rps", "lose", 0, "Alice")
stats = s.get_stats(G, "42", "rps")
ok(stats["played"] == 2 and stats["wins"] == 1 and stats["points"] == 30)
s.record_result(G, "55", "slots", "win", 777, "Bob")
ok(s.total_points(G, "55") == 777)
board = s.leaderboard(G)
ok(board[0]["user_id"] == "55" and board[1]["user_id"] == "42")
ok(len(s.get_stats(G, "42")) == 1)

sess = s.create_session(G, "42", "guess", new_guess_game(7), now=1000)
ok(sess["data"]["secret"] == 7)
active = s.active_session(G, "42", "guess", now=2000)
ok(active["id"] == sess["id"])
ok(s.active_session(G, "42", "guess", now=1000 + 7200) is None)  # expired
s.update_session(sess["id"], {"secret": 7, "attempts": 1, "done": True}, done=True)
ok(s.active_session(G, "42", "guess", now=2000) is None)
sess2 = s.create_session(G, "42", "trivia", {"index": 0}, now=1000)
sess3 = s.create_session(G, "42", "trivia", {"index": 1}, now=1000)
ok(s.get_session(sess2["id"])["done"] == 1)  # superseded
ok(s.active_session(G, "42", "trivia", now=2000)["id"] == sess3["id"])
print(f"ALL TESTS PASS ({checks} checks: rps, slots, trivia, guess, hangman, stats)")
