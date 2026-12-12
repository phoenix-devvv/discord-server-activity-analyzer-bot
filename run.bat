@echo off
cd /d %~dp0
if not exist venv (
  python -m venv venv
)
call venv\Scripts\activate.bat
pip install -q -r requirements.txt
if not exist .env (
  copy .env.example .env
  echo Created .env from .env.example - edit it and add your DISCORD_TOKEN, then run again.
  pause
  exit /b 1
)
python bot.py
pause
