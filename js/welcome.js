/**
 * welcome.js - welcome/goodbye embeds + per-guild settings (v5).
 * Mirrors welcome.py exactly: same table, templates and embed data.
 * No discord.js import here; bot.js renders the plain object.
 * Per-guild settings (/set_welcome etc.) override .env defaults.
 * Setting a value to null/'' clears the override.
 */
const { DatabaseSync } = require('node:sqlite');

const DEFAULT_WELCOME_MESSAGE = 'Welcome {user} to {server}! You are member #{member_count} 🎉';
const DEFAULT_GOODBYE_MESSAGE = '{username} left {server}. We are now {member_count} members.';
const DEFAULT_WELCOME_COLOR = 0x5865f2; // blurple
const DEFAULT_GOODBYE_COLOR = 0x99aab5; // grey

const SETTING_KEYS = [
  'welcome_channel_id', 'goodbye_channel_id', 'welcome_message',
  'goodbye_message', 'welcome_color', 'goodbye_color',
  'welcome_image_url', 'dm_welcome', 'autorole_id',
  'suggestions_channel_id', 'levelup_channel_id',
];

const COLOR_RE = /^(?:#|0x)?([0-9a-fA-F]{6})$/;

function parseColor(value, fallback = DEFAULT_WELCOME_COLOR) {
  if (Number.isInteger(value)) return value >= 0 && value <= 0xffffff ? value : fallback;
  if (value === null || value === undefined) return fallback;
  const match = COLOR_RE.exec(String(value).trim());
  return match ? parseInt(match[1], 16) : fallback;
}

function isValidColor(value) {
  if (Number.isInteger(value)) return value >= 0 && value <= 0xffffff;
  return Boolean(value && COLOR_RE.test(String(value).trim()));
}

function ordinal(n) {
  const num = Math.trunc(Number(n));
  let suffix = 'th';
  if (!(num % 100 >= 10 && num % 100 <= 20)) {
    suffix = { 1: 'st', 2: 'nd', 3: 'rd' }[num % 10] || 'th';
  }
  return `${num.toLocaleString('en-US')}${suffix}`;
}

/** Replace {user} {username} {server} {member_count}; unknown
 *  placeholders are left exactly as written. */
function renderTemplate(template, context = {}) {
  return String(template || '').replace(/\{([a-z_]+)\}/g, (whole, key) => (
    key in context && context[key] !== null && context[key] !== undefined
      ? String(context[key]) : whole
  ));
}

function toDate(value) {
  if (value === null || value === undefined) return null;
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value;
  if (typeof value === 'number') return new Date(value * 1000); // epoch seconds
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

function formatDuration(seconds) {
  const s = Math.max(0, Math.trunc(Number(seconds) || 0));
  for (const [unit, size] of [['year', 365 * 86400], ['month', 30 * 86400],
    ['day', 86400], ['hour', 3600], ['minute', 60]]) {
    if (s >= size) {
      const n = Math.floor(s / size);
      return `${n} ${unit}${n !== 1 ? 's' : ''}`;
    }
  }
  return `${s} second${s !== 1 ? 's' : ''}`;
}

function fmtCount(memberCount) {
  return memberCount === null || memberCount === undefined
    ? '?' : Number(memberCount).toLocaleString('en-US');
}

function templateContext({ username, userMention, serverName, memberCount }) {
  return {
    user: userMention || username,
    username,
    server: serverName,
    member_count: fmtCount(memberCount),
  };
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function buildWelcomeEmbedData({
  username, serverName, memberCount, userMention, avatarUrl,
  accountCreatedAt, joinedAt, messageTemplate, color, imageUrl, now,
} = {}) {
  const nowDate = toDate(now) || new Date();
  const fields = [{
    name: '👥 Member',
    value: memberCount !== null && memberCount !== undefined
      ? `You are the **${ordinal(memberCount)}** member` : 'Welcome!',
    inline: true,
  }];
  const created = toDate(accountCreatedAt);
  if (created) {
    fields.push({
      name: '📅 Account age',
      value: formatDuration((nowDate - created) / 1000),
      inline: true,
    });
  }
  const joined = toDate(joinedAt);
  if (joined) {
    fields.push({
      name: '🕐 Joined',
      value: `${String(joined.getUTCDate()).padStart(2, '0')} ${MONTHS[joined.getUTCMonth()]} ${joined.getUTCFullYear()}`,
      inline: true,
    });
  }
  return {
    title: `👋 Welcome, ${username}!`,
    description: renderTemplate(messageTemplate || DEFAULT_WELCOME_MESSAGE,
      templateContext({ username, userMention, serverName, memberCount })),
    color: parseColor(color, DEFAULT_WELCOME_COLOR),
    thumbnailUrl: avatarUrl || null,
    imageUrl: imageUrl || null,
    fields,
    footer: memberCount !== null && memberCount !== undefined
      ? `${serverName} • Member #${fmtCount(memberCount)}` : String(serverName),
  };
}

function buildGoodbyeEmbedData({
  username, serverName, memberCount, userMention, avatarUrl,
  joinedAt, messageTemplate, color, now,
} = {}) {
  const nowDate = toDate(now) || new Date();
  const fields = [{
    name: '👥 Members now',
    value: memberCount !== null && memberCount !== undefined
      ? `**${fmtCount(memberCount)}**` : '—',
    inline: true,
  }];
  const joined = toDate(joinedAt);
  if (joined) {
    fields.push({
      name: '🕐 Time in server',
      value: formatDuration((nowDate - joined) / 1000),
      inline: true,
    });
  }
  return {
    title: `👋 Goodbye, ${username}`,
    description: renderTemplate(messageTemplate || DEFAULT_GOODBYE_MESSAGE,
      templateContext({ username, userMention, serverName, memberCount })),
    color: parseColor(color, DEFAULT_GOODBYE_COLOR),
    thumbnailUrl: avatarUrl || null,
    imageUrl: null,
    fields,
    footer: memberCount !== null && memberCount !== undefined
      ? `${serverName} • ${fmtCount(memberCount)} members` : String(serverName),
  };
}

class GuildSettingsStore {
  constructor(dbPath) {
    this.db = new DatabaseSync(dbPath);
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS guild_settings (
        guild_id TEXT NOT NULL,
        key TEXT NOT NULL,
        value TEXT NOT NULL,
        PRIMARY KEY (guild_id, key)
      );
    `);
  }

  static checkKey(key) {
    if (!SETTING_KEYS.includes(key)) throw new Error(`Unknown guild setting: ${key}`);
  }

  getSetting(guildId, key, fallback = null) {
    GuildSettingsStore.checkKey(key);
    const row = this.db.prepare(
      'SELECT value FROM guild_settings WHERE guild_id=? AND key=?',
    ).get(String(guildId), key);
    return row ? row.value : fallback;
  }

  setSetting(guildId, key, value) {
    GuildSettingsStore.checkKey(key);
    if (value === null || value === undefined || String(value) === '') {
      this.db.prepare('DELETE FROM guild_settings WHERE guild_id=? AND key=?')
        .run(String(guildId), key);
      return null;
    }
    this.db.prepare(
      'INSERT OR REPLACE INTO guild_settings (guild_id, key, value) VALUES (?,?,?)',
    ).run(String(guildId), key, String(value));
    return String(value);
  }

  getAll(guildId, defaults = {}) {
    const merged = { ...defaults };
    const rows = this.db.prepare(
      'SELECT key, value FROM guild_settings WHERE guild_id=?',
    ).all(String(guildId));
    for (const row of rows) {
      if (SETTING_KEYS.includes(row.key)) merged[row.key] = row.value;
    }
    return merged;
  }
}

module.exports = {
  DEFAULT_WELCOME_MESSAGE, DEFAULT_GOODBYE_MESSAGE,
  DEFAULT_WELCOME_COLOR, DEFAULT_GOODBYE_COLOR, SETTING_KEYS,
  parseColor, isValidColor, ordinal, renderTemplate, formatDuration,
  buildWelcomeEmbedData, buildGoodbyeEmbedData, GuildSettingsStore,
};
