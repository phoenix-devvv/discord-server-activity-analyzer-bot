# Moderation and Anti-Nuke — v4

Advanced protection for the server, in both Python (repo root) and JavaScript (js/).
Same commands, same SQLite data, same safe defaults.

## Moderation commands
- /warn, /warnings, /clear_warnings — warning system with history
- /kick, /ban, /unban — with reason, permission-checked, logged
- /timeout, /untimeout — mute via Discord timeout
- /purge — bulk delete up to 100 messages
- /slowmode, /lock, /unlock — channel controls
- /modlog — recent moderation actions

Every action is logged in SQLite and posted as an embed to the mod-log channel if configured.

## AutoMod
- Spam burst detection, invite-link blocking, mention spam, caps spam, blocked words
- Violation: message deleted, warning logged, escalation to timeout at the threshold
- Mods and admins are exempt. Blocked words are empty by default — set AUTOMOD_BLOCKED_WORDS in .env

## Anti-Nuke
Protects against a rogue or compromised mod account destroying the server.

Tracked: channel delete/create, role delete/create, ban/kick bursts, webhook creation, permission changes.

Default thresholds (60 second window, configurable):
- Channel delete: 3
- Role delete: 3
- Ban: 5
- Kick: 5
- Webhook create: 3

Safe defaults:
- ANTI_NUKE_ACTION=alert — the bot alerts mods, it does NOT auto-ban anyone by default
- Server owner and whitelisted users never trigger anti-nuke
- Set ANTI_NUKE_ACTION=quarantine or ban only if you understand the risk
- If the actor cannot be identified from the audit log, the bot alerts and punishes nobody

Commands:
- /antinuke_status — enabled, action mode, thresholds, recent events
- /antinuke_whitelist_add, /antinuke_whitelist_remove, /antinuke_whitelist
- /lockdown, /unlockdown — emergency lock/unlock of all text channels (Administrator)
- /antinuke_test — simulate a trigger safely, harms nobody

## Required bot permissions
View Audit Log, Ban Members, Kick Members, Moderate Members, Manage Messages, Manage Channels, Manage Roles.
Put the bot role above the roles it must moderate, below your own admin role.

## Test safely first
Do not test ban/kick/lockdown/anti-nuke punishment on the real 800-member server first.
Use a small test server, check /antinuke_status and /antinuke_test, then enable quarantine/ban only if needed.
