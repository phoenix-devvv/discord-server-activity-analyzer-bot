@echo off
cd /d %~dp0
if not exist node_modules (
  npm install
)
if not exist .env (
  copy .env.example .env
  echo Created .env from .env.example - edit it and add your DISCORD_TOKEN, then run again.
  pause
  exit /b 1
)
node bot.js
pause
