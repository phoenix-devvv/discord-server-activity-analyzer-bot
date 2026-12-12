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

    # ---------- advanced v2 ----------

    def _daily_series(self, guild_id, days: int):
        """Daily message counts for the last `days` days, zeros filled,
        oldest first: [{'day': 'YYYY-MM-DD', 'messages': n}, ...]"""
        since = _days_ago_iso(days)
        counts = {}
        for row in self.conn.execute(
                "SELECT substr(ts,1,10) day, COUNT(*) c FROM messages"
                " WHERE guild_id=? AND ts>=? GROUP BY day",
                (str(guild_id), since)):
            counts[row["day"]] = row["c"]
        today = datetime.now(timezone.utc).date()
        series = []
        for i in range(days - 1, -1, -1):
            day = (today - timedelta(days=i)).isoformat()
            series.append({"day": day, "messages": counts.get(day, 0)})
        return series

    def get_trend(self, guild_id, days: int):
        """Daily trend with moving average, spikes and a simple forecast."""
        series = self._daily_series(guild_id, days)
        values = [d["messages"] for d in series]
        n = len(values)
        mean = sum(values) / n if n else 0
        variance = sum((v - mean) ** 2 for v in values) / n if n else 0
        sd = variance ** 0.5
        # 7-day moving average for each day (shorter window at the start)
        moving = []
        for i in range(n):
            window = values[max(0, i - 6):i + 1]
            moving.append(round(sum(window) / len(window), 1))
        # Spike days: well above the period average
        threshold = mean + 2 * sd if sd else mean * 1.5
        spikes = [series[i] for i in range(n)
                  if values[i] > threshold and values[i] > mean and values[i] >= 5]
        # Linear regression forecast for the next 7 days
        if n >= 2:
            xs = list(range(n))
            x_mean = sum(xs) / n
            denom = sum((x - x_mean) ** 2 for x in xs) or 1
            slope = sum((xs[i] - x_mean) * (values[i] - mean) for i in range(n)) / denom
            intercept = mean - slope * x_mean
            forecast_7d = round(sum(max(0.0, intercept + slope * (n + i)) for i in range(7)))
        else:
            slope, forecast_7d = 0.0, round(mean * 7)
        peak = max(series, key=lambda d: d["messages"]) if series else {"day": None, "messages": 0}
        quiet = min(series, key=lambda d: d["messages"]) if series else {"day": None, "messages": 0}
        overview = self.get_overview(guild_id, days)
        return {
            "days": days, "daily": series, "moving_average": moving,
            "mean_per_day": round(mean, 1), "peak_day": peak,
            "quietest_day": quiet, "spikes": spikes,
            "slope_per_day": round(slope, 2),
            "forecast_next_7_days": forecast_7d,
            "messages_delta_pct": overview["messages_delta_pct"],
        }

    def get_health(self, guild_id, days: int, total_members=None):
        """Server health score 0-100 from 5 components, 20 points each:
        activity volume, active ratio, growth, channel diversity, engagement."""
        ov = self.get_overview(guild_id, days)
        msgs_per_day = ov["messages"] / days if days else 0
        activity_pts = min(20.0, msgs_per_day / 100 * 20)
        if total_members:
            active_ratio = ov["active_members"] / total_members if total_members else 0
            active_pts = min(20.0, active_ratio / 0.25 * 20)
        else:
            active_ratio = None
            active_pts = min(20.0, ov["active_members"] / 50 * 20)
        growth_pts = max(0.0, min(20.0, 10 + ov["net_growth"]))
        top_share = (ov["top_channel"][1] / ov["messages"]) if ov["messages"] else 1.0
        diversity_pts = (1 - top_share) * 20 if ov["messages"] else 0.0
        reactions_per_msg = (ov["reactions"] / ov["messages"]) if ov["messages"] else 0.0
        engagement_pts = min(20.0, reactions_per_msg / 0.5 * 20)
        components = {
            "activity": round(activity_pts, 1),
            "active_ratio": round(active_pts, 1),
            "growth": round(growth_pts, 1),
            "diversity": round(diversity_pts, 1),
            "engagement": round(engagement_pts, 1),
        }
        score = round(sum(components.values()))
        grade = ("A" if score >= 85 else "B" if score >= 70 else
                 "C" if score >= 55 else "D" if score >= 40 else "F")
        tips = []
        if components["activity"] < 10:
            tips.append("Activity volume is low — post prompts, events or questions daily.")
        if components["active_ratio"] < 10:
            tips.append("Few members are active — welcome new joiners and ping roles for events.")
        if components["growth"] < 10:
            tips.append("Net growth is flat or negative — check leaves and invite sources.")
        if components["diversity"] < 10:
            tips.append("One channel dominates — seed topics in quieter channels.")
        if components["engagement"] < 10:
            tips.append("Reactions per message are low — react to members and run polls/contests.")
        return {
            "days": days, "score": score, "grade": grade,
            "components": components, "tips": tips,
            "messages_per_day": round(msgs_per_day, 1),
            "active_ratio_pct": round(active_ratio * 100, 1) if active_ratio is not None else None,
            "reactions_per_message": round(reactions_per_msg, 2),
            "overview": {k: ov[k] for k in ("messages", "active_members", "voice_minutes", "reactions", "joins", "leaves", "net_growth")},
        }

    def get_streaks(self, guild_id, days: int, limit: int = 10):
        """Longest and current consecutive-active-day streaks per member."""
        since = _days_ago_iso(days)
        per_user = {}
        for row in self.conn.execute(
                "SELECT user_id, username, substr(ts,1,10) day FROM messages"
                " WHERE guild_id=? AND ts>=? GROUP BY user_id, day",
                (str(guild_id), since)):
            entry = per_user.setdefault(row["user_id"],
                                        {"user_id": row["user_id"], "username": row["username"], "days_set": set()})
            entry["days_set"].add(row["day"])
        today = datetime.now(timezone.utc).date()
        results = []
        for entry in per_user.values():
            days_sorted = sorted(entry["days_set"])
            longest = run = 1 if days_sorted else 0
            for i in range(1, len(days_sorted)):
                prev = datetime.fromisoformat(days_sorted[i - 1]).date()
                cur = datetime.fromisoformat(days_sorted[i]).date()
                run = run + 1 if (cur - prev).days == 1 else 1
                longest = max(longest, run)
            # Current streak: consecutive days ending today or yesterday
            current = 0
            cursor = today
            if cursor.isoformat() not in entry["days_set"]:
                cursor = today - timedelta(days=1)
            while cursor.isoformat() in entry["days_set"]:
                current += 1
                cursor -= timedelta(days=1)
            results.append({
                "user_id": entry["user_id"], "username": entry["username"],
                "active_days": len(days_sorted),
                "longest_streak": longest, "current_streak": current,
            })
        results.sort(key=lambda r: (r["longest_streak"], r["active_days"]), reverse=True)
        return results[:limit]

    def get_engagement(self, guild_id, days: int, total_members=None):
        ov = self.get_overview(guild_id, days)
        since = _days_ago_iso(days)
        channel_rows = []
        msg_by_channel = {r["channel_id"]: r for r in self.conn.execute(
            "SELECT channel_id, channel_name, COUNT(*) c FROM messages"
            " WHERE guild_id=? AND ts>=? GROUP BY channel_id",
            (str(guild_id), since))}
        react_by_channel = {r["channel_id"]: r["c"] for r in self.conn.execute(
            "SELECT channel_id, COUNT(*) c FROM reactions"
            " WHERE guild_id=? AND ts>=? GROUP BY channel_id",
            (str(guild_id), since))}
        for cid, row in msg_by_channel.items():
            reactions = react_by_channel.get(cid, 0)
            channel_rows.append({
                "channel_id": cid, "channel_name": row["channel_name"] or "unknown",
                "messages": row["c"], "reactions": reactions,
                "reactions_per_message": round(reactions / row["c"], 2) if row["c"] else 0,
            })
        channel_rows.sort(key=lambda r: r["reactions_per_message"], reverse=True)
        return {
            "days": days,
            "reactions_per_message": round(ov["reactions"] / ov["messages"], 2) if ov["messages"] else 0,
            "messages_per_active_member": round(ov["messages"] / ov["active_members"], 1) if ov["active_members"] else 0,
            "voice_minutes_per_active_member": round(ov["voice_minutes"] / ov["active_members"], 1) if ov["active_members"] else 0,
            "active_ratio_pct": round(ov["active_members"] / total_members * 100, 1) if total_members else None,
            "channels": channel_rows[:10],
        }

    def get_voice_top(self, guild_id, days: int, limit: int = 10):
        since = _days_ago_iso(days)
        rows = self.conn.execute(
            "SELECT user_id, username, COALESCE(SUM(minutes),0) m, COUNT(*) sessions"
            " FROM voice_sessions WHERE guild_id=? AND joined_at>=?"
            " GROUP BY user_id ORDER BY m DESC LIMIT ?",
            (str(guild_id), since, limit)).fetchall()
        return [{"user_id": r["user_id"], "username": r["username"],
                 "voice_minutes": round(r["m"], 1), "sessions": r["sessions"]} for r in rows]

    def get_reactions_top(self, guild_id, days: int, limit: int = 10):
        since = _days_ago_iso(days)
        rows = self.conn.execute(
            "SELECT user_id, username, COUNT(*) c FROM reactions"
            " WHERE guild_id=? AND ts>=? GROUP BY user_id ORDER BY c DESC LIMIT ?",
            (str(guild_id), since, limit)).fetchall()
        emojis = self.conn.execute(
            "SELECT emoji, COUNT(*) c FROM reactions"
            " WHERE guild_id=? AND ts>=? AND emoji<>'' GROUP BY emoji ORDER BY c DESC LIMIT 10",
            (str(guild_id), since)).fetchall()
        return {
            "members": [{"user_id": r["user_id"], "username": r["username"], "reactions": r["c"]} for r in rows],
            "emojis": [{"emoji": r["emoji"], "count": r["c"]} for r in emojis],
        }

    def get_dead_channels(self, guild_id, days: int, all_channels=None):
        """Channels with zero or very low activity. Pass all_channels as
        [{'id':..., 'name':...}] from the guild to also catch zero-activity
        channels the bot has never seen a message in."""
        top = self.get_top_channels(guild_id, days, limit=1000)
        by_id = {c["channel_id"]: c for c in top}
        dead = []
        if all_channels:
            for ch in all_channels:
                cid = str(ch.get("id"))
                entry = by_id.get(cid)
                if not entry:
                    dead.append({"channel_id": cid, "channel_name": ch.get("name") or "unknown",
                                 "messages": 0, "share_pct": 0})
                elif entry["share_pct"] < 2 or entry["messages"] <= 2:
                    dead.append(entry)
        else:
            dead = [c for c in top if c["share_pct"] < 2 or c["messages"] <= 2]
        dead.sort(key=lambda c: c["messages"])
        return dead

    def get_inactive_members(self, guild_id, days: int, members, limit: int = 20):
        """Members (from the guild member list) with no messages in period.
        members: [{'id':..., 'username':...}, ...]"""
        since = _days_ago_iso(days)
        active_ids = {r["user_id"] for r in self.conn.execute(
            "SELECT DISTINCT user_id FROM messages WHERE guild_id=? AND ts>=?",
            (str(guild_id), since))}
        inactive = [{"user_id": str(m.get("id")), "username": m.get("username") or ""}
                    for m in members if str(m.get("id")) not in active_ids]
        total = len(members)
        return {
            "days": days, "total_members": total,
            "active_members": total - len(inactive),
            "inactive_members": len(inactive),
            "inactive_pct": round(len(inactive) / total * 100, 1) if total else 0,
            "sample": inactive[:limit],
        }

    def get_retention(self, guild_id, days: int):
        """Of members who joined in the period, how many posted after joining."""
        since = _days_ago_iso(days)
        joins = self.conn.execute(
            "SELECT user_id, username, ts FROM member_events"
            " WHERE guild_id=? AND kind='join' AND ts>=? ORDER BY ts",
            (str(guild_id), since)).fetchall()
        retained = 0
        first_post_hours = []
        for join in joins:
            row = self.conn.execute(
                "SELECT MIN(ts) first_ts FROM messages"
                " WHERE guild_id=? AND user_id=? AND ts>=?",
                (str(guild_id), join["user_id"], join["ts"])).fetchone()
            if row and row["first_ts"]:
                retained += 1
                delta = _parse_iso(row["first_ts"]) - _parse_iso(join["ts"])
                first_post_hours.append(delta.total_seconds() / 3600)
        first_post_hours.sort()
        median = (first_post_hours[len(first_post_hours) // 2]
                  if first_post_hours else None)
        return {
            "days": days, "joins": len(joins), "retained": retained,
            "retention_pct": round(retained / len(joins) * 100, 1) if joins else None,
            "median_hours_to_first_post": round(median, 1) if median is not None else None,
        }

    def get_segments(self, guild_id, days: int, total_members=None):
        """Member segments by messages in period: power / regular / casual / silent."""
        since = _days_ago_iso(days)
        rows = self.conn.execute(
            "SELECT user_id, COUNT(*) c FROM messages"
            " WHERE guild_id=? AND ts>=? GROUP BY user_id",
            (str(guild_id), since)).fetchall()
        power = sum(1 for r in rows if r["c"] >= 100)
        regular = sum(1 for r in rows if 20 <= r["c"] < 100)
        casual = sum(1 for r in rows if 1 <= r["c"] < 20)
        active = len(rows)
        silent = max(0, total_members - active) if total_members else None
        total = total_members or active
        def pct(n):
            return round(n / total * 100, 1) if total and n is not None else None
        return {
            "days": days,
            "power": power, "regular": regular, "casual": casual,
            "silent": silent, "active": active, "total": total,
            "power_pct": pct(power), "regular_pct": pct(regular),
            "casual_pct": pct(casual), "silent_pct": pct(silent),
        }

    def get_dashboard_bundle(self, guild_id, days: int, total_members=None):
        """JSON bundle for the web dashboard: overview, daily, members,
        channels, heatmap, health, trend, segments and retention."""
        ov = self.get_overview(guild_id, days)
        return {
            "generated_at": _now_iso(),
            "guild_id": str(guild_id),
            "days": days,
            "overview": {k: ov[k] for k in ("messages", "prev_messages", "messages_delta_pct",
                                            "active_members", "reactions", "voice_minutes",
                                            "joins", "leaves", "net_growth")},
            "daily": self.export_rows(guild_id, days),
            "members": self.get_top_members(guild_id, days, limit=100),
            "channels": self.get_top_channels(guild_id, days, limit=100),
            "heatmap": self.get_heatmap(guild_id, days),
            "health": self.get_health(guild_id, days, total_members),
            "trend": self.get_trend(guild_id, days),
            "segments": self.get_segments(guild_id, days, total_members),
            "retention": self.get_retention(guild_id, days),
            "streaks": self.get_streaks(guild_id, days, limit=20),
        }
