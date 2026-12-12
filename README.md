# Discord Server Activity Analyzer Bot — v1

A standalone Discord bot that lives in your server and answers activity questions in Discord — no uploaded export needed.

It tracks live, in local SQLite (`server_activity.db`):
- every message: who, which channel, when
- reactions, voice time, joins / leaves

This is the bot version of the web dashboard (Discord Server Activity Analyzer). The dashboard is for deep dives with charts and uploads; this bot is for quick answers inside Discord.

## Two languages — pick one

This repo has the same bot in **Python and JavaScript**. Run one, not both at the same time with the same token.

- **Python (this folder):** `bot.py` + `activity.py`, discord.py. Run `./run.sh` / `run.bat`, or `python bot.py`. Test: `python3 test_activity.py`
- **JavaScript (`js/`):** `js/bot.js` + `js/activity.js`, discord.js v14, Node 22.5+. Run `cd js && ./run.sh` / `run.bat`, or `npm install && node bot.js`. Test: `node js/test_activity.js`

Both track the same events in the same SQLite tables and have the same 8 commands, so they give the same numbers. See `js/README.md` for the JS setup.

## Commands

| Command | Who | What it shows |
|---|---|---|
| `/activity [days]` | Everyone | Overview: messages, active members, voice minutes, reactions, joins/leaves, net growth, top channel/member, with % change vs previous period |
| `/top [days] [limit]` | Everyone | Most active members, with share % |
| `/channels [days]` | Everyone | Most active channels |
| `/heatmap [days]` | Everyone | Peak hour (UTC) + busiest weekday, as a text bar chart |
| `/member <user> [days]` | Everyone | One member: messages, rank, voice, reactions, favourite channel |
| `/activity_scan [limit]` | Mods (Manage Messages) | Backfill from recent channel history — use this first, the bot only counts messages sent after it joins |
| `/activity_report [days] [channel]` | Mods | Post a summary embed to a channel |
| `/activity_export [days]` | Mods | Daily activity CSV as a file (same format as the dashboard export) |

`days` is 7, 14, 30 or 90 — anything else snaps to the nearest one. Default is 30.

## Setup — 15 minutes

### 1. Create the bot
1. Go to https://discord.com/developers/applications > New Application
2. Bot > Reset Token, copy it. **Never share it, never paste it in chat, never commit it.**
3. Bot > Privileged Gateway Intents: turn ON **Message Content Intent**, **Server Members Intent**, and **Voice States Intent**
4. OAuth2 > URL Generator: check `bot` + `applications.commands`. Bot Permissions: Send Messages, Read Message History, View Channels, Connect (voice, to see voice activity)
5. Open the generated URL, invite it to your server

### 2. Configure
```bash
cp .env.example .env
# Edit .env and fill in:
#   DISCORD_TOKEN = your bot token
#   GUILD_ID = your server ID (optional, faster sync)
```
Get GUILD_ID: Discord Settings > Advanced > Developer Mode ON, then right-click your server name > Copy Server ID.

### 3. Run it
Linux / macOS:
```bash
chmod +x run.sh
./run.sh
```
Windows: double-click `run.bat`.

`run.sh` / `run.bat` create a venv on first run, install requirements, create `.env` from `.env.example` if it is missing, then run `bot.py`.

### 4. Backfill, then check it
In Discord, as a mod:
```
/activity_scan limit:100
/activity
/top
/heatmap
```
`/activity_scan` scans the last 100 messages per text channel. Without it, `/activity` will show 0 — the bot cannot see messages from before it joined.

## How to run 24/7 on your spare laptop
Same as the Server Memory bot: copy this whole folder to the spare laptop, install Python 3.11+, run `./run.sh` / `run.bat` once, leave the laptop on and plugged in. The bot must stay online to track activity — if it is offline, those messages are not counted (run `/activity_scan` after downtime to catch up).

## Files
- `bot.py` — the bot, all slash commands + tracking events
- `activity.py` — SQLite tracker + all aggregation (overview, top, channels, heatmap, member, export)
- `config.py` — settings loaded from `.env`
- `requirements.txt` — discord.py, python-dotenv
- `.env.example` — config template (copy to `.env`, never commit `.env`)
- `run.sh` / `run.bat` — one-command setup + run
- `test_activity.py` — offline test, no token needed
- `server_activity.db` — created automatically on first run

## How to test it (without a token)
```bash
python3 -m py_compile bot.py activity.py config.py
python3 test_activity.py
# must print ALL TESTS PASS
```
The test simulates 100 messages from 3 users over 10 days and checks overview, top members/channels, heatmap, member stats, voice minutes (60), joins/leaves and the CSV export.

## Safety
- **Never share your bot token.** Anyone with it can control your bot. If it leaks, reset it in the Developer Portal immediately.
- Never put your token in chat, in a public repo, or in a screenshot.
- Only mods (Manage Messages) can use `/activity_scan`, `/activity_report` and `/activity_export`.
- The bot only tracks your server, it does not share that data elsewhere.
- All data is stored locally in `server_activity.db` — delete that file to wipe the history.
