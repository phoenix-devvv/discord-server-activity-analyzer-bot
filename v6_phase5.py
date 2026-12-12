"""
v6_phase5.py - utility tools, AutoMod config, level rewards (v6 Phase 5).
Mirrors js/v6_phase5.js exactly. No Discord import; bot.py owns embeds,
AutoMod enforcement and role grants. The calculator is a safe
recursive-descent parser (no eval) in both languages.
"""
import json
import random
import re
import sqlite3
from datetime import datetime, timezone

MAX_TODOS_PER_USER = 50
MAX_TODO_TEXT = 200
MAX_BLOCKED_WORDS = 200
MAX_REWARD_LEVEL = 1000

DEFAULT_AUTOMOD = {
    "enabled": 1,
    "spam_limit": 5,
    "spam_window_seconds": 5,
    "mention_limit": 5,
    "caps_percent": 70,
    "caps_min_length": 20,
    "block_invites": 1,
    "blocked_words": [],
    "exempt_role_id": None,
}


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


# ---------- Calculator (safe parser, no eval) ----------

_TOKEN_RE = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|([+\-*/%()]))")


def _tokenize(expression):
    tokens, pos = [], 0
    text = str(expression or "")
    if len(text) > 200:
        raise ValueError("Expression is too long (max 200 chars)")
    while pos < len(text):
        if text[pos].isspace():
            pos += 1
            continue
        match = _TOKEN_RE.match(text, pos)
        if not match:
            raise ValueError(f"Invalid character: {text[pos]!r}")
        pos = match.end()
        if match.group(1) is not None:
            tokens.append(("num", float(match.group(1))))
        else:
            tokens.append((match.group(2), match.group(2)))
    tokens.append(("end", None))
    return tokens


class _Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos][0]

    def next(self):
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def parse_expr(self):
        value = self.parse_term()
        while self.peek() in ("+", "-"):
            op = self.next()[0]
            rhs = self.parse_term()
            value = value + rhs if op == "+" else value - rhs
        return value

    def parse_term(self):
        value = self.parse_factor()
        while self.peek() in ("*", "/", "%"):
            op = self.next()[0]
            rhs = self.parse_factor()
            if op == "*":
                value *= rhs
            elif rhs == 0:
                raise ValueError("Division by zero")
            elif op == "/":
                value /= rhs
            else:
                value %= rhs
        return value

    def parse_factor(self):
        if self.peek() == "-":
            self.next()
            return -self.parse_factor()
        if self.peek() == "+":
            self.next()
            return self.parse_factor()
        if self.peek() == "(":
            self.next()
            value = self.parse_expr()
            if self.peek() != ")":
                raise ValueError("Missing closing parenthesis")
            self.next()
            return value
        if self.peek() == "num":
            return self.next()[1]
        raise ValueError("Expected a number")


def calculate(expression):
    """Safe arithmetic: + - * / % parentheses, decimals, unary minus.
    Returns int when the result is whole, else rounded float."""
    parser = _Parser(_tokenize(expression))
    value = parser.parse_expr()
    if parser.peek() != "end":
        raise ValueError("Unexpected extra input in expression")
    if abs(value) > 1e15:
        raise ValueError("Result is too large")
    if float(value).is_integer():
        return int(value)
    return round(value, 10)


# ---------- Timestamp / colour / choose helpers ----------

def parse_timestamp(value):
    """Epoch seconds/ms or ISO date -> epoch seconds (int)."""
    text = str(value or "").strip()
    if not text:
        raise ValueError("Give a Unix timestamp or ISO date")
    if re.fullmatch(r"-?\d+", text):
        number = int(text)
        if abs(number) >= 10**12:  # milliseconds
            number //= 1000
        return number
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Use a Unix timestamp or ISO date "
                         "like 2026-12-25 or 2026-12-25T18:00:00Z")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def discord_timestamp_formats(epoch):
    epoch = int(epoch)
    return {
        "epoch": epoch,
        "relative": f"<t:{epoch}:R>",
        "short": f"<t:{epoch}:f>",
        "long": f"<t:{epoch}:F>",
        "date": f"<t:{epoch}:D>",
        "time": f"<t:{epoch}:T>",
    }


def color_info(value):
    text = str(value or "").strip()
    match = re.fullmatch(r"(?:#|0x)?([0-9a-fA-F]{6})", text)
    if not match:
        raise ValueError("Colour must be a hex value like #5865F2")
    hex_value = match.group(1).upper()
    r, g, b = (int(hex_value[i:i + 2], 16) for i in (0, 2, 4))
    luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
    return {
        "hex": "#" + hex_value, "int": int(hex_value, 16),
        "r": r, "g": g, "b": b,
        "rgb": f"rgb({r}, {g}, {b})",
        "luminance": round(luminance, 3),
        "text_on_it": "#000000" if luminance > 0.6 else "#FFFFFF",
    }


def choose_option(options, index=None, rng=None):
    opts = [str(o).strip() for o in (options or []) if str(o).strip()]
    if len(opts) < 2:
        raise ValueError("Give at least 2 options separated by commas")
    if len(opts) > 20:
        raise ValueError("At most 20 options")
    if index is None:
        index = (rng or random).randrange(len(opts))
    return opts[int(index) % len(opts)]


# ---------- Validation ----------

def validate_automod_settings(settings):
    out = {}
    ranges = {
        "spam_limit": (2, 50), "spam_window_seconds": (1, 60),
        "mention_limit": (1, 50), "caps_percent": (10, 100),
        "caps_min_length": (1, 500),
    }
    for key, (low, high) in ranges.items():
        if settings.get(key) is not None:
            try:
                value = int(settings[key])
            except (TypeError, ValueError):
                raise ValueError(f"{key} must be a whole number")
            if not low <= value <= high:
                raise ValueError(f"{key} must be {low}-{high}")
            out[key] = value
    for key in ("enabled", "block_invites"):
        if settings.get(key) is not None:
            out[key] = 1 if settings[key] else 0
    return out


def clean_blocked_word(word) -> str:
    text = str(word or "").strip().lower()
    if not text or len(text) > 100:
        raise ValueError("Blocked word must be 1-100 characters")
    return text


def validate_reward_level(level) -> int:
    try:
        level = int(level)
    except (TypeError, ValueError):
        raise ValueError("Level must be a whole number")
    if not 1 <= level <= MAX_REWARD_LEVEL:
        raise ValueError(f"Level must be 1-{MAX_REWARD_LEVEL}")
    return level


class V6Phase5Store:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS automod_config (
            guild_id TEXT PRIMARY KEY,
            enabled INTEGER NOT NULL DEFAULT 1,
            spam_limit INTEGER NOT NULL DEFAULT 5,
            spam_window_seconds INTEGER NOT NULL DEFAULT 5,
            mention_limit INTEGER NOT NULL DEFAULT 5,
            caps_percent INTEGER NOT NULL DEFAULT 70,
            caps_min_length INTEGER NOT NULL DEFAULT 20,
            block_invites INTEGER NOT NULL DEFAULT 1,
            blocked_words TEXT NOT NULL DEFAULT '[]',
            exempt_role_id TEXT
        );
        CREATE TABLE IF NOT EXISTS level_rewards (
            guild_id TEXT NOT NULL, level INTEGER NOT NULL,
            role_id TEXT NOT NULL,
            PRIMARY KEY (guild_id, level)
        );
        CREATE TABLE IF NOT EXISTS todos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
            text TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0,
            created_ts TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_todos_user
            ON todos (guild_id, user_id, done);
        """)
        self.conn.commit()

    @staticmethod
    def _dict(row):
        return dict(row) if row is not None else None

    # ----- AutoMod config -----

    def get_automod_config(self, guild_id):
        row = self._dict(self.conn.execute(
            "SELECT * FROM automod_config WHERE guild_id=?",
            (str(guild_id),)).fetchone())
        if row is None:
            cfg = dict(DEFAULT_AUTOMOD)
            cfg["guild_id"] = str(guild_id)
            cfg["configured"] = False
            return cfg
        try:
            row["blocked_words"] = json.loads(row["blocked_words"] or "[]")
        except json.JSONDecodeError:
            row["blocked_words"] = []
        row["configured"] = True
        return row

    def _save_automod(self, cfg):
        self.conn.execute(
            """INSERT INTO automod_config
               (guild_id, enabled, spam_limit, spam_window_seconds,
                mention_limit, caps_percent, caps_min_length,
                block_invites, blocked_words, exempt_role_id)
               VALUES (?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(guild_id) DO UPDATE SET
                 enabled=excluded.enabled, spam_limit=excluded.spam_limit,
                 spam_window_seconds=excluded.spam_window_seconds,
                 mention_limit=excluded.mention_limit,
                 caps_percent=excluded.caps_percent,
                 caps_min_length=excluded.caps_min_length,
                 block_invites=excluded.block_invites,
                 blocked_words=excluded.blocked_words,
                 exempt_role_id=excluded.exempt_role_id""",
            (cfg["guild_id"], cfg["enabled"], cfg["spam_limit"],
             cfg["spam_window_seconds"], cfg["mention_limit"],
             cfg["caps_percent"], cfg["caps_min_length"],
             cfg["block_invites"], json.dumps(cfg["blocked_words"]),
             cfg["exempt_role_id"]))
        self.conn.commit()
        return self.get_automod_config(cfg["guild_id"])

    def set_automod_config(self, guild_id, **settings):
        cfg = self.get_automod_config(guild_id)
        cfg.update(validate_automod_settings(settings))
        if settings.get("exempt_role_id") is not None:
            cfg["exempt_role_id"] = str(settings["exempt_role_id"]) or None
        return self._save_automod(cfg)

    def add_blocked_word(self, guild_id, word):
        word = clean_blocked_word(word)
        cfg = self.get_automod_config(guild_id)
        if word in cfg["blocked_words"]:
            raise ValueError("That word is already blocked")
        if len(cfg["blocked_words"]) >= MAX_BLOCKED_WORDS:
            raise ValueError(f"Blocked list is full ({MAX_BLOCKED_WORDS})")
        cfg["blocked_words"] = sorted(cfg["blocked_words"] + [word])
        return self._save_automod(cfg)

    def remove_blocked_word(self, guild_id, word):
        word = clean_blocked_word(word)
        cfg = self.get_automod_config(guild_id)
        if word not in cfg["blocked_words"]:
            raise ValueError("That word is not on the blocked list")
        cfg["blocked_words"] = [w for w in cfg["blocked_words"] if w != word]
        return self._save_automod(cfg)

    def automod_check_config(self, guild_id):
        """Config dict in moderation.check_message() key format."""
        cfg = self.get_automod_config(guild_id)
        return {
            "enabled": bool(cfg["enabled"]),
            "spam_limit": cfg["spam_limit"],
            "spam_window_seconds": cfg["spam_window_seconds"],
            "mention_limit": cfg["mention_limit"],
            "caps_ratio": cfg["caps_percent"] / 100,
            "caps_min_length": cfg["caps_min_length"],
            "block_invites": bool(cfg["block_invites"]),
            "blocked_words": list(cfg["blocked_words"]),
            "exempt_role_id": cfg["exempt_role_id"],
            "configured": cfg["configured"],
        }

    # ----- Level rewards -----

    def set_level_reward(self, guild_id, level, role_id):
        level = validate_reward_level(level)
        self.conn.execute(
            """INSERT INTO level_rewards (guild_id, level, role_id)
               VALUES (?,?,?)
               ON CONFLICT(guild_id, level) DO UPDATE SET
                 role_id=excluded.role_id""",
            (str(guild_id), level, str(role_id)))
        self.conn.commit()
        return self.list_level_rewards(guild_id)

    def remove_level_reward(self, guild_id, level):
        level = validate_reward_level(level)
        cur = self.conn.execute(
            "DELETE FROM level_rewards WHERE guild_id=? AND level=?",
            (str(guild_id), level))
        self.conn.commit()
        if cur.rowcount == 0:
            raise ValueError(f"No reward set for level {level}")
        return True

    def list_level_rewards(self, guild_id):
        rows = self.conn.execute(
            """SELECT * FROM level_rewards WHERE guild_id=?
               ORDER BY level""", (str(guild_id),)).fetchall()
        return [dict(r) for r in rows]

    def rewards_up_to(self, guild_id, level):
        rows = self.conn.execute(
            """SELECT * FROM level_rewards
               WHERE guild_id=? AND level <= ? ORDER BY level""",
            (str(guild_id), int(level))).fetchall()
        return [dict(r) for r in rows]

    # ----- Todos -----

    def add_todo(self, guild_id, user_id, text):
        text = str(text or "").strip()
        if not text or len(text) > MAX_TODO_TEXT:
            raise ValueError(
                f"Todo must be 1-{MAX_TODO_TEXT} characters")
        count = self.conn.execute(
            """SELECT COUNT(*) c FROM todos
               WHERE guild_id=? AND user_id=? AND done=0""",
            (str(guild_id), str(user_id))).fetchone()["c"]
        if count >= MAX_TODOS_PER_USER:
            raise ValueError(
                f"You have {MAX_TODOS_PER_USER} open todos - finish some")
        cur = self.conn.execute(
            """INSERT INTO todos (guild_id, user_id, text, created_ts)
               VALUES (?,?,?,?)""",
            (str(guild_id), str(user_id), text, _now_iso()))
        self.conn.commit()
        return self._dict(self.conn.execute(
            "SELECT * FROM todos WHERE id=?",
            (cur.lastrowid,)).fetchone())

    def list_todos(self, guild_id, user_id, include_done=False):
        query = ("SELECT * FROM todos WHERE guild_id=? AND user_id=?"
                 + ("" if include_done else " AND done=0")
                 + " ORDER BY done, id")
        rows = self.conn.execute(
            query, (str(guild_id), str(user_id))).fetchall()
        return [dict(r) for r in rows]

    def complete_todo(self, guild_id, user_id, todo_id):
        cur = self.conn.execute(
            """UPDATE todos SET done=1
               WHERE id=? AND guild_id=? AND user_id=? AND done=0""",
            (int(todo_id), str(guild_id), str(user_id)))
        self.conn.commit()
        if cur.rowcount == 0:
            raise ValueError("Open todo not found with that ID")
        return True

    def remove_todo(self, guild_id, user_id, todo_id):
        cur = self.conn.execute(
            """DELETE FROM todos
               WHERE id=? AND guild_id=? AND user_id=?""",
            (int(todo_id), str(guild_id), str(user_id)))
        self.conn.commit()
        if cur.rowcount == 0:
            raise ValueError("Todo not found with that ID")
        return True
