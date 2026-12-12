/**
 * universal.js - leveling, AFK, reminders, polls, fun helpers (v5).
 * Mirrors universal.py exactly: same tables, curve and results.
 * No discord.js import. Randomness is injectable for deterministic tests.
 * Level curve: level = floor(sqrt(xp / 100)) — L1 at 100 XP, L2 at
 * 400, L3 at 900, L10 at 10,000. XP/message 15-25, 60s cooldown.
 */
const { DatabaseSync } = require('node:sqlite');

const XP_MIN = 15;
const XP_MAX = 25;
const DEFAULT_XP_COOLDOWN_SECONDS = 60;

const EIGHTBALL_ANSWERS = [
  'It is certain. ✅',
  'Without a doubt. ✅',
  'Yes, definitely. ✅',
  'Most likely. 👍',
  'Signs point to yes. 👍',
  'Reply hazy, try again. 🤔',
  'Ask again later. 🤔',
  'Better not tell you now. 🤔',
  "Don't count on it. ❌",
  'My reply is no. ❌',
  'Outlook not so good. ❌',
  'Very doubtful. ❌',
];

// ---------- Level curve (pure) ----------

function levelForXp(xp) {
  return Math.floor(Math.sqrt(Math.max(0, Math.trunc(Number(xp) || 0)) / 100));
}

function xpForLevel(level) {
  const l = Math.max(0, Math.trunc(Number(level) || 0));
  return 100 * l * l;
}

function levelProgress(xp) {
  const total = Math.max(0, Math.trunc(Number(xp) || 0));
  const level = levelForXp(total);
  const currentLevelXp = xpForLevel(level);
  const nextLevelXp = xpForLevel(level + 1);
  const span = nextLevelXp - currentLevelXp;
  const intoLevel = total - currentLevelXp;
  return {
    level,
    xp: total,
    currentLevelXp,
    nextLevelXp,
    intoLevel,
    neededForNext: nextLevelXp - total,
    pct: span ? Math.round((intoLevel / span) * 1000) / 10 : 100,
  };
}

// ---------- Fun helpers (pure, deterministic when injected) ----------

function eightball(index, rng) {
  const i = index === null || index === undefined
    ? Math.floor((rng || Math.random)() * EIGHTBALL_ANSWERS.length)
    : Math.trunc(Number(index));
  return EIGHTBALL_ANSWERS[((i % EIGHTBALL_ANSWERS.length) + EIGHTBALL_ANSWERS.length)
    % EIGHTBALL_ANSWERS.length];
}

function coinflip(value, rng) {
  const v = value === null || value === undefined
    ? Math.floor((rng || Math.random)() * 2) : Math.trunc(Number(value));
  return v % 2 === 0 ? 'Heads' : 'Tails';
}

function parseDice(spec) {
  const match = /^(\d*)d(\d+)$/i.exec(String(spec || '').trim());
  if (!match) throw new Error(`Invalid dice: ${spec} (try 2d6 or d20)`);
  const count = match[1] ? parseInt(match[1], 10) : 1;
  const sides = parseInt(match[2], 10);
  if (count < 1 || count > 20) throw new Error('Dice count must be 1-20');
  if (sides < 2 || sides > 1000) throw new Error('Dice sides must be 2-1000');
  return [count, sides];
}

function rollDice(spec = '1d6', { rng, rolls } = {}) {
  const [count, sides] = parseDice(spec);
  const rand = rng || Math.random;
  const result = rolls
    ? rolls.map((r) => Math.trunc(Number(r)))
    : Array.from({ length: count }, () => 1 + Math.floor(rand() * sides));
  if (result.length !== count || result.some((r) => r < 1 || r > sides)) {
    throw new Error('Injected rolls do not match the dice spec');
  }
  return {
    spec: `${count}d${sides}`,
    count,
    sides,
    rolls: result,
    total: result.reduce((a, b) => a + b, 0),
  };
}

// ---------- Polls (pure) ----------

function createPoll(question, options) {
  let opts = (options || []).map((o) => String(o).trim()).filter(Boolean);
  if (!opts.length) opts = ['Yes', 'No'];
  if (opts.length < 2) throw new Error('A poll needs at least 2 options');
  if (opts.length > 5) throw new Error('A poll can have at most 5 options');
  return { question: String(question).trim(), options: opts, votes: {} };
}

function pollResults(poll) {
  const counts = poll.options.map(() => 0);
  for (const idx of Object.values(poll.votes)) {
    if (idx >= 0 && idx < counts.length) counts[idx] += 1;
  }
  const total = counts.reduce((a, b) => a + b, 0);
  const percentages = counts.map((c) => (total ? Math.round((c / total) * 1000) / 10 : 0));
  return { counts, total, percentages };
}

function votePoll(poll, userId, optionIndex) {
  const idx = Math.trunc(Number(optionIndex));
  if (idx < 0 || idx >= poll.options.length) throw new Error('Invalid poll option');
  poll.votes[String(userId)] = idx; // one vote per user; re-vote moves it
  return pollResults(poll);
}

class UniversalStore {
  constructor(dbPath) {
    this.db = new DatabaseSync(dbPath);
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS xp (
        guild_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        username TEXT NOT NULL DEFAULT '',
        xp INTEGER NOT NULL DEFAULT 0,
        level INTEGER NOT NULL DEFAULT 0,
        messages INTEGER NOT NULL DEFAULT 0,
        last_xp_ts REAL NOT NULL DEFAULT 0,
        PRIMARY KEY (guild_id, user_id)
      );
      CREATE INDEX IF NOT EXISTS idx_xp_guild_xp ON xp (guild_id, xp DESC);
      CREATE TABLE IF NOT EXISTS afk (
        guild_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        username TEXT NOT NULL DEFAULT '',
        reason TEXT NOT NULL DEFAULT 'AFK',
        ts TEXT NOT NULL,
        PRIMARY KEY (guild_id, user_id)
      );
      CREATE TABLE IF NOT EXISTS reminders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id TEXT NOT NULL,
        channel_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        username TEXT NOT NULL DEFAULT '',
        text TEXT NOT NULL,
        due_ts REAL NOT NULL,
        done INTEGER NOT NULL DEFAULT 0,
        created_ts TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders (done, due_ts);
    `);
  }

  // ---------- XP / leveling ----------

  addXp({
    guildId, userId, username = '', amount, now,
    cooldownSeconds = DEFAULT_XP_COOLDOWN_SECONDS, rng,
  }) {
    const ts = now === null || now === undefined ? Date.now() / 1000 : Number(now);
    const row = this.db.prepare('SELECT * FROM xp WHERE guild_id=? AND user_id=?')
      .get(String(guildId), String(userId));
    let xp = row ? row.xp : 0;
    const messages = (row ? row.messages : 0) + 1;
    let lastTs = row ? row.last_xp_ts : 0;
    const previousLevel = levelForXp(xp);
    let gained = 0;
    if (ts - lastTs >= cooldownSeconds) {
      gained = amount !== null && amount !== undefined
        ? Math.trunc(Number(amount))
        : XP_MIN + Math.floor((rng || Math.random)() * (XP_MAX - XP_MIN + 1));
      xp += gained;
      lastTs = ts;
    }
    const level = levelForXp(xp);
    this.db.prepare(
      `INSERT INTO xp (guild_id, user_id, username, xp, level, messages, last_xp_ts)
       VALUES (?,?,?,?,?,?,?)
       ON CONFLICT(guild_id, user_id) DO UPDATE SET
         username=excluded.username, xp=excluded.xp, level=excluded.level,
         messages=excluded.messages, last_xp_ts=excluded.last_xp_ts`,
    ).run(String(guildId), String(userId), username || '', xp, level, messages, lastTs);
    return {
      gained,
      xp,
      level,
      previousLevel,
      leveledUp: level > previousLevel,
      messages,
      rank: this.rankPosition(guildId, userId),
    };
  }

  rankPosition(guildId, userId) {
    const row = this.db.prepare('SELECT xp FROM xp WHERE guild_id=? AND user_id=?')
      .get(String(guildId), String(userId));
    if (!row) return null;
    const ahead = this.db.prepare(
      'SELECT COUNT(*) c FROM xp WHERE guild_id=? AND xp>?',
    ).get(String(guildId), row.xp).c;
    return ahead + 1;
  }

  getRank(guildId, userId) {
    const row = this.db.prepare('SELECT * FROM xp WHERE guild_id=? AND user_id=?')
      .get(String(guildId), String(userId));
    const total = this.db.prepare('SELECT COUNT(*) c FROM xp WHERE guild_id=?')
      .get(String(guildId)).c;
    return {
      ...levelProgress(row ? row.xp : 0),
      username: row ? row.username : '',
      messages: row ? row.messages : 0,
      rank: this.rankPosition(guildId, userId),
      totalRanked: total,
    };
  }

  topLevels(guildId, limit = 10) {
    return this.db.prepare(
      `SELECT user_id, username, xp, level, messages FROM xp
       WHERE guild_id=? ORDER BY xp DESC, messages DESC LIMIT ?`,
    ).all(String(guildId), Math.trunc(Number(limit)) || 10);
  }

  // ---------- AFK ----------

  setAfk({ guildId, userId, username = '', reason = 'AFK', ts }) {
    this.db.prepare(
      'INSERT OR REPLACE INTO afk (guild_id, user_id, username, reason, ts) VALUES (?,?,?,?,?)',
    ).run(String(guildId), String(userId), username || '',
      String(reason || 'AFK').trim() || 'AFK', ts || new Date().toISOString());
    return this.getAfk(guildId, userId);
  }

  getAfk(guildId, userId) {
    return this.db.prepare('SELECT * FROM afk WHERE guild_id=? AND user_id=?')
      .get(String(guildId), String(userId)) || null;
  }

  clearAfk(guildId, userId) {
    const info = this.db.prepare('DELETE FROM afk WHERE guild_id=? AND user_id=?')
      .run(String(guildId), String(userId));
    return info.changes > 0;
  }

  // ---------- Reminders ----------

  addReminder({
    guildId, channelId, userId, text, dueTs, username = '',
  }) {
    const info = this.db.prepare(
      `INSERT INTO reminders (guild_id, channel_id, user_id, username, text, due_ts, created_ts)
       VALUES (?,?,?,?,?,?,?)`,
    ).run(String(guildId), String(channelId), String(userId), username || '',
      String(text), Number(dueTs), new Date().toISOString());
    return Number(info.lastInsertRowid);
  }

  listDueReminders(now, limit = 50) {
    const ts = now === null || now === undefined ? Date.now() / 1000 : Number(now);
    return this.db.prepare(
      'SELECT * FROM reminders WHERE done=0 AND due_ts<=? ORDER BY due_ts LIMIT ?',
    ).all(ts, Math.trunc(Number(limit)) || 50);
  }

  markReminderDone(reminderId) {
    const info = this.db.prepare('UPDATE reminders SET done=1 WHERE id=? AND done=0')
      .run(Math.trunc(Number(reminderId)));
    return info.changes > 0;
  }

  listReminders(guildId, userId, limit = 20) {
    return this.db.prepare(
      `SELECT * FROM reminders WHERE guild_id=? AND user_id=? AND done=0
       ORDER BY due_ts LIMIT ?`,
    ).all(String(guildId), String(userId), Math.trunc(Number(limit)) || 20);
  }
}

module.exports = {
  XP_MIN, XP_MAX, DEFAULT_XP_COOLDOWN_SECONDS, EIGHTBALL_ANSWERS,
  levelForXp, xpForLevel, levelProgress,
  eightball, coinflip, parseDice, rollDice,
  createPoll, votePoll, pollResults, UniversalStore,
};
