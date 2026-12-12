/**
 * moderation.js - moderation store + pure AutoMod checks (v4).
 * Mirrors moderation.py exactly: same tables, same violations,
 * same escalation thresholds. No discord.js import here.
 */
const { DatabaseSync } = require('node:sqlite');

// Escalation thresholds (warning count -> suggested action):
//   0-1 warn only, 2 timeout 10m, 3 timeout 60m, 4 kick, 5+ ban.
// The bot only auto-applies timeouts; kick/ban are surfaced to mods.
const ESCALATION = [
  [5, 'ban'],
  [4, 'kick'],
  [3, 'timeout_60m'],
  [2, 'timeout_10m'],
  [0, 'warn'],
];

const INVITE_RE = /(discord\.gg\/|discord(?:app)?\.com\/invite\/)/i;
const MENTION_RE = /<@!?\d+>|@everyone|@here/g;

function escalationFor(warningCount) {
  for (const [threshold, action] of ESCALATION) {
    if (warningCount >= threshold) return action;
  }
  return 'warn';
}

/**
 * Pure AutoMod check. Returns violations:
 * [{kind:'spam'|'invite'|'mention_spam'|'caps'|'blocked_word', detail}]
 * recentTimestamps: epoch seconds including this message.
 */
function checkMessage(content, recentTimestamps, config) {
  const cfg = config || {};
  const text = content || '';
  const violations = [];

  const spamLimit = cfg.spamLimit ?? 5;
  const spamWindow = cfg.spamWindowSeconds ?? 5;
  if (recentTimestamps && recentTimestamps.length) {
    const ts = [...recentTimestamps].sort((a, b) => a - b);
    if (ts.length > spamLimit && ts[ts.length - 1] - ts[ts.length - spamLimit - 1] <= spamWindow) {
      violations.push({ kind: 'spam', detail: `${ts.length} messages in ${spamWindow}s (limit ${spamLimit})` });
    }
  }

  if ((cfg.blockInvites ?? true) && INVITE_RE.test(text)) {
    violations.push({ kind: 'invite', detail: 'Discord invite link' });
  }

  const mentionLimit = cfg.mentionLimit ?? 5;
  const mentions = (text.match(MENTION_RE) || []).length;
  if (mentions > mentionLimit) {
    violations.push({ kind: 'mention_spam', detail: `${mentions} mentions (limit ${mentionLimit})` });
  }

  const capsRatio = cfg.capsRatio ?? 0.7;
  const capsMin = cfg.capsMinLength ?? 20;
  const letters = [...text].filter((c) => /[a-zA-Z]/.test(c));
  if (text.length > capsMin && letters.length) {
    const upper = letters.filter((c) => c === c.toUpperCase()).length;
    if (upper / letters.length > capsRatio) {
      violations.push({ kind: 'caps', detail: `${Math.round((upper / letters.length) * 100)}% caps` });
    }
  }

  const lowered = text.toLowerCase();
  for (const word of cfg.blockedWords || []) {
    const w = String(word).trim().toLowerCase();
    if (w && lowered.includes(w)) violations.push({ kind: 'blocked_word', detail: w });
  }

  return violations;
}

class ModerationStore {
  constructor(dbPath) {
    this.db = new DatabaseSync(dbPath);
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS warnings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        username TEXT NOT NULL DEFAULT '',
        moderator_id TEXT NOT NULL DEFAULT '',
        moderator_name TEXT NOT NULL DEFAULT '',
        reason TEXT NOT NULL DEFAULT '',
        ts TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_warnings_guild_user ON warnings (guild_id, user_id);

      CREATE TABLE IF NOT EXISTS mod_actions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id TEXT NOT NULL,
        action TEXT NOT NULL,
        target_id TEXT NOT NULL DEFAULT '',
        target_name TEXT NOT NULL DEFAULT '',
        moderator_id TEXT NOT NULL DEFAULT '',
        moderator_name TEXT NOT NULL DEFAULT '',
        reason TEXT NOT NULL DEFAULT '',
        ts TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_mod_actions_guild_ts ON mod_actions (guild_id, ts);
    `);
  }

  close() { this.db.close(); }

  warn({ guildId, userId, username, moderatorId, moderatorName, reason = '', ts }) {
    this.db.prepare(
      `INSERT INTO warnings (guild_id, user_id, username, moderator_id, moderator_name, reason, ts)
       VALUES (?, ?, ?, ?, ?, ?, ?)`
    ).run(String(guildId), String(userId), username || '', String(moderatorId),
      moderatorName || '', reason || '', ts || new Date().toISOString());
    return this.warningCount(guildId, userId);
  }

  warningCount(guildId, userId) {
    return this.db.prepare(
      `SELECT COUNT(*) AS c FROM warnings WHERE guild_id = ? AND user_id = ?`
    ).get(String(guildId), String(userId)).c;
  }

  listWarnings(guildId, userId, limit = 20) {
    return this.db.prepare(
      `SELECT * FROM warnings WHERE guild_id = ? AND user_id = ?
       ORDER BY ts DESC, id DESC LIMIT ?`
    ).all(String(guildId), String(userId), limit);
  }

  clearWarnings(guildId, userId) {
    const info = this.db.prepare(
      `DELETE FROM warnings WHERE guild_id = ? AND user_id = ?`
    ).run(String(guildId), String(userId));
    return Number(info.changes);
  }

  logAction({ guildId, action, targetId = '', targetName = '', moderatorId = '', moderatorName = '', reason = '', ts }) {
    this.db.prepare(
      `INSERT INTO mod_actions (guild_id, action, target_id, target_name, moderator_id, moderator_name, reason, ts)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?)`
    ).run(String(guildId), action, String(targetId), targetName || '',
      String(moderatorId), moderatorName || '', reason || '', ts || new Date().toISOString());
  }

  listModActions(guildId, limit = 20) {
    return this.db.prepare(
      `SELECT * FROM mod_actions WHERE guild_id = ? ORDER BY ts DESC, id DESC LIMIT ?`
    ).all(String(guildId), limit);
  }
}

module.exports = { ModerationStore, checkMessage, escalationFor, ESCALATION };
