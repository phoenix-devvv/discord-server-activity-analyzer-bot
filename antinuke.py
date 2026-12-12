"""
antinuke.py - anti-nuke tracker + pure threshold evaluation (v4).
Mirrors js/antinuke.js exactly: same tables, thresholds and results.

Safety model:
- Default action mode is "alert": the bot only posts a red alert embed
  and logs the event. It NEVER auto-bans by default.
- "quarantine" (strip roles / timeout) and "ban" only happen if the
  server owner explicitly sets ANTI_NUKE_ACTION in .env.
- Whitelisted actors and the server owner NEVER trigger, in any mode.
- If the actor cannot be identified from the audit log, the bot alerts
  with "unknown actor" and punishes nobody.

No Discord import here: evaluate() logic is unit-tested offline.
"""
import sqlite3
from datetime import datetime, timedelta, timezone

# Default thresholds: events of this kind inside the window that trigger.
DEFAULT_THRESHOLDS = {
    "channel_delete": 3,
    "channel_create": 5,
    "role_delete": 3,
    "role_create": 5,
    "ban": 5,
    "kick": 5,
    "webhook_create": 3,
    "permission_change": 5,
}
KINDS = tuple(DEFAULT_THRESHOLDS.keys())
ACTION_MODES = ("alert", "quarantine", "ban")


def _now():
    return datetime.now(timezone.utc)


def _parse_iso(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def normalize_action_mode(value) -> str:
    """Only alert/quarantine/ban are valid; anything else is alert."""
    mode = str(value or "alert").strip().lower()
    return mode if mode in ACTION_MODES else "alert"


class AntiNukeStore:
    """Anti-nuke events + whitelist in the same SQLite DB as activity."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS antinuke_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            actor_id TEXT NOT NULL DEFAULT '',
            actor_name TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL,
            target_id TEXT NOT NULL DEFAULT '',
            target_name TEXT NOT NULL DEFAULT '',
            triggered INTEGER NOT NULL DEFAULT 0,
            ts TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_antinuke_guild_actor_kind
            ON antinuke_events (guild_id, actor_id, kind, ts);

        CREATE TABLE IF NOT EXISTS antinuke_whitelist (
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            added_by TEXT NOT NULL DEFAULT '',
            ts TEXT NOT NULL,
            PRIMARY KEY (guild_id, user_id)
        );
        """)
        self.conn.commit()

    # ---------- whitelist ----------

    def whitelist_add(self, guild_id, user_id, username="", added_by="", ts=None):
        self.conn.execute(
            "INSERT OR REPLACE INTO antinuke_whitelist"
            " (guild_id, user_id, username, added_by, ts) VALUES (?,?,?,?,?)",
            (str(guild_id), str(user_id), username or "", str(added_by),
             ts or _now().isoformat()))
        self.conn.commit()
        return True

    def whitelist_remove(self, guild_id, user_id) -> bool:
        cur = self.conn.execute(
            "DELETE FROM antinuke_whitelist WHERE guild_id=? AND user_id=?",
            (str(guild_id), str(user_id)))
        self.conn.commit()
        return cur.rowcount > 0

    def whitelist_list(self, guild_id):
        rows = self.conn.execute(
            "SELECT * FROM antinuke_whitelist WHERE guild_id=? ORDER BY ts",
            (str(guild_id),)).fetchall()
        return [dict(r) for r in rows]

    def is_whitelisted(self, guild_id, user_id, extra_trusted_ids=None) -> bool:
        if extra_trusted_ids and str(user_id) in {str(x) for x in extra_trusted_ids}:
            return True
        row = self.conn.execute(
            "SELECT 1 FROM antinuke_whitelist WHERE guild_id=? AND user_id=?",
            (str(guild_id), str(user_id))).fetchone()
        return row is not None

    # ---------- events + evaluation ----------

    def count_recent(self, guild_id, actor_id, kind, window_seconds=60, now=None):
        now = now or _now()
        since = (now - timedelta(seconds=window_seconds)).isoformat()
        return self.conn.execute(
            "SELECT COUNT(*) c FROM antinuke_events"
            " WHERE guild_id=? AND actor_id=? AND kind=? AND ts>=?",
            (str(guild_id), str(actor_id), kind, since)).fetchone()["c"]

    def record_event(self, guild_id, actor_id, kind, target_id="",
                     target_name="", actor_name="", ts=None,
                     thresholds=None, window_seconds=60,
                     owner_id=None, extra_trusted_ids=None):
        """Record one destructive-action event and evaluate it.

        Returns dict: {triggered, count, threshold, kind, exempt, reason}
        Exempt = server owner or whitelisted/trusted actor: recorded for
        the log, but triggered is always False.
        """
        if kind not in DEFAULT_THRESHOLDS:
            raise ValueError(f"unknown anti-nuke kind: {kind}")
        limits = dict(DEFAULT_THRESHOLDS)
        if thresholds:
            limits.update(thresholds)
        threshold = limits[kind]
        when = _parse_iso(ts) if ts else _now()
        exempt = bool(
            (owner_id and str(actor_id) == str(owner_id))
            or self.is_whitelisted(guild_id, actor_id, extra_trusted_ids))
        # Count including this event, inside the window ending now.
        prior = self.count_recent(guild_id, actor_id, kind, window_seconds, now=when)
        count = prior + 1
        triggered = (not exempt) and count >= threshold
        self.conn.execute(
            "INSERT INTO antinuke_events (guild_id, actor_id, actor_name, kind,"
            " target_id, target_name, triggered, ts) VALUES (?,?,?,?,?,?,?,?)",
            (str(guild_id), str(actor_id), actor_name or "", kind,
             str(target_id), target_name or "", 1 if triggered else 0,
             when.isoformat()))
        self.conn.commit()
        if exempt:
            reason = "exempt (owner or whitelisted)"
        elif triggered:
            reason = f"{count} x {kind} in {window_seconds}s (threshold {threshold})"
        else:
            reason = f"{count}/{threshold} x {kind} in {window_seconds}s"
        return {"triggered": triggered, "count": count, "threshold": threshold,
                "kind": kind, "exempt": exempt, "reason": reason}

    # Backwards-friendly alias matching the task wording.
    def evaluate(self, guild_id, actor_id, kind, thresholds=None,
                 window_seconds=60, whitelist=None, owner_id=None, now=None):
        """Evaluate WITHOUT recording: would one more event of this kind
        by this actor trigger right now? whitelist = extra trusted IDs."""
        if kind not in DEFAULT_THRESHOLDS:
            raise ValueError(f"unknown anti-nuke kind: {kind}")
        limits = dict(DEFAULT_THRESHOLDS)
        if thresholds:
            limits.update(thresholds)
        threshold = limits[kind]
        exempt = bool(
            (owner_id and str(actor_id) == str(owner_id))
            or self.is_whitelisted(guild_id, actor_id, whitelist))
        count = self.count_recent(guild_id, actor_id, kind,
                                  window_seconds, now=now) + 1
        triggered = (not exempt) and count >= threshold
        return {"triggered": triggered, "count": count, "threshold": threshold,
                "kind": kind, "exempt": exempt,
                "reason": "exempt (owner or whitelisted)" if exempt else
                          f"{count} x {kind} in {window_seconds}s (threshold {threshold})"}

    def recent_events(self, guild_id, limit=10):
        rows = self.conn.execute(
            "SELECT * FROM antinuke_events WHERE guild_id=?"
            " ORDER BY ts DESC, id DESC LIMIT ?",
            (str(guild_id), limit)).fetchall()
        return [dict(r) for r in rows]
