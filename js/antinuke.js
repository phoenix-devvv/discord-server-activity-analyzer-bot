/**
 * antinuke.js - anti-nuke tracker + pure threshold evaluation (v4).
 * Mirrors antinuke.py exactly: same tables, thresholds and results.
 *
 * Safety: default action mode is "alert" (red alert embed + log only,
 * NEVER auto-ban). "quarantine"/"ban" only if ANTI_NUKE_ACTION is
 * explicitly set in .env. Owner + whitelisted actors never trigger.
 * Unknown actor (no audit-log match) = alert only, punish nobody.
 */
const { DatabaseSync } = require('node:sqlite');

const DEFAULT_THRESHOLDS = {
  channel_delete: 3,
  channel_create: 5,
  role_delete: 3,
  role_create: 5,
  ban: 5,
  kick: 5,
  webhook_create: 3,
  permission_change: 5,
};
const KINDS = Object.keys(DEFAULT_THRESHOLDS);
const ACTION_MODES = ['alert', 'quarantine', 'ban'];

function normalizeActionMode(value) {
  const mode = String(value || 'alert').trim().toLowerCase();
  return ACTION_MODES.includes(mode) ? mode : 'alert';
}

class AntiNukeStore {
  constructor(dbPath) {
    this.db = new DatabaseSync(dbPath);
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS antinuke_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id TEXT NOT NULL,
        actor_id TEXT NOT NULL DEFAULT '',
        actor_name TEXT NOT NULL DEFAULT '',
        kind TEXT NOT NULL,
        target_id TEXT NOT NULL DEFAULT '',
        target_name TEXT NOT NULL DEFAULT '',
        triggered INTEGER NOT NULL DEFAULT 0,
        ts TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_antinuke_guild_actor_kind
        ON antinuke_events (guild_id, actor_id, kind, ts);

      CREATE TABLE IF NOT EXISTS antinuke_whitelist (
        guild_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        username TEXT NOT NULL DEFAULT '',
        added_by TEXT NOT NULL DEFAULT '',
        ts TEXT NOT NULL,
        PRIMARY KEY (guild_id, user_id)
      );
    `);
  }

  close() { this.db.close(); }

  whitelistAdd(guildId, userId, username = '', addedBy = '', ts) {
    this.db.prepare(
      `INSERT OR REPLACE INTO antinuke_whitelist (guild_id, user_id, username, added_by, ts)
       VALUES (?, ?, ?, ?, ?)`
    ).run(String(guildId), String(userId), username || '', String(addedBy),
      ts || new Date().toISOString());
    return true;
  }

  whitelistRemove(guildId, userId) {
    const info = this.db.prepare(
      `DELETE FROM antinuke_whitelist WHERE guild_id = ? AND user_id = ?`
    ).run(String(guildId), String(userId));
    return Number(info.changes) > 0;
  }

  whitelistList(guildId) {
    return this.db.prepare(
      `SELECT * FROM antinuke_whitelist WHERE guild_id = ? ORDER BY ts`
    ).all(String(guildId));
  }

  isWhitelisted(guildId, userId, extraTrustedIds) {
    if (extraTrustedIds && extraTrustedIds.map(String).includes(String(userId))) return true;
    return !!this.db.prepare(
      `SELECT 1 AS x FROM antinuke_whitelist WHERE guild_id = ? AND user_id = ?`
    ).get(String(guildId), String(userId));
  }

  countRecent(guildId, actorId, kind, windowSeconds = 60, nowMs) {
    const since = new Date((nowMs ?? Date.now()) - windowSeconds * 1000).toISOString();
    return this.db.prepare(
      `SELECT COUNT(*) AS c FROM antinuke_events
       WHERE guild_id = ? AND actor_id = ? AND kind = ? AND ts >= ?`
    ).get(String(guildId), String(actorId), kind, since).c;
  }

  recordEvent({ guildId, actorId, kind, targetId = '', targetName = '', actorName = '', ts,
    thresholds, windowSeconds = 60, ownerId, extraTrustedIds }) {
    if (!KINDS.includes(kind)) throw new Error(`unknown anti-nuke kind: ${kind}`);
    const limits = { ...DEFAULT_THRESHOLDS, ...(thresholds || {}) };
    const threshold = limits[kind];
    const whenMs = ts ? Date.parse(ts) : Date.now();
    const exempt = !!((ownerId && String(actorId) === String(ownerId))
      || this.isWhitelisted(guildId, actorId, extraTrustedIds));
    const count = this.countRecent(guildId, actorId, kind, windowSeconds, whenMs) + 1;
    const triggered = !exempt && count >= threshold;
    this.db.prepare(
      `INSERT INTO antinuke_events (guild_id, actor_id, actor_name, kind, target_id, target_name, triggered, ts)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?)`
    ).run(String(guildId), String(actorId), actorName || '', kind,
      String(targetId), targetName || '', triggered ? 1 : 0,
      new Date(whenMs).toISOString());
    const reason = exempt
      ? 'exempt (owner or whitelisted)'
      : triggered
        ? `${count} x ${kind} in ${windowSeconds}s (threshold ${threshold})`
        : `${count}/${threshold} x ${kind} in ${windowSeconds}s`;
    return { triggered, count, threshold, kind, exempt, reason };
  }

  evaluate({ guildId, actorId, kind, thresholds, windowSeconds = 60, whitelist, ownerId, nowMs }) {
    if (!KINDS.includes(kind)) throw new Error(`unknown anti-nuke kind: ${kind}`);
    const limits = { ...DEFAULT_THRESHOLDS, ...(thresholds || {}) };
    const threshold = limits[kind];
    const exempt = !!((ownerId && String(actorId) === String(ownerId))
      || this.isWhitelisted(guildId, actorId, whitelist));
    const count = this.countRecent(guildId, actorId, kind, windowSeconds, nowMs) + 1;
    const triggered = !exempt && count >= threshold;
    return {
      triggered, count, threshold, kind, exempt,
      reason: exempt ? 'exempt (owner or whitelisted)'
        : `${count} x ${kind} in ${windowSeconds}s (threshold ${threshold})`,
    };
  }

  recentEvents(guildId, limit = 10) {
    return this.db.prepare(
      `SELECT * FROM antinuke_events WHERE guild_id = ? ORDER BY ts DESC, id DESC LIMIT ?`
    ).all(String(guildId), limit);
  }
}

module.exports = { AntiNukeStore, DEFAULT_THRESHOLDS, KINDS, ACTION_MODES, normalizeActionMode };
