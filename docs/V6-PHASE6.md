# Universal Bot v6 Phase 6

Status: In development after Phases 1-5. Dashboard, setup and help code must be built and tested in Python and JavaScript before upload. Version becomes 6.0.0 only after every phase passes.

## Dashboard Export
- One export bundle for activity, health, tickets, economy, giveaways and community stats
- Export contains aggregates and configuration, never the bot token or private messages
- Dashboard upload reads the v6 bundle and keeps older exports working

## Setup Wizard
- Guided /setup flow for welcome, goodbye, tickets, starboard, AutoMod and level rewards
- Each step checks bot permissions and role hierarchy before saving
- Admin can skip a step, revisit it later, and view the full configuration
- Safe defaults stay on until an admin deliberately changes them

## Searchable Help
- /help search finds commands by name, keyword and category
- Help shows top-level commands, subcommands, buttons and menus separately
- Every listed command has a real handler; aliases are labelled as aliases
- Permission requirements are shown before a member tries a staff command

## Release Gate for 6.0.0
- All Python tests pass and all JavaScript tests pass
- Command count verified under Discord's 100 top-level cap
- README, JavaScript README and CHANGELOG updated only after code uploads verify live
- Secret scan clean and private test-server run completed
- Rollback note: v5 remains available until v6 passes the live test
