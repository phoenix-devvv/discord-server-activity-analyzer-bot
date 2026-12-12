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

console.log('ALL TESTS PASS');
console.log(`overview: ${ov.messages} msgs, ${ov.activeMembers} active, ${ov.voiceMinutes} voice min, top=${ov.topMember}`);
store.close();
