# Discord Server Activity Analyzer Bot — JavaScript version

The same bot as the Python version in the repo root, written in JavaScript with discord.js v14. Pick the language you prefer — run one or the other, not both at the same time with the same token, or they will both count the same messages.

Python is in the repo root (`bot.py`, `activity.py`). This JS version is in `js/` and mirrors it exactly: same 40 commands, same SQLite tables, same numbers.

## Commands

Same as Python: `/help`, `/activity`, `/top`, `/channels`, `/heatmap`, `/member`, mod-only `/activity_scan`, `/activity_report`, `/activity_export`, plus advanced: `/health`, `/trend`, `/streaks`, `/engagement`, `/voice_top`, `/reactions_top`, `/dead_channels`, `/inactive` (mod), `/retention`, `/segments`, `/dashboard_export` (mod), moderation: `/warn`, `/warnings`, `/clear_warnings`, `/kick`, `/ban`, `/unban`, `/timeout`, `/untimeout`, `/purge`, `/slowmode`, `/lock`, `/unlock`, `/modlog` + AutoMod, and anti-nuke: `/antinuke_status`, `/antinuke_whitelist_add`, `/antinuke_whitelist_remove`, `/antinuke_whitelist`, `/lockdown`, `/unlockdown`, `/antinuke_test`. See the root README for what each one shows. `days` is 7, 14, 30 or 90, default 30.

## Bot UI (v3)

Every reply is a designed embed (shared author/footer/timestamp/colour, progress bars, medal badges, sparklines). `/activity`, `/health` and `/trend` have **7d / 14d / 30d / 90d** period buttons that re-render in place (active period highlighted + disabled). Leaderboards (`/top`, `/channels`, `/streaks`, `/voice_top`, `/reactions_top`, `/dead_channels`) paginate with **Prev/Next** buttons, 10 rows per page. `/help` lists all 40 commands grouped (incl. Moderation and Anti-nuke).

## Moderation + anti-nuke (v4)

Identical to Python — see the root README for the full tables. AutoMod (spam/invites/mention spam/caps/blocked words) is on by default, mods exempt, escalation auto-applies timeouts only. Anti-nuke watches channel/role delete+create, bans, kicks, webhooks and permission changes with per-60s thresholds, and defaults to **alert only**. Owner + whitelisted/trusted IDs never trigger.

## Setup

Needs Node.js 22.5 or newer (for built-in `node:sqlite` — no native dependency to compile).

### 1. Create the bot
Same as Python: https://discord.com/developers/applications > New Application, copy the token, turn ON **Message Content**, **Server Members** and **Voice States** intents, invite with `bot` + `applications.commands`. For moderation/anti-nuke the bot role also needs **View Audit Log, Ban/Kick Members, Moderate Members, Manage Messages, Manage Channels, Manage Roles**, placed above roles it must moderate.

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
- `bot.js` — the bot, all 40 slash commands + tracking, AutoMod and anti-nuke events
- `moderation.js` — warnings/mod-log store + pure AutoMod checks
- `antinuke.js` — anti-nuke events/whitelist + threshold evaluation
- `activity.js` — SQLite tracker + all aggregation (uses `node:sqlite`)
- `config.js` — settings loaded from `.env`
- `package.json` — discord.js, dotenv, Node >= 22.5
- `.env.example` — config template (copy to `.env`, never commit `.env`)
- `run.sh` / `run.bat` — one-command setup + run
- `test_activity.js` / `test_moderation.js` — offline tests, no token needed
- `server_activity.db` — created automatically on first run

## Test it (without a token)
```bash
node --check bot.js activity.js moderation.js antinuke.js config.js test_activity.js test_moderation.js
node test_activity.js && node test_moderation.js
# must print ALL TESTS PASS
```
The test simulates 100 messages from 3 users over 10 days and checks overview, top members/channels, heatmap, member stats, voice minutes (60), joins/leaves, the CSV export, and the advanced v2 features (health, trend, streaks, engagement, leaderboards, dead channels, inactive, retention, segments, dashboard bundle) — the same test and same numbers as Python.

## Safety
- **Never share your bot token.** If it leaks, reset it in the Developer Portal immediately.
- Moderation/anti-nuke commands are permission-checked as in the root README. Anti-nuke defaults to **alert only** (`ANTI_NUKE_ACTION=alert`) — nobody is auto-banned. Whitelist trusted admins and test on a test server before using quarantine/ban modes or lockdown on your real server. Actor identification is audit-log best effort; unknown actor = alert only.
- Data stays local in `server_activity.db` — delete that file to wipe the history.
