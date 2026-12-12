# UI Design System — v3 Redesign

The v2 UI was not enough. v3 fixes both surfaces: the web dashboard and the bot in Discord.

## Dashboard
- Dark Discord theme: deep charcoal/navy, blurple/violet gradient accent, glassy cards, soft borders, rounded corners
- Top bar with server identity, period pills (7/14/30/90 days), dataset switcher, Upload and Export actions
- KPI cards: large numbers, delta chips, sparklines, icons
- Trend chart: smooth gradient area chart, metric tabs, hover tooltips, peak annotation
- Health score: circular gauge 0-100 with grade and 5 component bars
- Heatmap: colour-scale weekday x hour grid with legend
- Leaderboard/channels: rank badges, avatar initials, share progress bars, instant search/sort
- Segments donut, insight cards (peak day, top channel, prime time, retention, forecast)
- Phone width: no overflow, no clipped text, charts resize

## Bot in Discord
- Every command is a rich embed: consistent author, footer, timestamp, colour
- /activity, /health, /trend: tappable 7/14/30/90 day buttons that update in place
- List commands: ranked rows, medals, progress bars, pagination
- /help: grouped command list (Overview, People, Channels, Advanced, Mod only)
- 20 commands total, identical in Python (repo root) and JavaScript (js/)

## Rules
- Same numbers in Python and JS, same SQLite data, no database migration
- No token or secret in any file
- Tests must pass in both languages before upload
