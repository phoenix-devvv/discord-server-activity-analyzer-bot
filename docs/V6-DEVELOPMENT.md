# Universal Bot v6 Development

Status: In development. v5 is the current live version (62 commands, Python + JavaScript).

## Rules
- Mirror every feature in Python and JavaScript.
- Stay under Discord's 100 top-level slash-command cap by using subcommand groups.
- Count top-level commands, subcommands, buttons and menus separately and honestly.
- Test both languages after each phase. No secrets in the repo.
- Safe defaults: moderation and anti-nuke actions stay alert-first unless an admin enables more.

## Phase 1 - Tickets, Giveaways, Roles
- Tickets: open, close, claim, add, remove, list, per-guild setup.
- Giveaways: create, enter, end, reroll, list, real winner selection.
- Roles: button/reaction role setup, list, remove, with permission checks.

## Phase 2 - Economy, Shop, Profile
- Balance, daily, work, shop, inventory, profile, achievements.

## Phase 3 - Community
- Starboard, birthdays, temporary voice channels, invite tracker.

## Phase 4 - Games and Fun
- Expanded games and fun commands with real handlers and tests.

## Phase 5 - Utility, AutoMod, Level Rewards
- Utility expansion, AutoMod configuration, level reward roles.

## Phase 6 - Dashboard, Setup, Help
- Dashboard export upgrade, setup wizard, searchable help.
- Version becomes 6.0.0 only after all phases pass tests in both languages.

## Live test still needed
- Bot token and server ID stay out of GitHub and chat.
- Test on a private test server first, especially tickets, roles, moderation, lockdown and anti-nuke.
