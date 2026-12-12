/** Offline tests for v6_phase4.js. Run: node test_v6_phase4.js */
const fs = require('node:fs'); const os = require('node:os');
const path = require('node:path'); const assert = require('node:assert/strict');
const { V6Phase4Store, guessNumber, hangmanDisplay, hangmanGuess,
  newGuessGame, newHangman, pickFact, pickJoke, pickRps, pickTrivia,
  rpsResult, slotsSpin, triviaAnswer } = require('./v6_phase4');
const DB = path.join(os.tmpdir(), 'test_v6_phase4_js.db');
if (fs.existsSync(DB)) fs.unlinkSync(DB);
const s = new V6Phase4Store(DB); const G = '123'; let checks = 0;
const ok = (c) => { checks++; assert.ok(c); };
const eq = (a, b) => { checks++; assert.deepEqual(a, b); };
const throws = (fn) => { checks++; assert.throws(fn); };

eq(rpsResult('rock', 'scissors'), 'win');
eq(rpsResult('rock', 'paper'), 'lose');
eq(rpsResult('paper', 'paper'), 'draw');
throws(() => rpsResult('spock', 'rock'));
ok(pickRps(0) === 'rock' && pickRps(2) === 'scissors');
let spin = slotsSpin([6, 6, 6]);
ok(spin.kind === 'triple' && spin.payout === 777);
spin = slotsSpin([0, 0, 1]);
ok(spin.kind === 'pair' && spin.payout === 10);
spin = slotsSpin([0, 1, 2]);
ok(spin.kind === 'none' && spin.payout === 0);
throws(() => slotsSpin([0, 1]));
const q = pickTrivia(0);
ok(q.question.startsWith('What is the capital') && q.correct === 1);
ok(triviaAnswer(0, 1) && !triviaAnswer(0, 0));

let game = newGuessGame(42);
let r = guessNumber(game, 10);
ok(r.result === 'low' && r.game.attempts === 1);
r = guessNumber(r.game, 90);
eq(r.result, 'high');
r = guessNumber(r.game, 42);
ok(r.result === 'correct' && r.points === 80);
throws(() => guessNumber(r.game, 42));
throws(() => guessNumber(newGuessGame(5), 101));
game = newGuessGame(100);
for (let i = 0; i < 10; i++) { r = guessNumber(game, 1); game = r.game; }
ok(r.result === 'out' && game.done);

const h = newHangman({ word: 'discord' });
eq(hangmanDisplay(h), '_ _ _ _ _ _ _');
r = hangmanGuess(h, 'd');
ok(r.result === 'hit' && r.display.startsWith('d'));
eq(hangmanGuess(r.game, 'd').result, 'repeat');
const r3 = hangmanGuess(r.game, 'z');
ok(r3.result === 'miss' && r3.game.wrong === 1);
game = newHangman({ word: 'abca' });
for (const letter of 'abc') { r = hangmanGuess(game, letter); game = r.game; }
ok(r.result === 'won' && r.points === 100);
game = newHangman({ word: 'xyz' });
for (const letter of 'abcdef') { r = hangmanGuess(game, letter); game = r.game; }
ok(r.result === 'lost' && game.wrong === 6);
throws(() => hangmanGuess(newHangman({ word: 'abc' }), 'ab'));
ok(pickJoke(0).includes('cache'));
ok(pickFact(0).includes('Honey'));

s.recordResult(G, '42', 'rps', { result: 'win', points: 30, username: 'Alice' });
s.recordResult(G, '42', 'rps', { result: 'lose', points: 0, username: 'Alice' });
const stats = s.getStats(G, '42', 'rps');
ok(stats.played === 2 && stats.wins === 1 && stats.points === 30);
s.recordResult(G, '55', 'slots', { result: 'win', points: 777, username: 'Bob' });
eq(s.totalPoints(G, '55'), 777);
const board = s.leaderboard(G);
ok(board[0].user_id === '55' && board[1].user_id === '42');
eq(s.getStats(G, '42').length, 1);

const sess = s.createSession({ guildId: G, userId: '42', kind: 'guess', data: newGuessGame(7), now: 1000 });
eq(sess.data.secret, 7);
eq(s.activeSession(G, '42', 'guess', 2000).id, sess.id);
eq(s.activeSession(G, '42', 'guess', 1000 + 7200), null);
s.updateSession(sess.id, { secret: 7, attempts: 1, done: true }, { done: true });
eq(s.activeSession(G, '42', 'guess', 2000), null);
const sess2 = s.createSession({ guildId: G, userId: '42', kind: 'trivia', data: { index: 0 }, now: 1000 });
const sess3 = s.createSession({ guildId: G, userId: '42', kind: 'trivia', data: { index: 1 }, now: 1000 });
eq(s.getSession(sess2.id).done, 1);
eq(s.activeSession(G, '42', 'trivia', 2000).id, sess3.id);
console.log(`ALL TESTS PASS (${checks} checks: rps, slots, trivia, guess, hangman, stats)`);
