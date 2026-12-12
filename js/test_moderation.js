/**
 * Offline tests for moderation.js + antinuke.js (v4). No token needed.
 * Run: node test_moderation.js  (must print ALL TESTS PASS)
 * Same scenarios and expected results as test_moderation.py.
 */
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');
const { ModerationStore, checkMessage, escalationFor } = require('./moderation');
const { AntiNukeStore, DEFAULT_THRESHOLDS, normalizeActionMode } = require('./antinuke');

const DB = path.join(os.tmpdir(), 'test_moderation_js.db');
if (fs.existsSync(DB)) fs.unlinkSync(DB);
const mod = new ModerationStore(DB);
const nuke = new AntiNukeStore(DB);
const G = '123';
const now = Date.now();
const iso = (ms) => new Date(ms).toISOString();

// --- Warnings CRUD ---
assert.equal(mod.warn({ guildId: G, userId: 'u1', username: 'Alice', moderatorId: 'm1', moderatorName: 'Mod', reason: 'spam' }), 1);
assert.equal(mod.warn({ guildId: G, userId: 'u1', username: 'Alice', moderatorId: 'm1', moderatorName: 'Mod', reason: 'caps' }), 2);
assert.equal(mod.warningCount(G, 'u1'), 2);
const warnings = mod.listWarnings(G, 'u1');
assert.equal(warnings.length, 2);
assert.equal(warnings[0].reason, 'caps');
assert.equal(mod.clearWarnings(G, 'u1'), 2);
assert.equal(mod.warningCount(G, 'u1'), 0);
assert.equal(mod.clearWarnings(G, 'u1'), 0);

// --- Mod action log ---
mod.logAction({ guildId: G, action: 'warn', targetId: 'u1', targetName: 'Alice', moderatorId: 'm1', moderatorName: 'Mod', reason: 'spam' });
mod.logAction({ guildId: G, action: 'kick', targetId: 'u2', targetName: 'Bob', moderatorId: 'm1', moderatorName: 'Mod', reason: 'rule 2' });
assert.deepEqual(mod.listModActions(G, 10).map((a) => a.action), ['kick', 'warn']);

// --- AutoMod checks ---
assert.deepEqual(checkMessage('hello everyone, how is the server today?', [1000], {}), []);

const spamTs = Array.from({ length: 7 }, (_, i) => 1000 + i * 0.5);
assert.deepEqual(checkMessage('hi', spamTs, {}).map((v) => v.kind), ['spam']);
assert.deepEqual(checkMessage('hi', Array.from({ length: 5 }, (_, i) => 1000 + i), {}), []);
assert.deepEqual(checkMessage('hi', Array.from({ length: 7 }, (_, i) => 1000 + i * 10), {}), []);

assert.deepEqual(checkMessage('join discord.gg/abc123 now', [1000], {}).map((v) => v.kind), ['invite']);
assert.deepEqual(checkMessage('see discord.com/invite/xyz', [1000], {}).map((v) => v.kind), ['invite']);

assert.deepEqual(checkMessage('THIS IS ALL CAPS AND IT IS VERY LOUD INDEED', [1000], {}).map((v) => v.kind), ['caps']);
assert.deepEqual(checkMessage('HELLO THERE', [1000], {}), []);

assert.deepEqual(checkMessage('<@1> <@2> <@3> <@4> <@5> <@6> look', [1000], {}).map((v) => v.kind), ['mention_spam']);
assert.deepEqual(checkMessage('<@1> <@2> hi', [1000], {}), []);

const blocked = checkMessage('this has BadWord in it', [1000], { blockedWords: ['badword'] });
assert.deepEqual(blocked.map((v) => v.kind), ['blocked_word']);
assert.equal(blocked[0].detail, 'badword');
assert.deepEqual(checkMessage('badword', [1000], { blockedWords: [] }), []);

// --- Escalation thresholds ---
assert.equal(escalationFor(0), 'warn');
assert.equal(escalationFor(1), 'warn');
assert.equal(escalationFor(2), 'timeout_10m');
assert.equal(escalationFor(3), 'timeout_60m');
assert.equal(escalationFor(4), 'kick');
assert.equal(escalationFor(5), 'ban');
assert.equal(escalationFor(99), 'ban');

// --- Anti-nuke thresholds ---
assert.equal(DEFAULT_THRESHOLDS.channel_delete, 3);
assert.equal(DEFAULT_THRESHOLDS.ban, 5);
assert.equal(normalizeActionMode('alert'), 'alert');
assert.equal(normalizeActionMode('BAN'), 'ban');
assert.equal(normalizeActionMode('destroy'), 'alert');
assert.equal(normalizeActionMode(null), 'alert');

const r1 = nuke.recordEvent({ guildId: G, actorId: 'bad1', kind: 'channel_delete', targetId: 'c1', targetName: 'general', ts: iso(now) });
const r2 = nuke.recordEvent({ guildId: G, actorId: 'bad1', kind: 'channel_delete', targetId: 'c2', targetName: 'memes', ts: iso(now + 10000) });
assert.equal(r1.triggered, false); assert.equal(r1.count, 1);
assert.equal(r2.triggered, false); assert.equal(r2.count, 2);
const r3 = nuke.recordEvent({ guildId: G, actorId: 'bad1', kind: 'channel_delete', targetId: 'c3', targetName: 'announce', ts: iso(now + 20000) });
assert.equal(r3.triggered, true); assert.equal(r3.count, 3); assert.equal(r3.threshold, 3);

const rOther = nuke.recordEvent({ guildId: G, actorId: 'other', kind: 'channel_delete', targetId: 'c4', targetName: 'x', ts: iso(now + 25000) });
assert.equal(rOther.triggered, false); assert.equal(rOther.count, 1);

// Window expiry
const old = now - 10 * 60 * 1000;
for (let i = 0; i < 2; i++) {
  nuke.recordEvent({ guildId: G, actorId: 'slow', kind: 'role_delete', targetId: `r${i}`, targetName: 'role', ts: iso(old + i * 5000) });
}
const rSlow = nuke.recordEvent({ guildId: G, actorId: 'slow', kind: 'role_delete', targetId: 'r9', targetName: 'role', ts: iso(now) });
assert.equal(rSlow.triggered, false); assert.equal(rSlow.count, 1);

// Whitelist + owner exemption
nuke.whitelistAdd(G, 'trusted1', 'Trusted', 'owner');
assert.equal(nuke.isWhitelisted(G, 'trusted1'), true);
for (let i = 0; i < 5; i++) {
  const r = nuke.recordEvent({ guildId: G, actorId: 'trusted1', kind: 'channel_delete', targetId: `c${i}`, targetName: 'ch', ts: iso(now + i * 1000) });
  assert.equal(r.triggered, false); assert.equal(r.exempt, true);
}
for (let i = 0; i < 5; i++) {
  const r = nuke.recordEvent({ guildId: G, actorId: 'owner1', kind: 'ban', targetId: `u${i}`, targetName: 'user', ts: iso(now + i * 1000), ownerId: 'owner1' });
  assert.equal(r.triggered, false); assert.equal(r.exempt, true);
}
const rCfg = nuke.recordEvent({ guildId: G, actorId: 'cfgtrusted', kind: 'channel_delete', targetId: 'c1', targetName: 'ch', ts: iso(now), extraTrustedIds: ['cfgtrusted'] });
assert.equal(rCfg.exempt, true); assert.equal(rCfg.triggered, false);

assert.equal(nuke.whitelistRemove(G, 'trusted1'), true);
assert.equal(nuke.isWhitelisted(G, 'trusted1'), false);
assert.equal(nuke.whitelistRemove(G, 'trusted1'), false);
assert.deepEqual(nuke.whitelistList(G), []);

const ev = nuke.evaluate({ guildId: G, actorId: 'bad1', kind: 'channel_delete', windowSeconds: 60, nowMs: now + 30000 });
assert.equal(ev.triggered, true); assert.equal(ev.count, 4);
const evSafe = nuke.evaluate({ guildId: G, actorId: 'newactor', kind: 'channel_delete', windowSeconds: 60, nowMs: now });
assert.equal(evSafe.triggered, false); assert.equal(evSafe.count, 1);

const recent = nuke.recentEvents(G, 5);
assert.equal(recent.length, 5);
assert.ok(nuke.recentEvents(G, 50).some((e) => e.triggered === 1));

console.log('ALL TESTS PASS');
console.log('moderation: warnings CRUD, mod log, automod (spam/invite/caps/mentions/blocked), escalation OK');
console.log('anti-nuke: thresholds, window expiry, whitelist/owner exemption, evaluate OK');
mod.close();
nuke.close();
