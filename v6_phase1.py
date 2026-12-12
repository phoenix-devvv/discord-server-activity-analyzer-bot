"""
v6_phase1.py - tickets, giveaways and button/reaction roles (v6 Phase 1).
Mirrors js/v6_phase1.js exactly: same tables, limits and results.

No Discord import here. bot.py owns channels, embeds, buttons and
reactions; this module owns validation + SQLite state, so every rule
below is unit-tested offline in test_v6_phase1.py. Randomness for
giveaway winners is injectable (indices / rng) for deterministic tests.

Safe defaults:
- a member may hold at most 3 open tickets (per-guild configurable 1-10)
- giveaways run 1 minute to 30 days, 1-20 winners, host cannot enter
- a role panel holds at most 25 roles (Discord's 5x5 button grid)
- @everyone / managed (bot) roles / roles at-or-above the bot's top
  role can never be put on a panel (checked again in bot.py)
"""
import random
import re
import sqlite3
import time
from datetime import datetime, timezone

DEFAULT_MAX_OPEN_TICKETS = 3
MAX_OPEN_TICKETS_LIMIT = 10
MAX_TICKET_SUBJECT = 200
MAX_GIVEAWAY_PRIZE = 200
MIN_GIVEAWAY_MINUTES = 1
MAX_GIVEAWAY_MINUTES = 30 * 24 * 60  # 30 days
MAX_GIVEAWAY_WINNERS = 20
MAX_PANEL_ITEMS = 25  # 5 action rows x 5 buttons
MAX_PANEL_TITLE = 100
MAX_PANEL_LABEL = 80
MAX_TRANSCRIPT_CHARS = 500_000

TICKET_STATUSES = ("open", "claimed", "closed")
GIVEAWAY_STATUSES = ("active", "ended", "cancelled")

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


# ---------- Pure validation / helpers ----------

def validate_max_open_tickets(value) -> int:
    """Per-guild open-ticket cap: an int in 1..10 or ValueError."""
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise ValueError("Max open tickets must be a whole number 1-10")
    if not 1 <= value <= MAX_OPEN_TICKETS_LIMIT:
        raise ValueError("Max open tickets must be between 1 and 10")
    return value


def clean_ticket_subject(subject) -> str:
    """Trimmed ticket subject ('' allowed -> caller shows a default)."""
    text = str(subject or "").strip()
    if len(text) > MAX_TICKET_SUBJECT:
        raise ValueError(
            f"Ticket subject must be {MAX_TICKET_SUBJECT} characters or less")
    return text


def ticket_channel_name(number, username) -> str:
    """'ticket-0007-alice-smith' - Discord-safe channel slug."""
    slug = _SLUG_RE.sub("-", str(username or "member").lower()).strip("-")
    slug = slug[:40].strip("-") or "member"
    return f"ticket-{int(number):04d}-{slug}"[:100]


def can_open_ticket(open_count, max_open) -> bool:
    return int(open_count) < validate_max_open_tickets(max_open)


def is_ticket_staff(user_id, ticket, has_manage_messages=False,
                    has_support_role=False) -> bool:
    """Staff = Manage Messages, the configured support role, or the
    member who claimed the ticket. The opener alone is not staff."""
    if has_manage_messages or has_support_role:
        return True
    claimed_by = (ticket or {}).get("claimed_by")
    return bool(claimed_by) and str(claimed_by) == str(user_id)


def can_close_ticket(user_id, ticket, has_manage_messages=False,
                     has_support_role=False) -> bool:
    """Opener or staff may close an unclosed ticket."""
    if not ticket or ticket.get("status") == "closed":
        return False
    if str(ticket.get("opener_id")) == str(user_id):
        return True
    return is_ticket_staff(user_id, ticket, has_manage_messages,
                           has_support_role)


def validate_giveaway(prize, minutes, winner_count):
    """Returns (prize, minutes, winner_count) cleaned, or ValueError."""
    prize = str(prize or "").strip()
    if not prize:
        raise ValueError("Giveaway prize cannot be empty")
    if len(prize) > MAX_GIVEAWAY_PRIZE:
        raise ValueError(
            f"Giveaway prize must be {MAX_GIVEAWAY_PRIZE} characters or less")
    try:
        minutes = int(minutes)
        winner_count = int(winner_count)
    except (TypeError, ValueError):
        raise ValueError("Giveaway minutes and winners must be whole numbers")
    if not MIN_GIVEAWAY_MINUTES <= minutes <= MAX_GIVEAWAY_MINUTES:
        raise ValueError(
            f"Giveaway length must be {MIN_GIVEAWAY_MINUTES}-"
            f"{MAX_GIVEAWAY_MINUTES} minutes (30 days max)")
    if not 1 <= winner_count <= MAX_GIVEAWAY_WINNERS:
        raise ValueError(
            f"Giveaway winners must be between 1 and {MAX_GIVEAWAY_WINNERS}")
    return prize, minutes, winner_count


def pick_winners(entries, winner_count, exclude_ids=(), indices=None,
                 rng=None):
    """Pick up to winner_count distinct entrants.

    entries: iterable of dicts with user_id. exclude_ids are removed
    first (reroll excludes previous winners). Inject indices=[...]
    (positions into the eligible list, in order) for deterministic
    tests; otherwise a shuffled copy is sampled with rng/random.
    Returns a list of entry dicts, never longer than the eligible pool.
    """
    excluded = {str(x) for x in (exclude_ids or ())}
    seen = set()
    eligible = []
    for entry in entries or []:
        uid = str(entry["user_id"])
        if uid in excluded or uid in seen:
            continue
        seen.add(uid)
        eligible.append(entry)
    count = max(0, min(int(winner_count), len(eligible)))
    if count == 0:
        return []
    if indices is not None:
        picked, used = [], set()
        for idx in indices:
            idx = int(idx)
            if not 0 <= idx < len(eligible):
                raise ValueError("Injected winner index out of range")
            if idx in used:
                continue
            used.add(idx)
            picked.append(eligible[idx])
            if len(picked) == count:
                break
        return picked
    pool = list(eligible)
    (rng or random).shuffle(pool)
    return pool[:count]


def is_giveaway_manager(user_id, giveaway, has_manage_messages=False,
                        has_manage_guild=False) -> bool:
    """Host, Manage Messages, or Manage Server may end/reroll/cancel."""
    if has_manage_messages or has_manage_guild:
        return True
    return bool(giveaway) and str(giveaway.get("host_id")) == str(user_id)


def clean_panel_title(title) -> str:
    text = str(title or "").strip()
    if not text:
        raise ValueError("Role panel title cannot be empty")
    if len(text) > MAX_PANEL_TITLE:
        raise ValueError(
            f"Role panel title must be {MAX_PANEL_TITLE} characters or less")
    return text


def clean_panel_label(label, fallback="") -> str:
    text = str(label or "").strip() or str(fallback or "").strip()
    if not text:
        raise ValueError("Role button label cannot be empty")
    if len(text) > MAX_PANEL_LABEL:
        raise ValueError(
            f"Role button label must be {MAX_PANEL_LABEL} characters or less")
    return text


def can_assign_role(role_position, bot_top_position, is_everyone=False,
                    is_managed=False):
    """(ok, reason). The bot can only grant roles strictly below its
    own top role; @everyone and integration-managed roles never."""
    if is_everyone:
        return False, "@everyone cannot be a self-assignable role"
    if is_managed:
        return False, "That role is managed by an integration/bot"
    if bot_top_position is not None and int(role_position) >= int(bot_top_position):
        return False, ("That role is at or above my highest role - "
                       "move my bot role above it first")
    return True, ""


def format_transcript(ticket, messages) -> str:
    """Plain-text ticket transcript. messages: dicts with ts, author,
    content (oldest first). Capped at MAX_TRANSCRIPT_CHARS."""
    lines = [
        f"Ticket #{ticket.get('number')} - {ticket.get('subject') or 'Support ticket'}",
        f"Guild: {ticket.get('guild_id')}  Channel: {ticket.get('channel_id')}",
        f"Opened by: {ticket.get('opener_name')} ({ticket.get('opener_id')}) "
        f"at {ticket.get('created_ts')}",
        f"Status: {ticket.get('status')}"
        + (f"  Claimed by: {ticket.get('claimed_by')}"
           if ticket.get("claimed_by") else "")
        + (f"  Closed by: {ticket.get('closed_by')} at {ticket.get('closed_ts')}"
           if ticket.get("closed_ts") else ""),
        "-" * 60,
    ]
    for msg in messages or []:
        content = str(msg.get("content") or "").strip()
        if msg.get("attachments"):
            content = (content + f" [attachments: {msg['attachments']}]").strip()
        lines.append(f"[{msg.get('ts', '')}] {msg.get('author', '')}: {content}")
    if not messages:
        lines.append("(no messages)")
    return "\n".join(lines)[:MAX_TRANSCRIPT_CHARS]


# ---------- Store ----------

class V6Phase1Store:
    """Tickets + giveaways + role panels in the same SQLite DB."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS ticket_config (
            guild_id TEXT PRIMARY KEY,
            category_id TEXT,
            support_role_id TEXT,
            log_channel_id TEXT,
            max_open_per_user INTEGER NOT NULL DEFAULT 3,
            next_number INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            number INTEGER NOT NULL,
            channel_id TEXT NOT NULL DEFAULT '',
            opener_id TEXT NOT NULL,
            opener_name TEXT NOT NULL DEFAULT '',
            subject TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            claimed_by TEXT,
            claimed_by_name TEXT NOT NULL DEFAULT '',
            created_ts TEXT NOT NULL,
            closed_ts TEXT,
            closed_by TEXT,
            close_reason TEXT NOT NULL DEFAULT '',
            transcript TEXT NOT NULL DEFAULT '',
            UNIQUE (guild_id, number)
        );
        CREATE INDEX IF NOT EXISTS idx_tickets_guild_status
            ON tickets (guild_id, status);
        CREATE INDEX IF NOT EXISTS idx_tickets_channel
            ON tickets (channel_id);

        CREATE TABLE IF NOT EXISTS ticket_participants (
            ticket_id INTEGER NOT NULL,
            user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (ticket_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS giveaways (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            channel_id TEXT NOT NULL DEFAULT '',
            message_id TEXT NOT NULL DEFAULT '',
            host_id TEXT NOT NULL,
            host_name TEXT NOT NULL DEFAULT '',
            prize TEXT NOT NULL,
            winner_count INTEGER NOT NULL DEFAULT 1,
            ends_ts REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            created_ts TEXT NOT NULL,
            ended_ts TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_giveaways_due
            ON giveaways (status, ends_ts);

        CREATE TABLE IF NOT EXISTS giveaway_entries (
            giveaway_id INTEGER NOT NULL,
            user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            entered_ts TEXT NOT NULL,
            PRIMARY KEY (giveaway_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS giveaway_winners (
            giveaway_id INTEGER NOT NULL,
            user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            round INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (giveaway_id, user_id, round)
        );

        CREATE TABLE IF NOT EXISTS role_panels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            channel_id TEXT NOT NULL DEFAULT '',
            message_id TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            created_by TEXT NOT NULL DEFAULT '',
            created_ts TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS role_panel_items (
            panel_id INTEGER NOT NULL,
            role_id TEXT NOT NULL,
            role_name TEXT NOT NULL DEFAULT '',
            label TEXT NOT NULL,
            emoji TEXT NOT NULL DEFAULT '',
            position INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (panel_id, role_id)
        );
        CREATE INDEX IF NOT EXISTS idx_role_items_message
            ON role_panel_items (panel_id, emoji);
        """)
        self.conn.commit()

    @staticmethod
    def _dict(row):
        return dict(row) if row is not None else None

    # ----- Ticket config -----

    def get_ticket_config(self, guild_id):
        row = self.conn.execute(
            "SELECT * FROM ticket_config WHERE guild_id=?",
            (str(guild_id),)).fetchone()
        if row is None:
            return {"guild_id": str(guild_id), "category_id": None,
                    "support_role_id": None, "log_channel_id": None,
                    "max_open_per_user": DEFAULT_MAX_OPEN_TICKETS,
                    "next_number": 1, "configured": False}
        cfg = dict(row)
        cfg["configured"] = True
        return cfg

    def set_ticket_config(self, guild_id, category_id=None,
                          support_role_id=None, log_channel_id=None,
                          max_open_per_user=None):
        """Update only the fields passed (None = leave unchanged).
        Pass '' to clear an ID field."""
        cfg = self.get_ticket_config(guild_id)
        if category_id is not None:
            cfg["category_id"] = str(category_id) or None
        if support_role_id is not None:
            cfg["support_role_id"] = str(support_role_id) or None
        if log_channel_id is not None:
            cfg["log_channel_id"] = str(log_channel_id) or None
        if max_open_per_user is not None:
            cfg["max_open_per_user"] = validate_max_open_tickets(
                max_open_per_user)
        self.conn.execute(
            """INSERT INTO ticket_config
               (guild_id, category_id, support_role_id, log_channel_id,
                max_open_per_user, next_number) VALUES (?,?,?,?,?,?)
               ON CONFLICT(guild_id) DO UPDATE SET
                 category_id=excluded.category_id,
                 support_role_id=excluded.support_role_id,
                 log_channel_id=excluded.log_channel_id,
                 max_open_per_user=excluded.max_open_per_user""",
            (str(guild_id), cfg["category_id"], cfg["support_role_id"],
             cfg["log_channel_id"], cfg["max_open_per_user"],
             cfg["next_number"]))
        self.conn.commit()
        return self.get_ticket_config(guild_id)

    # ----- Tickets -----

    def open_ticket_count(self, guild_id, user_id) -> int:
        row = self.conn.execute(
            """SELECT COUNT(*) c FROM tickets
               WHERE guild_id=? AND opener_id=? AND status != 'closed'""",
            (str(guild_id), str(user_id))).fetchone()
        return row["c"]

    def create_ticket(self, guild_id, opener_id, opener_name="",
                      subject="", max_open=None):
        """Reserve the next ticket number. Raises ValueError if the
        opener already holds max_open unclosed tickets. The caller
        creates the Discord channel, then set_ticket_channel(); on
        failure it must delete_ticket() so no ghost row remains."""
        cfg = self.get_ticket_config(guild_id)
        cap = validate_max_open_tickets(
            cfg["max_open_per_user"] if max_open is None else max_open)
        if not can_open_ticket(
                self.open_ticket_count(guild_id, opener_id), cap):
            raise ValueError(
                f"You already have {cap} open ticket(s) - close one first")
        subject = clean_ticket_subject(subject)
        number = cfg["next_number"]
        cur = self.conn.execute(
            """INSERT INTO tickets
               (guild_id, number, opener_id, opener_name, subject, created_ts)
               VALUES (?,?,?,?,?,?)""",
            (str(guild_id), number, str(opener_id), opener_name or "",
             subject, _now_iso()))
        self.conn.execute(
            """INSERT INTO ticket_config (guild_id, next_number) VALUES (?,?)
               ON CONFLICT(guild_id) DO UPDATE SET
                 next_number=excluded.next_number""",
            (str(guild_id), number + 1))
        self.conn.commit()
        return self.get_ticket(cur.lastrowid)

    def set_ticket_channel(self, ticket_id, channel_id):
        self.conn.execute("UPDATE tickets SET channel_id=? WHERE id=?",
                          (str(channel_id), int(ticket_id)))
        self.conn.commit()
        return self.get_ticket(ticket_id)

    def delete_ticket(self, ticket_id):
        self.conn.execute(
            "DELETE FROM ticket_participants WHERE ticket_id=?",
            (int(ticket_id),))
        cur = self.conn.execute("DELETE FROM tickets WHERE id=?",
                                (int(ticket_id),))
        self.conn.commit()
        return cur.rowcount > 0

    def get_ticket(self, ticket_id):
        return self._dict(self.conn.execute(
            "SELECT * FROM tickets WHERE id=?",
            (int(ticket_id),)).fetchone())

    def get_ticket_by_channel(self, channel_id):
        return self._dict(self.conn.execute(
            "SELECT * FROM tickets WHERE channel_id=? AND channel_id != ''",
            (str(channel_id),)).fetchone())

    def list_tickets(self, guild_id, status=None, limit=20):
        if status is not None and status not in TICKET_STATUSES + ("all",):
            raise ValueError(f"Ticket status must be one of {TICKET_STATUSES}")
        if status in (None, "all"):
            rows = self.conn.execute(
                """SELECT * FROM tickets WHERE guild_id=?
                   ORDER BY id DESC LIMIT ?""",
                (str(guild_id), int(limit))).fetchall()
        else:
            rows = self.conn.execute(
                """SELECT * FROM tickets WHERE guild_id=? AND status=?
                   ORDER BY id DESC LIMIT ?""",
                (str(guild_id), status, int(limit))).fetchall()
        return [dict(r) for r in rows]

    def claim_ticket(self, ticket_id, user_id, username=""):
        ticket = self.get_ticket(ticket_id)
        if ticket is None:
            raise ValueError("Ticket not found")
        if ticket["status"] == "closed":
            raise ValueError("That ticket is already closed")
        if ticket["claimed_by"] and str(ticket["claimed_by"]) != str(user_id):
            raise ValueError(
                f"Already claimed by {ticket['claimed_by_name'] or ticket['claimed_by']}")
        self.conn.execute(
            """UPDATE tickets SET status='claimed', claimed_by=?,
               claimed_by_name=? WHERE id=?""",
            (str(user_id), username or "", int(ticket_id)))
        self.conn.commit()
        return self.get_ticket(ticket_id)

    def close_ticket(self, ticket_id, closed_by, reason="",
                     transcript=""):
        ticket = self.get_ticket(ticket_id)
        if ticket is None:
            raise ValueError("Ticket not found")
        if ticket["status"] == "closed":
            raise ValueError("That ticket is already closed")
        self.conn.execute(
            """UPDATE tickets SET status='closed', closed_ts=?,
               closed_by=?, close_reason=?, transcript=? WHERE id=?""",
            (_now_iso(), str(closed_by), str(reason or "")[:500],
             str(transcript or "")[:MAX_TRANSCRIPT_CHARS], int(ticket_id)))
        self.conn.commit()
        return self.get_ticket(ticket_id)

    def add_ticket_participant(self, ticket_id, user_id, username=""):
        ticket = self.get_ticket(ticket_id)
        if ticket is None:
            raise ValueError("Ticket not found")
        if ticket["status"] == "closed":
            raise ValueError("That ticket is already closed")
        if str(user_id) == str(ticket["opener_id"]):
            raise ValueError("The ticket opener is already in the ticket")
        cur = self.conn.execute(
            """INSERT OR IGNORE INTO ticket_participants
               (ticket_id, user_id, username) VALUES (?,?,?)""",
            (int(ticket_id), str(user_id), username or ""))
        self.conn.commit()
        return cur.rowcount > 0  # False = already a participant

    def remove_ticket_participant(self, ticket_id, user_id):
        ticket = self.get_ticket(ticket_id)
        if ticket is None:
            raise ValueError("Ticket not found")
        if str(user_id) == str(ticket["opener_id"]):
            raise ValueError("The ticket opener cannot be removed")
        cur = self.conn.execute(
            "DELETE FROM ticket_participants WHERE ticket_id=? AND user_id=?",
            (int(ticket_id), str(user_id)))
        self.conn.commit()
        return cur.rowcount > 0

    def list_ticket_participants(self, ticket_id):
        rows = self.conn.execute(
            """SELECT * FROM ticket_participants WHERE ticket_id=?
               ORDER BY username, user_id""",
            (int(ticket_id),)).fetchall()
        return [dict(r) for r in rows]

    # ----- Giveaways -----

    def create_giveaway(self, guild_id, host_id, prize, minutes,
                        winner_count=1, host_name="", channel_id="",
                        now=None):
        prize, minutes, winner_count = validate_giveaway(
            prize, minutes, winner_count)
        now = time.time() if now is None else float(now)
        cur = self.conn.execute(
            """INSERT INTO giveaways
               (guild_id, channel_id, host_id, host_name, prize,
                winner_count, ends_ts, created_ts)
               VALUES (?,?,?,?,?,?,?,?)""",
            (str(guild_id), str(channel_id or ""), str(host_id),
             host_name or "", prize, winner_count, now + minutes * 60,
             _now_iso()))
        self.conn.commit()
        return self.get_giveaway(cur.lastrowid)

    def set_giveaway_message(self, giveaway_id, channel_id, message_id):
        self.conn.execute(
            "UPDATE giveaways SET channel_id=?, message_id=? WHERE id=?",
            (str(channel_id), str(message_id), int(giveaway_id)))
        self.conn.commit()
        return self.get_giveaway(giveaway_id)

    def delete_giveaway(self, giveaway_id):
        self.conn.execute("DELETE FROM giveaway_entries WHERE giveaway_id=?",
                          (int(giveaway_id),))
        self.conn.execute("DELETE FROM giveaway_winners WHERE giveaway_id=?",
                          (int(giveaway_id),))
        cur = self.conn.execute("DELETE FROM giveaways WHERE id=?",
                                (int(giveaway_id),))
        self.conn.commit()
        return cur.rowcount > 0

    def get_giveaway(self, giveaway_id):
        return self._dict(self.conn.execute(
            "SELECT * FROM giveaways WHERE id=?",
            (int(giveaway_id),)).fetchone())

    def list_giveaways(self, guild_id, status=None, limit=20):
        if status is not None and status not in GIVEAWAY_STATUSES + ("all",):
            raise ValueError(
                f"Giveaway status must be one of {GIVEAWAY_STATUSES}")
        if status in (None, "all"):
            rows = self.conn.execute(
                """SELECT * FROM giveaways WHERE guild_id=?
                   ORDER BY id DESC LIMIT ?""",
                (str(guild_id), int(limit))).fetchall()
        else:
            rows = self.conn.execute(
                """SELECT * FROM giveaways WHERE guild_id=? AND status=?
                   ORDER BY ends_ts LIMIT ?""",
                (str(guild_id), status, int(limit))).fetchall()
        return [dict(r) for r in rows]

    def list_due_giveaways(self, now=None, limit=50):
        now = time.time() if now is None else float(now)
        rows = self.conn.execute(
            """SELECT * FROM giveaways
               WHERE status='active' AND ends_ts <= ?
               ORDER BY ends_ts LIMIT ?""",
            (now, int(limit))).fetchall()
        return [dict(r) for r in rows]

    def enter_giveaway(self, giveaway_id, user_id, username=""):
        """Returns (entered_now, total_entries). Re-entering is a
        no-op, never a second chance. Host cannot enter."""
        giveaway = self.get_giveaway(giveaway_id)
        if giveaway is None:
            raise ValueError("Giveaway not found")
        if giveaway["status"] != "active":
            raise ValueError(f"That giveaway is {giveaway['status']}")
        if str(user_id) == str(giveaway["host_id"]):
            raise ValueError("The host cannot enter their own giveaway")
        cur = self.conn.execute(
            """INSERT OR IGNORE INTO giveaway_entries
               (giveaway_id, user_id, username, entered_ts) VALUES (?,?,?,?)""",
            (int(giveaway_id), str(user_id), username or "", _now_iso()))
        self.conn.commit()
        return cur.rowcount > 0, self.giveaway_entry_count(giveaway_id)

    def giveaway_entry_count(self, giveaway_id) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) c FROM giveaway_entries WHERE giveaway_id=?",
            (int(giveaway_id),)).fetchone()
        return row["c"]

    def list_giveaway_entries(self, giveaway_id):
        rows = self.conn.execute(
            """SELECT * FROM giveaway_entries WHERE giveaway_id=?
               ORDER BY entered_ts, user_id""",
            (int(giveaway_id),)).fetchall()
        return [dict(r) for r in rows]

    def list_giveaway_winners(self, giveaway_id):
        rows = self.conn.execute(
            """SELECT * FROM giveaway_winners WHERE giveaway_id=?
               ORDER BY round, username, user_id""",
            (int(giveaway_id),)).fetchall()
        return [dict(r) for r in rows]

    def _record_winners(self, giveaway_id, winners, round_no):
        for w in winners:
            self.conn.execute(
                """INSERT OR IGNORE INTO giveaway_winners
                   (giveaway_id, user_id, username, round) VALUES (?,?,?,?)""",
                (int(giveaway_id), str(w["user_id"]),
                 w.get("username", ""), int(round_no)))

    def end_giveaway(self, giveaway_id, indices=None, rng=None):
        """Mark ended + pick winners. Returns (giveaway, winners).
        Zero entries ends cleanly with an empty winner list."""
        giveaway = self.get_giveaway(giveaway_id)
        if giveaway is None:
            raise ValueError("Giveaway not found")
        if giveaway["status"] != "active":
            raise ValueError(f"That giveaway is already {giveaway['status']}")
        winners = pick_winners(
            self.list_giveaway_entries(giveaway_id),
            giveaway["winner_count"], indices=indices, rng=rng)
        self.conn.execute(
            """UPDATE giveaways SET status='ended', ended_ts=?
               WHERE id=? AND status='active'""",
            (_now_iso(), int(giveaway_id)))
        self._record_winners(giveaway_id, winners, 1)
        self.conn.commit()
        return self.get_giveaway(giveaway_id), winners

    def reroll_giveaway(self, giveaway_id, indices=None, rng=None):
        """Pick fresh winners from entrants who have never won this
        giveaway. Returns (giveaway, winners, round)."""
        giveaway = self.get_giveaway(giveaway_id)
        if giveaway is None:
            raise ValueError("Giveaway not found")
        if giveaway["status"] != "ended":
            raise ValueError("Only an ended giveaway can be rerolled")
        previous = self.list_giveaway_winners(giveaway_id)
        round_no = max([w["round"] for w in previous], default=1) + 1
        winners = pick_winners(
            self.list_giveaway_entries(giveaway_id),
            giveaway["winner_count"],
            exclude_ids=[w["user_id"] for w in previous],
            indices=indices, rng=rng)
        if not winners:
            raise ValueError(
                "No eligible entrants left to reroll (everyone already won)")
        self._record_winners(giveaway_id, winners, round_no)
        self.conn.commit()
        return self.get_giveaway(giveaway_id), winners, round_no

    def cancel_giveaway(self, giveaway_id):
        giveaway = self.get_giveaway(giveaway_id)
        if giveaway is None:
            raise ValueError("Giveaway not found")
        if giveaway["status"] != "active":
            raise ValueError(f"That giveaway is already {giveaway['status']}")
        self.conn.execute(
            """UPDATE giveaways SET status='cancelled', ended_ts=?
               WHERE id=?""",
            (_now_iso(), int(giveaway_id)))
        self.conn.commit()
        return self.get_giveaway(giveaway_id)

    # ----- Role panels (button + reaction roles) -----

    def create_role_panel(self, guild_id, title, description="",
                          created_by="", channel_id=""):
        title = clean_panel_title(title)
        cur = self.conn.execute(
            """INSERT INTO role_panels
               (guild_id, channel_id, title, description, created_by,
                created_ts) VALUES (?,?,?,?,?,?)""",
            (str(guild_id), str(channel_id or ""), title,
             str(description or "")[:1000], str(created_by or ""),
             _now_iso()))
        self.conn.commit()
        return self.get_role_panel(cur.lastrowid)

    def set_role_panel_message(self, panel_id, channel_id, message_id):
        self.conn.execute(
            "UPDATE role_panels SET channel_id=?, message_id=? WHERE id=?",
            (str(channel_id), str(message_id), int(panel_id)))
        self.conn.commit()
        return self.get_role_panel(panel_id)

    def get_role_panel(self, panel_id):
        panel = self._dict(self.conn.execute(
            "SELECT * FROM role_panels WHERE id=?",
            (int(panel_id),)).fetchone())
        if panel is not None:
            panel["items"] = self.list_role_panel_items(panel_id)
        return panel

    def list_role_panels(self, guild_id, limit=20):
        rows = self.conn.execute(
            """SELECT * FROM role_panels WHERE guild_id=?
               ORDER BY id DESC LIMIT ?""",
            (str(guild_id), int(limit))).fetchall()
        panels = []
        for row in rows:
            panel = dict(row)
            panel["items"] = self.list_role_panel_items(panel["id"])
            panels.append(panel)
        return panels

    def delete_role_panel(self, panel_id):
        self.conn.execute(
            "DELETE FROM role_panel_items WHERE panel_id=?", (int(panel_id),))
        cur = self.conn.execute(
            "DELETE FROM role_panels WHERE id=?", (int(panel_id),))
        self.conn.commit()
        return cur.rowcount > 0

    def list_role_panel_items(self, panel_id):
        rows = self.conn.execute(
            """SELECT * FROM role_panel_items WHERE panel_id=?
               ORDER BY position, label""",
            (int(panel_id),)).fetchall()
        return [dict(r) for r in rows]

    def add_role_panel_item(self, panel_id, role_id, label=None,
                            role_name="", emoji=""):
        panel = self.get_role_panel(panel_id)
        if panel is None:
            raise ValueError("Role panel not found")
        items = panel["items"]
        if any(str(i["role_id"]) == str(role_id) for i in items):
            raise ValueError("That role is already on this panel")
        emoji = str(emoji or "").strip()
        if emoji and any(i["emoji"] == emoji for i in items):
            raise ValueError(
                "That emoji is already used on this panel "
                "(reaction roles need one emoji per role)")
        if len(items) >= MAX_PANEL_ITEMS:
            raise ValueError(
                f"A panel holds at most {MAX_PANEL_ITEMS} roles "
                "(Discord button grid) - start a second panel")
        label = clean_panel_label(label, fallback=role_name)
        self.conn.execute(
            """INSERT INTO role_panel_items
               (panel_id, role_id, role_name, label, emoji, position)
               VALUES (?,?,?,?,?,?)""",
            (int(panel_id), str(role_id), role_name or "", label, emoji,
             len(items)))
        self.conn.commit()
        return self.get_role_panel(panel_id)

    def remove_role_panel_item(self, panel_id, role_id):
        if self.get_role_panel(panel_id) is None:
            raise ValueError("Role panel not found")
        cur = self.conn.execute(
            "DELETE FROM role_panel_items WHERE panel_id=? AND role_id=?",
            (int(panel_id), str(role_id)))
        self.conn.commit()
        if cur.rowcount == 0:
            raise ValueError("That role is not on this panel")
        return self.get_role_panel(panel_id)

    def find_role_by_message_emoji(self, message_id, emoji):
        """Reaction-role lookup: panel message + emoji -> item dict
        (with guild_id) or None."""
        if not message_id or not emoji:
            return None
        row = self.conn.execute(
            """SELECT i.*, p.guild_id AS guild_id
               FROM role_panel_items i
               JOIN role_panels p ON p.id = i.panel_id
               WHERE p.message_id=? AND i.emoji=? AND i.emoji != ''""",
            (str(message_id), str(emoji).strip())).fetchone()
        return dict(row) if row is not None else None
