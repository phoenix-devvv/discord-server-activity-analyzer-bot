# Changelog

## v6 — Universal Bot mega upgrade: 150 actions (2026-12-12)

88 new subcommands in 16 groups in both Python (repo root) and JavaScript (`js/`, package 6.0.0). **150 selectable slash actions, 78 top-level** (under Discord's 100 cap). New modules `v6_phase1.py`–`v6_phase6.py` and `js/v6_phase1.js`–`js/v6_phase6.js`, with matching tests. All 9 Python + 9 JavaScript test files pass; secret scan clean. No live Discord test yet — test on a private test server first.

- **Phase 1:** tickets (private channels, panel/claim/close buttons, transcripts), giveaways (auto-end, reroll), button/reaction roles with hierarchy checks.
- **Phase 2:** economy (daily streaks, jobs, wallet/bank, transfers), shop/inventory with optional role grants, profiles and 7 achievements. Fun coins only.
- **Phase 3:** starboard, birthdays, join-to-create temporary voice, invite tracker.
- **Phase 4:** games — rps, slots, button trivia, guess, hangman, stats/leaderboard, joke/fact. Points separate from coins, no gambling.
- **Phase 5:** tools (safe calculator, timestamps, colour, choose, todos), per-guild AutoMod configuration driving enforcement, level-reward roles.
- **Phase 6:** dashboard summary/export with `universal_bot` section, setup checklist + safe `/setup apply` (creates only missing channels, deletes nothing), searchable `/help`.
- Needs intents: Server Members, Message Content, Voice States. Permissions include Manage Channels/Roles/Server and Move Members for the relevant modules; bot role must sit above panel/reward/shop roles.

## v5 — Universal Bot: welcome/goodbye, leveling, utility, community, fun (2026-12-12)

Rebrand to **Universal Bot** (repo name unchanged): one bot for any server. 22 new commands in both Python (repo root) and JavaScript (`js/`). **62 commands total.** New modules `welcome.py`/`js/welcome.js` and `universal.py`/`js/universal.js`; new SQLite tables (guild_settings, xp, afk, reminders) in the same DB file — no migration, existing activity/moderation history keeps working. Activity, moderation and anti-nuke logic and test numbers unchanged.

- **Welcome/goodbye embeds:** post automatically on join/leave — avatar thumbnail, mention, member number (`801st member`), account age, join date / time in server, custom colour and banner image. Templates support `{user}` `{username}` `{server}` `{member_count}`. Defaults post to `#welcome`/`#goodbye` if those channels exist; goodbye has no fallback channel, so unconfigured servers are not spammed.
- **Setup commands (Manage Server):** `/set_welcome`, `/set_goodbye`, `/welcome_test`, `/goodbye_test`, `/autorole` (omit role to clear), `/welcome_config`, `/set_levelup`, `/set_suggestions`. Per-guild settings in SQLite override `.env` defaults. Optional DM welcome (`DM_WELCOME`) and auto-role on join (needs Manage Roles, bot role above the autorole). Welcome/goodbye need the Server Members intent.
- **Leveling:** 15–25 XP per message, 60s cooldown (`XP_COOLDOWN_SECONDS`, `LEVELING_ENABLED`), never for bots or AutoMod-removed messages. Curve `level = floor(sqrt(xp/100))`. `/rank` (progress bar, rank #), `/levels_top`, level-up embeds.
- **Utility:** `/ping`, `/serverinfo`, `/userinfo`, `/avatar`, `/botinfo` (version 5.0.0, 62 commands, uptime).
- **Community:** `/poll` with vote buttons (max 5 options, one vote per member, live counts/%; votes in memory — old buttons stop after a restart), `/suggest` to the suggestions channel with 👍/👎, `/afk` toggle with mention notices, `/remind` (1 min–30 days; fires while online, overdue on restart, 30s check loop).
- **Fun:** `/eightball`, `/coinflip`, `/roll` (dice parser `2d6`/`d20`, 1–20 dice, 2–1000 sides).
- Config: `WELCOME_CHANNEL_NAME`, `GOODBYE_CHANNEL_NAME`, `WELCOME_MESSAGE`, `GOODBYE_MESSAGE`, `WELCOME_COLOR`, `GOODBYE_COLOR`, `WELCOME_IMAGE_URL`, `DM_WELCOME`, `AUTOROLE_ID`, `SUGGESTIONS_CHANNEL_NAME`, `LEVELING_ENABLED`, `XP_COOLDOWN_SECONDS` in both `.env.example` files. Embed author/footer rebranded to Universal Bot; `/help` groups expanded.
- New offline tests `test_universal.py` + `js/test_universal.js` (templates, embed data, settings roundtrip, XP cooldown/level curve/rank/top, AFK, reminders, poll voting/percentages, dice, 8-ball/coinflip) — same results both languages. JS package 5.0.0.

## v4 — Moderation + anti-nuke (2026-12-12)

20 new commands in both Python (repo root) and JavaScript (`js/`). **40 commands total.** New modules `moderation.py`/`js/moderation.js` and `antinuke.py`/`js/antinuke.js`; new SQLite tables (warnings, mod_actions, antinuke_events, antinuke_whitelist) in the same DB file — no migration, existing activity history keeps working.

- **Moderation:** `/warn`, `/warnings`, `/clear_warnings`, `/kick`, `/ban` (delete_days), `/unban`, `/timeout`, `/untimeout`, `/purge` (max 100), `/slowmode`, `/lock`, `/unlock`, `/modlog`. Permission-checked, DM target best-effort, every action logged to DB and posted to the mod-log channel (`MOD_LOG_CHANNEL_NAME`/`ID`).
- **AutoMod** (on by default, mods/admins exempt): spam burst (>5/5s), invite links, mention spam (>5), caps spam, blocked words (`AUTOMOD_BLOCKED_WORDS`, empty default). Deletes the message, adds a warning, auto-applies timeouts at 2–3 warnings; kick/ban escalation (4/5+ warnings) is suggested to mods, never auto-applied. Runs after activity tracking, wrapped so it can never break tracking.
- **Anti-nuke:** `/antinuke_status`, `/antinuke_whitelist_add`, `/antinuke_whitelist_remove`, `/antinuke_whitelist`, `/lockdown`, `/unlockdown`, `/antinuke_test` (simulation, harms nobody). Watches channel/role delete+create, bans, kicks, webhook creation, permission changes. Thresholds per 60s: channel/role delete 3, webhook 3, others 5.
- **Safe defaults:** `ANTI_NUKE_ACTION=alert` — red alert embed + log only, **nobody is auto-banned**. `quarantine`/`ban` only if explicitly set in `.env`. Owner and whitelisted/trusted IDs never trigger. Unknown actor (no audit-log match) = alert only. Kick detection is audit-log best effort (Discord has no kick event).
- Config: `MOD_LOG_CHANNEL_NAME/ID`, `AUTOMOD_ENABLED`, `AUTOMOD_BLOCKED_WORDS`, `ANTI_NUKE_ENABLED`, `ANTI_NUKE_ACTION`, `ANTI_NUKE_WINDOW_SECONDS`, `ANTI_NUKE_TRUSTED_IDS` in both `.env.example` files.
- New offline tests `test_moderation.py` + `js/test_moderation.js` (warnings CRUD, mod log, AutoMod checks, escalation, anti-nuke thresholds/window/whitelist/owner exemption) — same results both languages. Activity tests unchanged. JS package 4.0.0.
- **Before live use:** bot role needs View Audit Log, Ban/Kick, Moderate Members, Manage Messages/Channels/Roles, above roles it moderates. Test destructive actions on a test server first, not the real 800-member server.

## v3 — Bot UI redesign (2026-12-12)

Full UI redesign in both Python (repo root) and JavaScript (`js/`). 20 commands total (added `/help`). No aggregation or database changes — same SQLite tables, same numbers, existing history keeps working.

- **Embed design system everywhere:** every command reply is now a rich embed with a shared "Activity Analyzer" author, period/page footer ("Tracked live in your server"), timestamp, blurple colour (green/orange/red where status matters), progress bars, medal/rank badges and sparklines. Plain-text replies are gone (exports and mod confirmations are clean embeds too).
- **Period buttons:** `/activity`, `/health` and `/trend` get 7d / 14d / 30d / 90d buttons; the active period is highlighted and disabled, tapping another re-renders the same embed in place.
- **Pagination:** `/top`, `/channels`, `/streaks`, `/voice_top`, `/reactions_top` and `/dead_channels` are paginated ranked embeds (10 per page) with Prev / Page x of y / Next buttons.
- **Designed embeds** for `/heatmap` (two-column hour chart + weekday bars), `/engagement`, `/segments`, `/retention`, `/inactive` and `/member` (avatar thumbnail, rank badge).
- **New `/help`** command: all commands grouped (Overview, People, Channels, Mod only).
- JS package version bumped to 3.0.0. Tests unchanged and still pass in both languages with identical numbers.

## v2 — Advanced analytics (2026-12-12)

11 new commands, in both Python (repo root) and JavaScript (`js/`). 19 commands total. No database migration needed — v2 reads the same SQLite tables as v1, so existing history keeps working.

- `/health` — server health score 0–100, grade A–F, 5 components (activity volume, active ratio, growth, channel diversity, engagement) with improvement tips
- `/trend` — daily sparkline, 7-day moving average, peak/quietest day, spike-day detection, linear 7-day forecast
- `/streaks` — longest and current consecutive-active-day streaks per member
- `/engagement` — reactions per message, messages/voice per active member, most engaging channels
- `/voice_top` — voice leaderboard (minutes + sessions)
- `/reactions_top` — reactions leaderboard + top emojis
- `/dead_channels` — zero/low-activity channels, including channels the bot has never seen a message in
- `/inactive` (mod) — members with no messages in the period
- `/retention` — new joiners who posted, retention %, median time to first post
- `/segments` — power (100+ msgs) / regular (20–99) / casual (1–19) / silent (0) segments
- `/dashboard_export` (mod) — JSON bundle for the web dashboard analyzer (overview, daily, members, channels, heatmap, health, trend, segments, retention, streaks)

Tests expanded in both languages (`test_activity.py`, `js/test_activity.js`) — same simulated data, same expected numbers, both print `ALL TESTS PASS`.

## v1.1 — JavaScript version (2026-12-12)

- Added a full JavaScript version in `js/` (discord.js v14, Node 22.5+, built-in `node:sqlite`) mirroring the Python bot exactly
- Root README now explains both languages; added `.gitignore`

## v1 — First release (2026-12-12)

- Standalone Discord bot tracking messages, reactions, voice time and joins/leaves in local SQLite
- Commands: `/activity`, `/top`, `/channels`, `/heatmap`, `/member`, `/activity_scan`, `/activity_report`, `/activity_export`
- Python version in the repo root, offline test with simulated data
