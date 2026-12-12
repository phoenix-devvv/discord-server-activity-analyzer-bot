/**
 * v6_phase4.js - games and fun expansion (v6 Phase 4).
 * Mirrors v6_phase4.py exactly. No discord.js import here.
 */
const { DatabaseSync } = require('node:sqlite');

const RPS_CHOICES = ['rock', 'paper', 'scissors'];
const RPS_EMOJI = { rock: '🪨', paper: '📄', scissors: '✂️' };
const RPS_BEATS = { rock: 'scissors', paper: 'rock', scissors: 'paper' };
const SLOT_SYMBOLS = ['🍒', '🍋', '🍇', '🔔', '⭐', '💎', '7️⃣'];
const SLOT_TRIPLE_PAYOUTS = [50, 60, 80, 120, 200, 400, 777];
const SLOT_PAIR_PAYOUT = 10;

const TRIVIA = [
  ['What is the capital of France?', ['London', 'Paris', 'Berlin', 'Madrid'], 1],
  ['Which planet is known as the Red Planet?', ['Venus', 'Jupiter', 'Mars', 'Saturn'], 2],
  ['How many sides does a hexagon have?', ['5', '6', '7', '8'], 1],
  ['What is H2O commonly known as?', ['Salt', 'Oxygen', 'Water', 'Hydrogen'], 2],
  ["Which animal is known as man's best friend?", ['Cat', 'Dog', 'Horse', 'Parrot'], 1],
  ['What is 15% of 200?', ['20', '25', '30', '35'], 2],
  ['Which ocean is the largest?', ['Atlantic', 'Indian', 'Arctic', 'Pacific'], 3],
  ['How many minutes are in 2.5 hours?', ['120', '150', '180', '210'], 1],
  ['Which gas do plants absorb?', ['Oxygen', 'Nitrogen', 'Carbon dioxide', 'Helium'], 2],
  ['What is the fastest land animal?', ['Lion', 'Horse', 'Cheetah', 'Gazelle'], 2],
  ['How many continents are there?', ['5', '6', '7', '8'], 2],
  ['Which instrument measures temperature?', ['Barometer', 'Thermometer', 'Altimeter', 'Hygrometer'], 1],
];

const HANGMAN_WORDS = [
  'discord', 'server', 'python', 'javascript', 'giveaway', 'ticket',
  'starboard', 'birthday', 'economy', 'moderator', 'channel', 'welcome',
  'leveling', 'reaction', 'voice', 'invite', 'profile', 'achievement',
];
const MAX_HANGMAN_WRONG = 6;
const GUESS_MIN = 1;
const GUESS_MAX = 100;
const MAX_GUESS_ATTEMPTS = 10;

const JOKES = [
  'Why did the developer go broke? He used up all his cache.',
  'Why do programmers prefer dark mode? Light attracts bugs.',
  "What did the server say to the client? '200 OK, you're doing great.'",
  "Why was the JavaScript developer sad? He didn't Node how to Express himself.",
  "How many programmers does it take to change a light bulb? None — it's a hardware problem.",
  'Why did the database administrator leave his wife? She had one-to-many relationships.',
  "What is a bot's favourite snack? Microchips.",
  'Why did the ticket go to therapy? Too many unresolved issues.',
];

const FACTS = [
  'Honey never spoils — archaeologists found edible honey in ancient Egyptian tombs.',
  'Octopuses have three hearts and blue blood.',
  'Bananas are berries, but strawberries are not (botanically).',
  'The first computer bug was a real moth found in a Harvard computer in 1947.',
  "Sea otters hold hands while sleeping so they don't drift apart.",
  'A day on Venus is longer than a year on Venus.',
  'Wombat poop is cube-shaped.',
  "The unicorn is Scotland's national animal.",
];

function rpsResult(player, botChoice) {
  const p = String(player || '').trim().toLowerCase();
  const b = String(botChoice || '').trim().toLowerCase();
  if (!RPS_CHOICES.includes(p) || !RPS_CHOICES.includes(b)) {
    throw new Error('Choose rock, paper or scissors');
  }
  if (p === b) return 'draw';
  return RPS_BEATS[p] === b ? 'win' : 'lose';
}

function pickRps(index = null, rng = null) {
  const idx = index === null || index === undefined
    ? Math.floor((rng || Math.random)() * RPS_CHOICES.length)
    : Math.trunc(Number(index));
  return RPS_CHOICES[((idx % 3) + 3) % 3];
}

function slotsSpin(indices = null, rng = null) {
  const rand = rng || Math.random;
  const idx = indices === null || indices === undefined
    ? [0, 1, 2].map(() => Math.floor(rand() * SLOT_SYMBOLS.length))
    : indices.map((i) => Math.trunc(Number(i)));
  if (idx.length !== 3 || idx.some((i) => i < 0 || i >= SLOT_SYMBOLS.length)) {
    throw new Error('Slot indices must be 3 values in range');
  }
  const reels = idx.map((i) => SLOT_SYMBOLS[i]);
  if (idx[0] === idx[1] && idx[1] === idx[2]) {
    return { reels, indices: idx, payout: SLOT_TRIPLE_PAYOUTS[idx[0]], kind: 'triple' };
  }
  if (new Set(idx).size === 2) return { reels, indices: idx, payout: SLOT_PAIR_PAYOUT, kind: 'pair' };
  return { reels, indices: idx, payout: 0, kind: 'none' };
}

function pickTrivia(index = null, rng = null) {
  const idx = index === null || index === undefined
    ? Math.floor((rng || Math.random)() * TRIVIA.length)
    : ((Math.trunc(Number(index)) % TRIVIA.length) + TRIVIA.length) % TRIVIA.length;
  const [question, options, correct] = TRIVIA[idx];
  return { index: idx, question, options: [...options], correct };
}

function triviaAnswer(questionIndex, optionIndex) {
  return Number(optionIndex) === pickTrivia(questionIndex).correct;
}

function newGuessGame(secret = null, rng = null) {
  const value = secret === null || secret === undefined
    ? GUESS_MIN + Math.floor((rng || Math.random)() * (GUESS_MAX - GUESS_MIN + 1))
    : Math.trunc(Number(secret));
  if (value < GUESS_MIN || value > GUESS_MAX) throw new Error(`Secret must be ${GUESS_MIN}-${GUESS_MAX}`);
  return { secret: value, attempts: 0, done: false };
}

function guessNumber(game, guess) {
  const next = { ...game };
  if (next.done) throw new Error('That guessing game is already finished');
  const value = Number(guess);
  if (!Number.isInteger(value)) throw new Error('Guess must be a whole number');
  if (value < GUESS_MIN || value > GUESS_MAX) throw new Error(`Guess must be ${GUESS_MIN}-${GUESS_MAX}`);
  next.attempts = Number(next.attempts || 0) + 1;
  if (value === next.secret) {
    next.done = true;
    return { result: 'correct', points: Math.max(10, 100 - (next.attempts - 1) * 10), game: next };
  }
  if (next.attempts >= MAX_GUESS_ATTEMPTS) {
    next.done = true;
    return { result: 'out', points: 0, game: next };
  }
  return { result: value < next.secret ? 'low' : 'high', points: 0, game: next };
}

function newHangman({ word = null, index = null, rng = null } = {}) {
  let value = word;
  if (value === null || value === undefined) {
    const idx = index === null || index === undefined
      ? Math.floor((rng || Math.random)() * HANGMAN_WORDS.length)
      : ((Math.trunc(Number(index)) % HANGMAN_WORDS.length) + HANGMAN_WORDS.length) % HANGMAN_WORDS.length;
    value = HANGMAN_WORDS[idx];
  }
  value = String(value).trim().toLowerCase();
  if (!/^[a-z]+$/.test(value) || value.length < 3) {
    throw new Error('Hangman word must be letters only, 3+ chars');
  }
  return { word: value, guessed: [], wrong: 0, done: false, won: false };
}

function hangmanDisplay(game) {
  const guessed = new Set(game.guessed || []);
  return [...game.word].map((c) => (guessed.has(c) ? c : '_')).join(' ');
}

function hangmanGuess(game, letter) {
  const next = {
    word: game.word, guessed: [...(game.guessed || [])],
    wrong: Number(game.wrong || 0), done: Boolean(game.done), won: Boolean(game.won),
  };
  if (next.done) throw new Error('That hangman game is already finished');
  const clean = String(letter || '').trim().toLowerCase();
  if (!/^[a-z]$/.test(clean)) throw new Error('Guess a single letter');
  if (next.guessed.includes(clean)) {
    return { result: 'repeat', points: 0, game: next, display: hangmanDisplay(next) };
  }
  next.guessed.push(clean);
  if (next.word.includes(clean)) {
    if ([...next.word].every((c) => next.guessed.includes(c))) {
      next.done = true;
      next.won = true;
      return { result: 'won', points: Math.max(10, 100 - next.wrong * 15), game: next, display: hangmanDisplay(next) };
    }
    return { result: 'hit', points: 0, game: next, display: hangmanDisplay(next) };
  }
  next.wrong += 1;
  if (next.wrong >= MAX_HANGMAN_WRONG) {
    next.done = true;
    return { result: 'lost', points: 0, game: next, display: hangmanDisplay(next) };
  }
  return { result: 'miss', points: 0, game: next, display: hangmanDisplay(next) };
}

function pickJoke(index = null, rng = null) {
  const idx = index === null || index === undefined
    ? Math.floor((rng || Math.random)() * JOKES.length) : Math.trunc(Number(index));
  return JOKES[((idx % JOKES.length) + JOKES.length) % JOKES.length];
}

function pickFact(index = null, rng = null) {
  const idx = index === null || index === undefined
    ? Math.floor((rng || Math.random)() * FACTS.length) : Math.trunc(Number(index));
  return FACTS[((idx % FACTS.length) + FACTS.length) % FACTS.length];
}

class V6Phase4Store {
  constructor(dbPath) {
    this.db = new DatabaseSync(dbPath);
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS game_stats (
        guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
        username TEXT NOT NULL DEFAULT '', game TEXT NOT NULL,
        played INTEGER NOT NULL DEFAULT 0, wins INTEGER NOT NULL DEFAULT 0,
        losses INTEGER NOT NULL DEFAULT 0, draws INTEGER NOT NULL DEFAULT 0,
        points INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (guild_id, user_id, game));
      CREATE TABLE IF NOT EXISTS game_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL,
        channel_id TEXT NOT NULL DEFAULT '', message_id TEXT NOT NULL DEFAULT '',
        user_id TEXT NOT NULL, kind TEXT NOT NULL,
        data TEXT NOT NULL DEFAULT '{}', done INTEGER NOT NULL DEFAULT 0,
        created_ts TEXT NOT NULL, expires_ts REAL NOT NULL DEFAULT 0);
      CREATE INDEX IF NOT EXISTS idx_game_sessions_user
        ON game_sessions (guild_id, user_id, kind, done);
    `);
  }

  close() { this.db.close(); }

  recordResult(guildId, userId, game, { result = 'played', points = 0, username = '' } = {}) {
    if (!['win', 'lose', 'draw', 'played'].includes(result)) throw new Error('Invalid game result');
    this.db.prepare(`INSERT INTO game_stats
      (guild_id, user_id, username, game, played, wins, losses, draws, points)
      VALUES (?,?,?,?,1,?,?,?,?) ON CONFLICT(guild_id, user_id, game) DO UPDATE SET
      username=excluded.username, played=played+1, wins=wins+excluded.wins,
      losses=losses+excluded.losses, draws=draws+excluded.draws,
      points=points+excluded.points`)
      .run(String(guildId), String(userId), username || '', String(game),
        result === 'win' ? 1 : 0, result === 'lose' ? 1 : 0,
        result === 'draw' ? 1 : 0, Number(points));
    return this.getStats(guildId, userId, game);
  }

  getStats(guildId, userId, game = null) {
    if (game) {
      return this.db.prepare(`SELECT * FROM game_stats
        WHERE guild_id=? AND user_id=? AND game=?`)
        .get(String(guildId), String(userId), String(game))
        || { guild_id: String(guildId), user_id: String(userId), username: '', game, played: 0, wins: 0, losses: 0, draws: 0, points: 0 };
    }
    return this.db.prepare(`SELECT * FROM game_stats
      WHERE guild_id=? AND user_id=? ORDER BY points DESC`)
      .all(String(guildId), String(userId));
  }

  totalPoints(guildId, userId) {
    return this.db.prepare(`SELECT COALESCE(SUM(points),0) p FROM game_stats
      WHERE guild_id=? AND user_id=?`).get(String(guildId), String(userId)).p;
  }

  leaderboard(guildId, limit = 10) {
    return this.db.prepare(`SELECT user_id, MAX(username) AS username,
      SUM(points) AS points, SUM(played) AS played, SUM(wins) AS wins
      FROM game_stats WHERE guild_id=? GROUP BY user_id
      ORDER BY points DESC, wins DESC LIMIT ?`).all(String(guildId), Number(limit));
  }

  createSession({ guildId, userId, kind, data, channelId = '', ttlSeconds = 3600, now = null }) {
    const ts = now === null || now === undefined ? Date.now() / 1000 : Number(now);
    this.db.prepare(`UPDATE game_sessions SET done=1
      WHERE guild_id=? AND user_id=? AND kind=? AND done=0`)
      .run(String(guildId), String(userId), String(kind));
    const info = this.db.prepare(`INSERT INTO game_sessions
      (guild_id, channel_id, user_id, kind, data, created_ts, expires_ts)
      VALUES (?,?,?,?,?,?,?)`)
      .run(String(guildId), String(channelId || ''), String(userId), String(kind),
        JSON.stringify(data), new Date().toISOString(), ts + ttlSeconds);
    return this.getSession(Number(info.lastInsertRowid));
  }

  getSession(sessionId) {
    const row = this.db.prepare('SELECT * FROM game_sessions WHERE id=?')
      .get(Number(sessionId)) || null;
    if (row) {
      try { row.data = JSON.parse(row.data || '{}'); } catch { row.data = {}; }
    }
    return row;
  }

  activeSession(guildId, userId, kind, now = null) {
    const ts = now === null || now === undefined ? Date.now() / 1000 : Number(now);
    const row = this.db.prepare(`SELECT * FROM game_sessions
      WHERE guild_id=? AND user_id=? AND kind=? AND done=0 AND expires_ts > ?
      ORDER BY id DESC LIMIT 1`).get(String(guildId), String(userId), String(kind), ts);
    return row ? this.getSession(row.id) : null;
  }

  updateSession(sessionId, data, { done = false, messageId = null } = {}) {
    if (messageId !== null && messageId !== undefined) {
      this.db.prepare('UPDATE game_sessions SET data=?, done=?, message_id=? WHERE id=?')
        .run(JSON.stringify(data), done ? 1 : 0, String(messageId), Number(sessionId));
    } else {
      this.db.prepare('UPDATE game_sessions SET data=?, done=? WHERE id=?')
        .run(JSON.stringify(data), done ? 1 : 0, Number(sessionId));
    }
    return this.getSession(sessionId);
  }
}

module.exports = {
  RPS_CHOICES, RPS_EMOJI, SLOT_SYMBOLS, SLOT_TRIPLE_PAYOUTS, SLOT_PAIR_PAYOUT,
  TRIVIA, HANGMAN_WORDS, MAX_HANGMAN_WRONG, GUESS_MIN, GUESS_MAX,
  MAX_GUESS_ATTEMPTS, JOKES, FACTS, rpsResult, pickRps, slotsSpin,
  pickTrivia, triviaAnswer, newGuessGame, guessNumber, newHangman,
  hangmanDisplay, hangmanGuess, pickJoke, pickFact, V6Phase4Store,
};
