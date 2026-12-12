# Universal Bot v6 Phase 5

Status: In development after Phases 1-4. Utility, AutoMod configuration and level-reward code must be built and tested in Python and JavaScript before upload.

## Utility Expansion
- Server, user, role, channel and emoji information embeds
- Timestamp, calculator, unit conversion and text tools
- Reminder list and cancel, AFK list, suggestion status tools
- Every utility reads real Discord or stored data; no placeholder answers

## AutoMod Configuration
- Admin configures spam, invite-link, mass-mention, caps and blocked-word rules per guild
- Each rule can be enabled, disabled and set to alert, delete, timeout or warn
- Safe default remains alert-first until an admin chooses stronger action
- Whitelisted roles and channels are exempt and shown in the config view
- Every AutoMod action is written to the mod log with its reason

## Level Rewards
- Admin maps levels to reward roles
- Reward roles are granted on level-up and checked against role hierarchy
- Dangerous permissions are never granted as level rewards
- Members can view the next reward and their progress toward it

## Test gate
- Python and JavaScript tests pass for config validation, rule matching and reward mapping
- Existing v5 and Phase 1-4 tests still pass, including moderation and anti-nuke
- Secret scan clean, private test server before main server
