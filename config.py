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
