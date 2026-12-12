/**
 * config.js - settings for the JS Activity Analyzer Bot, loaded from .env.
 * Edit .env (copy from .env.example), not this file.
 */
require('dotenv').config();

function intEnv(name, fallback) {
  const v = parseInt(process.env[name], 10);
  return Number.isFinite(v) ? v : fallback;
}

module.exports = {
  // Required: paste your bot token in .env. Never share it or commit .env.
  DISCORD_TOKEN: process.env.DISCORD_TOKEN || '',

  // Optional: your server ID, for faster slash-command sync.
  GUILD_ID: (process.env.GUILD_ID || '').trim() || null,

  DB_PATH: process.env.DB_PATH || 'server_activity.db',
  DEFAULT_DAYS: intEnv('DEFAULT_DAYS', 30),
  REPORT_CHANNEL_NAME: process.env.REPORT_CHANNEL_NAME || 'general',
  REPORT_CHANNEL_ID: (process.env.REPORT_CHANNEL_ID || '').trim() || null,
  LEADERBOARD_SIZE: intEnv('LEADERBOARD_SIZE', 10),
};
