/**
 * v6_phase3.js - starboard, birthdays, temp voice, invites (v6 Phase 3).
 * Mirrors v6_phase3.py exactly. No discord.js import here.
 */
const { DatabaseSync } = require('node:sqlite');

const DEFAULT_STAR_THRESHOLD = 3;
const DEFAULT_STAR_EMOJI = '⭐';
const DEFAULT_TEMPVOICE_NAME = "{user}'s channel";
const MAX_TEMPVOICE_LIMIT = 99;
const DAYS_IN_MONTH = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
const MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December'];

function validateStarThreshold(value) {
  const v = Number(value);
  if (!Number.isInteger(v) || v < 1 || v > 50) {
    throw new Error('Star threshold must be between 1 and 50');
  }
  return v;
}

function starboardAction(starCount, threshold, alreadyPosted) {
  const t = validateStarThreshold(threshold);
  if (Number(starCount) >= t) return alreadyPosted ? 'update' : 'post';
  return alreadyPosted ? 'delete' : 'none';
}

function validateBirthday(month, day, year = null) {
  const m = Number(month);
  const d = Number(day);
  const y = year ? Number(year) : null;
  if (!Number.isInteger(m) || !Number.isInteger(d) || (y !== null && !Number.isInteger(y))) {
    throw new Error('Birthday month/day/year must be whole numbers');
  }
  if (m < 1 || m > 12) throw new Error('Birthday month must be 1-12');
  if (d < 1 || d > DAYS_IN_MONTH[m - 1]) {
    throw new Error(`${MONTH_NAMES[m - 1]} has at most ${DAYS_IN_MONTH[m - 1]} days`);
  }
  if (y !== null && (y < 1900 || y > new Date().getUTCFullYear())) {
    throw new Error('Birthday year looks wrong');
  }
  return { month: m, day: d, year: y };
}

function celebrationMs(month, day, year) {
  let d = day;
  if (month === 2 && day === 29) {
    const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
    if (!leap) d = 28;
  }
  return Date.UTC(year, month - 1, d);
}

function parseToday(today) {
  if (!today) {
    const now = new Date();
    return Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  }
  if (typeof today === 'string') return Date.parse(`${today}T00:00:00Z`);
  return Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate());
}

function daysUntilBirthday(month, day, today = null) {
  const todayMs = parseToday(today);
  const year = new Date(todayMs).getUTCFullYear();
  const thisYear = celebrationMs(month, day, year);
  const target = thisYear >= todayMs ? thisYear : celebrationMs(month, day, year + 1);
  return Math.round((target - todayMs) / 86400000);
}

function isBirthdayToday(month, day, today = null) {
  return daysUntilBirthday(month, day, today) === 0;
}

function birthdayText(month, day, year = null) {
  return `${day} ${MONTH_NAMES[Number(month) - 1]}${year ? ` ${year}` : ''}`;
}

function renderTempvoiceName(template, username) {
  const name = String(template || DEFAULT_TEMPVOICE_NAME)
    .replaceAll('{user}', String(username || 'Member'))
    .replace(/\s+/g, ' ').trim().slice(0, 100);
  return name || DEFAULT_TEMPVOICE_NAME.replace('{user}', 'Member');
}

function validateVoiceLimit(value) {
  const v = Number(value);
  if (!Number.isInteger(v) || v < 0 || v > MAX_TEMPVOICE_LIMIT) {
    throw new Error('Voice limit must be 0 (unlimited) to 99');
  }
  return v;
}

function canManageTempvoice(userId, channelRow, hasManageChannels = false) {
  if (hasManageChannels) return true;
  return Boolean(channelRow) && String(channelRow.owner_id) === String(userId);
}

function findUsedInvite(before, after) {
  for (const [code, uses] of Object.entries(after || {})) {
    if (code in (before || {}) && Number(uses) > Number(before[code] || 0)) return code;
  }
  return null;
}

class V6Phase3Store {
  constructor(dbPath) {
    this.db = new DatabaseSync(dbPath);
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS starboard_config (
        guild_id TEXT PRIMARY KEY, channel_id TEXT,
        threshold INTEGER NOT NULL DEFAULT 3, emoji TEXT NOT NULL DEFAULT '⭐',
        enabled INTEGER NOT NULL DEFAULT 1);
      CREATE TABLE IF NOT EXISTS starboard_posts (
        guild_id TEXT NOT NULL, source_channel_id TEXT NOT NULL,
        source_message_id TEXT NOT NULL,
        starboard_message_id TEXT NOT NULL DEFAULT '',
        author_id TEXT NOT NULL DEFAULT '', star_count INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (guild_id, source_message_id));
      CREATE TABLE IF NOT EXISTS birthday_config (
        guild_id TEXT PRIMARY KEY, channel_id TEXT,
        enabled INTEGER NOT NULL DEFAULT 1);
      CREATE TABLE IF NOT EXISTS birthdays (
        guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
        username TEXT NOT NULL DEFAULT '', month INTEGER NOT NULL,
        day INTEGER NOT NULL, year INTEGER,
        last_announced TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (guild_id, user_id));
      CREATE TABLE IF NOT EXISTS tempvoice_config (
        guild_id TEXT PRIMARY KEY, hub_channel_id TEXT, category_id TEXT,
        name_template TEXT NOT NULL DEFAULT '{user}''s channel',
        default_limit INTEGER NOT NULL DEFAULT 0);
      CREATE TABLE IF NOT EXISTS tempvoice_channels (
        channel_id TEXT PRIMARY KEY, guild_id TEXT NOT NULL,
        owner_id TEXT NOT NULL, locked INTEGER NOT NULL DEFAULT 0,
        created_ts TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS invite_snapshot (
        guild_id TEXT NOT NULL, code TEXT NOT NULL,
        uses INTEGER NOT NULL DEFAULT 0, inviter_id TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (guild_id, code));
      CREATE TABLE IF NOT EXISTS invite_credits (
        guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
        username TEXT NOT NULL DEFAULT '', invites INTEGER NOT NULL DEFAULT 0,
        left_count INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (guild_id, user_id));
      CREATE TABLE IF NOT EXISTS member_inviter (
        guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
        inviter_id TEXT NOT NULL DEFAULT '', code TEXT NOT NULL DEFAULT '',
        joined_ts TEXT NOT NULL, left INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (guild_id, user_id));
    `);
  }

  close() { this.db.close(); }

  getStarboardConfig(guildId) {
    return this.db.prepare('SELECT * FROM starboard_config WHERE guild_id=?').get(String(guildId))
      || { guild_id: String(guildId), channel_id: null, threshold: DEFAULT_STAR_THRESHOLD, emoji: DEFAULT_STAR_EMOJI, enabled: 1 };
  }

  setStarboardConfig(guildId, { channelId, threshold, emoji, enabled } = {}) {
    const cfg = this.getStarboardConfig(guildId);
    if (channelId !== undefined && channelId !== null) cfg.channel_id = String(channelId) || null;
    if (threshold !== undefined && threshold !== null) cfg.threshold = validateStarThreshold(threshold);
    if (emoji !== undefined && emoji !== null) {
      const clean = String(emoji).trim();
      if (!clean || clean.length > 64) throw new Error('Starboard emoji cannot be empty');
      cfg.emoji = clean;
    }
    if (enabled !== undefined && enabled !== null) cfg.enabled = enabled ? 1 : 0;
    this.db.prepare(`INSERT INTO starboard_config
      (guild_id, channel_id, threshold, emoji, enabled) VALUES (?,?,?,?,?)
      ON CONFLICT(guild_id) DO UPDATE SET channel_id=excluded.channel_id,
      threshold=excluded.threshold, emoji=excluded.emoji, enabled=excluded.enabled`)
      .run(String(guildId), cfg.channel_id, cfg.threshold, cfg.emoji, cfg.enabled);
    return this.getStarboardConfig(guildId);
  }

  getStarboardPost(guildId, sourceMessageId) {
    return this.db.prepare(`SELECT * FROM starboard_posts
      WHERE guild_id=? AND source_message_id=?`)
      .get(String(guildId), String(sourceMessageId)) || null;
  }

  recordStarboardPost({ guildId, sourceChannelId, sourceMessageId, starboardMessageId, authorId, starCount }) {
    this.db.prepare(`INSERT INTO starboard_posts
      (guild_id, source_channel_id, source_message_id, starboard_message_id, author_id, star_count)
      VALUES (?,?,?,?,?,?) ON CONFLICT(guild_id, source_message_id) DO UPDATE SET
      starboard_message_id=excluded.starboard_message_id, star_count=excluded.star_count`)
      .run(String(guildId), String(sourceChannelId), String(sourceMessageId),
        String(starboardMessageId), String(authorId), Number(starCount));
    return this.getStarboardPost(guildId, sourceMessageId);
  }

  updateStarCount(guildId, sourceMessageId, starCount) {
    this.db.prepare(`UPDATE starboard_posts SET star_count=?
      WHERE guild_id=? AND source_message_id=?`)
      .run(Number(starCount), String(guildId), String(sourceMessageId));
  }

  deleteStarboardPost(guildId, sourceMessageId) {
    return this.db.prepare(`DELETE FROM starboard_posts
      WHERE guild_id=? AND source_message_id=?`)
      .run(String(guildId), String(sourceMessageId)).changes > 0;
  }

  topStarred(guildId, limit = 10) {
    return this.db.prepare(`SELECT * FROM starboard_posts WHERE guild_id=?
      ORDER BY star_count DESC LIMIT ?`).all(String(guildId), Number(limit));
  }

  getBirthdayConfig(guildId) {
    return this.db.prepare('SELECT * FROM birthday_config WHERE guild_id=?').get(String(guildId))
      || { guild_id: String(guildId), channel_id: null, enabled: 1 };
  }

  setBirthdayConfig(guildId, { channelId, enabled } = {}) {
    const cfg = this.getBirthdayConfig(guildId);
    if (channelId !== undefined && channelId !== null) cfg.channel_id = String(channelId) || null;
    if (enabled !== undefined && enabled !== null) cfg.enabled = enabled ? 1 : 0;
    this.db.prepare(`INSERT INTO birthday_config (guild_id, channel_id, enabled)
      VALUES (?,?,?) ON CONFLICT(guild_id) DO UPDATE SET
      channel_id=excluded.channel_id, enabled=excluded.enabled`)
      .run(String(guildId), cfg.channel_id, cfg.enabled);
    return this.getBirthdayConfig(guildId);
  }

  setBirthday(guildId, userId, { month, day, year = null, username = '' }) {
    const v = validateBirthday(month, day, year);
    this.db.prepare(`INSERT INTO birthdays
      (guild_id, user_id, username, month, day, year) VALUES (?,?,?,?,?,?)
      ON CONFLICT(guild_id, user_id) DO UPDATE SET username=excluded.username,
      month=excluded.month, day=excluded.day, year=excluded.year`)
      .run(String(guildId), String(userId), username || '', v.month, v.day, v.year);
    return this.getBirthday(guildId, userId);
  }

  getBirthday(guildId, userId) {
    return this.db.prepare('SELECT * FROM birthdays WHERE guild_id=? AND user_id=?')
      .get(String(guildId), String(userId)) || null;
  }

  removeBirthday(guildId, userId) {
    return this.db.prepare('DELETE FROM birthdays WHERE guild_id=? AND user_id=?')
      .run(String(guildId), String(userId)).changes > 0;
  }

  listBirthdays(guildId, today = null, limit = 50) {
    return this.db.prepare('SELECT * FROM birthdays WHERE guild_id=?')
      .all(String(guildId))
      .map((row) => ({ ...row, days_until: daysUntilBirthday(row.month, row.day, today) }))
      .sort((a, b) => a.days_until - b.days_until || String(a.username).localeCompare(String(b.username)))
      .slice(0, Number(limit));
  }

  birthdaysToday(today = null) {
    const todayMs = parseToday(today);
    const iso = new Date(todayMs).toISOString().slice(0, 10);
    return this.db.prepare('SELECT * FROM birthdays').all()
      .filter((r) => isBirthdayToday(r.month, r.day, iso) && r.last_announced !== iso);
  }

  markBirthdayAnnounced(guildId, userId, today = null) {
    const iso = typeof today === 'string' ? today
      : new Date(parseToday(today)).toISOString().slice(0, 10);
    this.db.prepare(`UPDATE birthdays SET last_announced=?
      WHERE guild_id=? AND user_id=?`).run(iso, String(guildId), String(userId));
  }

  getTempvoiceConfig(guildId) {
    return this.db.prepare('SELECT * FROM tempvoice_config WHERE guild_id=?').get(String(guildId))
      || { guild_id: String(guildId), hub_channel_id: null, category_id: null, name_template: DEFAULT_TEMPVOICE_NAME, default_limit: 0 };
  }

  setTempvoiceConfig(guildId, { hubChannelId, categoryId, nameTemplate, defaultLimit } = {}) {
    const cfg = this.getTempvoiceConfig(guildId);
    if (hubChannelId !== undefined && hubChannelId !== null) cfg.hub_channel_id = String(hubChannelId) || null;
    if (categoryId !== undefined && categoryId !== null) cfg.category_id = String(categoryId) || null;
    if (nameTemplate !== undefined && nameTemplate !== null) {
      const template = String(nameTemplate).trim();
      if (!template || template.length > 100) throw new Error('Name template must be 1-100 characters');
      cfg.name_template = template;
    }
    if (defaultLimit !== undefined && defaultLimit !== null) cfg.default_limit = validateVoiceLimit(defaultLimit);
    this.db.prepare(`INSERT INTO tempvoice_config
      (guild_id, hub_channel_id, category_id, name_template, default_limit)
      VALUES (?,?,?,?,?) ON CONFLICT(guild_id) DO UPDATE SET
      hub_channel_id=excluded.hub_channel_id, category_id=excluded.category_id,
      name_template=excluded.name_template, default_limit=excluded.default_limit`)
      .run(String(guildId), cfg.hub_channel_id, cfg.category_id, cfg.name_template, cfg.default_limit);
    return this.getTempvoiceConfig(guildId);
  }

  registerTempvoice(channelId, guildId, ownerId) {
    this.db.prepare(`INSERT OR REPLACE INTO tempvoice_channels
      (channel_id, guild_id, owner_id, locked, created_ts) VALUES (?,?,?,?,?)`)
      .run(String(channelId), String(guildId), String(ownerId), 0, new Date().toISOString());
    return this.getTempvoice(channelId);
  }

  getTempvoice(channelId) {
    return this.db.prepare('SELECT * FROM tempvoice_channels WHERE channel_id=?')
      .get(String(channelId)) || null;
  }

  setTempvoiceOwner(channelId, ownerId) {
    this.db.prepare('UPDATE tempvoice_channels SET owner_id=? WHERE channel_id=?')
      .run(String(ownerId), String(channelId));
    return this.getTempvoice(channelId);
  }

  setTempvoiceLocked(channelId, locked) {
    this.db.prepare('UPDATE tempvoice_channels SET locked=? WHERE channel_id=?')
      .run(locked ? 1 : 0, String(channelId));
    return this.getTempvoice(channelId);
  }

  removeTempvoice(channelId) {
    return this.db.prepare('DELETE FROM tempvoice_channels WHERE channel_id=?')
      .run(String(channelId)).changes > 0;
  }

  listTempvoice(guildId) {
    return this.db.prepare('SELECT * FROM tempvoice_channels WHERE guild_id=?').all(String(guildId));
  }

  replaceInviteSnapshot(guildId, invites) {
    this.db.prepare('DELETE FROM invite_snapshot WHERE guild_id=?').run(String(guildId));
    for (const inv of invites || []) {
      this.db.prepare(`INSERT OR REPLACE INTO invite_snapshot
        (guild_id, code, uses, inviter_id) VALUES (?,?,?,?)`)
        .run(String(guildId), String(inv.code), Number(inv.uses || 0), String(inv.inviter_id || ''));
    }
  }

  getInviteSnapshot(guildId) {
    const out = {};
    for (const row of this.db.prepare('SELECT * FROM invite_snapshot WHERE guild_id=?').all(String(guildId))) {
      out[row.code] = row;
    }
    return out;
  }

  creditInvite({ guildId, inviterId, inviterName = '', memberId = '', code = '' }) {
    if (inviterId) {
      this.db.prepare(`INSERT INTO invite_credits
        (guild_id, user_id, username, invites) VALUES (?,?,?,1)
        ON CONFLICT(guild_id, user_id) DO UPDATE SET
        invites=invites+1, username=excluded.username`)
        .run(String(guildId), String(inviterId), inviterName || '');
    }
    if (memberId) {
      this.db.prepare(`INSERT OR REPLACE INTO member_inviter
        (guild_id, user_id, inviter_id, code, joined_ts, left)
        VALUES (?,?,?,?,?,0)`)
        .run(String(guildId), String(memberId), String(inviterId || ''),
          String(code || ''), new Date().toISOString());
    }
    return inviterId ? this.getInviteStats(guildId, inviterId).invites : 0;
  }

  recordMemberLeft(guildId, userId) {
    const row = this.db.prepare(`SELECT * FROM member_inviter
      WHERE guild_id=? AND user_id=?`).get(String(guildId), String(userId)) || null;
    if (!row || row.left) return null;
    this.db.prepare(`UPDATE member_inviter SET left=1
      WHERE guild_id=? AND user_id=?`).run(String(guildId), String(userId));
    if (row.inviter_id) {
      this.db.prepare(`UPDATE invite_credits SET left_count=left_count+1
        WHERE guild_id=? AND user_id=?`).run(String(guildId), row.inviter_id);
    }
    return row;
  }

  getInviteStats(guildId, userId) {
    const row = this.db.prepare(`SELECT * FROM invite_credits
      WHERE guild_id=? AND user_id=?`).get(String(guildId), String(userId))
      || { guild_id: String(guildId), user_id: String(userId), username: '', invites: 0, left_count: 0 };
    row.net = row.invites - row.left_count;
    const invitedBy = this.db.prepare(`SELECT * FROM member_inviter
      WHERE guild_id=? AND user_id=?`).get(String(guildId), String(userId));
    row.invited_by = invitedBy ? invitedBy.inviter_id : '';
    return row;
  }

  inviteLeaderboard(guildId, limit = 10) {
    return this.db.prepare(`SELECT *, (invites - left_count) AS net
      FROM invite_credits WHERE guild_id=?
      ORDER BY net DESC, invites DESC LIMIT ?`).all(String(guildId), Number(limit));
  }

  resetInvites(guildId, userId = null) {
    if (userId) {
      return this.db.prepare(`DELETE FROM invite_credits
        WHERE guild_id=? AND user_id=?`).run(String(guildId), String(userId)).changes;
    }
    return this.db.prepare('DELETE FROM invite_credits WHERE guild_id=?').run(String(guildId)).changes;
  }
}

module.exports = {
  DEFAULT_STAR_THRESHOLD, DEFAULT_STAR_EMOJI, DEFAULT_TEMPVOICE_NAME,
  MAX_TEMPVOICE_LIMIT, MONTH_NAMES, validateStarThreshold, starboardAction,
  validateBirthday, daysUntilBirthday, isBirthdayToday, birthdayText,
  renderTempvoiceName, validateVoiceLimit, canManageTempvoice,
  findUsedInvite, V6Phase3Store,
};
