/**
 * Test the JS activity tracker without Discord or a token.
 * Same test as test_activity.py: 3 users, 2 channels, 100 messages
 * over 10 days, reactions, voice and joins/leaves.
 * Run: node test_activity.js  (must print ALL TESTS PASS)
 */
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');
const { ActivityStore } = require('./activity');

const DB = path.join(os.tmpdir(), 'test_activity_js.db');
if (fs.existsSync(DB)) fs.unlinkSync(DB);

const store = new ActivityStore(DB);
const GUILD = '123';
const now = Date.now();

const users = [['u1', 'Alice'], ['u2', 'Bob'], ['u3', 'Cara']];
const counts = { u1: 50, u2: 30, u3: 20 };
for (const [uid, name] of users) {
  for (let i = 0; i < counts[uid]; i++) {
    const day = new Date(now - (i % 10) * 24 * 60 * 60 * 1000 - 2 * 60 * 60 * 1000);
    store.logMessage({
      guildId: GUILD,
      channelId: i % 2 === 0 ? 'c1' : 'c2',
      channelName: i % 2 === 0 ? 'general' : 'memes',
      userId: uid, username: name, ts: day.toISOString(),
    });
  }
}

for (let i = 0; i < 12; i++) {
  store.logReaction({ guildId: GUILD, channelId: 'c1', userId: 'u1', username: 'Alice', emoji: '❤️', ts: new Date(now - 24 * 60 * 60 * 1000).toISOString() });
}
store.logVoiceJoin({ guildId: GUILD, channelId: 'v1', channelName: 'Voice', userId: 'u2', username: 'Bob', ts: new Date(now - 2 * 60 * 60 * 1000).toISOString() });
store.logVoiceLeave(GUILD, 'u2', new Date(now - 60 * 60 * 1000).toISOString());
store.logMemberEvent(GUILD, 'u9', 'Newbie', 'join', new Date(now - 2 * 24 * 60 * 60 * 1000).toISOString());
store.logMemberEvent(GUILD, 'u8', 'Leaver', 'leave', new Date(now - 3 * 24 * 60 * 60 * 1000).toISOString());

const ov = store.getOverview(GUILD, 30);
assert.equal(ov.messages, 100, 'messages');
assert.equal(ov.activeMembers, 3, 'active');
assert.equal(ov.reactions, 12, 'reactions');
assert.equal(ov.voiceMinutes, 60, 'voice minutes');
assert.equal(ov.joins, 1, 'joins');
assert.equal(ov.leaves, 1, 'leaves');
assert.equal(ov.netGrowth, 0, 'net growth');
assert.deepEqual(ov.topMember, ['Alice', 50], 'top member');
assert.equal(ov.topChannel[1], 50, 'top channel count');

const top = store.getTopMembers(GUILD, 30, 3);
assert.deepEqual(top.map((t) => t.username), ['Alice', 'Bob', 'Cara']);
assert.equal(top[0].sharePct, 50, 'top share');

const ch = store.getTopChannels(GUILD, 30, 2);
assert.equal(ch.length, 2);
assert.equal(ch[0].messages, 50);

const heat = store.getHeatmap(GUILD, 30);
assert.equal(heat.total, 100);
assert.notEqual(heat.peakHour, null);

const me = store.getMemberStats(GUILD, 'u1', 30);
assert.equal(me.messages, 50);
assert.equal(me.rank, 1);
assert.equal(me.reactionsGiven, 12);

const rows = store.exportRows(GUILD, 30);
assert.equal(rows.length, 10);
assert.equal(rows.reduce((a, r) => a + r.messages, 0), 100);
assert.ok(rows.every((r) => r.active_members >= 1));

// Voice leave with no open session must not crash
assert.equal(store.logVoiceLeave(GUILD, 'nobody'), 0);

// ---------- advanced v2 ----------
const health = store.getHealth(GUILD, 30, 800);
assert.deepEqual(Object.keys(health.components).sort(), ['activeRatio', 'activity', 'diversity', 'engagement', 'growth']);
assert.equal(health.score, Math.round(Object.values(health.components).reduce((a, b) => a + b, 0)));
assert.ok('ABCDF'.includes(health.grade) && health.score >= 0 && health.score <= 100);
assert.equal(health.activeRatioPct, 0.4); // 3 of 800

const trend = store.getTrend(GUILD, 30);
assert.equal(trend.daily.length, 30);
assert.equal(trend.daily.reduce((a, d) => a + d.messages, 0), 100);
assert.equal(trend.movingAverage.length, 30);
assert.ok(trend.forecastNext7Days >= 0);
assert.ok(trend.peakDay.messages >= trend.quietestDay.messages);

const streaks = store.getStreaks(GUILD, 30, 3);
assert.equal(streaks.length, 3);
assert.equal(streaks[0].longestStreak, 10);
assert.ok(streaks.every((s) => s.activeDays === 10));

const eng = store.getEngagement(GUILD, 30, 800);
assert.equal(eng.reactionsPerMessage, 0.12);
assert.equal(eng.messagesPerActiveMember, 33.3);
assert.equal(eng.activeRatioPct, 0.4);

const voiceTop = store.getVoiceTop(GUILD, 30, 10);
assert.equal(voiceTop[0].username, 'Bob');
assert.equal(voiceTop[0].voiceMinutes, 60);
const reactTop = store.getReactionsTop(GUILD, 30, 10);
assert.deepEqual(reactTop.members[0], { userId: 'u1', username: 'Alice', reactions: 12 });
assert.deepEqual(reactTop.emojis[0], { emoji: '❤️', count: 12 });

const dead = store.getDeadChannels(GUILD, 30, [
  { id: 'c1', name: 'general' }, { id: 'c2', name: 'memes' }, { id: 'c3', name: 'announcements' },
]);
assert.deepEqual(dead.map((d) => d.channelName), ['announcements']);
assert.equal(dead[0].messages, 0);

const inactive = store.getInactiveMembers(GUILD, 30, [
  { id: 'u1', username: 'Alice' }, { id: 'u2', username: 'Bob' },
  { id: 'u3', username: 'Cara' }, { id: 'u4', username: 'Dan' },
  { id: 'u5', username: 'Eve' },
]);
assert.equal(inactive.inactiveMembers, 2);
assert.equal(inactive.inactivePct, 40);
assert.deepEqual(inactive.sample.map((m) => m.username), ['Dan', 'Eve']);

const ret = store.getRetention(GUILD, 30);
assert.equal(ret.joins, 1);
assert.equal(ret.retained, 0);
assert.equal(ret.retentionPct, 0);

const seg = store.getSegments(GUILD, 30, 800);
assert.equal(seg.regular, 3);
assert.equal(seg.power, 0);
assert.equal(seg.casual, 0);
assert.equal(seg.silent, 797);
assert.equal(seg.active, 3);

const bundle = store.getDashboardBundle(GUILD, 30, 800);
assert.equal(bundle.overview.messages, 100);
assert.equal(bundle.daily.length, 10);
assert.equal(bundle.members.length, 3);
assert.equal(bundle.health.score, health.score);
assert.equal(bundle.segments.silent, 797);

// Second guild: retention with a joiner who posts 2 hours later
store.logMemberEvent('456', 'n1', 'NewPoster', 'join', new Date(now - 24 * 60 * 60 * 1000).toISOString());
store.logMessage({ guildId: '456', channelId: 'c1', channelName: 'general', userId: 'n1', username: 'NewPoster', ts: new Date(now - 22 * 60 * 60 * 1000).toISOString() });
const ret2 = store.getRetention('456', 30);
assert.equal(ret2.retained, 1);
assert.equal(ret2.retentionPct, 100);
assert.equal(ret2.medianHoursToFirstPost, 2);

console.log('ALL TESTS PASS');
console.log(`overview: ${ov.messages} msgs, ${ov.activeMembers} active, ${ov.voiceMinutes} voice min, top=${ov.topMember}`);
console.log(`health: ${health.score}/100 grade ${health.grade}, trend forecast next 7d ~${trend.forecastNext7Days} msgs`);
store.close();
