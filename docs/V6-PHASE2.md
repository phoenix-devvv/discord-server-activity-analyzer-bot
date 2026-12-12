# Universal Bot v6 Phase 2

Status: In development after Phase 1. Economy code must be built and tested in Python and JavaScript before upload.

## Economy
- Subcommand group: /eco
- Balance, daily reward, work, transfer, leaderboard
- Per-guild balances in SQLite, cooldowns stored server-side
- No negative balances, no self-transfer farming, transfer limits
- Every balance change is recorded so disputes can be checked

## Shop and Inventory
- Shop list, buy, inventory, use item where an item has a real effect
- Admins configure items and prices per guild
- Buying checks balance and stock before deducting coins
- Failed purchases never deduct coins

## Profile and Achievements
- Profile card with level, XP, balance, rank and achievements
- Achievements unlock from real tracked activity, not manual claims
- Privacy-safe: profile shows only server activity the bot already tracks

## Anti-abuse rules
- Cooldowns cannot be bypassed by restarting the bot
- Daily and work rewards are capped per guild configuration
- Admin coin adjustments require administrator permission and are logged

## Test gate
- Python and JavaScript economy tests pass with identical balances
- Transfer, insufficient-balance, cooldown and shop-purchase cases are tested
- Existing Phase 1 and v5 tests still pass
- Secret scan clean, no token or server ID in GitHub
