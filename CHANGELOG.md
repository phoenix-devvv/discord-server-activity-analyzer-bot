# Changelog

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
