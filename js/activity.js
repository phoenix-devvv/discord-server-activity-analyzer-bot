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

  // ---------- advanced v2 (mirrors activity.py) ----------

  dailySeries(guildId, days) {
    const since = daysAgoIso(days);
    const counts = {};
    for (const row of this.db.prepare(
      `SELECT substr(ts, 1, 10) AS day, COUNT(*) AS c FROM messages
       WHERE guild_id = ? AND ts >= ? GROUP BY day`).all(String(guildId), since)) {
      counts[row.day] = row.c;
    }
    const series = [];
    const now = Date.now();
    for (let i = days - 1; i >= 0; i--) {
      const day = new Date(now - i * 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
      series.push({ day, messages: counts[day] || 0 });
    }
    return series;
  }

  getTrend(guildId, days) {
    const series = this.dailySeries(guildId, days);
    const values = series.map((d) => d.messages);
    const n = values.length;
    const mean = n ? values.reduce((a, b) => a + b, 0) / n : 0;
    const variance = n ? values.reduce((a, v) => a + (v - mean) ** 2, 0) / n : 0;
    const sd = Math.sqrt(variance);
    const moving = values.map((_, i) => {
      const window = values.slice(Math.max(0, i - 6), i + 1);
      return Math.round((window.reduce((a, b) => a + b, 0) / window.length) * 10) / 10;
    });
    const threshold = sd ? mean + 2 * sd : mean * 1.5;
    const spikes = series.filter((d) => d.messages > threshold && d.messages > mean && d.messages >= 5);
    let slope = 0;
    let forecast7d = Math.round(mean * 7);
    if (n >= 2) {
      const xMean = (n - 1) / 2;
      const denom = values.reduce((a, _, i) => a + (i - xMean) ** 2, 0) || 1;
      slope = values.reduce((a, v, i) => a + (i - xMean) * (v - mean), 0) / denom;
      const intercept = mean - slope * xMean;
      let sum = 0;
      for (let i = 0; i < 7; i++) sum += Math.max(0, intercept + slope * (n + i));
      forecast7d = Math.round(sum);
    }
    const peak = series.reduce((a, d) => (d.messages > a.messages ? d : a), series[0] || { day: null, messages: 0 });
    const quiet = series.reduce((a, d) => (d.messages < a.messages ? d : a), series[0] || { day: null, messages: 0 });
    return {
      days, daily: series, movingAverage: moving,
      meanPerDay: Math.round(mean * 10) / 10,
      peakDay: peak, quietestDay: quiet, spikes,
      slopePerDay: Math.round(slope * 100) / 100,
      forecastNext7Days: forecast7d,
      messagesDeltaPct: this.getOverview(guildId, days).messagesDeltaPct,
    };
  }

  getHealth(guildId, days, totalMembers = null) {
    const ov = this.getOverview(guildId, days);
    const msgsPerDay = days ? ov.messages / days : 0;
    const activityPts = Math.min(20, (msgsPerDay / 100) * 20);
    let activeRatio = null;
    let activePts;
    if (totalMembers) {
      activeRatio = ov.activeMembers / totalMembers;
      activePts = Math.min(20, (activeRatio / 0.25) * 20);
    } else {
      activePts = Math.min(20, (ov.activeMembers / 50) * 20);
    }
    const growthPts = Math.max(0, Math.min(20, 10 + ov.netGrowth));
    const topShare = ov.messages ? ov.topChannel[1] / ov.messages : 1;
    const diversityPts = ov.messages ? (1 - topShare) * 20 : 0;
    const reactionsPerMsg = ov.messages ? ov.reactions / ov.messages : 0;
    const engagementPts = Math.min(20, (reactionsPerMsg / 0.5) * 20);
    const round1 = (v) => Math.round(v * 10) / 10;
    const components = {
      activity: round1(activityPts), activeRatio: round1(activePts),
      growth: round1(growthPts), diversity: round1(diversityPts),
      engagement: round1(engagementPts),
    };
    const score = Math.round(Object.values(components).reduce((a, b) => a + b, 0));
    const grade = score >= 85 ? 'A' : score >= 70 ? 'B' : score >= 55 ? 'C' : score >= 40 ? 'D' : 'F';
    const tips = [];
    if (components.activity < 10) tips.push('Activity volume is low — post prompts, events or questions daily.');
    if (components.activeRatio < 10) tips.push('Few members are active — welcome new joiners and ping roles for events.');
    if (components.growth < 10) tips.push('Net growth is flat or negative — check leaves and invite sources.');
    if (components.diversity < 10) tips.push('One channel dominates — seed topics in quieter channels.');
    if (components.engagement < 10) tips.push('Reactions per message are low — react to members and run polls/contests.');
    return {
      days, score, grade, components, tips,
      messagesPerDay: round1(msgsPerDay),
      activeRatioPct: activeRatio !== null ? round1(activeRatio * 100) : null,
      reactionsPerMessage: Math.round(reactionsPerMsg * 100) / 100,
      overview: { messages: ov.messages, activeMembers: ov.activeMembers, voiceMinutes: ov.voiceMinutes, reactions: ov.reactions, joins: ov.joins, leaves: ov.leaves, netGrowth: ov.netGrowth },
    };
  }

  getStreaks(guildId, days, limit = 10) {
    const since = daysAgoIso(days);
    const perUser = new Map();
    for (const row of this.db.prepare(
      `SELECT user_id, username, substr(ts, 1, 10) AS day FROM messages
       WHERE guild_id = ? AND ts >= ? GROUP BY user_id, day`).all(String(guildId), since)) {
      if (!perUser.has(row.user_id)) perUser.set(row.user_id, { userId: row.user_id, username: row.username, daysSet: new Set() });
      perUser.get(row.user_id).daysSet.add(row.day);
    }
    const todayMs = Date.parse(new Date().toISOString().slice(0, 10));
    const results = [];
    for (const entry of perUser.values()) {
      const sorted = [...entry.daysSet].sort();
      let longest = sorted.length ? 1 : 0;
      let run = longest;
      for (let i = 1; i < sorted.length; i++) {
        const diff = (Date.parse(sorted[i]) - Date.parse(sorted[i - 1])) / 86400000;
        run = diff === 1 ? run + 1 : 1;
        longest = Math.max(longest, run);
      }
      let current = 0;
      let cursor = todayMs;
      const iso = (ms) => new Date(ms).toISOString().slice(0, 10);
      if (!entry.daysSet.has(iso(cursor))) cursor -= 86400000;
      while (entry.daysSet.has(iso(cursor))) { current++; cursor -= 86400000; }
      results.push({ userId: entry.userId, username: entry.username, activeDays: sorted.length, longestStreak: longest, currentStreak: current });
    }
    results.sort((a, b) => b.longestStreak - a.longestStreak || b.activeDays - a.activeDays);
    return results.slice(0, limit);
  }

  getEngagement(guildId, days, totalMembers = null) {
    const ov = this.getOverview(guildId, days);
    const since = daysAgoIso(days);
    const g = String(guildId);
    const reactByChannel = {};
    for (const r of this.db.prepare(
      `SELECT channel_id, COUNT(*) AS c FROM reactions WHERE guild_id = ? AND ts >= ? GROUP BY channel_id`).all(g, since)) {
      reactByChannel[r.channel_id] = r.c;
    }
    const channels = this.db.prepare(
      `SELECT channel_id, channel_name, COUNT(*) AS c FROM messages WHERE guild_id = ? AND ts >= ? GROUP BY channel_id`).all(g, since)
      .map((r) => ({
        channelId: r.channel_id, channelName: r.channel_name || 'unknown',
        messages: r.c, reactions: reactByChannel[r.channel_id] || 0,
        reactionsPerMessage: r.c ? Math.round(((reactByChannel[r.channel_id] || 0) / r.c) * 100) / 100 : 0,
      }))
      .sort((a, b) => b.reactionsPerMessage - a.reactionsPerMessage)
      .slice(0, 10);
    const round1 = (v) => Math.round(v * 10) / 10;
    return {
      days,
      reactionsPerMessage: ov.messages ? Math.round((ov.reactions / ov.messages) * 100) / 100 : 0,
      messagesPerActiveMember: ov.activeMembers ? round1(ov.messages / ov.activeMembers) : 0,
      voiceMinutesPerActiveMember: ov.activeMembers ? round1(ov.voiceMinutes / ov.activeMembers) : 0,
      activeRatioPct: totalMembers ? round1((ov.activeMembers / totalMembers) * 100) : null,
      channels,
    };
  }

  getVoiceTop(guildId, days, limit = 10) {
    const since = daysAgoIso(days);
    return this.db.prepare(
      `SELECT user_id, username, COALESCE(SUM(minutes), 0) AS m, COUNT(*) AS sessions
       FROM voice_sessions WHERE guild_id = ? AND joined_at >= ?
       GROUP BY user_id ORDER BY m DESC LIMIT ?`).all(String(guildId), since, limit)
      .map((r) => ({ userId: r.user_id, username: r.username, voiceMinutes: Math.round(r.m * 10) / 10, sessions: r.sessions }));
  }

  getReactionsTop(guildId, days, limit = 10) {
    const since = daysAgoIso(days);
    const g = String(guildId);
    const members = this.db.prepare(
      `SELECT user_id, username, COUNT(*) AS c FROM reactions
       WHERE guild_id = ? AND ts >= ? GROUP BY user_id ORDER BY c DESC LIMIT ?`).all(g, since, limit)
      .map((r) => ({ userId: r.user_id, username: r.username, reactions: r.c }));
    const emojis = this.db.prepare(
      `SELECT emoji, COUNT(*) AS c FROM reactions
       WHERE guild_id = ? AND ts >= ? AND emoji <> '' GROUP BY emoji ORDER BY c DESC LIMIT 10`).all(g, since)
      .map((r) => ({ emoji: r.emoji, count: r.c }));
    return { members, emojis };
  }

  getDeadChannels(guildId, days, allChannels = null) {
    const top = this.getTopChannels(guildId, days, 1000);
    const byId = Object.fromEntries(top.map((c) => [c.channelId, c]));
    let dead;
    if (allChannels) {
      dead = [];
      for (const ch of allChannels) {
        const entry = byId[String(ch.id)];
        if (!entry) dead.push({ channelId: String(ch.id), channelName: ch.name || 'unknown', messages: 0, sharePct: 0 });
        else if (entry.sharePct < 2 || entry.messages <= 2) dead.push(entry);
      }
    } else {
      dead = top.filter((c) => c.sharePct < 2 || c.messages <= 2);
    }
    return dead.sort((a, b) => a.messages - b.messages);
  }

  getInactiveMembers(guildId, days, members, limit = 20) {
    const since = daysAgoIso(days);
    const activeIds = new Set(this.db.prepare(
      `SELECT DISTINCT user_id FROM messages WHERE guild_id = ? AND ts >= ?`).all(String(guildId), since).map((r) => r.user_id));
    const inactive = members.filter((m) => !activeIds.has(String(m.id)))
      .map((m) => ({ userId: String(m.id), username: m.username || '' }));
    const total = members.length;
    return {
      days, totalMembers: total,
      activeMembers: total - inactive.length,
      inactiveMembers: inactive.length,
      inactivePct: total ? Math.round((inactive.length / total) * 1000) / 10 : 0,
      sample: inactive.slice(0, limit),
    };
  }

  getRetention(guildId, days) {
    const since = daysAgoIso(days);
    const g = String(guildId);
    const joins = this.db.prepare(
      `SELECT user_id, username, ts FROM member_events
       WHERE guild_id = ? AND kind = 'join' AND ts >= ? ORDER BY ts`).all(g, since);
    let retained = 0;
    const hours = [];
    for (const join of joins) {
      const row = this.db.prepare(
        `SELECT MIN(ts) AS first_ts FROM messages WHERE guild_id = ? AND user_id = ? AND ts >= ?`
      ).get(g, join.user_id, join.ts);
      if (row && row.first_ts) {
        retained++;
        hours.push((Date.parse(row.first_ts) - Date.parse(join.ts)) / 3600000);
      }
    }
    hours.sort((a, b) => a - b);
    const median = hours.length ? hours[Math.floor(hours.length / 2)] : null;
    return {
      days, joins: joins.length, retained,
      retentionPct: joins.length ? Math.round((retained / joins.length) * 1000) / 10 : null,
      medianHoursToFirstPost: median !== null ? Math.round(median * 10) / 10 : null,
    };
  }

  getSegments(guildId, days, totalMembers = null) {
    const since = daysAgoIso(days);
    const rows = this.db.prepare(
      `SELECT user_id, COUNT(*) AS c FROM messages WHERE guild_id = ? AND ts >= ? GROUP BY user_id`
    ).all(String(guildId), since);
    const power = rows.filter((r) => r.c >= 100).length;
    const regular = rows.filter((r) => r.c >= 20 && r.c < 100).length;
    const casual = rows.filter((r) => r.c >= 1 && r.c < 20).length;
    const active = rows.length;
    const silent = totalMembers ? Math.max(0, totalMembers - active) : null;
    const total = totalMembers || active;
    const pct = (n) => (total && n !== null ? Math.round((n / total) * 1000) / 10 : null);
    return {
      days, power, regular, casual, silent, active, total,
      powerPct: pct(power), regularPct: pct(regular),
      casualPct: pct(casual), silentPct: pct(silent),
    };
  }

  getDashboardBundle(guildId, days, totalMembers = null) {
    const ov = this.getOverview(guildId, days);
    return {
      generatedAt: nowIso(),
      guildId: String(guildId),
      days,
      overview: { messages: ov.messages, prevMessages: ov.prevMessages, messagesDeltaPct: ov.messagesDeltaPct, activeMembers: ov.activeMembers, reactions: ov.reactions, voiceMinutes: ov.voiceMinutes, joins: ov.joins, leaves: ov.leaves, netGrowth: ov.netGrowth },
      daily: this.exportRows(guildId, days),
      members: this.getTopMembers(guildId, days, 100),
      channels: this.getTopChannels(guildId, days, 100),
      heatmap: this.getHeatmap(guildId, days),
      health: this.getHealth(guildId, days, totalMembers),
      trend: this.getTrend(guildId, days),
      segments: this.getSegments(guildId, days, totalMembers),
      retention: this.getRetention(guildId, days),
      streaks: this.getStreaks(guildId, days, 20),
    };
  }
}

module.exports = { ActivityStore };
