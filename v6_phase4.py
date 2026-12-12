"""
v6_phase4.py - games and fun expansion (v6 Phase 4).
Mirrors js/v6_phase4.js exactly. No Discord import; bot.py owns embeds
and buttons. Randomness is injectable for deterministic tests.
Game points are separate from economy coins (no gambling with coins).
"""
import json
import random
import sqlite3
import time
from datetime import datetime, timezone

RPS_CHOICES = ("rock", "paper", "scissors")
RPS_EMOJI = {"rock": "🪨", "paper": "📄", "scissors": "✂️"}
_RPS_BEATS = {"rock": "scissors", "paper": "rock", "scissors": "paper"}

SLOT_SYMBOLS = ["🍒", "🍋", "🍇", "🔔", "⭐", "💎", "7️⃣"]
# three-of-a-kind payout by symbol index; any pair pays SLOT_PAIR_PAYOUT
SLOT_TRIPLE_PAYOUTS = [50, 60, 80, 120, 200, 400, 777]
SLOT_PAIR_PAYOUT = 10

TRIVIA = [
    ("What is the capital of France?",
     ["London", "Paris", "Berlin", "Madrid"], 1),
    ("Which planet is known as the Red Planet?",
     ["Venus", "Jupiter", "Mars", "Saturn"], 2),
    ("How many sides does a hexagon have?",
     ["5", "6", "7", "8"], 1),
    ("What is H2O commonly known as?",
     ["Salt", "Oxygen", "Water", "Hydrogen"], 2),
    ("Which animal is known as man's best friend?",
     ["Cat", "Dog", "Horse", "Parrot"], 1),
    ("What is 15% of 200?",
     ["20", "25", "30", "35"], 2),
    ("Which ocean is the largest?",
     ["Atlantic", "Indian", "Arctic", "Pacific"], 3),
    ("How many minutes are in 2.5 hours?",
     ["120", "150", "180", "210"], 1),
    ("Which gas do plants absorb?",
     ["Oxygen", "Nitrogen", "Carbon dioxide", "Helium"], 2),
    ("What is the fastest land animal?",
     ["Lion", "Horse", "Cheetah", "Gazelle"], 2),
    ("How many continents are there?",
     ["5", "6", "7", "8"], 2),
    ("Which instrument measures temperature?",
     ["Barometer", "Thermometer", "Altimeter", "Hygrometer"], 1),
]

HANGMAN_WORDS = [
    "discord", "server", "python", "javascript", "giveaway", "ticket",
    "starboard", "birthday", "economy", "moderator", "channel", "welcome",
    "leveling", "reaction", "voice", "invite", "profile", "achievement",
]
MAX_HANGMAN_WRONG = 6
GUESS_MIN, GUESS_MAX = 1, 100
MAX_GUESS_ATTEMPTS = 10

JOKES = [
    "Why did the developer go broke? He used up all his cache.",
    "Why do programmers prefer dark mode? Light attracts bugs.",
    "What did the server say to the client? '200 OK, you're doing great.'",
    "Why was the JavaScript developer sad? He didn't Node how to Express himself.",
    "How many programmers does it take to change a light bulb? None — it's a hardware problem.",
    "Why did the database administrator leave his wife? She had one-to-many relationships.",
    "What is a bot's favourite snack? Microchips.",
    "Why did the ticket go to therapy? Too many unresolved issues.",
]

FACTS = [
    "Honey never spoils — archaeologists found edible honey in ancient Egyptian tombs.",
    "Octopuses have three hearts and blue blood.",
    "Bananas are berries, but strawberries are not (botanically).",
    "The first computer bug was a real moth found in a Harvard computer in 1947.",
    "Sea otters hold hands while sleeping so they don't drift apart.",
    "A day on Venus is longer than a year on Venus.",
    "Wombat poop is cube-shaped.",
    "The unicorn is Scotland's national animal.",
]


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def rps_result(player, bot_choice):
    """'win' | 'lose' | 'draw' from the player's perspective."""
    player = str(player or "").strip().lower()
    bot_choice = str(bot_choice or "").strip().lower()
    if player not in RPS_CHOICES or bot_choice not in RPS_CHOICES:
        raise ValueError("Choose rock, paper or scissors")
    if player == bot_choice:
        return "draw"
    return "win" if _RPS_BEATS[player] == bot_choice else "lose"


def pick_rps(index=None, rng=None):
    if index is None:
        index = (rng or random).randrange(len(RPS_CHOICES))
    return RPS_CHOICES[int(index) % len(RPS_CHOICES)]


def slots_spin(indices=None, rng=None):
    """Returns {reels:[emoji x3], indices, payout, kind}.
    kind: 'triple' | 'pair' | 'none'. Inject indices for tests."""
    if indices is None:
        rng = rng or random
        indices = [rng.randrange(len(SLOT_SYMBOLS)) for _ in range(3)]
    indices = [int(i) for i in indices]
    if len(indices) != 3 or any(
            not 0 <= i < len(SLOT_SYMBOLS) for i in indices):
        raise ValueError("Slot indices must be 3 values in range")
    reels = [SLOT_SYMBOLS[i] for i in indices]
    if indices[0] == indices[1] == indices[2]:
        return {"reels": reels, "indices": indices,
                "payout": SLOT_TRIPLE_PAYOUTS[indices[0]], "kind": "triple"}
    if len(set(indices)) == 2:
        return {"reels": reels, "indices": indices,
                "payout": SLOT_PAIR_PAYOUT, "kind": "pair"}
    return {"reels": reels, "indices": indices, "payout": 0, "kind": "none"}


def pick_trivia(index=None, rng=None):
    if index is None:
        index = (rng or random).randrange(len(TRIVIA))
    idx = int(index) % len(TRIVIA)
    question, options, correct = TRIVIA[idx]
    return {"index": idx, "question": question, "options": list(options),
            "correct": correct}


def trivia_answer(question_index, option_index) -> bool:
    question = pick_trivia(question_index)
    return int(option_index) == question["correct"]


def new_guess_game(secret=None, rng=None):
    if secret is None:
        secret = (rng or random).randint(GUESS_MIN, GUESS_MAX)
    secret = int(secret)
    if not GUESS_MIN <= secret <= GUESS_MAX:
        raise ValueError(f"Secret must be {GUESS_MIN}-{GUESS_MAX}")
    return {"secret": secret, "attempts": 0, "done": False}


def guess_number(game, guess):
    """Mutates a copy; returns {result: low|high|correct|out, game}.
    Points: 100 - 10 per extra attempt, minimum 10."""
    game = dict(game)
    if game.get("done"):
        raise ValueError("That guessing game is already finished")
    try:
        guess = int(guess)
    except (TypeError, ValueError):
        raise ValueError("Guess must be a whole number")
    if not GUESS_MIN <= guess <= GUESS_MAX:
        raise ValueError(f"Guess must be {GUESS_MIN}-{GUESS_MAX}")
    game["attempts"] = int(game.get("attempts", 0)) + 1
    if guess == game["secret"]:
        game["done"] = True
        points = max(10, 100 - (game["attempts"] - 1) * 10)
        return {"result": "correct", "points": points, "game": game}
    if game["attempts"] >= MAX_GUESS_ATTEMPTS:
        game["done"] = True
        return {"result": "out", "points": 0, "game": game}
    return {"result": "low" if guess < game["secret"] else "high",
            "points": 0, "game": game}


def new_hangman(word=None, index=None, rng=None):
    if word is None:
        if index is None:
            index = (rng or random).randrange(len(HANGMAN_WORDS))
        word = HANGMAN_WORDS[int(index) % len(HANGMAN_WORDS)]
    word = str(word).strip().lower()
    if not word.isalpha() or len(word) < 3:
        raise ValueError("Hangman word must be letters only, 3+ chars")
    return {"word": word, "guessed": [], "wrong": 0, "done": False,
            "won": False}


def hangman_display(game) -> str:
    guessed = set(game.get("guessed", []))
    return " ".join(c if c in guessed else "_" for c in game["word"])


def hangman_guess(game, letter):
    """Returns {result: hit|miss|repeat|won|lost, game, display}."""
    game = {"word": game["word"], "guessed": list(game.get("guessed", [])),
            "wrong": int(game.get("wrong", 0)),
            "done": bool(game.get("done")), "won": bool(game.get("won"))}
    if game["done"]:
        raise ValueError("That hangman game is already finished")
    letter = str(letter or "").strip().lower()
    if len(letter) != 1 or not letter.isalpha():
        raise ValueError("Guess a single letter")
    if letter in game["guessed"]:
        return {"result": "repeat", "points": 0, "game": game,
                "display": hangman_display(game)}
    game["guessed"].append(letter)
    if letter in game["word"]:
        if all(c in game["guessed"] for c in game["word"]):
            game["done"] = True
            game["won"] = True
            points = max(10, 100 - game["wrong"] * 15)
            return {"result": "won", "points": points, "game": game,
                    "display": hangman_display(game)}
        return {"result": "hit", "points": 0, "game": game,
                "display": hangman_display(game)}
    game["wrong"] += 1
    if game["wrong"] >= MAX_HANGMAN_WRONG:
        game["done"] = True
        return {"result": "lost", "points": 0, "game": game,
                "display": hangman_display(game)}
    return {"result": "miss", "points": 0, "game": game,
            "display": hangman_display(game)}


def pick_joke(index=None, rng=None):
    if index is None:
        index = (rng or random).randrange(len(JOKES))
    return JOKES[int(index) % len(JOKES)]


def pick_fact(index=None, rng=None):
    if index is None:
        index = (rng or random).randrange(len(FACTS))
    return FACTS[int(index) % len(FACTS)]


class V6Phase4Store:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS game_stats (
            guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '', game TEXT NOT NULL,
            played INTEGER NOT NULL DEFAULT 0,
            wins INTEGER NOT NULL DEFAULT 0,
            losses INTEGER NOT NULL DEFAULT 0,
            draws INTEGER NOT NULL DEFAULT 0,
            points INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id, game)
        );
        CREATE TABLE IF NOT EXISTS game_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL, channel_id TEXT NOT NULL DEFAULT '',
            message_id TEXT NOT NULL DEFAULT '',
            user_id TEXT NOT NULL, kind TEXT NOT NULL,
            data TEXT NOT NULL DEFAULT '{}',
            done INTEGER NOT NULL DEFAULT 0,
            created_ts TEXT NOT NULL, expires_ts REAL NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_game_sessions_user
            ON game_sessions (guild_id, user_id, kind, done);
        """)
        self.conn.commit()

    @staticmethod
    def _dict(row):
        return dict(row) if row is not None else None

    def record_result(self, guild_id, user_id, game, result="played",
                      points=0, username=""):
        """result: win|lose|draw|played. Points accumulate (can be 0)."""
        if result not in ("win", "lose", "draw", "played"):
            raise ValueError("Invalid game result")
        self.conn.execute(
            """INSERT INTO game_stats
               (guild_id, user_id, username, game, played, wins, losses,
                draws, points) VALUES (?,?,?,?,1,?,?,?,?)
               ON CONFLICT(guild_id, user_id, game) DO UPDATE SET
                 username=excluded.username, played=played+1,
                 wins=wins+excluded.wins, losses=losses+excluded.losses,
                 draws=draws+excluded.draws, points=points+excluded.points""",
            (str(guild_id), str(user_id), username or "", str(game),
             1 if result == "win" else 0, 1 if result == "lose" else 0,
             1 if result == "draw" else 0, int(points)))
        self.conn.commit()
        return self.get_stats(guild_id, user_id, game)

    def get_stats(self, guild_id, user_id, game=None):
        if game:
            row = self._dict(self.conn.execute(
                """SELECT * FROM game_stats
                   WHERE guild_id=? AND user_id=? AND game=?""",
                (str(guild_id), str(user_id), str(game))).fetchone())
            return row or {"guild_id": str(guild_id),
                           "user_id": str(user_id), "username": "",
                           "game": game, "played": 0, "wins": 0,
                           "losses": 0, "draws": 0, "points": 0}
        rows = self.conn.execute(
            """SELECT * FROM game_stats WHERE guild_id=? AND user_id=?
               ORDER BY points DESC""",
            (str(guild_id), str(user_id))).fetchall()
        return [dict(r) for r in rows]

    def total_points(self, guild_id, user_id) -> int:
        row = self.conn.execute(
            """SELECT COALESCE(SUM(points),0) p FROM game_stats
               WHERE guild_id=? AND user_id=?""",
            (str(guild_id), str(user_id))).fetchone()
        return row["p"]

    def leaderboard(self, guild_id, limit=10):
        rows = self.conn.execute(
            """SELECT user_id, MAX(username) AS username,
                      SUM(points) AS points, SUM(played) AS played,
                      SUM(wins) AS wins
               FROM game_stats WHERE guild_id=?
               GROUP BY user_id ORDER BY points DESC, wins DESC LIMIT ?""",
            (str(guild_id), int(limit))).fetchall()
        return [dict(r) for r in rows]

    # ----- Sessions (trivia / guess / hangman) -----

    def create_session(self, guild_id, user_id, kind, data,
                       channel_id="", ttl_seconds=3600, now=None):
        now = time.time() if now is None else float(now)
        # One active session per user+kind: supersede the old one.
        self.conn.execute(
            """UPDATE game_sessions SET done=1
               WHERE guild_id=? AND user_id=? AND kind=? AND done=0""",
            (str(guild_id), str(user_id), str(kind)))
        cur = self.conn.execute(
            """INSERT INTO game_sessions
               (guild_id, channel_id, user_id, kind, data, created_ts,
                expires_ts) VALUES (?,?,?,?,?,?,?)""",
            (str(guild_id), str(channel_id or ""), str(user_id), str(kind),
             json.dumps(data), _now_iso(), now + ttl_seconds))
        self.conn.commit()
        return self.get_session(cur.lastrowid)

    def get_session(self, session_id):
        row = self._dict(self.conn.execute(
            "SELECT * FROM game_sessions WHERE id=?",
            (int(session_id),)).fetchone())
        if row is not None:
            try:
                row["data"] = json.loads(row["data"] or "{}")
            except json.JSONDecodeError:
                row["data"] = {}
        return row

    def active_session(self, guild_id, user_id, kind, now=None):
        now = time.time() if now is None else float(now)
        row = self.conn.execute(
            """SELECT * FROM game_sessions
               WHERE guild_id=? AND user_id=? AND kind=? AND done=0
                 AND expires_ts > ?
               ORDER BY id DESC LIMIT 1""",
            (str(guild_id), str(user_id), str(kind), now)).fetchone()
        return self.get_session(row["id"]) if row else None

    def update_session(self, session_id, data, done=False,
                       message_id=None):
        if message_id is not None:
            self.conn.execute(
                """UPDATE game_sessions SET data=?, done=?, message_id=?
                   WHERE id=?""",
                (json.dumps(data), 1 if done else 0, str(message_id),
                 int(session_id)))
        else:
            self.conn.execute(
                "UPDATE game_sessions SET data=?, done=? WHERE id=?",
                (json.dumps(data), 1 if done else 0, int(session_id)))
        self.conn.commit()
        return self.get_session(session_id)
