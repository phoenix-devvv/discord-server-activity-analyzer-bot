"""
welcome.py - welcome/goodbye embeds + per-guild settings (v5).
Mirrors js/welcome.js exactly: same tables, templates and embed data.

No Discord import here: render_template() and the build_*_embed_data()
helpers return plain dicts and are unit-tested offline in
test_universal.py. bot.py turns the dict into a discord.Embed.

Per-guild settings (set with /set_welcome etc.) override the .env
defaults in config.py. Setting a value to None/"" clears the override.
"""
import re
import sqlite3
from datetime import datetime, timezone

DEFAULT_WELCOME_MESSAGE = "Welcome {user} to {server}! You are member #{member_count} 🎉"
DEFAULT_GOODBYE_MESSAGE = "{username} left {server}. We are now {member_count} members."
DEFAULT_WELCOME_COLOR = 0x5865F2  # blurple
DEFAULT_GOODBYE_COLOR = 0x99AAB5  # grey

# Keys stored per guild in guild_settings. Anything else is rejected so
# a typo in bot code cannot silently write junk rows.
SETTING_KEYS = (
    "welcome_channel_id",
    "goodbye_channel_id",
    "welcome_message",
    "goodbye_message",
    "welcome_color",
    "goodbye_color",
    "welcome_image_url",
    "dm_welcome",
    "autorole_id",
    "suggestions_channel_id",
    "levelup_channel_id",
)

_PLACEHOLDER_RE = re.compile(r"\{([a-z_]+)\}")
_COLOR_RE = re.compile(r"^(?:#|0x)?([0-9a-fA-F]{6})$")


def parse_color(value, fallback=DEFAULT_WELCOME_COLOR) -> int:
    """Parse '#5865F2' / '5865F2' / '0x5865F2' / an int into an int colour.
    Anything invalid returns the fallback colour."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value if 0 <= value <= 0xFFFFFF else fallback
    if value is None:
        return fallback
    match = _COLOR_RE.match(str(value).strip())
    return int(match.group(1), 16) if match else fallback


def is_valid_color(value) -> bool:
    if isinstance(value, int) and not isinstance(value, bool):
        return 0 <= value <= 0xFFFFFF
    return bool(value and _COLOR_RE.match(str(value).strip()))


def ordinal(n) -> str:
    """1 -> '1st', 2 -> '2nd', 3 -> '3rd', 11 -> '11th', 801 -> '801st'."""
    n = int(n)
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n:,}{suffix}"


def render_template(template, context=None) -> str:
    """Replace {user} {username} {server} {member_count} (and any other
    key in context). Unknown placeholders are left exactly as written."""
    ctx = context or {}

    def replace(match):
        key = match.group(1)
        return str(ctx[key]) if key in ctx and ctx[key] is not None else match.group(0)

    return _PLACEHOLDER_RE.sub(replace, template or "")


def _to_datetime(value):
    """Accept a datetime, ISO string, or epoch seconds -> aware datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def format_duration(seconds) -> str:
    """Human duration: '45 seconds', '3 hours', '12 days', '2 years'."""
    seconds = max(0, int(seconds))
    for unit, size in (("year", 365 * 86400), ("month", 30 * 86400),
                       ("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds >= size:
            n = seconds // size
            return f"{n} {unit}" + ("s" if n != 1 else "")
    return f"{seconds} second" + ("s" if seconds != 1 else "")


def _context(username, user_mention, server_name, member_count):
    return {
        "user": user_mention or username,
        "username": username,
        "server": server_name,
        "member_count": f"{int(member_count):,}" if member_count is not None else "?",
    }


def build_welcome_embed_data(username, server_name, member_count,
                             user_mention=None, avatar_url=None,
                             account_created_at=None, joined_at=None,
                             message_template=None, color=None,
                             image_url=None, now=None):
    """Plain-dict welcome embed: avatar thumbnail, member number,
    account age and join date. bot.py renders it as a discord.Embed."""
    now = _to_datetime(now) or datetime.now(timezone.utc)
    template = message_template or DEFAULT_WELCOME_MESSAGE
    fields = [{
        "name": "👥 Member",
        "value": f"You are the **{ordinal(member_count)}** member"
                 if member_count is not None else "Welcome!",
        "inline": True,
    }]
    created = _to_datetime(account_created_at)
    if created is not None:
        fields.append({
            "name": "📅 Account age",
            "value": format_duration((now - created).total_seconds()),
            "inline": True,
        })
    joined = _to_datetime(joined_at)
    if joined is not None:
        fields.append({
            "name": "🕐 Joined",
            "value": joined.strftime("%d %b %Y"),
            "inline": True,
        })
    return {
        "title": f"👋 Welcome, {username}!",
        "description": render_template(
            template, _context(username, user_mention, server_name, member_count)),
        "color": parse_color(color, DEFAULT_WELCOME_COLOR),
        "thumbnail_url": avatar_url or None,
        "image_url": image_url or None,
        "fields": fields,
        "footer": f"{server_name} • Member #{int(member_count):,}"
                  if member_count is not None else str(server_name),
    }


def build_goodbye_embed_data(username, server_name, member_count,
                             user_mention=None, avatar_url=None,
                             joined_at=None, message_template=None,
                             color=None, now=None):
    """Plain-dict goodbye embed: avatar, members remaining, and how
    long they were in the server (if the join date is known)."""
    now = _to_datetime(now) or datetime.now(timezone.utc)
    template = message_template or DEFAULT_GOODBYE_MESSAGE
    fields = [{
        "name": "👥 Members now",
        "value": f"**{int(member_count):,}**" if member_count is not None else "—",
        "inline": True,
    }]
    joined = _to_datetime(joined_at)
    if joined is not None:
        fields.append({
            "name": "🕐 Time in server",
            "value": format_duration((now - joined).total_seconds()),
            "inline": True,
        })
    return {
        "title": f"👋 Goodbye, {username}",
        "description": render_template(
            template, _context(username, user_mention, server_name, member_count)),
        "color": parse_color(color, DEFAULT_GOODBYE_COLOR),
        "thumbnail_url": avatar_url or None,
        "image_url": None,
        "fields": fields,
        "footer": f"{server_name} • {int(member_count):,} members"
                  if member_count is not None else str(server_name),
    }


class GuildSettingsStore:
    """Per-guild key/value settings in the same SQLite DB as activity.
    Values are stored as strings; get_all() merges stored overrides
    over caller-supplied defaults (from config/.env)."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS guild_settings (
            guild_id TEXT NOT NULL,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            PRIMARY KEY (guild_id, key)
        );
        """)
        self.conn.commit()

    @staticmethod
    def _check_key(key):
        if key not in SETTING_KEYS:
            raise ValueError(f"Unknown guild setting: {key}")

    def get_setting(self, guild_id, key, default=None):
        self._check_key(key)
        row = self.conn.execute(
            "SELECT value FROM guild_settings WHERE guild_id=? AND key=?",
            (str(guild_id), key)).fetchone()
        return row["value"] if row is not None else default

    def set_setting(self, guild_id, key, value):
        """Set an override. None/'' clears it (falls back to .env)."""
        self._check_key(key)
        if value is None or str(value) == "":
            self.conn.execute(
                "DELETE FROM guild_settings WHERE guild_id=? AND key=?",
                (str(guild_id), key))
            self.conn.commit()
            return None
        self.conn.execute(
            "INSERT OR REPLACE INTO guild_settings (guild_id, key, value)"
            " VALUES (?,?,?)",
            (str(guild_id), key, str(value)))
        self.conn.commit()
        return str(value)

    def get_all(self, guild_id, defaults=None):
        """All settings: defaults (from config) overridden by stored rows."""
        merged = dict(defaults or {})
        rows = self.conn.execute(
            "SELECT key, value FROM guild_settings WHERE guild_id=?",
            (str(guild_id),)).fetchall()
        for row in rows:
            if row["key"] in SETTING_KEYS:
                merged[row["key"]] = row["value"]
        return merged
