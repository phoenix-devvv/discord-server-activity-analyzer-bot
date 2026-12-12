/**
 * Offline tests for v6_phase1.js. No token needed.
 * Run: node test_v6_phase1.js (must print ALL TESTS PASS)
 * Same scenarios/results as test_v6_phase1.py.
 */
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');
const {
  V6Phase1Store, canAssignRole, canCloseTicket, canOpenTicket,
  cleanPanelLabel, cleanPanelTitle, cleanTicketSubject, formatTranscript,
  isGiveawayManager, isTicketStaff, pickWinners, ticketChannelName,
  validateGiveaway, validateMaxOpenTickets,
} = require('./v6_phase1');

const DB = path.join(os.tmpdir(), 'test_v6_phase1_js.db');
if (fs.existsSync(DB)) fs.unlinkSync(DB);
const s = new V6Phase1Store(DB);
const G = '123';
let checks = 0;
const ok = (cond) => { checks++; assert.ok(cond); };
const eq = (a, b) => { checks++; assert.deepEqual(a, b); };
const throws = (fn) => { checks++; assert.throws(fn); };

// Pure validation
eq(validateMaxOpenTickets(3), 3);
throws(() => validateMaxOpenTickets(0));
throws(() => validateMaxOpenTickets(11));
eq(cleanTicketSubject('  help me  '), 'help me');
throws(() => cleanTicketSubject('x'.repeat(201)));
eq(ticketChannelName(7, 'Alice Smith!'), 'ticket-0007-alice-smith');
eq(ticketChannelName(1, '!!!'), 'ticket-0001-member');
ok(canOpenTicket(2, 3) && !canOpenTicket(3, 3));
eq(validateGiveaway(' Nitro ', 60, 2), { prize: 'Nitro', minutes: 60, winnerCount: 2 });
throws(() => validateGiveaway('', 60, 1));
throws(() => validateGiveaway('x', 0, 1));
throws(() => validateGiveaway('x', 43201, 1));
throws(() => validateGiveaway('x', 60, 21));
eq(cleanPanelTitle(' Colours '), 'Colours');
throws(() => cleanPanelTitle(''));
eq(cleanPanelLabel(null, 'Red'), 'Red');
throws(() => cleanPanelLabel('x'.repeat(81)));
eq(canAssignRole(5, 10), { ok: true, reason: '' });
ok(canAssignRole(10, 10).ok === false);
ok(canAssignRole(1, 10, true).ok === false);
ok(canAssignRole(1, 10, false, true).ok === false);

const entries = [1, 2, 3, 4, 5].map((i) => ({ user_id: String(i), username: `u${i}` }));
eq(pickWinners(entries, 2, { indices: [3, 0] }).map((w) => w.user_id), ['4', '1']);
eq(pickWinners(entries, 2, { excludeIds: ['4', '1'], indices: [0, 1] }).map((w) => w.user_id), ['2', '3']);
eq(pickWinners(entries, 99, { indices: [0, 1, 2, 3, 4] }).length, 5);
eq(pickWinners([], 1), []);
throws(() => pickWinners(entries, 1, { indices: [9] }));

// Ticket lifecycle
let cfg = s.getTicketConfig(G);
ok(cfg.max_open_per_user === 3 && cfg.next_number === 1);
cfg = s.setTicketConfig(G, { categoryId: '900', supportRoleId: '901', logChannelId: '902', maxOpenPerUser: 2 });
ok(cfg.category_id === '900' && cfg.max_open_per_user === 2);
throws(() => s.setTicketConfig(G, { maxOpenPerUser: 99 }));

const t1 = s.createTicket({ guildId: G, openerId: '42', openerName: 'Alice', subject: 'Need help' });
ok(t1.number === 1 && t1.status === 'open');
s.setTicketChannel(t1.id, '1001');
eq(s.getTicketByChannel('1001').id, t1.id);
const t2 = s.createTicket({ guildId: G, openerId: '42', openerName: 'Alice', subject: 'Second' });
eq(t2.number, 2);
throws(() => s.createTicket({ guildId: G, openerId: '42', openerName: 'Alice', subject: 'Third over cap 2' }));
eq(s.openTicketCount(G, '42'), 2);

ok(isTicketStaff('99', t1, true));
ok(isTicketStaff('99', t1, false, true));
ok(!isTicketStaff('42', t1));
ok(canCloseTicket('42', t1) && canCloseTicket('99', t1, true));
ok(!canCloseTicket('77', t1));

const claimed = s.claimTicket(t1.id, '99', 'Mod');
ok(claimed.status === 'claimed' && claimed.claimed_by === '99');
ok(isTicketStaff('99', claimed));
throws(() => s.claimTicket(t1.id, '98', 'OtherMod'));
eq(s.claimTicket(t1.id, '99', 'Mod').status, 'claimed');

ok(s.addTicketParticipant(t1.id, '55', 'Bob') === true);
ok(s.addTicketParticipant(t1.id, '55', 'Bob') === false);
throws(() => s.addTicketParticipant(t1.id, '42', 'Alice'));
eq(s.listTicketParticipants(t1.id).map((p) => p.user_id), ['55']);
ok(s.removeTicketParticipant(t1.id, '55') === true);
ok(s.removeTicketParticipant(t1.id, '55') === false);
throws(() => s.removeTicketParticipant(t1.id, '42'));

const transcript = formatTranscript(t1, [
  { ts: '2026-12-12T10:00:00Z', author: 'Alice', content: 'hello' },
  { ts: '2026-12-12T10:01:00Z', author: 'Mod', content: '', attachments: 'shot.png' },
]);
ok(transcript.includes('Ticket #1 - Need help') && transcript.includes('Alice: hello'));
ok(transcript.includes('[attachments: shot.png]'));
const closed = s.closeTicket(t1.id, '99', 'Solved', transcript);
ok(closed.status === 'closed' && closed.transcript === transcript);
ok(!canCloseTicket('42', closed));
throws(() => s.closeTicket(t1.id, '99'));
throws(() => s.claimTicket(t1.id, '99'));
eq(s.openTicketCount(G, '42'), 1);
eq(s.listTickets(G, 'closed').map((t) => t.number), [1]);
eq(s.listTickets(G).length, 2);
throws(() => s.listTickets(G, 'bogus'));

// Giveaways
const g = s.createGiveaway({ guildId: G, hostId: '10', prize: 'Nitro', minutes: 60, winnerCount: 2, hostName: 'Host', channelId: '2000', now: 1000000 });
ok(g.status === 'active' && g.ends_ts === 1000000 + 3600);
s.setGiveawayMessage(g.id, '2000', '3000');
throws(() => s.enterGiveaway(g.id, '10', 'Host'));
for (const uid of ['1', '2', '3', '4']) ok(s.enterGiveaway(g.id, uid, `u${uid}`).entered === true);
const again = s.enterGiveaway(g.id, '1', 'u1');
ok(again.entered === false && again.total === 4);
ok(isGiveawayManager('10', g) && isGiveawayManager('99', g, true));
ok(!isGiveawayManager('1', g));
eq(s.listDueGiveaways(1000000 + 3600).map((x) => x.id), [g.id]);
eq(s.listDueGiveaways(1000000), []);

const ended = s.endGiveaway(g.id, { indices: [2, 0] });
eq(ended.giveaway.status, 'ended');
eq(ended.winners.map((w) => w.user_id), ['3', '1']);
throws(() => s.enterGiveaway(g.id, '5', 'u5'));
throws(() => s.endGiveaway(g.id));
const rerolled = s.rerollGiveaway(g.id, { indices: [0, 1] });
ok(rerolled.round === 2);
eq(rerolled.winners.map((w) => w.user_id), ['2', '4']);
throws(() => s.rerollGiveaway(g.id, { indices: [0] }));
eq(s.listGiveawayWinners(g.id).length, 4);

const empty = s.createGiveaway({ guildId: G, hostId: '10', prize: 'Nothing', minutes: 5, winnerCount: 1, now: 1000000 });
eq(s.endGiveaway(empty.id).winners, []);
const cancel = s.createGiveaway({ guildId: G, hostId: '10', prize: 'Later', minutes: 5, winnerCount: 1, now: 1000000 });
eq(s.cancelGiveaway(cancel.id).status, 'cancelled');
eq(s.listGiveaways(G, 'ended').length, 2);
eq(s.listGiveaways(G).length, 3);

// Role panels
let panel = s.createRolePanel({ guildId: G, title: 'Colours', description: 'Pick one', createdBy: '10', channelId: '4000' });
eq(panel.items, []);
s.setRolePanelMessage(panel.id, '4000', '5000');
panel = s.addRolePanelItem(panel.id, { roleId: '701', label: 'Red', roleName: 'Red', emoji: '🔴' });
panel = s.addRolePanelItem(panel.id, { roleId: '702', roleName: 'Blue', emoji: '🔵' });
eq(panel.items.map((i) => i.label), ['Red', 'Blue']);
throws(() => s.addRolePanelItem(panel.id, { roleId: '701', roleName: 'Red' }));
throws(() => s.addRolePanelItem(panel.id, { roleId: '703', roleName: 'Green', emoji: '🔴' }));
const found = s.findRoleByMessageEmoji('5000', '🔵');
ok(found.role_id === '702' && found.guild_id === G);
eq(s.findRoleByMessageEmoji('5000', '🟢'), null);
eq(s.findRoleByMessageEmoji('9999', '🔵'), null);
panel = s.removeRolePanelItem(panel.id, '701');
eq(panel.items.map((i) => i.role_id), ['702']);
throws(() => s.removeRolePanelItem(panel.id, '701'));
eq(s.listRolePanels(G).length, 1);
ok(s.deleteRolePanel(panel.id) === true);
eq(s.getRolePanel(panel.id), null);

const big = s.createRolePanel({ guildId: G, title: 'Big' });
for (let i = 0; i < 25; i++) s.addRolePanelItem(big.id, { roleId: String(1000 + i), roleName: `R${i}` });
throws(() => s.addRolePanelItem(big.id, { roleId: '9999', roleName: 'Overflow' }));

console.log(`ALL TESTS PASS (${checks} checks: tickets, giveaways, role panels)`);
