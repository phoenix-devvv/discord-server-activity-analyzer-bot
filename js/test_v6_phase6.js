/** Offline tests for v6_phase6.js. Run: node test_v6_phase6.js */
const fs = require('node:fs'); const os = require('node:os');
const path = require('node:path'); const assert = require('node:assert/strict');
const { V6Phase1Store } = require('./v6_phase1');
const { V6Phase2Store } = require('./v6_phase2');
const { buildDashboardBundle, catalogCounts, commandCatalog,
  evaluateSetup, guildCounts, searchCommands, setupGuide } = require('./v6_phase6');
let checks = 0;
const ok = (c) => { checks++; assert.ok(c); };
const eq = (a, b) => { checks++; assert.deepEqual(a, b); };
const throws = (fn) => { checks++; assert.throws(fn); };

const counts = catalogCounts();
eq(counts, { actions: 150, top_level: 78, v5_top_level: 62, v6_groups: 16, v6_subcommands: 88 });
ok(counts.top_level < 100);
eq(new Set(commandCatalog().map((c) => c.invocation)).size, 150);
eq(searchCommands('ticket close')[0].invocation, '/ticket close');
eq(searchCommands('/giveaway')[0].group, 'giveaway');
ok(searchCommands('coins', 7).every((c) => c.group === 'economy'));
eq(searchCommands('hangman')[0].invocation, '/game hangman');
eq(searchCommands('zzzqqq'), []);
eq(searchCommands('').length, 15);

const setup = evaluateSetup({ welcome: true, tickets: true });
ok(setup.done === 2 && setup.total === 12);
eq(setup.pct, 17);
eq(setup.next[0].key, 'suggestions');
eq(evaluateSetup({}).pct, 0);
const fullState = {};
for (const item of setup.items) fullState[item.key] = true;
const full = evaluateSetup(fullState);
ok(full.pct === 100 && full.next.length === 0);
ok(setupGuide().includes('Getting started'));
ok(setupGuide('tickets').includes('Tickets'));
throws(() => setupGuide('nope'));

const DB = path.join(os.tmpdir(), 'test_v6_phase6_js.db');
if (fs.existsSync(DB)) fs.unlinkSync(DB);
ok(Object.values(guildCounts(DB, '123')).every((v) => v === 0));
const p1 = new V6Phase1Store(DB); const p2 = new V6Phase2Store(DB);
p1.createTicket({ guildId: '123', openerId: '42', openerName: 'Alice', subject: 'help' });
p1.createGiveaway({ guildId: '123', hostId: '10', prize: 'Nitro', minutes: 60, winnerCount: 1 });
p2.addCoins('123', '42', 500, { username: 'Alice' });
const live = guildCounts(DB, '123');
ok(live.tickets_open === 1 && live.tickets_total === 1);
eq(live.giveaways_active, 1);
eq(live.coins_in_circulation, 500);
eq(live.economy_accounts, 1);
eq(guildCounts(DB, '999').tickets_open, 0);

const bundle = buildDashboardBundle({ overview: { messages: 5 } }, '123',
  live, setup, { generatedAt: '2026-12-12T00:00:00Z' });
eq(bundle.overview.messages, 5);
eq(bundle.universal_bot.version, '6.0.0');
eq(bundle.universal_bot.commands.actions, 150);
eq(bundle.universal_bot.counts.tickets_open, 1);
eq(bundle.universal_bot.setup.pct, 17);
console.log(`ALL TESTS PASS (${checks} checks: catalog/search, setup, dashboard bundle)`);
