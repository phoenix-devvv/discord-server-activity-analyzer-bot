# Universal Bot — v6

**One bot for any server.** Activity Analytics + Moderation + AutoMod + Anti-Nuke + Welcome/Goodbye + Leveling + Tickets + Giveaways + Roles + Economy/Shop/Profile + Starboard/Birthdays/Temp Voice/Invites + Games + Tools + Dashboard/Setup — **150 selectable slash actions** (78 top-level commands, under Discord's 100 cap), all as designed embeds.

> The repo name stays `discord-server-activity-analyzer-bot` (that is where it started); the bot itself is now the **Universal Bot**. The web dashboard (Discord Server Activity Analyzer) is still the deep-dive companion for charts and uploads; this bot does everything live inside Discord.

It tracks live, in local SQLite (`server_activity.db`):
- every message: who, which channel, when
- reactions, voice time, joins / leaves

This is the bot version of the web dashboard (Discord Server Activity Analyzer). The dashboard is for deep dives with charts and uploads; this bot is for quick answers inside Discord.

## Two languages — pick one

This repo has the same bot in **Python and JavaScript**. Run one, not both at the same time with the same token.

- **Python (this folder):** `bot.py` + modules, discord.py. Run `./run.sh` / `run.bat`, or `python bot.py`. Test: `python3 test_activity.py && python3 test_moderation.py && python3 test_universal.py && python3 test_v6_phase1.py && python3 test_v6_phase2.py && python3 test_v6_phase3.py && python3 test_v6_phase4.py && python3 test_v6_phase5.py && python3 test_v6_phase6.py`
- **JavaScript (`js/`):** `js/bot.js` + modules, discord.js v14, Node 22.5+. Run `cd js && ./run.sh` / `run.bat`, or `npm install && node bot.js`. Test: `cd js && npm test` (all 9 JS test files)

Both track the same events in the same SQLite tables and have the same 150 selectable slash actions (78 top-level), so they give the same numbers. See `js/README.md` for the JS setup.

## Modules

| Module | What it does |
|---|---|
| 📊 Activity Analytics | `/activity`, health score, trends, heatmap, streaks, segments, dashboard export |
| 🛡️ Moderation + AutoMod | Warn/kick/ban/timeout/purge/lock + automatic spam/invite/caps filtering |
| 🚨 Anti-Nuke | Watches destructive actions, alerts (alert-only by default), lockdown |
| 👋 Welcome / Goodbye | Join/leave embeds with avatar, member #, templates, autorole, optional DM |
| ⭐ Leveling | XP per message (15–25, 60s cooldown), levels, `/rank`, leaderboard |
| 🧰 Utility | `/ping`, `/serverinfo`, `/userinfo`, `/avatar`, `/botinfo` |
| 🗳️ Community | Button polls, suggestions with 👍/👎, AFK status, reminders |
| 🎲 Fun | `/eightball`, `/coinflip`, `/roll 2d6` |
| 🎫 Tickets / Giveaways / Roles (v6) | `/ticket`, `/giveaway`, `/roles` subcommand groups |
| 🪙 Economy / Shop / Profile (v6) | `/economy`, `/shop`, `/profile` — fun coins, achievements |
| 🌟 Community (v6) | `/starboard`, `/birthday`, `/tempvoice`, `/invites` |
| 🕹️ Games (v6) | `/game` trivia, hangman, guess, rps, slots, stats |
| 🧰 Tools / AutoMod / Rewards (v6) | `/tools`, `/automod`, `/rewards` |
| 📊 Dashboard / Setup (v6) | `/dashboard`, `/setup`, searchable `/help query:` |

## New in v6 — 88 subcommands in 16 groups

- **Phase 1:** `/ticket setup/panel/open/claim/close/add/remove/list/transcript`, `/giveaway create/enter/end/reroll/cancel/list`, `/roles create/add/remove/list/post/delete`
- **Phase 2:** `/economy balance/daily/work/deposit/withdraw/transfer/leaderboard`, `/shop list/add/remove/buy/inventory`, `/profile view/bio/color/achievements`
- **Phase 3:** `/starboard setup/config/top`, `/birthday setup/set/remove/list/upcoming`, `/tempvoice setup/name/limit/lock/unlock/claim`, `/invites view/leaderboard/reset`
- **Phase 4:** `/game rps/slots/trivia/guess_start/guess/hangman/hangman_guess/stats/leaderboard/joke/fact`
- **Phase 5:** `/tools calc/timestamp/color/choose/todo_add/todo_list/todo_done/todo_remove`, `/automod config/set/word_add/word_remove/word_list/exempt_role`, `/rewards add/remove/list/check`
- **Phase 6:** `/dashboard summary/export`, `/setup check/apply/guide`, searchable `/help query:<word>`

Honest count: 62 v5 top-level + 88 v6 subcommands = **150 selectable actions**; **78 top-level** total. Economy/game points are server fun only, no real money or coin gambling. Test on a private test server first, especially tickets, temp voice and `/setup apply`.

## Bot UI (v3)

Every reply is a designed embed — shared **Universal Bot** author, period/page footer, timestamp, blurple colour (green/orange/red where status matters), progress bars, medal badges and sparklines. No more plain-text walls.

- **Period buttons:** `/activity`, `/health` and `/trend` have **7d / 14d / 30d / 90d** buttons under the embed. The active period is highlighted and disabled; tapping another period re-renders the same embed in place.
- **Pagination:** `/top`, `/channels`, `/streaks`, `/voice_top`, `/reactions_top` and `/dead_channels` are ranked embeds (10 per page, bars + share %) with **◀ Prev / Page x of y / Next ▶** buttons.
- **`/help`** lists all 62 commands grouped: Overview, People, Channels, Mod only, Moderation, Anti-nuke, Welcome & goodbye, Leveling, Utility, Community, Fun.

## Commands

| Command | Who | What it shows |
|---|---|---|
| `/help [query]` | Everyone | Grouped/searchable list of all 150 actions |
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

### Welcome & goodbye (v5)

When a member joins, a **welcome embed** posts automatically: their avatar, a mention, their member number (`You are the 801st member`), account age and join date. When they leave, a **goodbye embed** posts with the new member count and how long they were in the server.

| Command | Who | What it does |
|---|---|---|
| `/set_welcome <channel> [message] [color] [image_url]` | Manage Server | Set welcome channel, template, hex colour, banner image |
| `/set_goodbye <channel> [message] [color]` | Manage Server | Set goodbye channel, template, colour |
| `/welcome_test` / `/goodbye_test` | Manage Server | Preview the embed for yourself (ephemeral) |
| `/autorole [role]` | Manage Server | Role given automatically on join; omit the role to clear |
| `/welcome_config` | Manage Server | Show the current welcome/goodbye/autorole setup |
| `/set_levelup [channel]` | Manage Server | Where level-up embeds post; omit to use the message channel |
| `/set_suggestions <channel>` | Manage Server | Where `/suggest` posts |

**Setup in 2 minutes:**
1. Create channels named **`#welcome`** and **`#goodbye`** (the defaults — or point `/set_welcome` / `/set_goodbye` at any channel).
2. Run `/welcome_test` to preview, then `/set_welcome channel:#welcome` to customise.
3. Optional: `/autorole role:@Member` so new joiners get a role instantly. The bot needs **Manage Roles** and its role must sit **above** the autorole in Server Settings > Roles, or Discord blocks it.
4. Welcome/goodbye need the **Server Members intent** (already required for tracking) — without it Discord never tells the bot someone joined.

**Message templates** support placeholders: `{user}` (mention), `{username}`, `{server}`, `{member_count}`. Defaults:
- Welcome: `Welcome {user} to {server}! You are member #{member_count} 🎉`
- Goodbye: `{username} left {server}. We are now {member_count} members.`

Per-guild `/set_*` settings override the `.env` defaults (`WELCOME_CHANNEL_NAME`, `WELCOME_MESSAGE`, `WELCOME_COLOR`, `WELCOME_IMAGE_URL`, `DM_WELCOME`, `AUTOROLE_ID`, …). Set `DM_WELCOME=true` to also DM the welcome embed to new members. Goodbye only posts if a goodbye channel is configured/found — servers that never set one up are not spammed.

### Leveling, utility, community, fun (v5)

| Command | Who | What it does |
|---|---|---|
| `/rank [user]` | Everyone | Level, total XP, progress bar to next level, rank # |
| `/levels_top` | Everyone | XP leaderboard (top 10) |
| `/ping` / `/serverinfo` / `/userinfo [user]` / `/avatar [user]` / `/botinfo` | Everyone | Latency, server/member info, full-size avatar, bot version/uptime |
| `/poll <question> [options]` | Everyone | Button poll, comma-separated options (max 5, default Yes/No), one vote per member, live counts + % |
| `/suggest <text>` | Everyone | Suggestion embed in the suggestions channel with 👍/👎 reactions |
| `/afk [reason]` | Everyone | Toggle AFK; mentioning you shows your reason + since when; speaking clears it |
| `/remind <minutes> <text>` | Everyone | Reminder ping in this channel when due (1 min – 30 days) |
| `/eightball <question>` / `/coinflip` / `/roll [2d6]` | Everyone | Fun commands; dice like `2d6`, `d20`, `3d8` (1–20 dice, 2–1000 sides) |

**Leveling:** 15–25 XP per message, at most once per 60s (`XP_COOLDOWN_SECONDS`), never for bots or AutoMod-removed messages. Level curve: `level = floor(sqrt(xp / 100))` — level 1 at 100 XP, level 2 at 400, level 10 at 10,000. Level-up embeds post in the `/set_levelup` channel or the message channel. Disable with `LEVELING_ENABLED=false`.

**Notes:** poll votes are kept in memory — after a bot restart, old poll buttons stop working (start a new `/poll`). Reminders only fire while the bot is online; overdue reminders fire on the next start.

`days` is 7, 14, 30 or 90 — anything else snaps to the nearest one. Default is 30.

## Setup — 15 minutes

### 1. Create the bot
1. Go to https://discord.com/developers/applications > New Application
2. Bot > Reset Token, copy it. **Never share it, never paste it in chat, never commit it.**
3. Bot > Privileged Gateway Intents: turn ON **Message Content Intent**, **Server Members Intent**, and **Voice States Intent**
4. OAuth2 > URL Generator: check `bot` + `applications.commands`. Bot Permissions: Send Messages, Read Message History, View Channels, Connect (voice), plus for moderation/anti-nuke/autorole: **View Audit Log, Ban Members, Kick Members, Moderate Members, Manage Messages, Manage Channels, Manage Roles**. Put the bot's role above the roles it must moderate and above the autorole, or Discord will block kick/ban/timeout/role-strip/autorole.
5. Open the generated URL, invite it to your server

### 2. Configure
```bash
cp .env.example .env
# Edit .env and fill in:
#   DISCORD_TOKEN = your bot token
#   GUILD_ID = your server ID (optional, faster sync)
#   MOD_LOG_CHANNEL_NAME=mod-log  AUTOMOD_ENABLED=true
#   ANTI_NUKE_ENABLED=true  ANTI_NUKE_ACTION=alert  (alert is the safe default)
#   WELCOME_CHANNEL_NAME=welcome  GOODBYE_CHANNEL_NAME=goodbye
#   DM_WELCOME=false  LEVELING_ENABLED=true  XP_COOLDOWN_SECONDS=60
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
- `bot.py` — the bot, all 62 slash commands + tracking, AutoMod, anti-nuke, welcome/goodbye, leveling, reminder loop
- `welcome.py` — per-guild settings store + welcome/goodbye embed builders + templates
- `universal.py` — XP/leveling, AFK, reminders, polls, dice/8-ball/coinflip helpers
- `moderation.py` — warnings/mod-log store + pure AutoMod checks
- `antinuke.py` — anti-nuke events/whitelist + threshold evaluation
- `activity.py` — SQLite tracker + all aggregation (overview, top, channels, heatmap, member, export, health, trend, streaks, engagement, retention, segments)
- `config.py` — settings loaded from `.env`
- `requirements.txt` — discord.py, python-dotenv
- `.env.example` — config template (copy to `.env`, never commit `.env`)
- `run.sh` / `run.bat` — one-command setup + run
- `test_activity.py` / `test_moderation.py` / `test_universal.py` — offline tests, no token needed
- `CHANGELOG.md` — version history
- `js/` — the same bot in JavaScript (see `js/README.md`)
- `server_activity.db` — created automatically on first run

## How to test it (without a token)
```bash
python3 -m py_compile bot.py activity.py moderation.py antinuke.py welcome.py universal.py config.py test_activity.py test_moderation.py test_universal.py
python3 test_activity.py && python3 test_moderation.py && python3 test_universal.py
# must print ALL TESTS PASS
```
The test simulates 100 messages from 3 users over 10 days and checks overview, top members/channels, heatmap, member stats, voice minutes (60), joins/leaves, the CSV export, and the advanced v2 features (health score, trend forecast, streaks, engagement, voice/reactions leaderboards, dead channels, inactive members, retention, segments, dashboard bundle). The JS test checks the same numbers. `test_moderation.py` covers warnings CRUD, mod log, AutoMod (spam/invite/caps/mentions/blocked words), escalation thresholds, anti-nuke thresholds/window expiry/whitelist+owner exemption. `test_universal.py` covers welcome templates/embed data, settings roundtrip, XP cooldown/level curve/rank/top, AFK, reminders, poll voting/percentages, dice parsing, 8-ball/coinflip — same scenarios and numbers in JS.

## Safety
- **Never share your bot token.** Anyone with it can control your bot. If it leaks, reset it in the Developer Portal immediately.
- Never put your token in chat, in a public repo, or in a screenshot.
- Moderation commands are permission-checked (Manage Messages / Kick / Ban / Moderate Members / Manage Channels as listed above); anti-nuke whitelist/test need Administrator or Manage Server, lockdown needs Administrator; welcome/goodbye/autorole/suggestions/level-up setup needs Manage Server.
- Anti-nuke defaults to **alert only**. Only set `ANTI_NUKE_ACTION=quarantine` or `ban` after testing on a test server, and whitelist your trusted admins first (`/antinuke_whitelist_add` or `ANTI_NUKE_TRUSTED_IDS`).
- The bot only tracks your server, it does not share that data elsewhere.
- All data is stored locally in `server_activity.db` — delete that file to wipe the history.
