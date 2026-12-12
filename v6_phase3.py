"""
v6_phase3.py - starboard, birthdays, temp voice, invites (v6 Phase 3).
Mirrors js/v6_phase3.js exactly. No Discord import; bot.py owns events
(reactions, voice state, member join, invite fetch) and embeds.
"""
import re
import sqlite3
from datetime import date, datetime, timezone

DEFAULT_STAR_THRESHOLD = 3
DEFAULT_STAR_EMOJI = "⭐"
DEFAULT_TEMPVOICE_NAME = "{user}'s channel"
MAX_TEMPVOICE_LIMIT = 99

_DAYS_IN_MONTH = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
MONTH_NAMES = ["January", "February", "March", "April", "May", "June",
               "July", "August", "September", "October", "November",
               "December"]


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def validate_star_threshold(value) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise ValueError("Star threshold must be a whole number 1-50")
    if not 1 <= value <= 50:
        raise ValueError("Star threshold must be between 1 and 50")
    return value


def starboard_action(star_count, threshold, already_posted) -> str:
    """'post' | 'update' | 'delete' | 'none' for a reaction change."""
    threshold = validate_star_threshold(threshold)
    if int(star_count) >= threshold:
        return "update" if already_posted else "post"
    return "delete" if already_posted else "none"


def validate_birthday(month, day, year=None):
    try:
        month, day = int(month), int(day)
        year = int(year) if year else None
    except (TypeError, ValueError):
        raise ValueError("Birthday month/day/year must be whole numbers")
    if not 1 <= month <= 12:
        raise ValueError("Birthday month must be 1-12")
    if not 1 <= day <= _DAYS_IN_MONTH[month - 1]:
        raise ValueError(
            f"{MONTH_NAMES[month - 1]} has at most "
            f"{_DAYS_IN_MONTH[month - 1]} days")
    if year is not None and not 1900 <= year <= datetime.now(
            timezone.utc).year:
        raise ValueError("Birthday year looks wrong")
    # Feb 29 is allowed (celebrated Feb 28 in non-leap years).
    return month, day, year


def _celebration_date(month, day, year):
    """Date a birthday is celebrated in `year` (Feb29 -> Feb28)."""
    if month == 2 and day == 29:
        leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
        if not leap:
            day = 28
    return date(year, month, day)


def days_until_birthday(month, day, today=None) -> int:
    today = today or datetime.now(timezone.utc).date()
    if isinstance(today, str):
        today = date.fromisoformat(today)
    this_year = _celebration_date(month, day, today.year)
    if this_year >= today:
        return (this_year - today).days
    return (_celebration_date(month, day, today.year + 1) - today).days


def is_birthday_today(month, day, today=None) -> bool:
    return days_until_birthday(month, day, today) == 0


def birthday_text(month, day, year=None) -> str:
    text = f"{day} {MONTH_NAMES[int(month) - 1]}"
    return text + (f" {year}" if year else "")


def render_tempvoice_name(template, username) -> str:
    name = str(template or DEFAULT_TEMPVOICE_NAME).replace(
        "{user}", str(username or "Member"))
    name = re.sub(r"\s+", " ", name).strip()[:100]
    return name or DEFAULT_TEMPVOICE_NAME.replace("{user}", "Member")


def validate_voice_limit(value) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise ValueError("Voice limit must be 0 (unlimited) to 99")
    if not 0 <= value <= MAX_TEMPVOICE_LIMIT:
        raise ValueError("Voice limit must be 0 (unlimited) to 99")
    return value


def can_manage_tempvoice(user_id, channel_row, has_manage_channels=False):
    if has_manage_channels:
        return True
    return bool(channel_row) and str(channel_row.get("owner_id")) == str(user_id)


def find_used_invite(before, after):
    """before/after: {code: uses}. Returns code whose uses increased
    (the invite a new member used), or None if unknown/vanity."""
    for code, uses in (after or {}).items():
        if int(uses) > int((before or {}).get(code, 0)):
            # A brand-new code appearing with uses also counts only if
            # it existed before with fewer uses; new codes start at 0
            # in the snapshot when created, so require known-before.
            if code in (before or {}):
                return code
    return None


class V6Phase3Store:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS starboard_config (
            guild_id TEXT PRIMARY KEY, channel_id TEXT,
            threshold INTEGER NOT NULL DEFAULT 3,
            emoji TEXT NOT NULL DEFAULT '⭐',
            enabled INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS starboard_posts (
            guild_id TEXT NOT NULL, source_channel_id TEXT NOT NULL,
            source_message_id TEXT NOT NULL,
            starboard_message_id TEXT NOT NULL DEFAULT '',
            author_id TEXT NOT NULL DEFAULT '',
            star_count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, source_message_id)
        );
        CREATE TABLE IF NOT EXISTS birthday_config (
            guild_id TEXT PRIMARY KEY, channel_id TEXT,
            enabled INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS birthdays (
            guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            month INTEGER NOT NULL, day INTEGER NOT NULL, year INTEGER,
            last_announced TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (guild_id, user_id)
        );
        CREATE TABLE IF NOT EXISTS tempvoice_config (
            guild_id TEXT PRIMARY KEY, hub_channel_id TEXT,
            category_id TEXT,
            name_template TEXT NOT NULL DEFAULT '{user}''s channel',
            default_limit INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS tempvoice_channels (
            channel_id TEXT PRIMARY KEY, guild_id TEXT NOT NULL,
            owner_id TEXT NOT NULL, locked INTEGER NOT NULL DEFAULT 0,
            created_ts TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS invite_snapshot (
            guild_id TEXT NOT NULL, code TEXT NOT NULL,
            uses INTEGER NOT NULL DEFAULT 0,
            inviter_id TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (guild_id, code)
        );
        CREATE TABLE IF NOT EXISTS invite_credits (
            guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            invites INTEGER NOT NULL DEFAULT 0,
            left_count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id)
        );
        CREATE TABLE IF NOT EXISTS member_inviter (
            guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
            inviter_id TEXT NOT NULL DEFAULT '',
            code TEXT NOT NULL DEFAULT '', joined_ts TEXT NOT NULL,
            left INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id)
        );
        """)
        self.conn.commit()

    @staticmethod
    def _dict(row):
        return dict(row) if row is not None else None

    # ----- Starboard -----

    def get_starboard_config(self, guild_id):
        row = self._dict(self.conn.execute(
            "SELECT * FROM starboard_config WHERE guild_id=?",
            (str(guild_id),)).fetchone())
        return row or {"guild_id": str(guild_id), "channel_id": None,
                       "threshold": DEFAULT_STAR_THRESHOLD,
                       "emoji": DEFAULT_STAR_EMOJI, "enabled": 1}

    def set_starboard_config(self, guild_id, channel_id=None,
                             threshold=None, emoji=None, enabled=None):
        cfg = self.get_starboard_config(guild_id)
        if channel_id is not None:
            cfg["channel_id"] = str(channel_id) or None
        if threshold is not None:
            cfg["threshold"] = validate_star_threshold(threshold)
        if emoji is not None:
            emoji = str(emoji).strip()
            if not emoji or len(emoji) > 64:
                raise ValueError("Starboard emoji cannot be empty")
            cfg["emoji"] = emoji
        if enabled is not None:
            cfg["enabled"] = 1 if enabled else 0
        self.conn.execute(
            """INSERT INTO starboard_config
               (guild_id, channel_id, threshold, emoji, enabled)
               VALUES (?,?,?,?,?)
               ON CONFLICT(guild_id) DO UPDATE SET
                 channel_id=excluded.channel_id,
                 threshold=excluded.threshold, emoji=excluded.emoji,
                 enabled=excluded.enabled""",
            (str(guild_id), cfg["channel_id"], cfg["threshold"],
             cfg["emoji"], cfg["enabled"]))
        self.conn.commit()
        return self.get_starboard_config(guild_id)

    def get_starboard_post(self, guild_id, source_message_id):
        return self._dict(self.conn.execute(
            """SELECT * FROM starboard_posts
               WHERE guild_id=? AND source_message_id=?""",
            (str(guild_id), str(source_message_id))).fetchone())

    def record_starboard_post(self, guild_id, source_channel_id,
                              source_message_id, starboard_message_id,
                              author_id, star_count):
        self.conn.execute(
            """INSERT INTO starboard_posts
               (guild_id, source_channel_id, source_message_id,
                starboard_message_id, author_id, star_count)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(guild_id, source_message_id) DO UPDATE SET
                 starboard_message_id=excluded.starboard_message_id,
                 star_count=excluded.star_count""",
            (str(guild_id), str(source_channel_id),
             str(source_message_id), str(starboard_message_id),
             str(author_id), int(star_count)))
        self.conn.commit()
        return self.get_starboard_post(guild_id, source_message_id)

    def update_star_count(self, guild_id, source_message_id, star_count):
        self.conn.execute(
            """UPDATE starboard_posts SET star_count=?
               WHERE guild_id=? AND source_message_id=?""",
            (int(star_count), str(guild_id), str(source_message_id)))
        self.conn.commit()

    def delete_starboard_post(self, guild_id, source_message_id):
        cur = self.conn.execute(
            """DELETE FROM starboard_posts
               WHERE guild_id=? AND source_message_id=?""",
            (str(guild_id), str(source_message_id)))
        self.conn.commit()
        return cur.rowcount > 0

    def top_starred(self, guild_id, limit=10):
        rows = self.conn.execute(
            """SELECT * FROM starboard_posts WHERE guild_id=?
               ORDER BY star_count DESC LIMIT ?""",
            (str(guild_id), int(limit))).fetchall()
        return [dict(r) for r in rows]

    # ----- Birthdays -----

    def get_birthday_config(self, guild_id):
        row = self._dict(self.conn.execute(
            "SELECT * FROM birthday_config WHERE guild_id=?",
            (str(guild_id),)).fetchone())
        return row or {"guild_id": str(guild_id), "channel_id": None,
                       "enabled": 1}

    def set_birthday_config(self, guild_id, channel_id=None, enabled=None):
        cfg = self.get_birthday_config(guild_id)
        if channel_id is not None:
            cfg["channel_id"] = str(channel_id) or None
        if enabled is not None:
            cfg["enabled"] = 1 if enabled else 0
        self.conn.execute(
            """INSERT INTO birthday_config (guild_id, channel_id, enabled)
               VALUES (?,?,?)
               ON CONFLICT(guild_id) DO UPDATE SET
                 channel_id=excluded.channel_id, enabled=excluded.enabled""",
            (str(guild_id), cfg["channel_id"], cfg["enabled"]))
        self.conn.commit()
        return self.get_birthday_config(guild_id)

    def set_birthday(self, guild_id, user_id, month, day, year=None,
                     username=""):
        month, day, year = validate_birthday(month, day, year)
        self.conn.execute(
            """INSERT INTO birthdays
               (guild_id, user_id, username, month, day, year)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(guild_id, user_id) DO UPDATE SET
                 username=excluded.username, month=excluded.month,
                 day=excluded.day, year=excluded.year""",
            (str(guild_id), str(user_id), username or "", month, day, year))
        self.conn.commit()
        return self.get_birthday(guild_id, user_id)

    def get_birthday(self, guild_id, user_id):
        return self._dict(self.conn.execute(
            "SELECT * FROM birthdays WHERE guild_id=? AND user_id=?",
            (str(guild_id), str(user_id))).fetchone())

    def remove_birthday(self, guild_id, user_id):
        cur = self.conn.execute(
            "DELETE FROM birthdays WHERE guild_id=? AND user_id=?",
            (str(guild_id), str(user_id)))
        self.conn.commit()
        return cur.rowcount > 0

    def list_birthdays(self, guild_id, today=None, limit=50):
        rows = [dict(r) for r in self.conn.execute(
            "SELECT * FROM birthdays WHERE guild_id=?",
            (str(guild_id),)).fetchall()]
        for row in rows:
            row["days_until"] = days_until_birthday(
                row["month"], row["day"], today)
        rows.sort(key=lambda r: (r["days_until"], r["username"]))
        return rows[:int(limit)]

    def birthdays_today(self, today=None):
        """All guilds' birthdays today, not yet announced today."""
        today = today or datetime.now(timezone.utc).date()
        if isinstance(today, str):
            today = date.fromisoformat(today)
        rows = [dict(r) for r in self.conn.execute(
            "SELECT * FROM birthdays").fetchall()]
        return [r for r in rows
                if is_birthday_today(r["month"], r["day"], today)
                and r["last_announced"] != today.isoformat()]

    def mark_birthday_announced(self, guild_id, user_id, today=None):
        today = today or datetime.now(timezone.utc).date()
        value = today if isinstance(today, str) else today.isoformat()
        self.conn.execute(
            """UPDATE birthdays SET last_announced=?
               WHERE guild_id=? AND user_id=?""",
            (value, str(guild_id), str(user_id)))
        self.conn.commit()

    # ----- Temp voice -----

    def get_tempvoice_config(self, guild_id):
        row = self._dict(self.conn.execute(
            "SELECT * FROM tempvoice_config WHERE guild_id=?",
            (str(guild_id),)).fetchone())
        return row or {"guild_id": str(guild_id), "hub_channel_id": None,
                       "category_id": None,
                       "name_template": DEFAULT_TEMPVOICE_NAME,
                       "default_limit": 0}

    def set_tempvoice_config(self, guild_id, hub_channel_id=None,
                             category_id=None, name_template=None,
                             default_limit=None):
        cfg = self.get_tempvoice_config(guild_id)
        if hub_channel_id is not None:
            cfg["hub_channel_id"] = str(hub_channel_id) or None
        if category_id is not None:
            cfg["category_id"] = str(category_id) or None
        if name_template is not None:
            template = str(name_template).strip()
            if not template or len(template) > 100:
                raise ValueError("Name template must be 1-100 characters")
            cfg["name_template"] = template
        if default_limit is not None:
            cfg["default_limit"] = validate_voice_limit(default_limit)
        self.conn.execute(
            """INSERT INTO tempvoice_config
               (guild_id, hub_channel_id, category_id, name_template,
                default_limit) VALUES (?,?,?,?,?)
               ON CONFLICT(guild_id) DO UPDATE SET
                 hub_channel_id=excluded.hub_channel_id,
                 category_id=excluded.category_id,
                 name_template=excluded.name_template,
                 default_limit=excluded.default_limit""",
            (str(guild_id), cfg["hub_channel_id"], cfg["category_id"],
             cfg["name_template"], cfg["default_limit"]))
        self.conn.commit()
        return self.get_tempvoice_config(guild_id)

    def register_tempvoice(self, channel_id, guild_id, owner_id):
        self.conn.execute(
            """INSERT OR REPLACE INTO tempvoice_channels
               (channel_id, guild_id, owner_id, locked, created_ts)
               VALUES (?,?,?,?,?)""",
            (str(channel_id), str(guild_id), str(owner_id), 0, _now_iso()))
        self.conn.commit()
        return self.get_tempvoice(channel_id)

    def get_tempvoice(self, channel_id):
        return self._dict(self.conn.execute(
            "SELECT * FROM tempvoice_channels WHERE channel_id=?",
            (str(channel_id),)).fetchone())

    def set_tempvoice_owner(self, channel_id, owner_id):
        self.conn.execute(
            "UPDATE tempvoice_channels SET owner_id=? WHERE channel_id=?",
            (str(owner_id), str(channel_id)))
        self.conn.commit()
        return self.get_tempvoice(channel_id)

    def set_tempvoice_locked(self, channel_id, locked):
        self.conn.execute(
            "UPDATE tempvoice_channels SET locked=? WHERE channel_id=?",
            (1 if locked else 0, str(channel_id)))
        self.conn.commit()
        return self.get_tempvoice(channel_id)

    def remove_tempvoice(self, channel_id):
        cur = self.conn.execute(
            "DELETE FROM tempvoice_channels WHERE channel_id=?",
            (str(channel_id),))
        self.conn.commit()
        return cur.rowcount > 0

    def list_tempvoice(self, guild_id):
        rows = self.conn.execute(
            "SELECT * FROM tempvoice_channels WHERE guild_id=?",
            (str(guild_id),)).fetchall()
        return [dict(r) for r in rows]

    # ----- Invites -----

    def replace_invite_snapshot(self, guild_id, invites):
        """invites: [{code, uses, inviter_id}] full current list."""
        self.conn.execute("DELETE FROM invite_snapshot WHERE guild_id=?",
                          (str(guild_id),))
        for inv in invites or []:
            self.conn.execute(
                """INSERT OR REPLACE INTO invite_snapshot
                   (guild_id, code, uses, inviter_id) VALUES (?,?,?,?)""",
                (str(guild_id), str(inv["code"]), int(inv.get("uses", 0)),
                 str(inv.get("inviter_id") or "")))
        self.conn.commit()

    def get_invite_snapshot(self, guild_id):
        rows = self.conn.execute(
            "SELECT * FROM invite_snapshot WHERE guild_id=?",
            (str(guild_id),)).fetchall()
        return {r["code"]: dict(r) for r in rows}

    def credit_invite(self, guild_id, inviter_id, inviter_name="",
                      member_id="", code=""):
        """Record that member joined via inviter's invite. Returns
        inviter's new total. Unknown inviter ('') credits nobody."""
        if inviter_id:
            self.conn.execute(
                """INSERT INTO invite_credits
                   (guild_id, user_id, username, invites) VALUES (?,?,?,1)
                   ON CONFLICT(guild_id, user_id) DO UPDATE SET
                     invites=invites+1, username=excluded.username""",
                (str(guild_id), str(inviter_id), inviter_name or ""))
        if member_id:
            self.conn.execute(
                """INSERT OR REPLACE INTO member_inviter
                   (guild_id, user_id, inviter_id, code, joined_ts, left)
                   VALUES (?,?,?,?,?,0)""",
                (str(guild_id), str(member_id), str(inviter_id or ""),
                 str(code or ""), _now_iso()))
        self.conn.commit()
        return self.get_invite_stats(guild_id, inviter_id)["invites"] \
            if inviter_id else 0

    def record_member_left(self, guild_id, user_id):
        row = self._dict(self.conn.execute(
            """SELECT * FROM member_inviter
               WHERE guild_id=? AND user_id=?""",
            (str(guild_id), str(user_id))).fetchone())
        if row is None or row["left"]:
            return None
        self.conn.execute(
            """UPDATE member_inviter SET left=1
               WHERE guild_id=? AND user_id=?""",
            (str(guild_id), str(user_id)))
        if row["inviter_id"]:
            self.conn.execute(
                """UPDATE invite_credits SET left_count=left_count+1
                   WHERE guild_id=? AND user_id=?""",
                (str(guild_id), row["inviter_id"]))
        self.conn.commit()
        return row

    def get_invite_stats(self, guild_id, user_id):
        row = self._dict(self.conn.execute(
            """SELECT * FROM invite_credits
               WHERE guild_id=? AND user_id=?""",
            (str(guild_id), str(user_id))).fetchone())
        if row is None:
            row = {"guild_id": str(guild_id), "user_id": str(user_id),
                   "username": "", "invites": 0, "left_count": 0}
        row["net"] = row["invites"] - row["left_count"]
        invited_by = self._dict(self.conn.execute(
            """SELECT * FROM member_inviter
               WHERE guild_id=? AND user_id=?""",
            (str(guild_id), str(user_id))).fetchone())
        row["invited_by"] = invited_by["inviter_id"] if invited_by else ""
        return row

    def invite_leaderboard(self, guild_id, limit=10):
        rows = self.conn.execute(
            """SELECT *, (invites - left_count) AS net
               FROM invite_credits WHERE guild_id=?
               ORDER BY net DESC, invites DESC LIMIT ?""",
            (str(guild_id), int(limit))).fetchall()
        return [dict(r) for r in rows]

    def reset_invites(self, guild_id, user_id=None):
        if user_id:
            cur = self.conn.execute(
                """DELETE FROM invite_credits
                   WHERE guild_id=? AND user_id=?""",
                (str(guild_id), str(user_id)))
        else:
            cur = self.conn.execute(
                "DELETE FROM invite_credits WHERE guild_id=?",
                (str(guild_id),))
        self.conn.commit()
        return cur.rowcount
