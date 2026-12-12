"""
activity.py - SQLite activity tracker for the Activity Analyzer Bot.

Tracks, per server (guild):
- messages: who, where, when
- reactions: who reacted, where, when
- voice_sessions: who joined which voice channel, for how long
- member_events: joins and leaves

All timestamps are stored as UTC ISO strings. All aggregation is
done in SQL / Python from those raw events, so the same data powers
/activity, /top, /channels, /heatmap, /member and the CSV export -
and the same logic is used by test_activity.py without Discord.
"""
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _days_ago_iso(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


def _parse_iso(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


class ActivityStore:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._create_tables()

    def _create_tables(self):
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            channel_id TEXT NOT NULL,
            channel_name TEXT NOT NULL DEFAULT '',
            user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            ts TEXT NOT NULL,
            has_attachment INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_messages_guild_ts
            ON messages (guild_id, ts);
        CREATE INDEX IF NOT EXISTS idx_messages_guild_user
            ON messages (guild_id, user_id);

        CREATE TABLE IF NOT EXISTS reactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            channel_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            emoji TEXT NOT NULL DEFAULT '',
            ts TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_reactions_guild_ts
            ON reactions (guild_id, ts);

        CREATE TABLE IF NOT EXISTS voice_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            channel_id TEXT NOT NULL,
            channel_name TEXT NOT NULL DEFAULT '',
            user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            joined_at TEXT NOT NULL,
            left_at TEXT,
            minutes REAL NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_voice_guild_joined
            ON voice_sessions (guild_id, joined_at);

        CREATE TABLE IF NOT EXISTS member_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL,  -- 'join' or 'leave'
            ts TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_member_events_guild_ts
            ON member_events (guild_id, ts);
        """)
        self.conn.commit()

    # ---------- logging ----------

    def log_message(self, guild_id, channel_id, channel_name, user_id,
                    username, ts=None, has_attachment=False):
        self.conn.execute(
            "INSERT INTO messages (guild_id, channel_id, channel_name,"
            " user_id, username, ts, has_attachment) VALUES (?,?,?,?,?,?,?)",
            (str(guild_id), str(channel_id), channel_name or "",
             str(user_id), username or "", ts or _now_iso(),
             1 if has_attachment else 0),
        )
        self.conn.commit()

    def log_reaction(self, guild_id, channel_id, user_id, username,
                     emoji="", ts=None):
        self.conn.execute(
            "INSERT INTO reactions (guild_id, channel_id, user_id,"
            " username, emoji, ts) VALUES (?,?,?,?,?,?)",
            (str(guild_id), str(channel_id), str(user_id),
             username or "", emoji or "", ts or _now_iso()),
        )
        self.conn.commit()

    def log_voice_join(self, guild_id, channel_id, channel_name,
                       user_id, username, ts=None):
        self.conn.execute(
            "INSERT INTO voice_sessions (guild_id, channel_id, channel_name,"
            " user_id, username, joined_at) VALUES (?,?,?,?,?,?)",
            (str(guild_id), str(channel_id), channel_name or "",
             str(user_id), username or "", ts or _now_iso()),
        )
        self.conn.commit()

    def log_voice_leave(self, guild_id, user_id, ts=None):
        """Close the user's latest open voice session in this guild."""
        left = ts or _now_iso()
        row = self.conn.execute(
            "SELECT id, joined_at FROM voice_sessions"
            " WHERE guild_id=? AND user_id=? AND left_at IS NULL"
            " ORDER BY joined_at DESC LIMIT 1",
            (str(guild_id), str(user_id)),
        ).fetchone()
        if not row:
            return 0
        minutes = max(
            0.0,
            (_parse_iso(left) - _parse_iso(row["joined_at"])).total_seconds() / 60.0,
        )
        self.conn.execute(
            "UPDATE voice_sessions SET left_at=?, minutes=? WHERE id=?",
            (left, round(minutes, 2), row["id"]),
        )
        self.conn.commit()
        return 1

    def log_member_event(self, guild_id, user_id, username, kind, ts=None):
        assert kind in ("join", "leave")
        self.conn.execute(
            "INSERT INTO member_events (guild_id, user_id, username, kind, ts)"
            " VALUES (?,?,?,?,?)",
            (str(guild_id), str(user_id), username or "", kind,
             ts or _now_iso()),
        )
        self.conn.commit()

    # ---------- aggregation ----------

    def get_overview(self, guild_id, days: int):
        """KPIs for /activity. Also returns the previous period for deltas."""
        since = _days_ago_iso(days)
        prev_since = _days_ago_iso(days * 2)
        g = str(guild_id)

        def count(table, start, end=None):
            if end:
                row = self.conn.execute(
                    f"SELECT COUNT(*) c FROM {table}"
                    " WHERE guild_id=? AND ts>=? AND ts<?",
                    (g, start, end)).fetchone()
            else:
                row = self.conn.execute(
                    f"SELECT COUNT(*) c FROM {table}"
                    " WHERE guild_id=? AND ts>=?",
                    (g, start)).fetchone()
            return row["c"]

        def voice_minutes(start, end=None):
            if end:
                row = self.conn.execute(
                    "SELECT COALESCE(SUM(minutes),0) m FROM voice_sessions"
                    " WHERE guild_id=? AND joined_at>=? AND joined_at<?",
                    (g, start, end)).fetchone()
            else:
                row = self.conn.execute(
                    "SELECT COALESCE(SUM(minutes),0) m FROM voice_sessions"
                    " WHERE guild_id=? AND joined_at>=?",
                    (g, start)).fetchone()
            return round(row["m"], 1)

        messages = count("messages", since)
        prev_messages = count("messages", prev_since, since)
        active = self.conn.execute(
            "SELECT COUNT(DISTINCT user_id) c FROM messages"
            " WHERE guild_id=? AND ts>=?", (g, since)).fetchone()["c"]
        reactions = count("reactions", since)
        voice = voice_minutes(since)
        joins = self.conn.execute(
            "SELECT COUNT(*) c FROM member_events"
            " WHERE guild_id=? AND kind='join' AND ts>=?",
            (g, since)).fetchone()["c"]
        leaves = self.conn.execute(
            "SELECT COUNT(*) c FROM member_events"
            " WHERE guild_id=? AND kind='leave' AND ts>=?",
            (g, since)).fetchone()["c"]

        top_channel = self.conn.execute(
            "SELECT channel_name, COUNT(*) c FROM messages"
            " WHERE guild_id=? AND ts>=? GROUP BY channel_name"
            " ORDER BY c DESC LIMIT 1", (g, since)).fetchone()
        top_member = self.conn.execute(
            "SELECT username, COUNT(*) c FROM messages"
            " WHERE guild_id=? AND ts>=? GROUP BY user_id"
            " ORDER BY c DESC LIMIT 1", (g, since)).fetchone()

        # Daily series, oldest first, for the trend line in the dashboard.
        daily = defaultdict(int)
        for row in self.conn.execute(
                "SELECT ts FROM messages WHERE guild_id=? AND ts>=?",
                (g, since)):
            daily[_parse_iso(row["ts"]).date().isoformat()] += 1

        return {
            "days": days,
            "messages": messages,
            "prev_messages": prev_messages,
            "messages_delta_pct": (
                round((messages - prev_messages) / prev_messages * 100, 1)
                if prev_messages else None),
            "active_members": active,
            "reactions": reactions,
            "voice_minutes": voice,
            "joins": joins,
            "leaves": leaves,
            "net_growth": joins - leaves,
            "top_channel": (top_channel["channel_name"], top_channel["c"])
                           if top_channel else (None, 0),
            "top_member": (top_member["username"], top_member["c"])
                          if top_member else (None, 0),
            "daily": dict(sorted(daily.items())),
        }

    def get_top_members(self, guild_id, days: int, limit: int = 10):
        since = _days_ago_iso(days)
        rows = self.conn.execute(
            "SELECT user_id, username, COUNT(*) c FROM messages"
            " WHERE guild_id=? AND ts>=? GROUP BY user_id"
            " ORDER BY c DESC LIMIT ?",
            (str(guild_id), since, limit)).fetchall()
        total = self.conn.execute(
            "SELECT COUNT(*) c FROM messages WHERE guild_id=? AND ts>=?",
            (str(guild_id), since)).fetchone()["c"]
        return [
            {"user_id": r["user_id"], "username": r["username"],
             "messages": r["c"],
             "share_pct": round(r["c"] / total * 100, 1) if total else 0}
            for r in rows
        ]

    def get_top_channels(self, guild_id, days: int, limit: int = 10):
        since = _days_ago_iso(days)
        rows = self.conn.execute(
            "SELECT channel_id, channel_name, COUNT(*) c FROM messages"
            " WHERE guild_id=? AND ts>=? GROUP BY channel_id"
            " ORDER BY c DESC LIMIT ?",
            (str(guild_id), since, limit)).fetchall()
        total = self.conn.execute(
            "SELECT COUNT(*) c FROM messages WHERE guild_id=? AND ts>=?",
            (str(guild_id), since)).fetchone()["c"]
        return [
            {"channel_id": r["channel_id"],
             "channel_name": r["channel_name"] or "unknown",
             "messages": r["c"],
             "share_pct": round(r["c"] / total * 100, 1) if total else 0}
            for r in rows
        ]

    def get_heatmap(self, guild_id, days: int):
        """Messages by hour (0-23 UTC) and by weekday, for /heatmap."""
        since = _days_ago_iso(days)
        hours = Counter()
        weekdays = Counter()
        for row in self.conn.execute(
                "SELECT ts FROM messages WHERE guild_id=? AND ts>=?",
                (str(guild_id), since)):
            dt = _parse_iso(row["ts"])
            hours[dt.hour] += 1
            weekdays[dt.strftime("%a")] += 1
        peak_hour = max(hours, key=hours.get) if hours else None
        order = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        return {
            "days": days,
            "hours": {h: hours.get(h, 0) for h in range(24)},
            "weekdays": {d: weekdays.get(d, 0) for d in order},
            "peak_hour": peak_hour,
            "peak_hour_count": hours.get(peak_hour, 0) if peak_hour is not None else 0,
            "total": sum(hours.values()),
        }

    def get_member_stats(self, guild_id, user_id, days: int):
        since = _days_ago_iso(days)
        g, u = str(guild_id), str(user_id)
        messages = self.conn.execute(
            "SELECT COUNT(*) c FROM messages"
            " WHERE guild_id=? AND user_id=? AND ts>=?",
            (g, u, since)).fetchone()["c"]
        reactions_given = self.conn.execute(
            "SELECT COUNT(*) c FROM reactions"
            " WHERE guild_id=? AND user_id=? AND ts>=?",
            (g, u, since)).fetchone()["c"]
        voice = self.conn.execute(
            "SELECT COALESCE(SUM(minutes),0) m FROM voice_sessions"
            " WHERE guild_id=? AND user_id=? AND joined_at>=?",
            (g, u, since)).fetchone()["m"]
        rank_row = self.conn.execute(
            "SELECT user_id, COUNT(*) c FROM messages"
            " WHERE guild_id=? AND ts>=? GROUP BY user_id ORDER BY c DESC",
            (g, since)).fetchall()
        rank = next((i + 1 for i, r in enumerate(rank_row)
                     if r["user_id"] == u), None)
        fav = self.conn.execute(
            "SELECT channel_name, COUNT(*) c FROM messages"
            " WHERE guild_id=? AND user_id=? AND ts>=? GROUP BY channel_name"
            " ORDER BY c DESC LIMIT 1", (g, u, since)).fetchone()
        return {
            "days": days, "messages": messages,
            "reactions_given": reactions_given,
            "voice_minutes": round(voice, 1),
            "rank": rank,
            "total_ranked": len(rank_row),
            "favourite_channel": (fav["channel_name"], fav["c"]) if fav else (None, 0),
        }

    def export_rows(self, guild_id, days: int):
        """Rows for the CSV export: one row per day, channel and member."""
        since = _days_ago_iso(days)
        g = str(guild_id)
        daily = self.conn.execute(
            "SELECT substr(ts,1,10) day, COUNT(*) messages,"
            " COUNT(DISTINCT user_id) active_members FROM messages"
            " WHERE guild_id=? AND ts>=? GROUP BY day ORDER BY day",
            (g, since)).fetchall()
        return [dict(r) for r in daily]
