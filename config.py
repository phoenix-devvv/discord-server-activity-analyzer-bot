"""
config.py - settings for the Discord Server Activity Analyzer Bot.
Edit .env (copy from .env.example), not this file.
"""
import os
from dotenv import load_dotenv

load_dotenv()

# Required: paste your bot token in .env. Never share it or commit .env.
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "")

# Optional: your server ID, for faster slash-command sync.
# Discord Settings > Advanced > Developer Mode ON, then right-click
# your server name > Copy Server ID.
GUILD_ID = os.getenv("GUILD_ID", "").strip() or None

# SQLite file for activity. Created automatically on first run.
DB_PATH = os.getenv("DB_PATH", "server_activity.db")

# Default period (days) for /activity when no period is given.
DEFAULT_DAYS = int(os.getenv("DEFAULT_DAYS", "30"))

# Where /activity_report posts if no channel is given.
REPORT_CHANNEL_NAME = os.getenv("REPORT_CHANNEL_NAME", "general")
REPORT_CHANNEL_ID = os.getenv("REPORT_CHANNEL_ID", "").strip() or None

# How many rows /top and /channels show by default.
LEADERBOARD_SIZE = int(os.getenv("LEADERBOARD_SIZE", "10"))

# ---------- Moderation + anti-nuke (v4, safe defaults) ----------

def _bool_env(name, default=True):
    return os.getenv(name, "true" if default else "false").strip().lower() in ("1", "true", "yes", "on")

def _list_env(name):
    return [x.strip() for x in os.getenv(name, "").split(",") if x.strip()]

# Channel for mod-log / anti-nuke alert embeds (name or ID).
MOD_LOG_CHANNEL_NAME = os.getenv("MOD_LOG_CHANNEL_NAME", "mod-log")
MOD_LOG_CHANNEL_ID = os.getenv("MOD_LOG_CHANNEL_ID", "").strip() or None

# AutoMod: on by default for spam/invites/mentions/caps.
# Blocked words are empty by default - add your own comma list in .env.
AUTOMOD_ENABLED = _bool_env("AUTOMOD_ENABLED", True)
AUTOMOD_BLOCKED_WORDS = _list_env("AUTOMOD_BLOCKED_WORDS")

# Anti-nuke: on by default, but action mode is ALERT ONLY by default.
# Set ANTI_NUKE_ACTION=quarantine or ban only if you understand the risk.
ANTI_NUKE_ENABLED = _bool_env("ANTI_NUKE_ENABLED", True)
ANTI_NUKE_ACTION = os.getenv("ANTI_NUKE_ACTION", "alert").strip().lower()
if ANTI_NUKE_ACTION not in ("alert", "quarantine", "ban"):
    ANTI_NUKE_ACTION = "alert"
ANTI_NUKE_WINDOW_SECONDS = int(os.getenv("ANTI_NUKE_WINDOW_SECONDS", "60"))
# Extra trusted user IDs that never trigger anti-nuke (comma list).
ANTI_NUKE_TRUSTED_IDS = _list_env("ANTI_NUKE_TRUSTED_IDS")

# ---------- Universal Bot (v5): welcome/goodbye, leveling, community ----------
# Per-guild /set_welcome etc. overrides these .env defaults.

WELCOME_CHANNEL_NAME = os.getenv("WELCOME_CHANNEL_NAME", "welcome")
GOODBYE_CHANNEL_NAME = os.getenv("GOODBYE_CHANNEL_NAME", "goodbye")
WELCOME_MESSAGE = os.getenv(
    "WELCOME_MESSAGE",
    "Welcome {user} to {server}! You are member #{member_count} 🎉")
GOODBYE_MESSAGE = os.getenv(
    "GOODBYE_MESSAGE",
    "{username} left {server}. We are now {member_count} members.")
WELCOME_COLOR = os.getenv("WELCOME_COLOR", "#5865F2")
GOODBYE_COLOR = os.getenv("GOODBYE_COLOR", "#99AAB5")
WELCOME_IMAGE_URL = os.getenv("WELCOME_IMAGE_URL", "").strip() or None
DM_WELCOME = _bool_env("DM_WELCOME", False)
AUTOROLE_ID = os.getenv("AUTOROLE_ID", "").strip() or None
SUGGESTIONS_CHANNEL_NAME = os.getenv("SUGGESTIONS_CHANNEL_NAME", "suggestions")
LEVELING_ENABLED = _bool_env("LEVELING_ENABLED", True)
XP_COOLDOWN_SECONDS = int(os.getenv("XP_COOLDOWN_SECONDS", "60"))

# ---------- Universal Bot v6 Phase 1: tickets/giveaways/roles ----------
# Per-guild /ticket setup overrides these .env defaults.
TICKET_CATEGORY_ID = os.getenv("TICKET_CATEGORY_ID", "").strip() or None
TICKET_SUPPORT_ROLE_ID = os.getenv("TICKET_SUPPORT_ROLE_ID", "").strip() or None
TICKET_LOG_CHANNEL_ID = os.getenv("TICKET_LOG_CHANNEL_ID", "").strip() or None
TICKET_MAX_OPEN_PER_USER = int(os.getenv("TICKET_MAX_OPEN_PER_USER", "3"))

# ---------- Universal Bot v6 Phase 2: economy/shop/profile ----------
ECONOMY_CURRENCY_NAME = os.getenv("ECONOMY_CURRENCY_NAME", "Coins")
ECONOMY_DAILY_AMOUNT = int(os.getenv("ECONOMY_DAILY_AMOUNT", "250"))
ECONOMY_WORK_COOLDOWN_SECONDS = int(
    os.getenv("ECONOMY_WORK_COOLDOWN_SECONDS", "3600"))
