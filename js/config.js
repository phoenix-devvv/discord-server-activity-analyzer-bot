/**
 * config.js - settings for the JS Activity Analyzer Bot, loaded from .env.
 * Edit .env (copy from .env.example), not this file.
 */
require('dotenv').config();

function intEnv(name, fallback) {
  const v = parseInt(process.env[name], 10);
  return Number.isFinite(v) ? v : fallback;
}

function boolEnv(name, fallback = true) {
  const v = (process.env[name] ?? (fallback ? 'true' : 'false')).trim().toLowerCase();
  return ['1', 'true', 'yes', 'on'].includes(v);
}

function listEnv(name) {
  return (process.env[name] || '').split(',').map((x) => x.trim()).filter(Boolean);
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

  // Moderation + anti-nuke (v4, safe defaults)
  MOD_LOG_CHANNEL_NAME: process.env.MOD_LOG_CHANNEL_NAME || 'mod-log',
  MOD_LOG_CHANNEL_ID: (process.env.MOD_LOG_CHANNEL_ID || '').trim() || null,
  AUTOMOD_ENABLED: boolEnv('AUTOMOD_ENABLED', true),
  AUTOMOD_BLOCKED_WORDS: listEnv('AUTOMOD_BLOCKED_WORDS'),
  ANTI_NUKE_ENABLED: boolEnv('ANTI_NUKE_ENABLED', true),
  // alert (default, safe) | quarantine | ban — anything else becomes alert
  ANTI_NUKE_ACTION: ['alert', 'quarantine', 'ban'].includes(
    (process.env.ANTI_NUKE_ACTION || 'alert').trim().toLowerCase())
    ? (process.env.ANTI_NUKE_ACTION || 'alert').trim().toLowerCase() : 'alert',
  ANTI_NUKE_WINDOW_SECONDS: intEnv('ANTI_NUKE_WINDOW_SECONDS', 60),
  ANTI_NUKE_TRUSTED_IDS: listEnv('ANTI_NUKE_TRUSTED_IDS'),

  // Universal Bot (v5): welcome/goodbye, leveling, community.
  // Per-guild /set_welcome etc. overrides these .env defaults.
  WELCOME_CHANNEL_NAME: process.env.WELCOME_CHANNEL_NAME || 'welcome',
  GOODBYE_CHANNEL_NAME: process.env.GOODBYE_CHANNEL_NAME || 'goodbye',
  WELCOME_MESSAGE: process.env.WELCOME_MESSAGE
    || 'Welcome {user} to {server}! You are member #{member_count} 🎉',
  GOODBYE_MESSAGE: process.env.GOODBYE_MESSAGE
    || '{username} left {server}. We are now {member_count} members.',
  WELCOME_COLOR: process.env.WELCOME_COLOR || '#5865F2',
  GOODBYE_COLOR: process.env.GOODBYE_COLOR || '#99AAB5',
  WELCOME_IMAGE_URL: (process.env.WELCOME_IMAGE_URL || '').trim() || null,
  DM_WELCOME: boolEnv('DM_WELCOME', false),
  AUTOROLE_ID: (process.env.AUTOROLE_ID || '').trim() || null,
  SUGGESTIONS_CHANNEL_NAME: process.env.SUGGESTIONS_CHANNEL_NAME || 'suggestions',
  LEVELING_ENABLED: boolEnv('LEVELING_ENABLED', true),
  XP_COOLDOWN_SECONDS: intEnv('XP_COOLDOWN_SECONDS', 60),

  // Universal Bot v6 Phase 1: tickets/giveaways/roles.
  // Per-guild /ticket setup overrides these .env defaults.
  TICKET_CATEGORY_ID: (process.env.TICKET_CATEGORY_ID || '').trim() || null,
  TICKET_SUPPORT_ROLE_ID: (process.env.TICKET_SUPPORT_ROLE_ID || '').trim() || null,
  TICKET_LOG_CHANNEL_ID: (process.env.TICKET_LOG_CHANNEL_ID || '').trim() || null,
  TICKET_MAX_OPEN_PER_USER: intEnv('TICKET_MAX_OPEN_PER_USER', 3),

  // Universal Bot v6 Phase 2: economy/shop/profile
  ECONOMY_CURRENCY_NAME: process.env.ECONOMY_CURRENCY_NAME || 'Coins',
  ECONOMY_DAILY_AMOUNT: intEnv('ECONOMY_DAILY_AMOUNT', 250),
  ECONOMY_WORK_COOLDOWN_SECONDS: intEnv('ECONOMY_WORK_COOLDOWN_SECONDS', 3600),
};
