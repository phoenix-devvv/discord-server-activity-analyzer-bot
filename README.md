# Discord Server Activity Analyzer Bot — v4

A standalone Discord bot that lives in your server and answers activity questions in Discord — no uploaded export needed.

It tracks live, in local SQLite (`server_activity.db`):
- every message: who, which channel, when
- reactions, voice time, joins / leaves

This is the bot version of the web dashboard (Discord Server Activity Analyzer). The dashboard is for deep dives with charts and uploads; this bot is for quick answers inside Discord.

## Two languages — pick one

This repo has the same bot in **Python and JavaScript**. Run one, not both at the same time with the same token.

- **Python (this folder):** `bot.py` + `activity.py`, discord.py. Run `./run.sh` / `run.bat`, or `python bot.py`. Test: `python3 test_activity.py && python3 test_moderation.py`
- **JavaScript (`js/`):** `js/bot.js` + `js/activity.js`, discord.js v14, Node 22.5+. Run `cd js && ./run.sh` / `run.bat`, or `npm install && node bot.js`. Test: `node js/test_activity.js && node js/test_moderation.js`

Both track the same events in the same SQLite tables and have the same 40 commands, so they give the same numbers. See `js/README.md` for the JS setup.

## Bot UI (v3)

Every reply is a designed embed — shared **Activity Analyzer** author, period/page footer, timestamp, blurple colour (green/orange/red where status matters), progress bars, medal badges and sparklines. No more plain-text walls.

- **Period buttons:** `/activity`, `/health` and `/trend` have **7d / 14d / 30d / 90d** buttons under the embed. The active period is highlighted and disabled; tapping another period re-renders the same embed in place.
- **Pagination:** `/top`, `/channels`, `/streaks`, `/voice_top`, `/reactions_top` and `/dead_channels` are ranked embeds (10 per page, bars + share %) with **◀ Prev / Page x of y / Next ▶** buttons.
- **`/help`** lists every command grouped: Overview, People, Channels, Mod only, Moderation, Anti-nuke.

## Commands

| Command | Who | What it shows |
|---|---|---|
| `/help` | Everyone | Grouped list of all 40 commands |
| `/activity [days]` | Everyone | Overview: messages, active members, voice minutes, reactions, joins/leaves, net growth, top channel/member, with % change vs previous period |
| `/top [days] [limit]` | Everyone | Most active members, with share % |
| `/channels [days]` | Everyone | Most active channels |
| `/heatmap [days]` | Everyone | Peak hour (UTC) + busiest weekday, as a text bar chart |
| `/member <user> [days]` | Everyone | One member: messages, rank, voice, reactions, favourite channel |
| `/activity_scan [limit]` | Mods (Manage Messages) | Backfill from recent channel history — use this first, the bot only counts messages sent after it joins |
| `/activity_report [days] [channel]` | Mods | Post a summary embed to a channel |
| `/activity_export [days]` | Mods | Daily activity CSV as a file (same format as the dashboard export) |

### Advanced commands

| Command | Who | What it shows |
|---|---|---|
| `/health [days]` | Everyone | Server health score 0–100 with grade A–F, 5 components (activity, active ratio, growth, diversity, engagement) and improvement tips |
| `/trend [days]` | Everyone | Daily sparkline, average, peak/quietest day, spike days, direction and a 7-day forecast |
| `/streaks [days] [limit]` | Everyone | Longest and current consecutive-active-day streaks |
| `/engagement [days]` | Everyone | Reactions per message, messages/voice per active member, most engaging channels |
| `/voice_top [days]` | Everyone | Voice leaderboard: minutes and sessions |
| `/reactions_top [days]` | Everyone | Reactions leaderboard + top emojis |
| `/dead_channels [days]` | Everyone | Zero or low-activity channels to revive, merge or archive |
| `/inactive [days]` | Mods | Members with no messages in the period, with % and a sample list |
| `/retention [days]` | Everyone | New joiners who posted at least once, % retained, median time to first post |
| `/segments [days]` | Everyone | Power (100+ msgs) / regular (20–99) / casual (1–19) / silent (0) member segments |
| `/dashboard_export [days]` | Mods | JSON bundle (overview, daily, members, channels, heatmap, health, trend, segments, retention, streaks) for the web dashboard analyzer |


### Moderation (v4)

| Command | Who | What it does |
|---|---|---|
| `/warn <user> <reason>` | Mods | Warn a member; stored, DM'd, posted to mod-log |
| `/warnings <user>` / `/clear_warnings <user>` | Mods | List / clear a member's warnings |
| `/kick <user> [reason]` | Kick Members | Kick, with DM + mod-log |
| `/ban <user> [reason] [delete_days]` / `/unban <user_id>` | Ban Members | Ban (0–7 days history delete) / unban by ID |
| `/timeout <user> <minutes>` / `/untimeout <user>` | Moderate Members | Timeout / remove timeout |
| `/purge <amount>` | Manage Messages | Bulk-delete up to 100 messages |
| `/slowmode <seconds>` | Manage Channels | Set slowmode (0 = off) |
| `/lock` / `/unlock` | Manage Channels | Lock/unlock this channel for @everyone |
| `/modlog [limit]` | Mods | Recent moderation actions |

**AutoMod** (on by default, mods/admins exempt): deletes spam bursts (>5 msgs/5s), Discord invite links, mention spam (>5), caps spam (>70% caps, length >20) and blocked words (`AUTOMOD_BLOCKED_WORDS`, empty by default). Each hit adds a warning. Escalation: 2 warnings = 10m timeout, 3 = 1h timeout (auto-applied), 4 = kick and 5+ = ban are **suggested to mods in the log, never auto-applied**. Set `AUTOMOD_ENABLED=false` to disable.

### Anti-nuke (v4)

| Command | Who | What it does |
|---|---|---|
| `/antinuke_status` | Everyone | Enabled, action mode, thresholds, whitelist count, recent events |
| `/antinuke_whitelist_add <user>` / `/antinuke_whitelist_remove <user>` / `/antinuke_whitelist` | Admin / Manage Server | Manage trusted users who never trigger anti-nuke |
| `/lockdown` / `/unlockdown` | Administrator | Lock/unlock **all** text channels for @everyone |
| `/antinuke_test` | Admin / Manage Server | Simulate thresholds — harms nobody |

Watches channel/role delete+create, bans, kicks, webhook creation and permission changes. Default thresholds per 60s window: channel/role delete 3, webhook create 3, ban/kick/channel create/role create/permission change 5.

> **Safe by default:** `ANTI_NUKE_ACTION=alert` — the bot only posts a red alert embed to the mod-log channel and logs the event. **Nobody is auto-banned.** `quarantine` (strip roles + 1h timeout) and `ban` modes exist but only run if you explicitly set them in `.env`. The server owner and whitelisted/trusted IDs never trigger. If the actor cannot be identified from the audit log, the bot alerts with "unknown actor" and punishes nobody.

Actor identification uses the audit log (best effort): it needs the bot to have **View Audit Log**, and Discord has no kick event, so kicks are detected by checking the audit log when a member leaves. A voluntary leave has no kick entry. **Test moderation/anti-nuke on a test server first — do not test destructive actions on your real 800-member server.**

`days` is 7, 14, 30 or 90 — anything else snaps to the nearest one. Default is 30.

## Setup — 15 minutes

### 1. Create the bot
1. Go to https://discord.com/developers/applications > New Application
2. Bot > Reset Token, copy it. **Never share it, never paste it in chat, never commit it.**
3. Bot > Privileged Gateway Intents: turn ON **Message Content Intent**, **Server Members Intent**, and **Voice States Intent**
4. OAuth2 > URL Generator: check `bot` + `applications.commands`. Bot Permissions: Send Messages, Read Message History, View Channels, Connect (voice), plus for moderation/anti-nuke: **View Audit Log, Ban Members, Kick Members, Moderate Members, Manage Messages, Manage Channels, Manage Roles**. Put the bot's role above the roles it must moderate, or Discord will block kick/ban/timeout/role-strip.
5. Open the generated URL, invite it to your server

### 2. Configure
```bash
cp .env.example .env
# Edit .env and fill in:
#   DISCORD_TOKEN = your bot token
#   GUILD_ID = your server ID (optional, faster sync)
#   MOD_LOG_CHANNEL_NAME=mod-log  AUTOMOD_ENABLED=true
#   ANTI_NUKE_ENABLED=true  ANTI_NUKE_ACTION=alert  (alert is the safe default)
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
- `bot.py` — the bot, all 40 slash commands + tracking, AutoMod and anti-nuke events
- `moderation.py` — warnings/mod-log store + pure AutoMod checks
- `antinuke.py` — anti-nuke events/whitelist + threshold evaluation
- `activity.py` — SQLite tracker + all aggregation (overview, top, channels, heatmap, member, export, health, trend, streaks, engagement, retention, segments)
- `config.py` — settings loaded from `.env`
- `requirements.txt` — discord.py, python-dotenv
- `.env.example` — config template (copy to `.env`, never commit `.env`)
- `run.sh` / `run.bat` — one-command setup + run
- `test_activity.py` / `test_moderation.py` — offline tests, no token needed
- `CHANGELOG.md` — version history
- `js/` — the same bot in JavaScript (see `js/README.md`)
- `server_activity.db` — created automatically on first run

## How to test it (without a token)
```bash
python3 -m py_compile bot.py activity.py moderation.py antinuke.py config.py test_activity.py test_moderation.py
python3 test_activity.py && python3 test_moderation.py
# must print ALL TESTS PASS
```
The test simulates 100 messages from 3 users over 10 days and checks overview, top members/channels, heatmap, member stats, voice minutes (60), joins/leaves, the CSV export, and the advanced v2 features (health score, trend forecast, streaks, engagement, voice/reactions leaderboards, dead channels, inactive members, retention, segments, dashboard bundle). The JS test checks the same numbers. `test_moderation.py` covers warnings CRUD, mod log, AutoMod (spam/invite/caps/mentions/blocked words), escalation thresholds, anti-nuke thresholds/window expiry/whitelist+owner exemption — same scenarios in JS.

## Safety
- **Never share your bot token.** Anyone with it can control your bot. If it leaks, reset it in the Developer Portal immediately.
- Never put your token in chat, in a public repo, or in a screenshot.
- Moderation commands are permission-checked (Manage Messages / Kick / Ban / Moderate Members / Manage Channels as listed above); anti-nuke whitelist/test need Administrator or Manage Server, lockdown needs Administrator.
- Anti-nuke defaults to **alert only**. Only set `ANTI_NUKE_ACTION=quarantine` or `ban` after testing on a test server, and whitelist your trusted admins first (`/antinuke_whitelist_add` or `ANTI_NUKE_TRUSTED_IDS`).
- The bot only tracks your server, it does not share that data elsewhere.
- All data is stored locally in `server_activity.db` — delete that file to wipe the history.
