# Discord Server Activity Analyzer Bot — JavaScript version

The same bot as the Python version in the repo root, written in JavaScript with discord.js v14. Pick the language you prefer — run one or the other, not both at the same time with the same token, or they will both count the same messages.

Python is in the repo root (`bot.py`, `activity.py`). This JS version is in `js/` and mirrors it exactly: same 20 commands, same SQLite tables, same numbers.

## Commands

Same as Python: `/help`, `/activity`, `/top`, `/channels`, `/heatmap`, `/member`, mod-only `/activity_scan`, `/activity_report`, `/activity_export`, plus advanced: `/health`, `/trend`, `/streaks`, `/engagement`, `/voice_top`, `/reactions_top`, `/dead_channels`, `/inactive` (mod), `/retention`, `/segments`, `/dashboard_export` (mod). See the root README for what each one shows. `days` is 7, 14, 30 or 90, default 30.

## Bot UI (v3)

Every reply is a designed embed (shared author/footer/timestamp/colour, progress bars, medal badges, sparklines). `/activity`, `/health` and `/trend` have **7d / 14d / 30d / 90d** period buttons that re-render in place (active period highlighted + disabled). Leaderboards (`/top`, `/channels`, `/streaks`, `/voice_top`, `/reactions_top`, `/dead_channels`) paginate with **Prev/Next** buttons, 10 rows per page. `/help` lists all 20 commands grouped.

## Setup

Needs Node.js 22.5 or newer (for built-in `node:sqlite` — no native dependency to compile).

### 1. Create the bot
Same as Python: https://discord.com/developers/applications > New Application, copy the token, turn ON **Message Content**, **Server Members** and **Voice States** intents, invite with `bot` + `applications.commands`.

### 2. Configure
```bash
cd js
cp .env.example .env
# Edit .env: DISCORD_TOKEN, GUILD_ID (optional)
```

### 3. Run it
Linux / macOS:
```bash
chmod +x run.sh
./run.sh
```
Windows: double-click `run.bat`.

That installs discord.js + dotenv, then runs `node bot.js`.

### 4. Backfill, then check it
In Discord, as a mod:
```
/activity_scan limit:100
/activity
/top
/heatmap
```

## Files in js/
- `bot.js` — the bot, all slash commands + tracking events
- `activity.js` — SQLite tracker + all aggregation (uses `node:sqlite`)
- `config.js` — settings loaded from `.env`
- `package.json` — discord.js, dotenv, Node >= 22.5
- `.env.example` — config template (copy to `.env`, never commit `.env`)
- `run.sh` / `run.bat` — one-command setup + run
- `test_activity.js` — offline test, no token needed
- `server_activity.db` — created automatically on first run

## Test it (without a token)
```bash
node --check bot.js activity.js config.js
node test_activity.js
# must print ALL TESTS PASS
```
The test simulates 100 messages from 3 users over 10 days and checks overview, top members/channels, heatmap, member stats, voice minutes (60), joins/leaves, the CSV export, and the advanced v2 features (health, trend, streaks, engagement, leaderboards, dead channels, inactive, retention, segments, dashboard bundle) — the same test and same numbers as Python.

## Safety
- **Never share your bot token.** If it leaks, reset it in the Developer Portal immediately.
- Only mods (Manage Messages) can use `/activity_scan`, `/activity_report`, `/activity_export`, `/inactive` and `/dashboard_export`.
- Data stays local in `server_activity.db` — delete that file to wipe the history.
