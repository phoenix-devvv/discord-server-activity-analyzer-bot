/** Offline tests for v6_phase2.js. Run: node test_v6_phase2.js */
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');
const {
  V6Phase2Store, achievementProgress, cleanBio, cleanProfileColor,
  dailyReward, parseAmountOrAll, pickJob, validateAmount,
} = require('./v6_phase2');

const DB = path.join(os.tmpdir(), 'test_v6_phase2_js.db');
if (fs.existsSync(DB)) fs.unlinkSync(DB);
const s = new V6Phase2Store(DB);
const G = '123';
let checks = 0;
const ok = (c) => { checks++; assert.ok(c); };
const eq = (a, b) => { checks++; assert.deepEqual(a, b); };
const throws = (fn) => { checks++; assert.throws(fn); };

eq(validateAmount(50), 50);
throws(() => validateAmount(0));
throws(() => validateAmount(-5));
eq(parseAmountOrAll('all', 123), 123);
throws(() => parseAmountOrAll('all', 0));
eq(dailyReward(1), 250);
eq(dailyReward(2), 275);
eq(dailyReward(30), 250 + 7 * 25);
eq(pickJob(0, 100), { job: '🍕 Pizza delivery', amount: 100 });
throws(() => pickJob(0, 9999));
eq(cleanBio(' hi '), 'hi');
throws(() => cleanBio('x'.repeat(301)));
eq(cleanProfileColor('#5865f2'), '#5865F2');
eq(cleanProfileColor(''), '');
throws(() => cleanProfileColor('blue'));
const prog = achievementProgress({ net_worth: 150, bank: 0 });
ok(prog[0].unlocked && prog[0].current === 100);
ok(!prog[1].unlocked);

const d1 = s.claimDaily(G, '42', { username: 'Alice', today: '2026-12-10' });
ok(d1.amount === 250 && d1.streak === 1);
eq(d1.account.wallet, 250);
throws(() => s.claimDaily(G, '42', { username: 'Alice', today: '2026-12-10' }));
const d2 = s.claimDaily(G, '42', { username: 'Alice', today: '2026-12-11' });
ok(d2.amount === 275 && d2.streak === 2);
const d3 = s.claimDaily(G, '42', { username: 'Alice', today: '2026-12-13' });
ok(d3.streak === 1 && d3.amount === 250);
eq(s.getAccount(G, '42').wallet, 775);

const w = s.work(G, '42', { username: 'Alice', now: 100000, jobIndex: 1, reward: 200 });
ok(w.job === '🎮 Game tester' && w.amount === 200);
ok(w.account.wallet === 975 && w.account.work_count === 1);
throws(() => s.work(G, '42', { username: 'Alice', now: 100100 }));
const w2 = s.work(G, '42', { username: 'Alice', now: 100000 + 3600, jobIndex: 0, reward: 80 });
eq(w2.account.wallet, 1055);

let acct = s.deposit(G, '42', 500);
ok(acct.wallet === 555 && acct.bank === 500);
acct = s.deposit(G, '42', 'all');
ok(acct.wallet === 0 && acct.bank === 1055);
throws(() => s.deposit(G, '42', 1));
acct = s.withdraw(G, '42', 255);
ok(acct.wallet === 255 && acct.bank === 800);
throws(() => s.transfer(G, '42', '42', 10));
throws(() => s.transfer(G, '42', '55', 9999));
const tr = s.transfer(G, '42', '55', 200, { fromName: 'Alice', toName: 'Bob' });
eq(tr.sender.wallet, 55);
eq(tr.receiver.wallet, 200);
eq(tr.sender.transfer_sent_total, 200);
const board = s.leaderboard(G);
ok(board[0].user_id === '42' && board[0].net_worth === 855);
eq(board[1].user_id, '55');

const item = s.addShopItem({ guildId: G, name: 'VIP Role', price: 100, description: 'Shiny role', roleId: '777', stock: 2, createdBy: '10' });
ok(item.stock === 2 && item.role_id === '777');
const free = s.addShopItem({ guildId: G, name: 'Sticker', price: 10 });
eq(free.stock, -1);
throws(() => s.addShopItem({ guildId: G, name: '', price: 10 }));
throws(() => s.addShopItem({ guildId: G, name: 'Bad', price: 0 }));
throws(() => s.addShopItem({ guildId: G, name: 'Bad', price: 10, stock: 0 }));
eq(s.listShopItems(G).map((i) => i.name), ['Sticker', 'VIP Role']);
s.addCoins(G, '55', 1000, { username: 'Bob' });
const buy = s.buyItem(G, '55', item.id, { qty: 2, username: 'Bob' });
ok(buy.total === 200 && buy.item.stock === 0);
eq(buy.account.wallet, 1000);
throws(() => s.buyItem(G, '55', item.id));
throws(() => s.buyItem(G, '42', free.id, { qty: 100 }));
const inv = s.listInventory(G, '55');
ok(inv.length === 1 && inv[0].qty === 2 && inv[0].name === 'VIP Role');
ok(s.removeShopItem(G, free.id) === true);
throws(() => s.removeShopItem(G, free.id));
throws(() => s.buyItem(G, '55', free.id));

const profile = s.setProfile(G, '42', { bio: 'Hello server', color: '#ff0000' });
ok(profile.bio === 'Hello server' && profile.color === '#FF0000');
eq(s.getProfile(G, '99').bio, '');
const first = s.evaluateAchievements(G, '42', 'Alice');
ok(first.newly.some((a) => a.key === 'first_coins'));
eq(s.evaluateAchievements(G, '42', 'Alice').newly, []);
s.addCoins(G, '42', 20000, { username: 'Alice' });
ok(s.evaluateAchievements(G, '42', 'Alice').newly.some((a) => a.key === 'rich'));

console.log(`ALL TESTS PASS (${checks} checks: economy, shop, profile, achievements)`);
