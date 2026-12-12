/** Offline tests for v6_phase3.js. Run: node test_v6_phase3.js */
const fs = require('node:fs'); const os = require('node:os');
const path = require('node:path'); const assert = require('node:assert/strict');
const { V6Phase3Store, birthdayText, canManageTempvoice, daysUntilBirthday,
  findUsedInvite, isBirthdayToday, renderTempvoiceName, starboardAction,
  validateBirthday, validateStarThreshold, validateVoiceLimit } = require('./v6_phase3');
const DB = path.join(os.tmpdir(), 'test_v6_phase3_js.db');
if (fs.existsSync(DB)) fs.unlinkSync(DB);
const s = new V6Phase3Store(DB); const G = '123'; let checks = 0;
const ok = (c) => { checks++; assert.ok(c); };
const eq = (a, b) => { checks++; assert.deepEqual(a, b); };
const throws = (fn) => { checks++; assert.throws(fn); };

eq(validateStarThreshold(3), 3);
throws(() => validateStarThreshold(0));
eq(starboardAction(3, 3, false), 'post');
eq(starboardAction(5, 3, true), 'update');
eq(starboardAction(2, 3, true), 'delete');
eq(starboardAction(1, 3, false), 'none');
eq(validateBirthday(2, 29), { month: 2, day: 29, year: null });
throws(() => validateBirthday(2, 30));
throws(() => validateBirthday(13, 1));
eq(daysUntilBirthday(12, 25, '2026-12-12'), 13);
eq(daysUntilBirthday(1, 1, '2026-12-12'), 20);
ok(isBirthdayToday(12, 12, '2026-12-12'));
ok(isBirthdayToday(2, 29, '2027-02-28'));
ok(!isBirthdayToday(2, 29, '2028-02-28'));
eq(birthdayText(12, 25, 2000), '25 December 2000');
eq(renderTempvoiceName("{user}'s room", 'Alice'), "Alice's room");
eq(validateVoiceLimit(0), 0);
throws(() => validateVoiceLimit(100));
ok(canManageTempvoice('42', { owner_id: '42' }));
ok(!canManageTempvoice('43', { owner_id: '42' }));
ok(canManageTempvoice('43', { owner_id: '42' }, true));
eq(findUsedInvite({ a: 1, b: 2 }, { a: 1, b: 3 }), 'b');
eq(findUsedInvite({ a: 1 }, { a: 1, new: 1 }), null);
eq(findUsedInvite({}, {}), null);

let cfg = s.setStarboardConfig(G, { channelId: '900', threshold: 5, emoji: '🌟' });
ok(cfg.threshold === 5 && cfg.emoji === '🌟');
s.recordStarboardPost({ guildId: G, sourceChannelId: '100', sourceMessageId: '200', starboardMessageId: '300', authorId: '42', starCount: 5 });
eq(s.getStarboardPost(G, '200').star_count, 5);
s.updateStarCount(G, '200', 9);
eq(s.topStarred(G)[0].star_count, 9);
ok(s.deleteStarboardPost(G, '200') === true);
eq(s.getStarboardPost(G, '200'), null);

s.setBirthdayConfig(G, { channelId: '901' });
s.setBirthday(G, '42', { month: 12, day: 25, username: 'Alice' });
s.setBirthday(G, '55', { month: 12, day: 12, year: 2000, username: 'Bob' });
const rows = s.listBirthdays(G, '2026-12-12');
eq(rows.map((r) => r.user_id), ['55', '42']);
ok(rows[0].days_until === 0 && rows[1].days_until === 13);
const today = s.birthdaysToday('2026-12-12');
ok(today.length === 1 && today[0].user_id === '55');
s.markBirthdayAnnounced(G, '55', '2026-12-12');
eq(s.birthdaysToday('2026-12-12'), []);
ok(s.removeBirthday(G, '42') === true);
ok(s.removeBirthday(G, '42') === false);

cfg = s.setTempvoiceConfig(G, { hubChannelId: '700', categoryId: '701', nameTemplate: '{user} zone', defaultLimit: 5 });
eq(cfg.default_limit, 5);
s.registerTempvoice('800', G, '42');
eq(s.getTempvoice('800').owner_id, '42');
s.setTempvoiceLocked('800', true);
eq(s.getTempvoice('800').locked, 1);
s.setTempvoiceOwner('800', '55');
eq(s.getTempvoice('800').owner_id, '55');
eq(s.listTempvoice(G).length, 1);
ok(s.removeTempvoice('800') === true);

s.replaceInviteSnapshot(G, [{ code: 'abc', uses: 2, inviter_id: '42' }, { code: 'xyz', uses: 0, inviter_id: '55' }]);
const snap = s.getInviteSnapshot(G);
ok(snap.abc.uses === 2 && snap.xyz.inviter_id === '55');
eq(s.creditInvite({ guildId: G, inviterId: '42', inviterName: 'Alice', memberId: '99', code: 'abc' }), 1);
eq(s.creditInvite({ guildId: G, inviterId: '42', inviterName: 'Alice', memberId: '98', code: 'abc' }), 2);
const stats = s.getInviteStats(G, '42');
ok(stats.invites === 2 && stats.net === 2);
eq(s.getInviteStats(G, '99').invited_by, '42');
eq(s.recordMemberLeft(G, '99').inviter_id, '42');
eq(s.recordMemberLeft(G, '99'), null);
eq(s.getInviteStats(G, '42').net, 1);
eq(s.inviteLeaderboard(G)[0].user_id, '42');
eq(s.resetInvites(G, '42'), 1);
eq(s.getInviteStats(G, '42').invites, 0);
console.log(`ALL TESTS PASS (${checks} checks: starboard, birthdays, temp voice, invites)`);
