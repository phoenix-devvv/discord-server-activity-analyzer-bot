/**
 * v6_phase5.js - utility tools, AutoMod config, level rewards (v6 Phase 5).
 * Mirrors v6_phase5.py exactly. Calculator is a safe parser (no eval).
 */
const { DatabaseSync } = require('node:sqlite');

const MAX_TODOS_PER_USER = 50;
const MAX_TODO_TEXT = 200;
const MAX_BLOCKED_WORDS = 200;
const MAX_REWARD_LEVEL = 1000;
const DEFAULT_AUTOMOD = {
  enabled: 1, spam_limit: 5, spam_window_seconds: 5, mention_limit: 5,
  caps_percent: 70, caps_min_length: 20, block_invites: 1,
  blocked_words: [], exempt_role_id: null,
};

function tokenize(expression) {
  const text = String(expression || '');
  if (text.length > 200) throw new Error('Expression is too long (max 200 chars)');
  const tokens = [];
  let pos = 0;
  while (pos < text.length) {
    if (/\s/.test(text[pos])) { pos++; continue; }
    const rest = text.slice(pos);
    const num = rest.match(/^\d+(?:\.\d+)?/);
    if (num) {
      tokens.push({ type: 'num', value: Number(num[0]) });
      pos += num[0].length;
    } else if ('+-*/%()'.includes(text[pos])) {
      tokens.push({ type: text[pos], value: text[pos] });
      pos++;
    } else {
      throw new Error(`Invalid character: '${text[pos]}'`);
    }
  }
  tokens.push({ type: 'end', value: null });
  return tokens;
}

function calculate(expression) {
  const tokens = tokenize(expression);
  let pos = 0;
  const peek = () => tokens[pos].type;
  const next = () => tokens[pos++];

  function parseExpr() {
    let value = parseTerm();
    while (peek() === '+' || peek() === '-') {
      const op = next().type;
      const rhs = parseTerm();
      value = op === '+' ? value + rhs : value - rhs;
    }
    return value;
  }
  function parseTerm() {
    let value = parseFactor();
    while (['*', '/', '%'].includes(peek())) {
      const op = next().type;
      const rhs = parseFactor();
      if (op === '*') value *= rhs;
      else if (rhs === 0) throw new Error('Division by zero');
      else if (op === '/') value /= rhs;
      else value %= rhs;
    }
    return value;
  }
  function parseFactor() {
    if (peek() === '-') { next(); return -parseFactor(); }
    if (peek() === '+') { next(); return parseFactor(); }
    if (peek() === '(') {
      next();
      const value = parseExpr();
      if (peek() !== ')') throw new Error('Missing closing parenthesis');
      next();
      return value;
    }
    if (peek() === 'num') return next().value;
    throw new Error('Expected a number');
  }

  const value = parseExpr();
  if (peek() !== 'end') throw new Error('Unexpected extra input in expression');
  if (Math.abs(value) > 1e15) throw new Error('Result is too large');
  return Number.isInteger(value) ? value : Math.round(value * 1e10) / 1e10;
}

function parseTimestamp(value) {
  const text = String(value || '').trim();
  if (!text) throw new Error('Give a Unix timestamp or ISO date');
  if (/^-?\d+$/.test(text)) {
    let number = Number(text);
    if (Math.abs(number) >= 1e12) number = Math.trunc(number / 1000);
    return number;
  }
  const ms = Date.parse(text.endsWith('Z') || /[+-]\d{2}:?\d{2}$/.test(text)
    ? text : `${text}Z`);
  if (Number.isNaN(ms)) {
    throw new Error('Use a Unix timestamp or ISO date like 2026-12-25 or 2026-12-25T18:00:00Z');
  }
  return Math.trunc(ms / 1000);
}

function discordTimestampFormats(epoch) {
  const value = Math.trunc(Number(epoch));
  return {
    epoch: value,
    relative: `<t:${value}:R>`, short: `<t:${value}:f>`,
    long: `<t:${value}:F>`, date: `<t:${value}:D>`, time: `<t:${value}:T>`,
  };
}

function colorInfo(value) {
  const match = String(value || '').trim().match(/^(?:#|0x)?([0-9a-fA-F]{6})$/);
  if (!match) throw new Error('Colour must be a hex value like #5865F2');
  const hex = match[1].toUpperCase();
  const r = parseInt(hex.slice(0, 2), 16);
  const g = parseInt(hex.slice(2, 4), 16);
  const b = parseInt(hex.slice(4, 6), 16);
  const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  return {
    hex: `#${hex}`, int: parseInt(hex, 16), r, g, b,
    rgb: `rgb(${r}, ${g}, ${b})`,
    luminance: Math.round(luminance * 1000) / 1000,
    text_on_it: luminance > 0.6 ? '#000000' : '#FFFFFF',
  };
}

function chooseOption(options, index = null, rng = null) {
  const opts = (options || []).map((o) => String(o).trim()).filter(Boolean);
  if (opts.length < 2) throw new Error('Give at least 2 options separated by commas');
  if (opts.length > 20) throw new Error('At most 20 options');
  const idx = index === null || index === undefined
    ? Math.floor((rng || Math.random)() * opts.length) : Math.trunc(Number(index));
  return opts[((idx % opts.length) + opts.length) % opts.length];
}

function validateAutomodSettings(settings) {
  const ranges = {
    spam_limit: [2, 50], spam_window_seconds: [1, 60],
    mention_limit: [1, 50], caps_percent: [10, 100], caps_min_length: [1, 500],
  };
  const out = {};
  for (const [key, [low, high]] of Object.entries(ranges)) {
    if (settings[key] !== undefined && settings[key] !== null) {
      const value = Number(settings[key]);
      if (!Number.isInteger(value)) throw new Error(`${key} must be a whole number`);
      if (value < low || value > high) throw new Error(`${key} must be ${low}-${high}`);
      out[key] = value;
    }
  }
  for (const key of ['enabled', 'block_invites']) {
    if (settings[key] !== undefined && settings[key] !== null) out[key] = settings[key] ? 1 : 0;
  }
  return out;
}

function cleanBlockedWord(word) {
  const text = String(word || '').trim().toLowerCase();
  if (!text || text.length > 100) throw new Error('Blocked word must be 1-100 characters');
  return text;
}

function validateRewardLevel(level) {
  const value = Number(level);
  if (!Number.isInteger(value)) throw new Error('Level must be a whole number');
  if (value < 1 || value > MAX_REWARD_LEVEL) throw new Error(`Level must be 1-${MAX_REWARD_LEVEL}`);
  return value;
}

class V6Phase5Store {
  constructor(dbPath) {
    this.db = new DatabaseSync(dbPath);
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS automod_config (
        guild_id TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 1,
        spam_limit INTEGER NOT NULL DEFAULT 5,
        spam_window_seconds INTEGER NOT NULL DEFAULT 5,
        mention_limit INTEGER NOT NULL DEFAULT 5,
        caps_percent INTEGER NOT NULL DEFAULT 70,
        caps_min_length INTEGER NOT NULL DEFAULT 20,
        block_invites INTEGER NOT NULL DEFAULT 1,
        blocked_words TEXT NOT NULL DEFAULT '[]', exempt_role_id TEXT);
      CREATE TABLE IF NOT EXISTS level_rewards (
        guild_id TEXT NOT NULL, level INTEGER NOT NULL, role_id TEXT NOT NULL,
        PRIMARY KEY (guild_id, level));
      CREATE TABLE IF NOT EXISTS todos (
        id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL,
        user_id TEXT NOT NULL, text TEXT NOT NULL,
        done INTEGER NOT NULL DEFAULT 0, created_ts TEXT NOT NULL);
      CREATE INDEX IF NOT EXISTS idx_todos_user ON todos (guild_id, user_id, done);
    `);
  }

  close() { this.db.close(); }

  getAutomodConfig(guildId) {
    const row = this.db.prepare('SELECT * FROM automod_config WHERE guild_id=?')
      .get(String(guildId)) || null;
    if (!row) {
      return { ...DEFAULT_AUTOMOD, blocked_words: [], guild_id: String(guildId), configured: false };
    }
    try { row.blocked_words = JSON.parse(row.blocked_words || '[]'); }
    catch { row.blocked_words = []; }
    row.configured = true;
    return row;
  }

  saveAutomod(cfg) {
    this.db.prepare(`INSERT INTO automod_config
      (guild_id, enabled, spam_limit, spam_window_seconds, mention_limit,
       caps_percent, caps_min_length, block_invites, blocked_words, exempt_role_id)
      VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(guild_id) DO UPDATE SET
      enabled=excluded.enabled, spam_limit=excluded.spam_limit,
      spam_window_seconds=excluded.spam_window_seconds,
      mention_limit=excluded.mention_limit, caps_percent=excluded.caps_percent,
      caps_min_length=excluded.caps_min_length,
      block_invites=excluded.block_invites,
      blocked_words=excluded.blocked_words,
      exempt_role_id=excluded.exempt_role_id`)
      .run(cfg.guild_id, cfg.enabled, cfg.spam_limit, cfg.spam_window_seconds,
        cfg.mention_limit, cfg.caps_percent, cfg.caps_min_length,
        cfg.block_invites, JSON.stringify(cfg.blocked_words), cfg.exempt_role_id);
    return this.getAutomodConfig(cfg.guild_id);
  }

  setAutomodConfig(guildId, settings = {}) {
    const cfg = this.getAutomodConfig(guildId);
    Object.assign(cfg, validateAutomodSettings(settings));
    if (settings.exempt_role_id !== undefined && settings.exempt_role_id !== null) {
      cfg.exempt_role_id = String(settings.exempt_role_id) || null;
    }
    return this.saveAutomod(cfg);
  }

  addBlockedWord(guildId, word) {
    const clean = cleanBlockedWord(word);
    const cfg = this.getAutomodConfig(guildId);
    if (cfg.blocked_words.includes(clean)) throw new Error('That word is already blocked');
    if (cfg.blocked_words.length >= MAX_BLOCKED_WORDS) {
      throw new Error(`Blocked list is full (${MAX_BLOCKED_WORDS})`);
    }
    cfg.blocked_words = [...cfg.blocked_words, clean].sort();
    return this.saveAutomod(cfg);
  }

  removeBlockedWord(guildId, word) {
    const clean = cleanBlockedWord(word);
    const cfg = this.getAutomodConfig(guildId);
    if (!cfg.blocked_words.includes(clean)) throw new Error('That word is not on the blocked list');
    cfg.blocked_words = cfg.blocked_words.filter((w) => w !== clean);
    return this.saveAutomod(cfg);
  }

  automodCheckConfig(guildId) {
    const cfg = this.getAutomodConfig(guildId);
    return {
      enabled: Boolean(cfg.enabled),
      spamLimit: cfg.spam_limit,
      spamWindowSeconds: cfg.spam_window_seconds,
      mentionLimit: cfg.mention_limit,
      capsRatio: cfg.caps_percent / 100,
      capsMinLength: cfg.caps_min_length,
      blockInvites: Boolean(cfg.block_invites),
      blockedWords: [...cfg.blocked_words],
      exemptRoleId: cfg.exempt_role_id,
      configured: cfg.configured,
    };
  }

  setLevelReward(guildId, level, roleId) {
    const value = validateRewardLevel(level);
    this.db.prepare(`INSERT INTO level_rewards (guild_id, level, role_id)
      VALUES (?,?,?) ON CONFLICT(guild_id, level) DO UPDATE SET role_id=excluded.role_id`)
      .run(String(guildId), value, String(roleId));
    return this.listLevelRewards(guildId);
  }

  removeLevelReward(guildId, level) {
    const value = validateRewardLevel(level);
    const changes = this.db.prepare('DELETE FROM level_rewards WHERE guild_id=? AND level=?')
      .run(String(guildId), value).changes;
    if (!changes) throw new Error(`No reward set for level ${value}`);
    return true;
  }

  listLevelRewards(guildId) {
    return this.db.prepare(`SELECT * FROM level_rewards WHERE guild_id=?
      ORDER BY level`).all(String(guildId));
  }

  rewardsUpTo(guildId, level) {
    return this.db.prepare(`SELECT * FROM level_rewards
      WHERE guild_id=? AND level <= ? ORDER BY level`)
      .all(String(guildId), Number(level));
  }

  addTodo(guildId, userId, text) {
    const clean = String(text || '').trim();
    if (!clean || clean.length > MAX_TODO_TEXT) {
      throw new Error(`Todo must be 1-${MAX_TODO_TEXT} characters`);
    }
    const count = this.db.prepare(`SELECT COUNT(*) c FROM todos
      WHERE guild_id=? AND user_id=? AND done=0`)
      .get(String(guildId), String(userId)).c;
    if (count >= MAX_TODOS_PER_USER) {
      throw new Error(`You have ${MAX_TODOS_PER_USER} open todos - finish some`);
    }
    const info = this.db.prepare(`INSERT INTO todos
      (guild_id, user_id, text, created_ts) VALUES (?,?,?,?)`)
      .run(String(guildId), String(userId), clean, new Date().toISOString());
    return this.db.prepare('SELECT * FROM todos WHERE id=?')
      .get(Number(info.lastInsertRowid));
  }

  listTodos(guildId, userId, includeDone = false) {
    return this.db.prepare(`SELECT * FROM todos WHERE guild_id=? AND user_id=?${includeDone ? '' : ' AND done=0'} ORDER BY done, id`)
      .all(String(guildId), String(userId));
  }

  completeTodo(guildId, userId, todoId) {
    const changes = this.db.prepare(`UPDATE todos SET done=1
      WHERE id=? AND guild_id=? AND user_id=? AND done=0`)
      .run(Number(todoId), String(guildId), String(userId)).changes;
    if (!changes) throw new Error('Open todo not found with that ID');
    return true;
  }

  removeTodo(guildId, userId, todoId) {
    const changes = this.db.prepare(`DELETE FROM todos
      WHERE id=? AND guild_id=? AND user_id=?`)
      .run(Number(todoId), String(guildId), String(userId)).changes;
    if (!changes) throw new Error('Todo not found with that ID');
    return true;
  }
}

module.exports = {
  MAX_TODOS_PER_USER, MAX_TODO_TEXT, MAX_BLOCKED_WORDS, MAX_REWARD_LEVEL,
  DEFAULT_AUTOMOD, calculate, parseTimestamp, discordTimestampFormats,
  colorInfo, chooseOption, validateAutomodSettings, cleanBlockedWord,
  validateRewardLevel, V6Phase5Store,
};
