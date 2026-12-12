"""
universal.py - leveling, AFK, reminders, polls and fun helpers (v5).
Mirrors js/universal.js exactly: same tables, curve and results.

No Discord import here. Randomness is injectable (amount / rolls /
index arguments) so test_universal.py is fully deterministic.

Level curve: level = floor(sqrt(xp / 100)), so level 1 at 100 XP,
level 2 at 400 XP, level 3 at 900 XP, level 10 at 10,000 XP.
XP per message: 15-25, at most once per XP_COOLDOWN_SECONDS (60s).
"""
import math
import random
import re
import sqlite3
import time
from datetime import datetime, timezone

XP_MIN, XP_MAX = 15, 25
DEFAULT_XP_COOLDOWN_SECONDS = 60

EIGHTBALL_ANSWERS = [
    "It is certain. ✅",
    "Without a doubt. ✅",
    "Yes, definitely. ✅",
    "Most likely. 👍",
    "Signs point to yes. 👍",
    "Reply hazy, try again. 🤔",
    "Ask again later. 🤔",
    "Better not tell you now. 🤔",
    "Don't count on it. ❌",
    "My reply is no. ❌",
    "Outlook not so good. ❌",
    "Very doubtful. ❌",
]

_DICE_RE = re.compile(r"^(\d*)d(\d+)$", re.IGNORECASE)


# ---------- Level curve (pure) ----------

def level_for_xp(xp) -> int:
    return math.floor(math.sqrt(max(0, int(xp)) / 100))


def xp_for_level(level) -> int:
    """Total XP needed to reach a level: 100 * level^2."""
    level = max(0, int(level))
    return 100 * level * level


def level_progress(xp):
    """{level, xp, current_level_xp, next_level_xp, into_level,
    needed_for_next, pct} for progress bars."""
    xp = max(0, int(xp))
    level = level_for_xp(xp)
    current = xp_for_level(level)
    nxt = xp_for_level(level + 1)
    span = nxt - current
    into = xp - current
    return {
        "level": level,
        "xp": xp,
        "current_level_xp": current,
        "next_level_xp": nxt,
        "into_level": into,
        "needed_for_next": nxt - xp,
        "pct": round(into / span * 100, 1) if span else 100.0,
    }


# ---------- Fun helpers (pure, deterministic when injected) ----------

def eightball(index=None, rng=None) -> str:
    if index is None:
        index = (rng or random).randrange(len(EIGHTBALL_ANSWERS))
    return EIGHTBALL_ANSWERS[int(index) % len(EIGHTBALL_ANSWERS)]


def coinflip(value=None, rng=None) -> str:
    """value: 0 -> Heads, 1 -> Tails (injected for tests)."""
    if value is None:
        value = (rng or random).randrange(2)
    return "Heads" if int(value) % 2 == 0 else "Tails"


def parse_dice(spec):
    """'2d6' -> (2, 6); 'd20' -> (1, 20). Raises ValueError if invalid.
    Limits: 1-20 dice, 2-1000 sides."""
    match = _DICE_RE.match(str(spec or "").strip())
    if not match:
        raise ValueError(f"Invalid dice: {spec!r} (try 2d6 or d20)")
    count = int(match.group(1)) if match.group(1) else 1
    sides = int(match.group(2))
    if not 1 <= count <= 20:
        raise ValueError("Dice count must be 1-20")
    if not 2 <= sides <= 1000:
        raise ValueError("Dice sides must be 2-1000")
    return count, sides


def roll_dice(spec="1d6", rng=None, rolls=None):
    """Roll dice. Inject rolls=[...] for deterministic tests.
    Returns {spec, count, sides, rolls, total}."""
    count, sides = parse_dice(spec)
    if rolls is None:
        rolls = [(rng or random).randint(1, sides) for _ in range(count)]
    rolls = [int(r) for r in rolls]
    if len(rolls) != count or any(not 1 <= r <= sides for r in rolls):
        raise ValueError("Injected rolls do not match the dice spec")
    return {
        "spec": f"{count}d{sides}",
        "count": count,
        "sides": sides,
        "rolls": rolls,
        "total": sum(rolls),
    }


# ---------- Polls (pure) ----------

def create_poll(question, options=None):
    """Poll dict {question, options, votes:{user_id: option_index}}.
    Default options are Yes/No. 2-5 options, blanks removed."""
    opts = [str(o).strip() for o in (options or []) if str(o).strip()]
    if not opts:
        opts = ["Yes", "No"]
    if len(opts) < 2:
        raise ValueError("A poll needs at least 2 options")
    if len(opts) > 5:
        raise ValueError("A poll can have at most 5 options")
    return {"question": str(question).strip(), "options": opts, "votes": {}}


def vote_poll(poll, user_id, option_index):
    """One vote per user; voting again moves the vote. Returns results."""
    idx = int(option_index)
    if not 0 <= idx < len(poll["options"]):
        raise ValueError("Invalid poll option")
    poll["votes"][str(user_id)] = idx
    return poll_results(poll)


def poll_results(poll):
    counts = [0] * len(poll["options"])
    for idx in poll["votes"].values():
        if 0 <= idx < len(counts):
            counts[idx] += 1
    total = sum(counts)
    percentages = [round(c / total * 100, 1) if total else 0.0 for c in counts]
    return {"counts": counts, "total": total, "percentages": percentages}


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


class UniversalStore:
    """XP/levels + AFK + reminders in the same SQLite DB as activity."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS xp (
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            xp INTEGER NOT NULL DEFAULT 0,
            level INTEGER NOT NULL DEFAULT 0,
            messages INTEGER NOT NULL DEFAULT 0,
            last_xp_ts REAL NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id)
        );
        CREATE INDEX IF NOT EXISTS idx_xp_guild_xp ON xp (guild_id, xp DESC);

        CREATE TABLE IF NOT EXISTS afk (
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            reason TEXT NOT NULL DEFAULT 'AFK',
            ts TEXT NOT NULL,
            PRIMARY KEY (guild_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            channel_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            text TEXT NOT NULL,
            due_ts REAL NOT NULL,
            done INTEGER NOT NULL DEFAULT 0,
            created_ts TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_reminders_due
            ON reminders (done, due_ts);
        """)
        self.conn.commit()

    # ---------- XP / leveling ----------

    def add_xp(self, guild_id, user_id, username="", amount=None,
               now=None, cooldown_seconds=DEFAULT_XP_COOLDOWN_SECONDS,
               rng=None):
        """Grant XP for one message, respecting the cooldown.

        Every call counts as a message; XP is only granted if the
        cooldown has passed. Inject amount/now for deterministic tests.
        Returns {gained, xp, level, previous_level, leveled_up,
        messages, rank}."""
        now = time.time() if now is None else float(now)
        row = self.conn.execute(
            "SELECT * FROM xp WHERE guild_id=? AND user_id=?",
            (str(guild_id), str(user_id))).fetchone()
        xp = row["xp"] if row else 0
        messages = (row["messages"] if row else 0) + 1
        last_ts = row["last_xp_ts"] if row else 0
        previous_level = level_for_xp(xp)
        gained = 0
        if now - last_ts >= cooldown_seconds:
            gained = (int(amount) if amount is not None
                      else (rng or random).randint(XP_MIN, XP_MAX))
            xp += gained
            last_ts = now
        level = level_for_xp(xp)
        self.conn.execute(
            "INSERT INTO xp (guild_id, user_id, username, xp, level,"
            " messages, last_xp_ts) VALUES (?,?,?,?,?,?,?)"
            " ON CONFLICT(guild_id, user_id) DO UPDATE SET"
            " username=excluded.username, xp=excluded.xp,"
            " level=excluded.level, messages=excluded.messages,"
            " last_xp_ts=excluded.last_xp_ts",
            (str(guild_id), str(user_id), username or "", xp, level,
             messages, last_ts))
        self.conn.commit()
        return {
            "gained": gained,
            "xp": xp,
            "level": level,
            "previous_level": previous_level,
            "leveled_up": level > previous_level,
            "messages": messages,
            "rank": self.rank_position(guild_id, user_id),
        }

    def rank_position(self, guild_id, user_id):
        """1-based rank by XP, or None if the member has no XP row."""
        row = self.conn.execute(
            "SELECT xp FROM xp WHERE guild_id=? AND user_id=?",
            (str(guild_id), str(user_id))).fetchone()
        if row is None:
            return None
        ahead = self.conn.execute(
            "SELECT COUNT(*) c FROM xp WHERE guild_id=? AND xp>?",
            (str(guild_id), row["xp"])).fetchone()["c"]
        return ahead + 1

    def get_rank(self, guild_id, user_id):
        """Full rank card data; zeroed defaults for a member with no XP."""
        row = self.conn.execute(
            "SELECT * FROM xp WHERE guild_id=? AND user_id=?",
            (str(guild_id), str(user_id))).fetchone()
        xp = row["xp"] if row else 0
        total = self.conn.execute(
            "SELECT COUNT(*) c FROM xp WHERE guild_id=?",
            (str(guild_id),)).fetchone()["c"]
        result = level_progress(xp)
        result.update({
            "username": row["username"] if row else "",
            "messages": row["messages"] if row else 0,
            "rank": self.rank_position(guild_id, user_id),
            "total_ranked": total,
        })
        return result

    def top_levels(self, guild_id, limit=10):
        rows = self.conn.execute(
            "SELECT user_id, username, xp, level, messages FROM xp"
            " WHERE guild_id=? ORDER BY xp DESC, messages DESC LIMIT ?",
            (str(guild_id), int(limit))).fetchall()
        return [dict(r) for r in rows]

    # ---------- AFK ----------

    def set_afk(self, guild_id, user_id, username="", reason="AFK", ts=None):
        self.conn.execute(
            "INSERT OR REPLACE INTO afk (guild_id, user_id, username,"
            " reason, ts) VALUES (?,?,?,?,?)",
            (str(guild_id), str(user_id), username or "",
             (reason or "AFK").strip() or "AFK", ts or _now_iso()))
        self.conn.commit()
        return self.get_afk(guild_id, user_id)

    def get_afk(self, guild_id, user_id):
        row = self.conn.execute(
            "SELECT * FROM afk WHERE guild_id=? AND user_id=?",
            (str(guild_id), str(user_id))).fetchone()
        return dict(row) if row is not None else None

    def clear_afk(self, guild_id, user_id) -> bool:
        cur = self.conn.execute(
            "DELETE FROM afk WHERE guild_id=? AND user_id=?",
            (str(guild_id), str(user_id)))
        self.conn.commit()
        return cur.rowcount > 0

    # ---------- Reminders ----------

    def add_reminder(self, guild_id, channel_id, user_id, text, due_ts,
                     username=""):
        cur = self.conn.execute(
            "INSERT INTO reminders (guild_id, channel_id, user_id,"
            " username, text, due_ts, created_ts) VALUES (?,?,?,?,?,?,?)",
            (str(guild_id), str(channel_id), str(user_id), username or "",
             str(text), float(due_ts), _now_iso()))
        self.conn.commit()
        return cur.lastrowid

    def list_due_reminders(self, now=None, limit=50):
        now = time.time() if now is None else float(now)
        rows = self.conn.execute(
            "SELECT * FROM reminders WHERE done=0 AND due_ts<=?"
            " ORDER BY due_ts LIMIT ?",
            (now, int(limit))).fetchall()
        return [dict(r) for r in rows]

    def mark_reminder_done(self, reminder_id) -> bool:
        cur = self.conn.execute(
            "UPDATE reminders SET done=1 WHERE id=? AND done=0",
            (int(reminder_id),))
        self.conn.commit()
        return cur.rowcount > 0

    def list_reminders(self, guild_id, user_id, limit=20):
        rows = self.conn.execute(
            "SELECT * FROM reminders WHERE guild_id=? AND user_id=?"
            " AND done=0 ORDER BY due_ts LIMIT ?",
            (str(guild_id), str(user_id), int(limit))).fetchall()
        return [dict(r) for r in rows]
