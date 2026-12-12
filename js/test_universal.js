/**
 * Offline tests for welcome.js + universal.js (v5). No token needed.
 * Run: node test_universal.js  (must print ALL TESTS PASS)
 * Same scenarios and expected results as test_universal.py.
 */
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');
const {
  GuildSettingsStore, buildGoodbyeEmbedData, buildWelcomeEmbedData,
  formatDuration, isValidColor, ordinal, parseColor, renderTemplate,
} = require('./welcome');
const {
  EIGHTBALL_ANSWERS, UniversalStore, coinflip, createPoll, eightball,
  levelForXp, levelProgress, parseDice, pollResults, rollDice, votePoll,
  xpForLevel,
} = require('./universal');

const DB = path.join(os.tmpdir(), 'test_universal_js.db');
if (fs.existsSync(DB)) fs.unlinkSync(DB);
const settings = new GuildSettingsStore(DB);
const uni = new UniversalStore(DB);
const G = '123';
const now = new Date('2026-12-12T12:00:00Z');
const daysAgo = (d) => new Date(now.getTime() - d * 86400 * 1000);

// --- Template rendering ---
const ctx = {
  user: '<@42>', username: 'Alice', server: 'Phoenix', member_count: '801',
};
assert.equal(renderTemplate('Welcome {user} to {server}! #{member_count}', ctx),
  'Welcome <@42> to Phoenix! #801');
assert.equal(renderTemplate('Hi {username} {unknown} {level}', ctx),
  'Hi Alice {unknown} {level}');
assert.equal(renderTemplate('', ctx), '');
assert.equal(renderTemplate(null, ctx), '');

// --- Colour + ordinal + duration helpers ---
assert.equal(parseColor('#5865F2'), 0x5865f2);
assert.equal(parseColor('5865f2'), 0x5865f2);
assert.equal(parseColor('0x99AAB5'), 0x99aab5);
assert.equal(parseColor(0x123456), 0x123456);
assert.equal(parseColor('not-a-color'), 0x5865f2);
assert.equal(parseColor(null, 0x99aab5), 0x99aab5);
assert.ok(isValidColor('#5865F2') && !isValidColor('blue'));
assert.deepEqual([1, 2, 3, 4, 11, 12, 13, 21, 801, 1000].map(ordinal),
  ['1st', '2nd', '3rd', '4th', '11th', '12th', '13th', '21st', '801st', '1,000th']);
assert.equal(formatDuration(45), '45 seconds');
assert.equal(formatDuration(3600), '1 hour');
assert.equal(formatDuration(12 * 86400), '12 days');
assert.equal(formatDuration(800 * 86400), '2 years');

// --- Welcome / goodbye embed data ---
const welcome = buildWelcomeEmbedData({
  username: 'Alice', serverName: 'Phoenix', memberCount: 801,
  userMention: '<@42>', avatarUrl: 'https://example.com/a.png',
  accountCreatedAt: daysAgo(800), joinedAt: now, now,
});
assert.equal(welcome.title, '👋 Welcome, Alice!');
assert.equal(welcome.description, 'Welcome <@42> to Phoenix! You are member #801 🎉');
assert.equal(welcome.color, 0x5865f2);
assert.equal(welcome.thumbnailUrl, 'https://example.com/a.png');
assert.equal(welcome.imageUrl, null);
assert.equal(welcome.footer, 'Phoenix • Member #801');
const fieldMap = Object.fromEntries(welcome.fields.map((f) => [f.name, f.value]));
assert.equal(fieldMap['👥 Member'], 'You are the **801st** member');
assert.equal(fieldMap['📅 Account age'], '2 years');
assert.equal(fieldMap['🕐 Joined'], '12 Dec 2026');

const custom = buildWelcomeEmbedData({
  username: 'Bob', serverName: 'Phoenix', memberCount: 802,
  messageTemplate: 'Yo {username}, #{member_count}', color: '#FF0000',
  imageUrl: 'https://example.com/banner.png', now,
});
assert.equal(custom.description, 'Yo Bob, #802');
assert.equal(custom.color, 0xff0000);
assert.equal(custom.imageUrl, 'https://example.com/banner.png');

const goodbye = buildGoodbyeEmbedData({
  username: 'Alice', serverName: 'Phoenix', memberCount: 800,
  avatarUrl: 'https://example.com/a.png', joinedAt: daysAgo(90), now,
});
assert.equal(goodbye.title, '👋 Goodbye, Alice');
assert.equal(goodbye.description, 'Alice left Phoenix. We are now 800 members.');
assert.equal(goodbye.color, 0x99aab5);
assert.equal(goodbye.footer, 'Phoenix • 800 members');
const gFields = Object.fromEntries(goodbye.fields.map((f) => [f.name, f.value]));
assert.equal(gFields['👥 Members now'], '**800**');
assert.equal(gFields['🕐 Time in server'], '3 months');
assert.equal(buildGoodbyeEmbedData({
  username: 'Bob', serverName: 'Phoenix', memberCount: 799, now,
}).fields.length, 1);

// --- Guild settings store roundtrip + defaults merge ---
assert.equal(settings.getSetting(G, 'welcome_channel_id'), null);
assert.equal(settings.getSetting(G, 'welcome_channel_id', 'fallback'), 'fallback');
assert.equal(settings.setSetting(G, 'welcome_channel_id', '999'), '999');
settings.setSetting(G, 'welcome_message', 'Hi {user}!');
assert.equal(settings.getSetting(G, 'welcome_channel_id'), '999');
const merged = settings.getAll(G, {
  welcome_message: 'default', goodbye_message: 'bye default', dm_welcome: 'false',
});
assert.equal(merged.welcome_channel_id, '999');
assert.equal(merged.welcome_message, 'Hi {user}!');
assert.equal(merged.goodbye_message, 'bye default');
assert.equal(settings.setSetting(G, 'welcome_message', null), null);
assert.equal(settings.getAll(G, { welcome_message: 'default' }).welcome_message, 'default');
assert.equal(settings.getSetting('other', 'welcome_channel_id'), null);
assert.throws(() => settings.setSetting(G, 'not_a_key', 'x'));

// --- Level curve ---
assert.deepEqual([0, 99, 100, 399, 400, 900, 10000].map(levelForXp),
  [0, 0, 1, 1, 2, 3, 10]);
assert.deepEqual([0, 1, 2, 3, 10].map(xpForLevel), [0, 100, 400, 900, 10000]);
const prog = levelProgress(250);
assert.equal(prog.level, 1);
assert.equal(prog.intoLevel, 150);
assert.equal(prog.neededForNext, 150);
assert.equal(prog.pct, 50);

// --- XP cooldown, level-up, rank, top ---
const r1 = uni.addXp({
  guildId: G, userId: 'u1', username: 'Alice', amount: 20, now: 1000,
});
assert.equal(r1.gained, 20);
assert.equal(r1.xp, 20);
assert.equal(r1.level, 0);
assert.equal(r1.leveledUp, false);
assert.equal(r1.messages, 1);
assert.equal(r1.rank, 1);
const r2 = uni.addXp({
  guildId: G, userId: 'u1', username: 'Alice', amount: 20, now: 1030,
});
assert.equal(r2.gained, 0);
assert.equal(r2.xp, 20);
assert.equal(r2.messages, 2);
const r3 = uni.addXp({
  guildId: G, userId: 'u1', username: 'Alice', amount: 90, now: 1061,
});
assert.equal(r3.gained, 90);
assert.equal(r3.xp, 110);
assert.equal(r3.level, 1);
assert.equal(r3.previousLevel, 0);
assert.equal(r3.leveledUp, true);
uni.addXp({
  guildId: G, userId: 'u2', username: 'Bob', amount: 500, now: 1000,
});
uni.addXp({
  guildId: G, userId: 'u3', username: 'Cara', amount: 50, now: 1000,
});
assert.equal(uni.rankPosition(G, 'u2'), 1);
assert.equal(uni.rankPosition(G, 'u1'), 2);
assert.equal(uni.rankPosition(G, 'u3'), 3);
assert.equal(uni.rankPosition(G, 'nobody'), null);
const rank = uni.getRank(G, 'u1');
assert.equal(rank.level, 1);
assert.equal(rank.xp, 110);
assert.equal(rank.rank, 2);
assert.equal(rank.totalRanked, 3);
assert.equal(rank.messages, 3);
const emptyRank = uni.getRank(G, 'nobody');
assert.equal(emptyRank.xp, 0);
assert.equal(emptyRank.level, 0);
assert.equal(emptyRank.rank, null);
const top = uni.topLevels(G, 10);
assert.deepEqual(top.map((t) => t.username), ['Bob', 'Alice', 'Cara']);
assert.equal(top[0].level, 2);
assert.equal(top[0].xp, 500);

// --- AFK ---
assert.equal(uni.getAfk(G, 'u1'), null);
const afk = uni.setAfk({
  guildId: G, userId: 'u1', username: 'Alice', reason: 'lunch',
  ts: '2026-12-12T12:00:00+00:00',
});
assert.equal(afk.reason, 'lunch');
assert.equal(uni.getAfk(G, 'u1').username, 'Alice');
uni.setAfk({
  guildId: G, userId: 'u1', username: 'Alice', reason: 'dinner',
});
assert.equal(uni.getAfk(G, 'u1').reason, 'dinner');
assert.equal(uni.clearAfk(G, 'u1'), true);
assert.equal(uni.getAfk(G, 'u1'), null);
assert.equal(uni.clearAfk(G, 'u1'), false);

// --- Reminders ---
const id1 = uni.addReminder({
  guildId: G, channelId: 'c1', userId: 'u1', text: 'drink water',
  dueTs: 2000, username: 'Alice',
});
const id2 = uni.addReminder({
  guildId: G, channelId: 'c1', userId: 'u1', text: 'stretch',
  dueTs: 5000, username: 'Alice',
});
assert.ok(id2 > id1);
assert.deepEqual(uni.listDueReminders(1999).map((r) => r.text), []);
assert.deepEqual(uni.listDueReminders(2000).map((r) => r.text), ['drink water']);
assert.equal(uni.markReminderDone(id1), true);
assert.equal(uni.markReminderDone(id1), false);
assert.equal(uni.listDueReminders(9999)[0].text, 'stretch');
assert.deepEqual(uni.listReminders(G, 'u1').map((r) => r.text), ['stretch']);

// --- Polls ---
const poll = createPoll('Best day?', ['Mon', 'Fri', 'Sat']);
assert.deepEqual(pollResults(poll), {
  counts: [0, 0, 0], total: 0, percentages: [0, 0, 0],
});
votePoll(poll, 'u1', 1);
votePoll(poll, 'u2', 1);
let res = votePoll(poll, 'u3', 2);
assert.deepEqual(res.counts, [0, 2, 1]);
assert.equal(res.total, 3);
assert.deepEqual(res.percentages, [0, 66.7, 33.3]);
res = votePoll(poll, 'u3', 1);
assert.deepEqual(res.counts, [0, 3, 0]);
assert.deepEqual(res.percentages, [0, 100, 0]);
assert.deepEqual(createPoll('Yes or no?').options, ['Yes', 'No']);
assert.throws(() => createPoll('Q?', ['only']));
assert.throws(() => createPoll('Q?', ['a', 'b', 'c', 'd', 'e', 'f']));
assert.throws(() => votePoll(poll, 'u9', 9));

// --- Dice ---
assert.deepEqual(parseDice('2d6'), [2, 6]);
assert.deepEqual(parseDice('d20'), [1, 20]);
assert.deepEqual(parseDice(' 3D8 '), [3, 8]);
for (const bad of ['', 'abc', '2x6', '0d6', '21d6', '1d1', '1d1001', 'd']) {
  assert.throws(() => parseDice(bad), undefined, `bad dice ${bad}`);
}
assert.deepEqual(rollDice('2d6', { rolls: [3, 5] }), {
  spec: '2d6', count: 2, sides: 6, rolls: [3, 5], total: 8,
});
assert.equal(rollDice('d20', { rolls: [20] }).total, 20);

// --- Eightball / coinflip deterministic ---
assert.equal(eightball(0), EIGHTBALL_ANSWERS[0]);
assert.equal(eightball(EIGHTBALL_ANSWERS.length), EIGHTBALL_ANSWERS[0]);
assert.equal(coinflip(0), 'Heads');
assert.equal(coinflip(1), 'Tails');

console.log('ALL TESTS PASS');
console.log('welcome: template, embed data, settings roundtrip OK');
console.log('universal: xp cooldown/levels/rank, afk, reminders, poll, dice, fun OK');
