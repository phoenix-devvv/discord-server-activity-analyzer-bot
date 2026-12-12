/**
 * v6_phase1.js - tickets, giveaways, button/reaction roles (v6 Phase 1).
 * Mirrors v6_phase1.py exactly: same tables, limits and results.
 * No discord.js import here; bot.js owns channels/embeds/buttons.
 * Winner randomness is injectable (indices / rng) for tests.
 */
const { DatabaseSync } = require('node:sqlite');

const DEFAULT_MAX_OPEN_TICKETS = 3;
const MAX_OPEN_TICKETS_LIMIT = 10;
const MAX_TICKET_SUBJECT = 200;
const MAX_GIVEAWAY_PRIZE = 200;
const MIN_GIVEAWAY_MINUTES = 1;
const MAX_GIVEAWAY_MINUTES = 30 * 24 * 60;
const MAX_GIVEAWAY_WINNERS = 20;
const MAX_PANEL_ITEMS = 25;
const MAX_PANEL_TITLE = 100;
const MAX_PANEL_LABEL = 80;
const MAX_TRANSCRIPT_CHARS = 500000;
const TICKET_STATUSES = ['open', 'claimed', 'closed'];
const GIVEAWAY_STATUSES = ['active', 'ended', 'cancelled'];

function validateMaxOpenTickets(value) {
  const v = Number(value);
  if (!Number.isInteger(v) || v < 1 || v > MAX_OPEN_TICKETS_LIMIT) {
    throw new Error('Max open tickets must be between 1 and 10');
  }
  return v;
}

function cleanTicketSubject(subject) {
  const text = String(subject || '').trim();
  if (text.length > MAX_TICKET_SUBJECT) {
    throw new Error(`Ticket subject must be ${MAX_TICKET_SUBJECT} characters or less`);
  }
  return text;
}

function ticketChannelName(number, username) {
  let slug = String(username || 'member').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
  slug = slug.slice(0, 40).replace(/^-+|-+$/g, '') || 'member';
  return `ticket-${String(Math.trunc(Number(number))).padStart(4, '0')}-${slug}`.slice(0, 100);
}

function canOpenTicket(openCount, maxOpen) {
  return Number(openCount) < validateMaxOpenTickets(maxOpen);
}

function isTicketStaff(userId, ticket, hasManageMessages = false, hasSupportRole = false) {
  if (hasManageMessages || hasSupportRole) return true;
  return Boolean(ticket?.claimed_by) && String(ticket.claimed_by) === String(userId);
}

function canCloseTicket(userId, ticket, hasManageMessages = false, hasSupportRole = false) {
  if (!ticket || ticket.status === 'closed') return false;
  if (String(ticket.opener_id) === String(userId)) return true;
  return isTicketStaff(userId, ticket, hasManageMessages, hasSupportRole);
}

function validateGiveaway(prize, minutes, winnerCount) {
  const cleanPrize = String(prize || '').trim();
  if (!cleanPrize) throw new Error('Giveaway prize cannot be empty');
  if (cleanPrize.length > MAX_GIVEAWAY_PRIZE) {
    throw new Error(`Giveaway prize must be ${MAX_GIVEAWAY_PRIZE} characters or less`);
  }
  const mins = Number(minutes);
  const winners = Number(winnerCount);
  if (!Number.isInteger(mins) || !Number.isInteger(winners)) {
    throw new Error('Giveaway minutes and winners must be whole numbers');
  }
  if (mins < MIN_GIVEAWAY_MINUTES || mins > MAX_GIVEAWAY_MINUTES) {
    throw new Error(`Giveaway length must be ${MIN_GIVEAWAY_MINUTES}-${MAX_GIVEAWAY_MINUTES} minutes (30 days max)`);
  }
  if (winners < 1 || winners > MAX_GIVEAWAY_WINNERS) {
    throw new Error(`Giveaway winners must be between 1 and ${MAX_GIVEAWAY_WINNERS}`);
  }
  return { prize: cleanPrize, minutes: mins, winnerCount: winners };
}

function pickWinners(entries, winnerCount, { excludeIds = [], indices = null, rng = null } = {}) {
  const excluded = new Set((excludeIds || []).map(String));
  const seen = new Set();
  const eligible = [];
  for (const entry of entries || []) {
    const uid = String(entry.user_id);
    if (excluded.has(uid) || seen.has(uid)) continue;
    seen.add(uid);
    eligible.push(entry);
  }
  const count = Math.max(0, Math.min(Math.trunc(Number(winnerCount)) || 0, eligible.length));
  if (!count) return [];
  if (indices !== null && indices !== undefined) {
    const picked = [];
    const used = new Set();
    for (const raw of indices) {
      const idx = Math.trunc(Number(raw));
      if (idx < 0 || idx >= eligible.length) throw new Error('Injected winner index out of range');
      if (used.has(idx)) continue;
      used.add(idx);
      picked.push(eligible[idx]);
      if (picked.length === count) break;
    }
    return picked;
  }
  const pool = [...eligible];
  const rand = rng || Math.random;
  for (let i = pool.length - 1; i > 0; i--) {
    const j = Math.floor(rand() * (i + 1));
    [pool[i], pool[j]] = [pool[j], pool[i]];
  }
  return pool.slice(0, count);
}

function isGiveawayManager(userId, giveaway, hasManageMessages = false, hasManageGuild = false) {
  if (hasManageMessages || hasManageGuild) return true;
  return Boolean(giveaway) && String(giveaway.host_id) === String(userId);
}

function cleanPanelTitle(title) {
  const text = String(title || '').trim();
  if (!text) throw new Error('Role panel title cannot be empty');
  if (text.length > MAX_PANEL_TITLE) throw new Error(`Role panel title must be ${MAX_PANEL_TITLE} characters or less`);
  return text;
}

function cleanPanelLabel(label, fallback = '') {
  const text = String(label || '').trim() || String(fallback || '').trim();
  if (!text) throw new Error('Role button label cannot be empty');
  if (text.length > MAX_PANEL_LABEL) throw new Error(`Role button label must be ${MAX_PANEL_LABEL} characters or less`);
  return text;
}

function canAssignRole(rolePosition, botTopPosition, isEveryone = false, isManaged = false) {
  if (isEveryone) return { ok: false, reason: '@everyone cannot be a self-assignable role' };
  if (isManaged) return { ok: false, reason: 'That role is managed by an integration/bot' };
  if (botTopPosition !== null && botTopPosition !== undefined
      && Number(rolePosition) >= Number(botTopPosition)) {
    return { ok: false, reason: 'That role is at or above my highest role - move my bot role above it first' };
  }
  return { ok: true, reason: '' };
}

function formatTranscript(ticket, messages) {
  const lines = [
    `Ticket #${ticket.number} - ${ticket.subject || 'Support ticket'}`,
    `Guild: ${ticket.guild_id}  Channel: ${ticket.channel_id}`,
    `Opened by: ${ticket.opener_name} (${ticket.opener_id}) at ${ticket.created_ts}`,
    `Status: ${ticket.status}`
      + (ticket.claimed_by ? `  Claimed by: ${ticket.claimed_by}` : '')
      + (ticket.closed_ts ? `  Closed by: ${ticket.closed_by} at ${ticket.closed_ts}` : ''),
    '-'.repeat(60),
  ];
  for (const msg of messages || []) {
    let content = String(msg.content || '').trim();
    if (msg.attachments) content = `${content} [attachments: ${msg.attachments}]`.trim();
    lines.push(`[${msg.ts || ''}] ${msg.author || ''}: ${content}`);
  }
  if (!messages || !messages.length) lines.push('(no messages)');
  return lines.join('\n').slice(0, MAX_TRANSCRIPT_CHARS);
}

class V6Phase1Store {
  constructor(dbPath) {
    this.db = new DatabaseSync(dbPath);
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS ticket_config (
        guild_id TEXT PRIMARY KEY, category_id TEXT, support_role_id TEXT,
        log_channel_id TEXT, max_open_per_user INTEGER NOT NULL DEFAULT 3,
        next_number INTEGER NOT NULL DEFAULT 1);
      CREATE TABLE IF NOT EXISTS tickets (
        id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL,
        number INTEGER NOT NULL, channel_id TEXT NOT NULL DEFAULT '',
        opener_id TEXT NOT NULL, opener_name TEXT NOT NULL DEFAULT '',
        subject TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'open',
        claimed_by TEXT, claimed_by_name TEXT NOT NULL DEFAULT '',
        created_ts TEXT NOT NULL, closed_ts TEXT, closed_by TEXT,
        close_reason TEXT NOT NULL DEFAULT '',
        transcript TEXT NOT NULL DEFAULT '', UNIQUE (guild_id, number));
      CREATE INDEX IF NOT EXISTS idx_tickets_guild_status ON tickets (guild_id, status);
      CREATE INDEX IF NOT EXISTS idx_tickets_channel ON tickets (channel_id);
      CREATE TABLE IF NOT EXISTS ticket_participants (
        ticket_id INTEGER NOT NULL, user_id TEXT NOT NULL,
        username TEXT NOT NULL DEFAULT '', PRIMARY KEY (ticket_id, user_id));
      CREATE TABLE IF NOT EXISTS giveaways (
        id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL,
        channel_id TEXT NOT NULL DEFAULT '', message_id TEXT NOT NULL DEFAULT '',
        host_id TEXT NOT NULL, host_name TEXT NOT NULL DEFAULT '',
        prize TEXT NOT NULL, winner_count INTEGER NOT NULL DEFAULT 1,
        ends_ts REAL NOT NULL, status TEXT NOT NULL DEFAULT 'active',
        created_ts TEXT NOT NULL, ended_ts TEXT);
      CREATE INDEX IF NOT EXISTS idx_giveaways_due ON giveaways (status, ends_ts);
      CREATE TABLE IF NOT EXISTS giveaway_entries (
        giveaway_id INTEGER NOT NULL, user_id TEXT NOT NULL,
        username TEXT NOT NULL DEFAULT '', entered_ts TEXT NOT NULL,
        PRIMARY KEY (giveaway_id, user_id));
      CREATE TABLE IF NOT EXISTS giveaway_winners (
        giveaway_id INTEGER NOT NULL, user_id TEXT NOT NULL,
        username TEXT NOT NULL DEFAULT '', round INTEGER NOT NULL DEFAULT 1,
        PRIMARY KEY (giveaway_id, user_id, round));
      CREATE TABLE IF NOT EXISTS role_panels (
        id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL,
        channel_id TEXT NOT NULL DEFAULT '', message_id TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
        created_by TEXT NOT NULL DEFAULT '', created_ts TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS role_panel_items (
        panel_id INTEGER NOT NULL, role_id TEXT NOT NULL,
        role_name TEXT NOT NULL DEFAULT '', label TEXT NOT NULL,
        emoji TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (panel_id, role_id));
      CREATE INDEX IF NOT EXISTS idx_role_items_message ON role_panel_items (panel_id, emoji);
    `);
  }

  close() { this.db.close(); }

  getTicketConfig(guildId) {
    const row = this.db.prepare('SELECT * FROM ticket_config WHERE guild_id=?').get(String(guildId));
    if (row) return { ...row, configured: true };
    return {
      guild_id: String(guildId), category_id: null, support_role_id: null,
      log_channel_id: null, max_open_per_user: DEFAULT_MAX_OPEN_TICKETS, next_number: 1, configured: false,
    };
  }

  setTicketConfig(guildId, { categoryId, supportRoleId, logChannelId, maxOpenPerUser } = {}) {
    const cfg = this.getTicketConfig(guildId);
    if (categoryId !== undefined && categoryId !== null) cfg.category_id = String(categoryId) || null;
    if (supportRoleId !== undefined && supportRoleId !== null) cfg.support_role_id = String(supportRoleId) || null;
    if (logChannelId !== undefined && logChannelId !== null) cfg.log_channel_id = String(logChannelId) || null;
    if (maxOpenPerUser !== undefined && maxOpenPerUser !== null) cfg.max_open_per_user = validateMaxOpenTickets(maxOpenPerUser);
    this.db.prepare(`INSERT INTO ticket_config
      (guild_id, category_id, support_role_id, log_channel_id, max_open_per_user, next_number)
      VALUES (?,?,?,?,?,?) ON CONFLICT(guild_id) DO UPDATE SET
      category_id=excluded.category_id, support_role_id=excluded.support_role_id,
      log_channel_id=excluded.log_channel_id, max_open_per_user=excluded.max_open_per_user`)
      .run(String(guildId), cfg.category_id, cfg.support_role_id, cfg.log_channel_id,
        cfg.max_open_per_user, cfg.next_number);
    return this.getTicketConfig(guildId);
  }

  openTicketCount(guildId, userId) {
    return this.db.prepare(`SELECT COUNT(*) c FROM tickets
      WHERE guild_id=? AND opener_id=? AND status != 'closed'`)
      .get(String(guildId), String(userId)).c;
  }

  createTicket({ guildId, openerId, openerName = '', subject = '', maxOpen = null }) {
    const cfg = this.getTicketConfig(guildId);
    const cap = validateMaxOpenTickets(maxOpen === null || maxOpen === undefined ? cfg.max_open_per_user : maxOpen);
    if (!canOpenTicket(this.openTicketCount(guildId, openerId), cap)) {
      throw new Error(`You already have ${cap} open ticket(s) - close one first`);
    }
    const cleanSubject = cleanTicketSubject(subject);
    const number = cfg.next_number;
    const info = this.db.prepare(`INSERT INTO tickets
      (guild_id, number, opener_id, opener_name, subject, created_ts) VALUES (?,?,?,?,?,?)`)
      .run(String(guildId), number, String(openerId), openerName || '', cleanSubject, new Date().toISOString());
    this.db.prepare(`INSERT INTO ticket_config (guild_id, next_number) VALUES (?,?)
      ON CONFLICT(guild_id) DO UPDATE SET next_number=excluded.next_number`)
      .run(String(guildId), number + 1);
    return this.getTicket(Number(info.lastInsertRowid));
  }

  setTicketChannel(ticketId, channelId) {
    this.db.prepare('UPDATE tickets SET channel_id=? WHERE id=?').run(String(channelId), Number(ticketId));
    return this.getTicket(ticketId);
  }

  deleteTicket(ticketId) {
    this.db.prepare('DELETE FROM ticket_participants WHERE ticket_id=?').run(Number(ticketId));
    return this.db.prepare('DELETE FROM tickets WHERE id=?').run(Number(ticketId)).changes > 0;
  }

  getTicket(ticketId) {
    return this.db.prepare('SELECT * FROM tickets WHERE id=?').get(Number(ticketId)) || null;
  }

  getTicketByChannel(channelId) {
    return this.db.prepare("SELECT * FROM tickets WHERE channel_id=? AND channel_id != ''")
      .get(String(channelId)) || null;
  }

  listTickets(guildId, status = null, limit = 20) {
    if (status !== null && status !== undefined && ![...TICKET_STATUSES, 'all'].includes(status)) {
      throw new Error(`Ticket status must be one of ${TICKET_STATUSES.join(', ')}`);
    }
    if (!status || status === 'all') {
      return this.db.prepare('SELECT * FROM tickets WHERE guild_id=? ORDER BY id DESC LIMIT ?')
        .all(String(guildId), Number(limit));
    }
    return this.db.prepare('SELECT * FROM tickets WHERE guild_id=? AND status=? ORDER BY id DESC LIMIT ?')
      .all(String(guildId), status, Number(limit));
  }

  claimTicket(ticketId, userId, username = '') {
    const ticket = this.getTicket(ticketId);
    if (!ticket) throw new Error('Ticket not found');
    if (ticket.status === 'closed') throw new Error('That ticket is already closed');
    if (ticket.claimed_by && String(ticket.claimed_by) !== String(userId)) {
      throw new Error(`Already claimed by ${ticket.claimed_by_name || ticket.claimed_by}`);
    }
    this.db.prepare(`UPDATE tickets SET status='claimed', claimed_by=?, claimed_by_name=? WHERE id=?`)
      .run(String(userId), username || '', Number(ticketId));
    return this.getTicket(ticketId);
  }

  closeTicket(ticketId, closedBy, reason = '', transcript = '') {
    const ticket = this.getTicket(ticketId);
    if (!ticket) throw new Error('Ticket not found');
    if (ticket.status === 'closed') throw new Error('That ticket is already closed');
    this.db.prepare(`UPDATE tickets SET status='closed', closed_ts=?, closed_by=?,
      close_reason=?, transcript=? WHERE id=?`)
      .run(new Date().toISOString(), String(closedBy), String(reason || '').slice(0, 500),
        String(transcript || '').slice(0, MAX_TRANSCRIPT_CHARS), Number(ticketId));
    return this.getTicket(ticketId);
  }

  addTicketParticipant(ticketId, userId, username = '') {
    const ticket = this.getTicket(ticketId);
    if (!ticket) throw new Error('Ticket not found');
    if (ticket.status === 'closed') throw new Error('That ticket is already closed');
    if (String(userId) === String(ticket.opener_id)) throw new Error('The ticket opener is already in the ticket');
    return this.db.prepare(`INSERT OR IGNORE INTO ticket_participants
      (ticket_id, user_id, username) VALUES (?,?,?)`)
      .run(Number(ticketId), String(userId), username || '').changes > 0;
  }

  removeTicketParticipant(ticketId, userId) {
    const ticket = this.getTicket(ticketId);
    if (!ticket) throw new Error('Ticket not found');
    if (String(userId) === String(ticket.opener_id)) throw new Error('The ticket opener cannot be removed');
    return this.db.prepare('DELETE FROM ticket_participants WHERE ticket_id=? AND user_id=?')
      .run(Number(ticketId), String(userId)).changes > 0;
  }

  listTicketParticipants(ticketId) {
    return this.db.prepare(`SELECT * FROM ticket_participants WHERE ticket_id=?
      ORDER BY username, user_id`).all(Number(ticketId));
  }

  createGiveaway({ guildId, hostId, prize, minutes, winnerCount = 1, hostName = '', channelId = '', now = null }) {
    const v = validateGiveaway(prize, minutes, winnerCount);
    const ts = now === null || now === undefined ? Date.now() / 1000 : Number(now);
    const info = this.db.prepare(`INSERT INTO giveaways
      (guild_id, channel_id, host_id, host_name, prize, winner_count, ends_ts, created_ts)
      VALUES (?,?,?,?,?,?,?,?)`)
      .run(String(guildId), String(channelId || ''), String(hostId), hostName || '',
        v.prize, v.winnerCount, ts + v.minutes * 60, new Date().toISOString());
    return this.getGiveaway(Number(info.lastInsertRowid));
  }

  setGiveawayMessage(giveawayId, channelId, messageId) {
    this.db.prepare('UPDATE giveaways SET channel_id=?, message_id=? WHERE id=?')
      .run(String(channelId), String(messageId), Number(giveawayId));
    return this.getGiveaway(giveawayId);
  }

  deleteGiveaway(giveawayId) {
    this.db.prepare('DELETE FROM giveaway_entries WHERE giveaway_id=?').run(Number(giveawayId));
    this.db.prepare('DELETE FROM giveaway_winners WHERE giveaway_id=?').run(Number(giveawayId));
    return this.db.prepare('DELETE FROM giveaways WHERE id=?').run(Number(giveawayId)).changes > 0;
  }

  getGiveaway(giveawayId) {
    return this.db.prepare('SELECT * FROM giveaways WHERE id=?').get(Number(giveawayId)) || null;
  }

  listGiveaways(guildId, status = null, limit = 20) {
    if (status !== null && status !== undefined && ![...GIVEAWAY_STATUSES, 'all'].includes(status)) {
      throw new Error(`Giveaway status must be one of ${GIVEAWAY_STATUSES.join(', ')}`);
    }
    if (!status || status === 'all') {
      return this.db.prepare('SELECT * FROM giveaways WHERE guild_id=? ORDER BY id DESC LIMIT ?')
        .all(String(guildId), Number(limit));
    }
    return this.db.prepare('SELECT * FROM giveaways WHERE guild_id=? AND status=? ORDER BY ends_ts LIMIT ?')
      .all(String(guildId), status, Number(limit));
  }

  listDueGiveaways(now = null, limit = 50) {
    const ts = now === null || now === undefined ? Date.now() / 1000 : Number(now);
    return this.db.prepare(`SELECT * FROM giveaways WHERE status='active' AND ends_ts <= ?
      ORDER BY ends_ts LIMIT ?`).all(ts, Number(limit));
  }

  enterGiveaway(giveawayId, userId, username = '') {
    const giveaway = this.getGiveaway(giveawayId);
    if (!giveaway) throw new Error('Giveaway not found');
    if (giveaway.status !== 'active') throw new Error(`That giveaway is ${giveaway.status}`);
    if (String(userId) === String(giveaway.host_id)) throw new Error('The host cannot enter their own giveaway');
    const entered = this.db.prepare(`INSERT OR IGNORE INTO giveaway_entries
      (giveaway_id, user_id, username, entered_ts) VALUES (?,?,?,?)`)
      .run(Number(giveawayId), String(userId), username || '', new Date().toISOString()).changes > 0;
    return { entered, total: this.giveawayEntryCount(giveawayId) };
  }

  giveawayEntryCount(giveawayId) {
    return this.db.prepare('SELECT COUNT(*) c FROM giveaway_entries WHERE giveaway_id=?')
      .get(Number(giveawayId)).c;
  }

  listGiveawayEntries(giveawayId) {
    return this.db.prepare(`SELECT * FROM giveaway_entries WHERE giveaway_id=?
      ORDER BY entered_ts, user_id`).all(Number(giveawayId));
  }

  listGiveawayWinners(giveawayId) {
    return this.db.prepare(`SELECT * FROM giveaway_winners WHERE giveaway_id=?
      ORDER BY round, username, user_id`).all(Number(giveawayId));
  }

  recordWinners(giveawayId, winners, round) {
    for (const w of winners) {
      this.db.prepare(`INSERT OR IGNORE INTO giveaway_winners
        (giveaway_id, user_id, username, round) VALUES (?,?,?,?)`)
        .run(Number(giveawayId), String(w.user_id), w.username || '', Number(round));
    }
  }

  endGiveaway(giveawayId, { indices = null, rng = null } = {}) {
    const giveaway = this.getGiveaway(giveawayId);
    if (!giveaway) throw new Error('Giveaway not found');
    if (giveaway.status !== 'active') throw new Error(`That giveaway is already ${giveaway.status}`);
    const winners = pickWinners(this.listGiveawayEntries(giveawayId),
      giveaway.winner_count, { indices, rng });
    this.db.prepare(`UPDATE giveaways SET status='ended', ended_ts=?
      WHERE id=? AND status='active'`).run(new Date().toISOString(), Number(giveawayId));
    this.recordWinners(giveawayId, winners, 1);
    return { giveaway: this.getGiveaway(giveawayId), winners };
  }

  rerollGiveaway(giveawayId, { indices = null, rng = null } = {}) {
    const giveaway = this.getGiveaway(giveawayId);
    if (!giveaway) throw new Error('Giveaway not found');
    if (giveaway.status !== 'ended') throw new Error('Only an ended giveaway can be rerolled');
    const previous = this.listGiveawayWinners(giveawayId);
    const round = Math.max(1, ...previous.map((w) => w.round)) + 1;
    const winners = pickWinners(this.listGiveawayEntries(giveawayId),
      giveaway.winner_count, { excludeIds: previous.map((w) => w.user_id), indices, rng });
    if (!winners.length) throw new Error('No eligible entrants left to reroll (everyone already won)');
    this.recordWinners(giveawayId, winners, round);
    return { giveaway: this.getGiveaway(giveawayId), winners, round };
  }

  cancelGiveaway(giveawayId) {
    const giveaway = this.getGiveaway(giveawayId);
    if (!giveaway) throw new Error('Giveaway not found');
    if (giveaway.status !== 'active') throw new Error(`That giveaway is already ${giveaway.status}`);
    this.db.prepare(`UPDATE giveaways SET status='cancelled', ended_ts=? WHERE id=?`)
      .run(new Date().toISOString(), Number(giveawayId));
    return this.getGiveaway(giveawayId);
  }

  createRolePanel({ guildId, title, description = '', createdBy = '', channelId = '' }) {
    const cleanTitle = cleanPanelTitle(title);
    const info = this.db.prepare(`INSERT INTO role_panels
      (guild_id, channel_id, title, description, created_by, created_ts) VALUES (?,?,?,?,?,?)`)
      .run(String(guildId), String(channelId || ''), cleanTitle,
        String(description || '').slice(0, 1000), String(createdBy || ''), new Date().toISOString());
    return this.getRolePanel(Number(info.lastInsertRowid));
  }

  setRolePanelMessage(panelId, channelId, messageId) {
    this.db.prepare('UPDATE role_panels SET channel_id=?, message_id=? WHERE id=?')
      .run(String(channelId), String(messageId), Number(panelId));
    return this.getRolePanel(panelId);
  }

  getRolePanel(panelId) {
    const panel = this.db.prepare('SELECT * FROM role_panels WHERE id=?').get(Number(panelId)) || null;
    if (panel) panel.items = this.listRolePanelItems(panelId);
    return panel;
  }

  listRolePanels(guildId, limit = 20) {
    return this.db.prepare('SELECT * FROM role_panels WHERE guild_id=? ORDER BY id DESC LIMIT ?')
      .all(String(guildId), Number(limit))
      .map((panel) => ({ ...panel, items: this.listRolePanelItems(panel.id) }));
  }

  deleteRolePanel(panelId) {
    this.db.prepare('DELETE FROM role_panel_items WHERE panel_id=?').run(Number(panelId));
    return this.db.prepare('DELETE FROM role_panels WHERE id=?').run(Number(panelId)).changes > 0;
  }

  listRolePanelItems(panelId) {
    return this.db.prepare(`SELECT * FROM role_panel_items WHERE panel_id=?
      ORDER BY position, label`).all(Number(panelId));
  }

  addRolePanelItem(panelId, { roleId, label = null, roleName = '', emoji = '' }) {
    const panel = this.getRolePanel(panelId);
    if (!panel) throw new Error('Role panel not found');
    if (panel.items.some((i) => String(i.role_id) === String(roleId))) {
      throw new Error('That role is already on this panel');
    }
    const cleanEmoji = String(emoji || '').trim();
    if (cleanEmoji && panel.items.some((i) => i.emoji === cleanEmoji)) {
      throw new Error('That emoji is already used on this panel (reaction roles need one emoji per role)');
    }
    if (panel.items.length >= MAX_PANEL_ITEMS) {
      throw new Error(`A panel holds at most ${MAX_PANEL_ITEMS} roles (Discord button grid) - start a second panel`);
    }
    const cleanLabel = cleanPanelLabel(label, roleName);
    this.db.prepare(`INSERT INTO role_panel_items
      (panel_id, role_id, role_name, label, emoji, position) VALUES (?,?,?,?,?,?)`)
      .run(Number(panelId), String(roleId), roleName || '', cleanLabel, cleanEmoji, panel.items.length);
    return this.getRolePanel(panelId);
  }

  removeRolePanelItem(panelId, roleId) {
    if (!this.getRolePanel(panelId)) throw new Error('Role panel not found');
    const changes = this.db.prepare('DELETE FROM role_panel_items WHERE panel_id=? AND role_id=?')
      .run(Number(panelId), String(roleId)).changes;
    if (!changes) throw new Error('That role is not on this panel');
    return this.getRolePanel(panelId);
  }

  findRoleByMessageEmoji(messageId, emoji) {
    if (!messageId || !emoji) return null;
    return this.db.prepare(`SELECT i.*, p.guild_id AS guild_id
      FROM role_panel_items i JOIN role_panels p ON p.id = i.panel_id
      WHERE p.message_id=? AND i.emoji=? AND i.emoji != ''`)
      .get(String(messageId), String(emoji).trim()) || null;
  }
}

module.exports = {
  DEFAULT_MAX_OPEN_TICKETS, MAX_OPEN_TICKETS_LIMIT, MAX_TICKET_SUBJECT,
  MAX_GIVEAWAY_PRIZE, MIN_GIVEAWAY_MINUTES, MAX_GIVEAWAY_MINUTES,
  MAX_GIVEAWAY_WINNERS, MAX_PANEL_ITEMS, MAX_PANEL_TITLE, MAX_PANEL_LABEL,
  MAX_TRANSCRIPT_CHARS, TICKET_STATUSES, GIVEAWAY_STATUSES,
  validateMaxOpenTickets, cleanTicketSubject, ticketChannelName,
  canOpenTicket, isTicketStaff, canCloseTicket, validateGiveaway,
  pickWinners, isGiveawayManager, cleanPanelTitle, cleanPanelLabel,
  canAssignRole, formatTranscript, V6Phase1Store,
};
