"""
moderation.py - moderation store + pure AutoMod checks (v4).
Mirrors js/moderation.js exactly: same tables, same violations,
same escalation thresholds, so Python and JS give the same results.

No Discord import here: check_message() and escalation_for() are pure
functions and are unit-tested offline in test_moderation.py.
"""
import re
import sqlite3
from datetime import datetime, timezone

# Escalation thresholds (warning count -> suggested action):
#   0-1 warnings: warn only
#   2 warnings:   timeout 10 minutes
#   3 warnings:   timeout 1 hour
#   4 warnings:   kick
#   5+ warnings:  ban
ESCALATION = [
    (5, "ban"),
    (4, "kick"),
    (3, "timeout_60m"),
    (2, "timeout_10m"),
    (0, "warn"),
]

INVITE_RE = re.compile(r"(discord\.gg/|discord(?:app)?\.com/invite/)", re.IGNORECASE)
MENTION_RE = re.compile(r"<@!?\d+>|@everyone|@here")


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def escalation_for(warning_count: int) -> str:
    """Suggested action for a member's total warning count.
    See ESCALATION table above. The bot only auto-applies timeouts;
    kick/ban suggestions are surfaced to mods, never auto-applied."""
    for threshold, action in ESCALATION:
        if warning_count >= threshold:
            return action
    return "warn"


def check_message(content, recent_timestamps=None, config=None):
    """Pure AutoMod check. Returns a list of violation dicts:
    [{'kind': 'spam'|'invite'|'mention_spam'|'caps'|'blocked_word',
      'detail': str}, ...]. Empty list means the message is clean.

    recent_timestamps: epoch seconds (floats) of the author's recent
    messages, including this one. Spam = more than spam_limit messages
    inside spam_window_seconds (default >5 in 5s).
    config keys (all optional): spam_limit, spam_window_seconds,
    mention_limit, caps_ratio, caps_min_length, blocked_words (list),
    block_invites (bool, default True).
    """
    cfg = config or {}
    text = content or ""
    violations = []

    # Spam burst
    spam_limit = cfg.get("spam_limit", 5)
    spam_window = cfg.get("spam_window_seconds", 5)
    if recent_timestamps:
        ts = sorted(recent_timestamps)
        if len(ts) > spam_limit and ts[-1] - ts[-spam_limit - 1] <= spam_window:
            violations.append({
                "kind": "spam",
                "detail": f"{len(ts)} messages in {spam_window}s (limit {spam_limit})",
            })

    # Invite links
    if cfg.get("block_invites", True) and INVITE_RE.search(text):
        violations.append({"kind": "invite", "detail": "Discord invite link"})

    # Mention spam
    mention_limit = cfg.get("mention_limit", 5)
    mentions = len(MENTION_RE.findall(text))
    if mentions > mention_limit:
        violations.append({
            "kind": "mention_spam",
            "detail": f"{mentions} mentions (limit {mention_limit})",
        })

    # Caps spam: >70% of letters uppercase and length > 20
    caps_ratio = cfg.get("caps_ratio", 0.7)
    caps_min = cfg.get("caps_min_length", 20)
    letters = [c for c in text if c.isalpha()]
    if len(text) > caps_min and letters:
        upper = sum(1 for c in letters if c.isupper())
        if upper / len(letters) > caps_ratio:
            violations.append({
                "kind": "caps",
                "detail": f"{round(upper / len(letters) * 100)}% caps",
            })

    # Blocked words (case-insensitive, whole configured list)
    lowered = text.lower()
    for word in cfg.get("blocked_words") or []:
        w = str(word).strip().lower()
        if w and w in lowered:
            violations.append({"kind": "blocked_word", "detail": w})

    return violations


class ModerationStore:
    """Warnings + mod-action log in the same SQLite DB as activity."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS warnings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            moderator_id TEXT NOT NULL DEFAULT '',
            moderator_name TEXT NOT NULL DEFAULT '',
            reason TEXT NOT NULL DEFAULT '',
            ts TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_warnings_guild_user
            ON warnings (guild_id, user_id);

        CREATE TABLE IF NOT EXISTS mod_actions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            action TEXT NOT NULL,
            target_id TEXT NOT NULL DEFAULT '',
            target_name TEXT NOT NULL DEFAULT '',
            moderator_id TEXT NOT NULL DEFAULT '',
            moderator_name TEXT NOT NULL DEFAULT '',
            reason TEXT NOT NULL DEFAULT '',
            ts TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_mod_actions_guild_ts
            ON mod_actions (guild_id, ts);
        """)
        self.conn.commit()

    def warn(self, guild_id, user_id, username, moderator_id,
             moderator_name, reason="", ts=None):
        """Add a warning. Returns the member's new total warning count."""
        self.conn.execute(
            "INSERT INTO warnings (guild_id, user_id, username, moderator_id,"
            " moderator_name, reason, ts) VALUES (?,?,?,?,?,?,?)",
            (str(guild_id), str(user_id), username or "", str(moderator_id),
             moderator_name or "", reason or "", ts or _now_iso()))
        self.conn.commit()
        return self.warning_count(guild_id, user_id)

    def warning_count(self, guild_id, user_id) -> int:
        return self.conn.execute(
            "SELECT COUNT(*) c FROM warnings WHERE guild_id=? AND user_id=?",
            (str(guild_id), str(user_id))).fetchone()["c"]

    def list_warnings(self, guild_id, user_id, limit=20):
        rows = self.conn.execute(
            "SELECT * FROM warnings WHERE guild_id=? AND user_id=?"
            " ORDER BY ts DESC, id DESC LIMIT ?",
            (str(guild_id), str(user_id), limit)).fetchall()
        return [dict(r) for r in rows]

    def clear_warnings(self, guild_id, user_id) -> int:
        """Delete all warnings for a member. Returns how many were removed."""
        cur = self.conn.execute(
            "DELETE FROM warnings WHERE guild_id=? AND user_id=?",
            (str(guild_id), str(user_id)))
        self.conn.commit()
        return cur.rowcount

    def log_action(self, guild_id, action, target_id="", target_name="",
                   moderator_id="", moderator_name="", reason="", ts=None):
        self.conn.execute(
            "INSERT INTO mod_actions (guild_id, action, target_id, target_name,"
            " moderator_id, moderator_name, reason, ts) VALUES (?,?,?,?,?,?,?,?)",
            (str(guild_id), action, str(target_id), target_name or "",
             str(moderator_id), moderator_name or "", reason or "",
             ts or _now_iso()))
        self.conn.commit()

    def list_mod_actions(self, guild_id, limit=20):
        rows = self.conn.execute(
            "SELECT * FROM mod_actions WHERE guild_id=?"
            " ORDER BY ts DESC, id DESC LIMIT ?",
            (str(guild_id), limit)).fetchall()
        return [dict(r) for r in rows]
