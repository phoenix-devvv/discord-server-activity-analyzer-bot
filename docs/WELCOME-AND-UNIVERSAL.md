# Welcome, Goodbye and Universal Bot — v5

One bot for any server. Python in the repo root, JavaScript in js/, same commands and data.

## Modules
- Activity analytics — /activity, /health, /trend, /top, heatmap, segments, retention
- Moderation + AutoMod — warn, kick, ban, timeout, purge, slowmode, lock, modlog
- Anti-nuke — thresholds, whitelist, lockdown, alert-only safe default
- Welcome / Goodbye — rich embeds, auto-role, optional DM welcome
- Leveling — XP with cooldown, /rank, /levels_top, level-up embeds
- Utility — /ping, /serverinfo, /userinfo, /avatar, /botinfo
- Community — /poll with vote buttons, /suggest, /afk, /remind
- Fun — /eightball, /coinflip, /roll

## Welcome embed
When a member joins, the bot posts a rich embed: avatar, welcome message, member number, account age and join date.
Default message: Welcome {user} to {server}! You are member #{member_count}

Placeholders: {user} {username} {server} {member_count}

Setup:
1. Create a #welcome channel
2. Run /set_welcome and pick the channel, message, colour and optional banner image
3. Run /welcome_test to preview your own welcome embed
4. Optional: /autorole to give every new member a role automatically

## Goodbye embed
When a member leaves, the bot posts a goodbye embed: avatar, username, time in the server and the new member count.
Setup: create #goodbye, run /set_goodbye, preview with /goodbye_test

Per-server settings are saved in SQLite, so the same bot works differently in every server. Environment variables in .env are only defaults.

## Permissions
Server Members intent for join/leave events. Manage Roles for auto-role (bot role must be above the auto-role). Manage Server to change welcome/goodbye settings.
