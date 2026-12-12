#!/bin/bash
set -e
cd "$(dirname "$0")"
if [ ! -d node_modules ]; then
  npm install
fi
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example - edit it and add your DISCORD_TOKEN, then run again."
  exit 1
fi
node bot.js
