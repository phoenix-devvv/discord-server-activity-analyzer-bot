# Universal Bot — JavaScript version (v6)

**One bot for any server** — activity analytics, moderation, AutoMod, anti-nuke, welcome/goodbye, leveling, utility, polls/suggestions/AFK/reminders and fun. The same bot as the Python version in the repo root, written in JavaScript with discord.js v14. (Repo name stays `discord-server-activity-analyzer-bot`.) Pick the language you prefer — run one or the other, not both at the same time with the same token, or they will both count the same messages.

Python is in the repo root (`bot.py` + modules). This JS version is in `js/` and mirrors it exactly: same 150 selectable slash actions (78 top-level), same SQLite tables, same numbers.

## Commands

Same as Python (150 actions): v6 groups `/ticket`, `/giveaway`, `/roles`, `/economy`, `/shop`, `/profile`, `/starboard`, `/birthday`, `/tempvoice`, `/invites`, `/game`, `/tools`, `/automod`, `/rewards`, `/dashboard`, `/setup`, searchable `/help query:`; plus v5: activity `/help`, `/activity`, `/top`, `/channels`, `/heatmap`, `/member`, `/activity_scan`, `/activity_report`, `/activity_export`, `/health`, `/trend`, `/streaks`, `/engagement`, `/voice_top`, `/reactions_top`, `/dead_channels`, `/inactive`, `/retention`, `/segments`, `/dashboard_export`; moderation `/warn`, `/warnings`, `/clear_warnings`, `/kick`, `/ban`, `/unban`, `/timeout`, `/untimeout`, `/purge`, `/slowmode`, `/lock`, `/unlock`, `/modlog` + AutoMod; anti-nuke `/antinuke_status`, `/antinuke_whitelist_add`, `/antinuke_whitelist_remove`, `/antinuke_whitelist`, `/lockdown`, `/unlockdown`, `/antinuke_test`; welcome `/set_welcome`, `/set_goodbye`, `/welcome_test`, `/goodbye_test`, `/autorole`, `/welcome_config`, `/set_levelup`; leveling `/rank`, `/levels_top`; utility `/ping`, `/serverinfo`, `/userinfo`, `/avatar`, `/botinfo`; community `/poll`, `/suggest`, `/set_suggestions`, `/afk`, `/remind`; fun `/eightball`, `/coinflip`, `/roll`. See the root README for what each one shows. `days` is 7, 14, 30 or 90, default 30.

## Bot UI (v3)

Every reply is a designed embed (shared author/footer/timestamp/colour, progress bars, medal badges, sparklines). `/activity`, `/health` and `/trend` have **7d / 14d / 30d / 90d** period buttons that re-render in place (active period highlighted + disabled). Leaderboards (`/top`, `/channels`, `/streaks`, `/voice_top`, `/reactions_top`, `/dead_channels`) paginate with **Prev/Next** buttons, 10 rows per page. `/help` lists/searches all 150 actions grouped (incl. Moderation, Anti-nuke, Welcome & goodbye, Leveling, Utility, Community, Fun).

## Welcome/goodbye + leveling + community (v5)

Identical to Python — see the root README for setup. Welcome/goodbye embeds post automatically on join/leave (avatar, member #, account age / time in server), with `{user}` `{username}` `{server}` `{member_count}` templates, per-guild `/set_welcome` `/set_goodbye` overrides, `/autorole`, optional DM welcome. Create `#welcome`/`#goodbye`, preview with `/welcome_test`. Leveling: 15–25 XP/message, 60s cooldown, `/rank` + `/levels_top`. Plus button `/poll`, `/suggest` with 👍/👎, `/afk`, `/remind`, utility and fun commands. Poll votes are in-memory (old buttons stop after a restart); reminders fire while the bot is online, overdue ones on restart.

## Moderation + anti-nuke (v4)

Identical to Python — see the root README for the full tables. AutoMod (spam/invites/mention spam/caps/blocked words) is on by default, mods exempt, escalation auto-applies timeouts only. Anti-nuke watches channel/role delete+create, bans, kicks, webhooks and permission changes with per-60s thresholds, and defaults to **alert only**. Owner + whitelisted/trusted IDs never trigger.

## Setup

Needs Node.js 22.5 or newer (for built-in `node:sqlite` — no native dependency to compile).

### 1. Create the bot
Same as Python: https://discord.com/developers/applications > New Application, copy the token, turn ON **Message Content**, **Server Members** and **Voice States** intents, invite with `bot` + `applications.commands`. For moderation/anti-nuke/autorole the bot role also needs **View Audit Log, Ban/Kick Members, Moderate Members, Manage Messages, Manage Channels, Manage Roles**, placed above roles it must moderate and above the autorole. Welcome/goodbye need the Server Members intent.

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
- `bot.js` — the bot, all 150 slash actions (78 top-level) + tracking, AutoMod, anti-nuke, welcome/goodbye, leveling, reminder loop
- `welcome.js` — per-guild settings store + welcome/goodbye embed builders + templates
- `universal.js` — XP/leveling, AFK, reminders, polls, dice/8-ball/coinflip helpers
- `moderation.js` — warnings/mod-log store + pure AutoMod checks
- `antinuke.js` — anti-nuke events/whitelist + threshold evaluation
- `activity.js` — SQLite tracker + all aggregation (uses `node:sqlite`)
- `config.js` — settings loaded from `.env`
- `package.json` — discord.js, dotenv, Node >= 22.5
- `.env.example` — config template (copy to `.env`, never commit `.env`)
- `run.sh` / `run.bat` — one-command setup + run
- `v6_phase1.js`–`v6_phase6.js` — v6 tickets/economy/community/games/tools/dashboard logic
- `test_activity.js` / `test_moderation.js` / `test_universal.js` / `test_v6_phase1.js`–`test_v6_phase6.js` — offline tests, no token needed (`npm test`)
- `server_activity.db` — created automatically on first run

## Test it (without a token)
```bash
node --check bot.js activity.js moderation.js antinuke.js welcome.js universal.js config.js test_activity.js test_moderation.js test_universal.js
node test_activity.js && node test_moderation.js && node test_universal.js
# must print ALL TESTS PASS
```
The test simulates 100 messages from 3 users over 10 days and checks overview, top members/channels, heatmap, member stats, voice minutes (60), joins/leaves, the CSV export, and the advanced v2 features (health, trend, streaks, engagement, leaderboards, dead channels, inactive, retention, segments, dashboard bundle) — the same test and same numbers as Python.

## Safety
- **Never share your bot token.** If it leaks, reset it in the Developer Portal immediately.
- Moderation/anti-nuke/welcome-setup commands are permission-checked as in the root README (welcome setup needs Manage Server; autorole needs Manage Roles with the bot role above the autorole). Anti-nuke defaults to **alert only** (`ANTI_NUKE_ACTION=alert`) — nobody is auto-banned. Whitelist trusted admins and test on a test server before using quarantine/ban modes or lockdown on your real server. Actor identification is audit-log best effort; unknown actor = alert only.
- Data stays local in `server_activity.db` — delete that file to wipe the history.
