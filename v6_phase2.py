"""
v6_phase2.py - economy, shop, profiles, achievements (v6 Phase 2).
Mirrors js/v6_phase2.js exactly. No Discord import; bot.py owns embeds
and role grants. Randomness (work job/reward) is injectable for tests.

Safe defaults: coins are server-local fun currency (no real money),
daily once per UTC day, work cooldown 1h, transfers cannot overdraw,
shop prices/stock are validated, buying is atomic with stock.
"""
import random
import re
import sqlite3
import time
from datetime import datetime, timezone

DEFAULT_DAILY_AMOUNT = 250
DAILY_STREAK_BONUS = 25
MAX_DAILY_STREAK_BONUS_DAYS = 7
DEFAULT_WORK_COOLDOWN_SECONDS = 3600
MAX_AMOUNT = 1_000_000_000
MAX_SHOP_PRICE = 1_000_000_000
MAX_SHOP_ITEMS = 100
MAX_BIO = 300

JOBS = [
    ("🍕 Pizza delivery", 80, 180),
    ("🎮 Game tester", 100, 220),
    ("🧹 Server cleaner", 60, 140),
    ("🎨 Emoji artist", 90, 200),
    ("🤖 Bot babysitter", 120, 260),
    ("📦 Package sorter", 70, 160),
    ("🎧 Playlist curator", 80, 190),
    ("🏆 Tournament referee", 110, 240),
]

# key, name, description, stat, threshold
ACHIEVEMENTS = [
    ("first_coins", "🪙 First Coins", "Hold 100 coins", "net_worth", 100),
    ("saver", "🏦 Saver", "Bank 5,000 coins", "bank", 5000),
    ("rich", "💎 Rich", "Hold 10,000 coins", "net_worth", 10000),
    ("worker", "💼 Worker", "Work 10 shifts", "work_count", 10),
    ("daily_7", "📅 Week Streak", "7-day daily streak", "daily_streak", 7),
    ("shopper", "🛒 Shopper", "Buy 5 shop items", "purchase_count", 5),
    ("generous", "🎁 Generous", "Transfer 1,000 coins total",
     "transfer_sent_total", 1000),
]

_COLOR_RE = re.compile(r"^(?:#|0x)?([0-9a-fA-F]{6})$")


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def validate_amount(amount, label="Amount") -> int:
    try:
        amount = int(amount)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a whole number")
    if amount <= 0:
        raise ValueError(f"{label} must be more than 0")
    if amount > MAX_AMOUNT:
        raise ValueError(f"{label} is too large (max {MAX_AMOUNT:,})")
    return amount


def parse_amount_or_all(value, available) -> int:
    """'all' -> available balance; otherwise a validated amount."""
    if isinstance(value, str) and value.strip().lower() == "all":
        if int(available) <= 0:
            raise ValueError("You have nothing to move")
        return int(available)
    return validate_amount(value)


def daily_reward(streak, base=DEFAULT_DAILY_AMOUNT) -> int:
    """Base + streak bonus, bonus capped at 7 days of streak."""
    streak = max(1, int(streak))
    bonus_days = min(streak - 1, MAX_DAILY_STREAK_BONUS_DAYS)
    return int(base) + bonus_days * DAILY_STREAK_BONUS


def pick_job(index=None, reward=None, rng=None):
    """(job_name, reward). Inject index/reward for deterministic tests."""
    rng = rng or random
    if index is None:
        index = rng.randrange(len(JOBS))
    name, low, high = JOBS[int(index) % len(JOBS)]
    if reward is None:
        reward = rng.randint(low, high)
    reward = int(reward)
    if not low <= reward <= high:
        raise ValueError(f"Injected reward must be {low}-{high} for {name}")
    return name, reward


def clean_bio(bio) -> str:
    text = str(bio or "").strip()
    if len(text) > MAX_BIO:
        raise ValueError(f"Bio must be {MAX_BIO} characters or less")
    return text


def clean_profile_color(color) -> str:
    text = str(color or "").strip()
    if not text:
        return ""
    match = _COLOR_RE.match(text)
    if not match:
        raise ValueError("Colour must be a hex value like #5865F2")
    return "#" + match.group(1).upper()


def achievement_progress(stats):
    """All achievements with current/threshold/unlocked, pure."""
    out = []
    for key, name, desc, stat, threshold in ACHIEVEMENTS:
        current = int((stats or {}).get(stat, 0) or 0)
        out.append({"key": key, "name": name, "description": desc,
                    "stat": stat, "current": min(current, threshold),
                    "threshold": threshold,
                    "unlocked": current >= threshold})
    return out


class V6Phase2Store:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS economy_accounts (
            guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            wallet INTEGER NOT NULL DEFAULT 0,
            bank INTEGER NOT NULL DEFAULT 0,
            last_daily_date TEXT NOT NULL DEFAULT '',
            daily_streak INTEGER NOT NULL DEFAULT 0,
            daily_count INTEGER NOT NULL DEFAULT 0,
            last_work_ts REAL NOT NULL DEFAULT 0,
            work_count INTEGER NOT NULL DEFAULT 0,
            purchase_count INTEGER NOT NULL DEFAULT 0,
            transfer_sent_total INTEGER NOT NULL DEFAULT 0,
            total_earned INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id)
        );
        CREATE TABLE IF NOT EXISTS economy_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
            kind TEXT NOT NULL, amount INTEGER NOT NULL,
            detail TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS shop_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL, name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            price INTEGER NOT NULL, role_id TEXT,
            stock INTEGER NOT NULL DEFAULT -1,
            created_by TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1, created_ts TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS inventory (
            guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
            item_id INTEGER NOT NULL, qty INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id, item_id)
        );
        CREATE TABLE IF NOT EXISTS profiles (
            guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
            bio TEXT NOT NULL DEFAULT '', color TEXT NOT NULL DEFAULT '',
            updated_ts TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (guild_id, user_id)
        );
        CREATE TABLE IF NOT EXISTS user_achievements (
            guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
            achievement_key TEXT NOT NULL, unlocked_ts TEXT NOT NULL,
            PRIMARY KEY (guild_id, user_id, achievement_key)
        );
        """)
        self.conn.commit()

    @staticmethod
    def _dict(row):
        return dict(row) if row is not None else None

    def _log(self, guild_id, user_id, kind, amount, detail=""):
        self.conn.execute(
            """INSERT INTO economy_transactions
               (guild_id, user_id, kind, amount, detail, ts)
               VALUES (?,?,?,?,?,?)""",
            (str(guild_id), str(user_id), kind, int(amount),
             str(detail or "")[:200], _now_iso()))

    # ----- Accounts -----

    def get_account(self, guild_id, user_id, username=""):
        self.conn.execute(
            """INSERT OR IGNORE INTO economy_accounts
               (guild_id, user_id, username) VALUES (?,?,?)""",
            (str(guild_id), str(user_id), username or ""))
        if username:
            self.conn.execute(
                """UPDATE economy_accounts SET username=?
                   WHERE guild_id=? AND user_id=?""",
                (username, str(guild_id), str(user_id)))
        self.conn.commit()
        row = self._dict(self.conn.execute(
            "SELECT * FROM economy_accounts WHERE guild_id=? AND user_id=?",
            (str(guild_id), str(user_id))).fetchone())
        row["net_worth"] = row["wallet"] + row["bank"]
        return row

    def _save(self, account):
        self.conn.execute(
            """UPDATE economy_accounts SET wallet=?, bank=?,
               last_daily_date=?, daily_streak=?, daily_count=?,
               last_work_ts=?, work_count=?, purchase_count=?,
               transfer_sent_total=?, total_earned=?
               WHERE guild_id=? AND user_id=?""",
            (account["wallet"], account["bank"], account["last_daily_date"],
             account["daily_streak"], account["daily_count"],
             account["last_work_ts"], account["work_count"],
             account["purchase_count"], account["transfer_sent_total"],
             account["total_earned"], account["guild_id"],
             account["user_id"]))

    def add_coins(self, guild_id, user_id, amount, kind="grant",
                  username="", detail=""):
        amount = validate_amount(amount)
        acct = self.get_account(guild_id, user_id, username)
        acct["wallet"] += amount
        acct["total_earned"] += amount
        self._save(acct)
        self._log(guild_id, user_id, kind, amount, detail)
        self.conn.commit()
        return self.get_account(guild_id, user_id)

    def claim_daily(self, guild_id, user_id, username="", today=None,
                    base=DEFAULT_DAILY_AMOUNT):
        """Once per UTC day. today: 'YYYY-MM-DD' injectable.
        Returns {amount, streak, account}."""
        today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        acct = self.get_account(guild_id, user_id, username)
        if acct["last_daily_date"] == today:
            raise ValueError("Daily already claimed today (UTC) - "
                             "come back tomorrow")
        # Streak continues only if yesterday was claimed.
        streak = 1
        if acct["last_daily_date"]:
            try:
                last = datetime.strptime(acct["last_daily_date"], "%Y-%m-%d")
                cur = datetime.strptime(today, "%Y-%m-%d")
                if (cur - last).days == 1:
                    streak = acct["daily_streak"] + 1
            except ValueError:
                streak = 1
        amount = daily_reward(streak, base)
        acct["wallet"] += amount
        acct["total_earned"] += amount
        acct["last_daily_date"] = today
        acct["daily_streak"] = streak
        acct["daily_count"] += 1
        self._save(acct)
        self._log(guild_id, user_id, "daily", amount, f"streak {streak}")
        self.conn.commit()
        return {"amount": amount, "streak": streak,
                "account": self.get_account(guild_id, user_id)}

    def work(self, guild_id, user_id, username="", now=None,
             cooldown_seconds=DEFAULT_WORK_COOLDOWN_SECONDS,
             job_index=None, reward=None, rng=None):
        now = time.time() if now is None else float(now)
        acct = self.get_account(guild_id, user_id, username)
        wait = acct["last_work_ts"] + cooldown_seconds - now
        if wait > 0:
            raise ValueError(
                f"You are tired - work again in {int(wait // 60) + 1} minute(s)")
        job, amount = pick_job(job_index, reward, rng)
        acct["wallet"] += amount
        acct["total_earned"] += amount
        acct["last_work_ts"] = now
        acct["work_count"] += 1
        self._save(acct)
        self._log(guild_id, user_id, "work", amount, job)
        self.conn.commit()
        return {"job": job, "amount": amount,
                "account": self.get_account(guild_id, user_id)}

    def deposit(self, guild_id, user_id, amount, username=""):
        acct = self.get_account(guild_id, user_id, username)
        amount = parse_amount_or_all(amount, acct["wallet"])
        if amount > acct["wallet"]:
            raise ValueError(f"You only have {acct['wallet']:,} in your wallet")
        acct["wallet"] -= amount
        acct["bank"] += amount
        self._save(acct)
        self._log(guild_id, user_id, "deposit", amount)
        self.conn.commit()
        return self.get_account(guild_id, user_id)

    def withdraw(self, guild_id, user_id, amount, username=""):
        acct = self.get_account(guild_id, user_id, username)
        amount = parse_amount_or_all(amount, acct["bank"])
        if amount > acct["bank"]:
            raise ValueError(f"You only have {acct['bank']:,} in your bank")
        acct["bank"] -= amount
        acct["wallet"] += amount
        self._save(acct)
        self._log(guild_id, user_id, "withdraw", amount)
        self.conn.commit()
        return self.get_account(guild_id, user_id)

    def transfer(self, guild_id, from_id, to_id, amount,
                 from_name="", to_name=""):
        if str(from_id) == str(to_id):
            raise ValueError("You cannot transfer coins to yourself")
        amount = validate_amount(amount)
        sender = self.get_account(guild_id, from_id, from_name)
        if amount > sender["wallet"]:
            raise ValueError(
                f"You only have {sender['wallet']:,} in your wallet "
                "(withdraw from bank first)")
        receiver = self.get_account(guild_id, to_id, to_name)
        sender["wallet"] -= amount
        sender["transfer_sent_total"] += amount
        receiver["wallet"] += amount
        self._save(sender)
        self._save(receiver)
        self._log(guild_id, from_id, "transfer_out", -amount, str(to_id))
        self._log(guild_id, to_id, "transfer_in", amount, str(from_id))
        self.conn.commit()
        return {"sender": self.get_account(guild_id, from_id),
                "receiver": self.get_account(guild_id, to_id),
                "amount": amount}

    def leaderboard(self, guild_id, limit=10):
        rows = self.conn.execute(
            """SELECT *, (wallet + bank) AS net_worth
               FROM economy_accounts WHERE guild_id=?
               ORDER BY net_worth DESC, wallet DESC LIMIT ?""",
            (str(guild_id), int(limit))).fetchall()
        return [dict(r) for r in rows]

    # ----- Shop -----

    def add_shop_item(self, guild_id, name, price, description="",
                      role_id=None, stock=-1, created_by=""):
        name = str(name or "").strip()
        if not name or len(name) > 100:
            raise ValueError("Shop item name must be 1-100 characters")
        price = validate_amount(price, "Price")
        if price > MAX_SHOP_PRICE:
            raise ValueError("Price is too large")
        stock = int(stock)
        if stock < -1 or stock == 0:
            raise ValueError("Stock must be -1 (unlimited) or 1+")
        count = self.conn.execute(
            "SELECT COUNT(*) c FROM shop_items WHERE guild_id=? AND active=1",
            (str(guild_id),)).fetchone()["c"]
        if count >= MAX_SHOP_ITEMS:
            raise ValueError(f"Shop is full ({MAX_SHOP_ITEMS} items)")
        cur = self.conn.execute(
            """INSERT INTO shop_items
               (guild_id, name, description, price, role_id, stock,
                created_by, created_ts) VALUES (?,?,?,?,?,?,?,?)""",
            (str(guild_id), name, str(description or "")[:500], price,
             str(role_id) if role_id else None, stock,
             str(created_by or ""), _now_iso()))
        self.conn.commit()
        return self.get_shop_item(cur.lastrowid)

    def get_shop_item(self, item_id):
        return self._dict(self.conn.execute(
            "SELECT * FROM shop_items WHERE id=?",
            (int(item_id),)).fetchone())

    def list_shop_items(self, guild_id, limit=25):
        rows = self.conn.execute(
            """SELECT * FROM shop_items WHERE guild_id=? AND active=1
               ORDER BY price, id LIMIT ?""",
            (str(guild_id), int(limit))).fetchall()
        return [dict(r) for r in rows]

    def remove_shop_item(self, guild_id, item_id):
        cur = self.conn.execute(
            """UPDATE shop_items SET active=0
               WHERE id=? AND guild_id=? AND active=1""",
            (int(item_id), str(guild_id)))
        self.conn.commit()
        if cur.rowcount == 0:
            raise ValueError("Shop item not found")
        return True

    def buy_item(self, guild_id, user_id, item_id, qty=1, username=""):
        qty = validate_amount(qty, "Quantity")
        if qty > 100:
            raise ValueError("Quantity must be 100 or less")
        item = self.get_shop_item(item_id)
        if item is None or str(item["guild_id"]) != str(guild_id) \
                or not item["active"]:
            raise ValueError("Shop item not found")
        if item["stock"] != -1 and item["stock"] < qty:
            raise ValueError(f"Only {item['stock']} left in stock")
        total = item["price"] * qty
        acct = self.get_account(guild_id, user_id, username)
        if total > acct["wallet"]:
            raise ValueError(
                f"That costs {total:,} but your wallet has "
                f"{acct['wallet']:,} (withdraw from bank first)")
        acct["wallet"] -= total
        acct["purchase_count"] += qty
        self._save(acct)
        if item["stock"] != -1:
            self.conn.execute(
                "UPDATE shop_items SET stock=stock-? WHERE id=?",
                (qty, int(item_id)))
        self.conn.execute(
            """INSERT INTO inventory (guild_id, user_id, item_id, qty)
               VALUES (?,?,?,?)
               ON CONFLICT(guild_id, user_id, item_id)
               DO UPDATE SET qty=qty+excluded.qty""",
            (str(guild_id), str(user_id), int(item_id), qty))
        self._log(guild_id, user_id, "shop_buy", -total, item["name"])
        self.conn.commit()
        return {"item": self.get_shop_item(item_id), "qty": qty,
                "total": total,
                "account": self.get_account(guild_id, user_id)}

    def list_inventory(self, guild_id, user_id):
        rows = self.conn.execute(
            """SELECT i.qty, s.* FROM inventory i
               JOIN shop_items s ON s.id = i.item_id
               WHERE i.guild_id=? AND i.user_id=? AND i.qty > 0
               ORDER BY s.name""",
            (str(guild_id), str(user_id))).fetchall()
        return [dict(r) for r in rows]

    # ----- Profiles + achievements -----

    def get_profile(self, guild_id, user_id):
        row = self._dict(self.conn.execute(
            "SELECT * FROM profiles WHERE guild_id=? AND user_id=?",
            (str(guild_id), str(user_id))).fetchone())
        return row or {"guild_id": str(guild_id), "user_id": str(user_id),
                       "bio": "", "color": "", "updated_ts": ""}

    def set_profile(self, guild_id, user_id, bio=None, color=None):
        profile = self.get_profile(guild_id, user_id)
        if bio is not None:
            profile["bio"] = clean_bio(bio)
        if color is not None:
            profile["color"] = clean_profile_color(color)
        self.conn.execute(
            """INSERT INTO profiles (guild_id, user_id, bio, color, updated_ts)
               VALUES (?,?,?,?,?)
               ON CONFLICT(guild_id, user_id) DO UPDATE SET
                 bio=excluded.bio, color=excluded.color,
                 updated_ts=excluded.updated_ts""",
            (str(guild_id), str(user_id), profile["bio"],
             profile["color"], _now_iso()))
        self.conn.commit()
        return self.get_profile(guild_id, user_id)

    def stats_for(self, guild_id, user_id, username=""):
        acct = self.get_account(guild_id, user_id, username)
        return {
            "net_worth": acct["net_worth"], "wallet": acct["wallet"],
            "bank": acct["bank"], "work_count": acct["work_count"],
            "daily_streak": acct["daily_streak"],
            "daily_count": acct["daily_count"],
            "purchase_count": acct["purchase_count"],
            "transfer_sent_total": acct["transfer_sent_total"],
            "total_earned": acct["total_earned"],
        }

    def evaluate_achievements(self, guild_id, user_id, username=""):
        """Unlock newly-earned achievements. Returns (progress, newly)."""
        progress = achievement_progress(
            self.stats_for(guild_id, user_id, username))
        already = {r["achievement_key"] for r in self.conn.execute(
            """SELECT achievement_key FROM user_achievements
               WHERE guild_id=? AND user_id=?""",
            (str(guild_id), str(user_id))).fetchall()}
        newly = []
        for item in progress:
            item["unlocked"] = item["unlocked"] or item["key"] in already
            if item["unlocked"] and item["key"] not in already:
                self.conn.execute(
                    """INSERT OR IGNORE INTO user_achievements
                       (guild_id, user_id, achievement_key, unlocked_ts)
                       VALUES (?,?,?,?)""",
                    (str(guild_id), str(user_id), item["key"], _now_iso()))
                newly.append(item)
        self.conn.commit()
        return progress, newly
