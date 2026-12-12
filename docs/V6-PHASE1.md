# Universal Bot v6 Phase 1

Status: In development. Code is being built and tested in Python and JavaScript before upload. Nothing in this phase is live until the code commits and tests are verified.

## Tickets
- Subcommand group: /ticket
- Open, close, claim, add member, remove member, list
- Per-guild setup, staff role checks, private ticket channels
- Close reason and transcript/export where feasible
- Safe default: only ticket owner and configured staff can view a ticket

## Giveaways
- Subcommand group: /giveaway
- Create, enter, end, reroll, list
- Real entrant storage and winner selection, no fake winners
- Prize, winner count, end time and host shown in a rich embed
- Ended giveaways cannot be entered again

## Roles
- Subcommand group: /roles
- Button or reaction role setup, list, remove
- Permission and role-hierarchy checks before assigning any role
- Dangerous roles must never be self-assignable

## Counting rule
- Top-level slash commands, subcommands, buttons and menus are counted separately.
- The bot must stay under Discord's 100 top-level slash-command cap.

## Test gate
- Python compile and Phase 1 tests pass
- JavaScript syntax check and Phase 1 tests pass
- Existing activity, moderation, anti-nuke, welcome and universal tests still pass
- Secret scan clean: no bot token or server ID in GitHub
- Live test on a private test server before use on the main server

## Next
- Upload tested Python Phase 1 files visibly in Chrome
- Upload tested JavaScript Phase 1 files visibly in Chrome
- Update README and CHANGELOG only after both uploads verify live
