/**
 * activity.js - SQLite activity tracker for the JS Activity Analyzer Bot.
 * Mirrors activity.py exactly: same tables, same events, same aggregation,
 * so the Python and JS bots produce the same numbers from the same data.
 *
 * Uses Node's built-in node:sqlite (Node 22.5+ / 24), so there is no
 * native dependency to compile. All timestamps are UTC ISO strings.
 */
const { DatabaseSync } = require('node:sqlite');

function nowIso() {
  return new Date().toISOString();
}

function daysAgoIso(days) {
  return new Date(Date.now() - days * 24 * 60 * 60 * 1000).toISOString();
}

function parseIso(value) {
  return new Date(value);
}

class ActivityStore {
  constructor(dbPath) {
    this.db = new DatabaseSync(dbPath);
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id TEXT NOT NULL,
        channel_id TEXT NOT NULL,
        channel_name TEXT NOT NULL DEFAULT '',
        user_id TEXT NOT NULL,
        username TEXT NOT NULL DEFAULT '',
        ts TEXT NOT NULL,
        has_attachment INTEGER NOT NULL DEFAULT 0
      );
      CREATE INDEX IF NOT EXISTS idx_messages_guild_ts ON messages (guild_id, ts);
      CREATE INDEX IF NOT EXISTS idx_messages_guild_user ON messages (guild_id, user_id);

      CREATE TABLE IF NOT EXISTS reactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id TEXT NOT NULL,
        channel_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        username TEXT NOT NULL DEFAULT '',
        emoji TEXT NOT NULL DEFAULT '',
        ts TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_reactions_guild_ts ON reactions (guild_id, ts);

      CREATE TABLE IF NOT EXISTS voice_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id TEXT NOT NULL,
        channel_id TEXT NOT NULL,
        channel_name TEXT NOT NULL DEFAULT '',
        user_id TEXT NOT NULL,
        username TEXT NOT NULL DEFAULT '',
        joined_at TEXT NOT NULL,
        left_at TEXT,
        minutes REAL NOT NULL DEFAULT 0
      );
      CREATE INDEX IF NOT EXISTS idx_voice_guild_joined ON voice_sessions (guild_id, joined_at);

      CREATE TABLE IF NOT EXISTS member_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        username TEXT NOT NULL DEFAULT '',
        kind TEXT NOT NULL,
        ts TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_member_events_guild_ts ON member_events (guild_id, ts);
    `);
  }

  close() { this.db.close(); }

  // ---------- logging ----------

  logMessage({ guildId, channelId, channelName, userId, username, ts, hasAttachment = false }) {
    this.db.prepare(
      `INSERT INTO messages (guild_id, channel_id, channel_name, user_id, username, ts, has_attachment)
       VALUES (?, ?, ?, ?, ?, ?, ?)`
    ).run(String(guildId), String(channelId), channelName || '', String(userId),
      username || '', ts || nowIso(), hasAttachment ? 1 : 0);
  }

  logReaction({ guildId, channelId, userId, username, emoji = '', ts }) {
    this.db.prepare(
      `INSERT INTO reactions (guild_id, channel_id, user_id, username, emoji, ts)
       VALUES (?, ?, ?, ?, ?, ?)`
    ).run(String(guildId), String(channelId), String(userId), username || '', emoji || '', ts || nowIso());
  }

  logVoiceJoin({ guildId, channelId, channelName, userId, username, ts }) {
    this.db.prepare(
      `INSERT INTO voice_sessions (guild_id, channel_id, channel_name, user_id, username, joined_at)
       VALUES (?, ?, ?, ?, ?, ?)`
    ).run(String(guildId), String(channelId), channelName || '', String(userId), username || '', ts || nowIso());
  }

  logVoiceLeave(guildId, userId, ts) {
    const left = ts || nowIso();
    const row = this.db.prepare(
      `SELECT id, joined_at FROM voice_sessions
       WHERE guild_id = ? AND user_id = ? AND left_at IS NULL
       ORDER BY joined_at DESC LIMIT 1`
    ).get(String(guildId), String(userId));
    if (!row) return 0;
    const minutes = Math.max(0, (parseIso(left) - parseIso(row.joined_at)) / 60000);
    this.db.prepare(
      `UPDATE voice_sessions SET left_at = ?, minutes = ? WHERE id = ?`
    ).run(left, Math.round(minutes * 100) / 100, row.id);
    return 1;
  }

  logMemberEvent(guildId, userId, username, kind, ts) {
    if (kind !== 'join' && kind !== 'leave') throw new Error(`bad kind: ${kind}`);
    this.db.prepare(
      `INSERT INTO member_events (guild_id, user_id, username, kind, ts) VALUES (?, ?, ?, ?, ?)`
    ).run(String(guildId), String(userId), username || '', kind, ts || nowIso());
  }

  // ---------- aggregation ----------

  getOverview(guildId, days) {
    const g = String(guildId);
    const since = daysAgoIso(days);
    const prevSince = daysAgoIso(days * 2);

    const count = (table, start, end) => {
      const row = end
        ? this.db.prepare(`SELECT COUNT(*) c FROM ${table} WHERE guild_id = ? AND ts >= ? AND ts < ?`).get(g, start, end)
        : this.db.prepare(`SELECT COUNT(*) c FROM ${table} WHERE guild_id = ? AND ts >= ?`).get(g, start);
      return row.c;
    };
    const voiceMinutes = (start, end) => {
      const row = end
        ? this.db.prepare(`SELECT COALESCE(SUM(minutes), 0) m FROM voice_sessions WHERE guild_id = ? AND joined_at >= ? AND joined_at < ?`).get(g, start, end)
        : this.db.prepare(`SELECT COALESCE(SUM(minutes), 0) m FROM voice_sessions WHERE guild_id = ? AND joined_at >= ?`).get(g, start);
      return Math.round(row.m * 10) / 10;
    };

    const messages = count('messages', since);
    const prevMessages = count('messages', prevSince, since);
    const active = this.db.prepare(
      `SELECT COUNT(DISTINCT user_id) c FROM messages WHERE guild_id = ? AND ts >= ?`
    ).get(g, since).c;
    const reactions = count('reactions', since);
    const voice = voiceMinutes(since);
    const joins = this.db.prepare(
      `SELECT COUNT(*) c FROM member_events WHERE guild_id = ? AND kind = 'join' AND ts >= ?`
    ).get(g, since).c;
    const leaves = this.db.prepare(
      `SELECT COUNT(*) c FROM member_events WHERE guild_id = ? AND kind = 'leave' AND ts >= ?`
    ).get(g, since).c;

    const topChannel = this.db.prepare(
      `SELECT channel_name, COUNT(*) c FROM messages WHERE guild_id = ? AND ts >= ?
       GROUP BY channel_name ORDER BY c DESC LIMIT 1`
    ).get(g, since);
    const topMember = this.db.prepare(
      `SELECT username, COUNT(*) c FROM messages WHERE guild_id = ? AND ts >= ?
       GROUP BY user_id ORDER BY c DESC LIMIT 1`
    ).get(g, since);

    const daily = {};
    for (const row of this.db.prepare(
      `SELECT ts FROM messages WHERE guild_id = ? AND ts >= ?`).all(g, since)) {
      const day = parseIso(row.ts).toISOString().slice(0, 10);
      daily[day] = (daily[day] || 0) + 1;
    }
    const sortedDaily = Object.fromEntries(Object.entries(daily).sort());

    return {
      days,
      messages,
      prevMessages,
      messagesDeltaPct: prevMessages ? Math.round(((messages - prevMessages) / prevMessages) * 1000) / 10 : null,
      activeMembers: active,
      reactions,
      voiceMinutes: voice,
      joins,
      leaves,
      netGrowth: joins - leaves,
      topChannel: topChannel ? [topChannel.channel_name, topChannel.c] : [null, 0],
      topMember: topMember ? [topMember.username, topMember.c] : [null, 0],
      daily: sortedDaily,
    };
  }

  getTopMembers(guildId, days, limit = 10) {
    const g = String(guildId);
    const since = daysAgoIso(days);
    const rows = this.db.prepare(
      `SELECT user_id, username, COUNT(*) c FROM messages
       WHERE guild_id = ? AND ts >= ? GROUP BY user_id ORDER BY c DESC LIMIT ?`
    ).all(g, since, limit);
    const total = this.db.prepare(
      `SELECT COUNT(*) c FROM messages WHERE guild_id = ? AND ts >= ?`
    ).get(g, since).c;
    return rows.map((r) => ({
      userId: r.user_id, username: r.username, messages: r.c,
      sharePct: total ? Math.round((r.c / total) * 1000) / 10 : 0,
    }));
  }

  getTopChannels(guildId, days, limit = 10) {
    const g = String(guildId);
    const since = daysAgoIso(days);
    const rows = this.db.prepare(
      `SELECT channel_id, channel_name, COUNT(*) c FROM messages
       WHERE guild_id = ? AND ts >= ? GROUP BY channel_id ORDER BY c DESC LIMIT ?`
    ).all(g, since, limit);
    const total = this.db.prepare(
      `SELECT COUNT(*) c FROM messages WHERE guild_id = ? AND ts >= ?`
    ).get(g, since).c;
    return rows.map((r) => ({
      channelId: r.channel_id, channelName: r.channel_name || 'unknown', messages: r.c,
      sharePct: total ? Math.round((r.c / total) * 1000) / 10 : 0,
    }));
  }

  getHeatmap(guildId, days) {
    const g = String(guildId);
    const since = daysAgoIso(days);
    const hours = Array(24).fill(0);
    const weekdays = { Mon: 0, Tue: 0, Wed: 0, Thu: 0, Fri: 0, Sat: 0, Sun: 0 };
    const names = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
    for (const row of this.db.prepare(
      `SELECT ts FROM messages WHERE guild_id = ? AND ts >= ?`).all(g, since)) {
      const dt = parseIso(row.ts);
      hours[dt.getUTCHours()] += 1;
      weekdays[names[dt.getUTCDay()]] += 1;
    }
    let peakHour = null;
    let peakCount = 0;
    hours.forEach((c, h) => { if (c > peakCount) { peakCount = c; peakHour = h; } });
    return {
      days,
      hours: Object.fromEntries(hours.map((c, h) => [h, c])),
      weekdays,
      peakHour,
      peakHourCount: peakCount,
      total: hours.reduce((a, b) => a + b, 0),
    };
  }

  getMemberStats(guildId, userId, days) {
    const g = String(guildId);
    const u = String(userId);
    const since = daysAgoIso(days);
    const messages = this.db.prepare(
      `SELECT COUNT(*) c FROM messages WHERE guild_id = ? AND user_id = ? AND ts >= ?`
    ).get(g, u, since).c;
    const reactionsGiven = this.db.prepare(
      `SELECT COUNT(*) c FROM reactions WHERE guild_id = ? AND user_id = ? AND ts >= ?`
    ).get(g, u, since).c;
    const voice = this.db.prepare(
      `SELECT COALESCE(SUM(minutes), 0) m FROM voice_sessions WHERE guild_id = ? AND user_id = ? AND joined_at >= ?`
    ).get(g, u, since).m;
    const ranked = this.db.prepare(
      `SELECT user_id, COUNT(*) c FROM messages WHERE guild_id = ? AND ts >= ? GROUP BY user_id ORDER BY c DESC`
    ).all(g, since);
    const rank = ranked.findIndex((r) => r.user_id === u) + 1 || null;
    const fav = this.db.prepare(
      `SELECT channel_name, COUNT(*) c FROM messages WHERE guild_id = ? AND user_id = ? AND ts >= ?
       GROUP BY channel_name ORDER BY c DESC LIMIT 1`
    ).get(g, u, since);
    return {
      days, messages, reactionsGiven,
      voiceMinutes: Math.round(voice * 10) / 10,
      rank: rank || null,
      totalRanked: ranked.length,
      favouriteChannel: fav ? [fav.channel_name, fav.c] : [null, 0],
    };
  }

  exportRows(guildId, days) {
    const g = String(guildId);
    const since = daysAgoIso(days);
    return this.db.prepare(
      `SELECT substr(ts, 1, 10) AS day, COUNT(*) AS messages,
              COUNT(DISTINCT user_id) AS active_members
       FROM messages WHERE guild_id = ? AND ts >= ? GROUP BY day ORDER BY day`
    ).all(g, since);
  }
}

module.exports = { ActivityStore };
