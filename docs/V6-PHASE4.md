# Universal Bot v6 Phase 4

Status: In development after Phases 1-3. Games code must be built and tested in Python and JavaScript before upload.

## Games
- Subcommand group: /game
- Trivia with timed answers and score tracking
- Guess the number with hints and attempt limits
- Rock paper scissors against the bot or another member
- Tic-tac-toe with buttons and win/draw detection
- Word scramble and hangman with per-channel game state

## Fun
- Expanded eightball, coinflip and dice with rich embeds
- Random choice, rate, and would-you-rather style prompts
- Every fun command has a real handler; aliases do not count as new commands

## Fair play rules
- One active game per channel unless the game supports multiple players
- Game state expires cleanly and never blocks a channel forever
- Scores feed achievements only from completed, validated games
- No real-money gambling; economy coins stay inside the server game

## Test gate
- Python and JavaScript tests pass for win, draw, timeout and score logic
- Existing v5 and Phase 1-3 tests still pass
- Secret scan clean, private test server before main server
