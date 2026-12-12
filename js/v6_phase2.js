/**
 * v6_phase2.js - economy, shop, profiles, achievements (v6 Phase 2).
 * Mirrors v6_phase2.py exactly. No discord.js import here.
 */
const { DatabaseSync } = require('node:sqlite');

const DEFAULT_DAILY_AMOUNT = 250;
const DAILY_STREAK_BONUS = 25;
const MAX_DAILY_STREAK_BONUS_DAYS = 7;
const DEFAULT_WORK_COOLDOWN_SECONDS = 3600;
const MAX_AMOUNT = 1000000000;
const MAX_SHOP_PRICE = 1000000000;
const MAX_SHOP_ITEMS = 100;
const MAX_BIO = 300;

const JOBS = [
  ['🍕 Pizza delivery', 80, 180],
  ['🎮 Game tester', 100, 220],
  ['🧹 Server cleaner', 60, 140],
  ['🎨 Emoji artist', 90, 200],
  ['🤖 Bot babysitter', 120, 260],
  ['📦 Package sorter', 70, 160],
  ['🎧 Playlist curator', 80, 190],
  ['🏆 Tournament referee', 110, 240],
];

const ACHIEVEMENTS = [
  ['first_coins', '🪙 First Coins', 'Hold 100 coins', 'net_worth', 100],
  ['saver', '🏦 Saver', 'Bank 5,000 coins', 'bank', 5000],
  ['rich', '💎 Rich', 'Hold 10,000 coins', 'net_worth', 10000],
  ['worker', '💼 Worker', 'Work 10 shifts', 'work_count', 10],
  ['daily_7', '📅 Week Streak', '7-day daily streak', 'daily_streak', 7],
  ['shopper', '🛒 Shopper', 'Buy 5 shop items', 'purchase_count', 5],
  ['generous', '🎁 Generous', 'Transfer 1,000 coins total', 'transfer_sent_total', 1000],
];

function validateAmount(amount, label = 'Amount') {
  const v = Number(amount);
  if (!Number.isInteger(v)) throw new Error(`${label} must be a whole number`);
  if (v <= 0) throw new Error(`${label} must be more than 0`);
  if (v > MAX_AMOUNT) throw new Error(`${label} is too large (max ${MAX_AMOUNT.toLocaleString('en-US')})`);
  return v;
}

function parseAmountOrAll(value, available) {
  if (typeof value === 'string' && value.trim().toLowerCase() === 'all') {
    if (Number(available) <= 0) throw new Error('You have nothing to move');
    return Number(available);
  }
  return validateAmount(value);
}

function dailyReward(streak, base = DEFAULT_DAILY_AMOUNT) {
  const s = Math.max(1, Math.trunc(Number(streak)) || 1);
  return Number(base) + Math.min(s - 1, MAX_DAILY_STREAK_BONUS_DAYS) * DAILY_STREAK_BONUS;
}

function pickJob(index = null, reward = null, rng = null) {
  const rand = rng || Math.random;
  const idx = index === null || index === undefined
    ? Math.floor(rand() * JOBS.length) : Math.trunc(Number(index));
  const [name, low, high] = JOBS[((idx % JOBS.length) + JOBS.length) % JOBS.length];
  const amount = reward === null || reward === undefined
    ? low + Math.floor(rand() * (high - low + 1)) : Math.trunc(Number(reward));
  if (amount < low || amount > high) throw new Error(`Injected reward must be ${low}-${high} for ${name}`);
  return { job: name, amount };
}

function cleanBio(bio) {
  const text = String(bio || '').trim();
  if (text.length > MAX_BIO) throw new Error(`Bio must be ${MAX_BIO} characters or less`);
  return text;
}

function cleanProfileColor(color) {
  const text = String(color || '').trim();
  if (!text) return '';
  const match = text.match(/^(?:#|0x)?([0-9a-fA-F]{6})$/);
  if (!match) throw new Error('Colour must be a hex value like #5865F2');
  return `#${match[1].toUpperCase()}`;
}

function achievementProgress(stats) {
  return ACHIEVEMENTS.map(([key, name, description, stat, threshold]) => {
    const current = Number((stats || {})[stat] || 0);
    return {
      key, name, description, stat,
      current: Math.min(current, threshold), threshold,
      unlocked: current >= threshold,
    };
  });
}

class V6Phase2Store {
  constructor(dbPath) {
    this.db = new DatabaseSync(dbPath);
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS economy_accounts (
        guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
        username TEXT NOT NULL DEFAULT '', wallet INTEGER NOT NULL DEFAULT 0,
        bank INTEGER NOT NULL DEFAULT 0, last_daily_date TEXT NOT NULL DEFAULT '',
        daily_streak INTEGER NOT NULL DEFAULT 0, daily_count INTEGER NOT NULL DEFAULT 0,
        last_work_ts REAL NOT NULL DEFAULT 0, work_count INTEGER NOT NULL DEFAULT 0,
        purchase_count INTEGER NOT NULL DEFAULT 0,
        transfer_sent_total INTEGER NOT NULL DEFAULT 0,
        total_earned INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (guild_id, user_id));
      CREATE TABLE IF NOT EXISTS economy_transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL,
        user_id TEXT NOT NULL, kind TEXT NOT NULL, amount INTEGER NOT NULL,
        detail TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS shop_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id TEXT NOT NULL,
        name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
        price INTEGER NOT NULL, role_id TEXT, stock INTEGER NOT NULL DEFAULT -1,
        created_by TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1,
        created_ts TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS inventory (
        guild_id TEXT NOT NULL, user_id TEXT NOT NULL, item_id INTEGER NOT NULL,
        qty INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (guild_id, user_id, item_id));
      CREATE TABLE IF NOT EXISTS profiles (
        guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
        bio TEXT NOT NULL DEFAULT '', color TEXT NOT NULL DEFAULT '',
        updated_ts TEXT NOT NULL DEFAULT '', PRIMARY KEY (guild_id, user_id));
      CREATE TABLE IF NOT EXISTS user_achievements (
        guild_id TEXT NOT NULL, user_id TEXT NOT NULL,
        achievement_key TEXT NOT NULL, unlocked_ts TEXT NOT NULL,
        PRIMARY KEY (guild_id, user_id, achievement_key));
    `);
  }

  close() { this.db.close(); }

  log(guildId, userId, kind, amount, detail = '') {
    this.db.prepare(`INSERT INTO economy_transactions
      (guild_id, user_id, kind, amount, detail, ts) VALUES (?,?,?,?,?,?)`)
      .run(String(guildId), String(userId), kind, Number(amount),
        String(detail || '').slice(0, 200), new Date().toISOString());
  }

  getAccount(guildId, userId, username = '') {
    this.db.prepare(`INSERT OR IGNORE INTO economy_accounts
      (guild_id, user_id, username) VALUES (?,?,?)`)
      .run(String(guildId), String(userId), username || '');
    if (username) {
      this.db.prepare('UPDATE economy_accounts SET username=? WHERE guild_id=? AND user_id=?')
        .run(username, String(guildId), String(userId));
    }
    const row = this.db.prepare('SELECT * FROM economy_accounts WHERE guild_id=? AND user_id=?')
      .get(String(guildId), String(userId));
    row.net_worth = row.wallet + row.bank;
    return row;
  }

  save(acct) {
    this.db.prepare(`UPDATE economy_accounts SET wallet=?, bank=?,
      last_daily_date=?, daily_streak=?, daily_count=?, last_work_ts=?,
      work_count=?, purchase_count=?, transfer_sent_total=?, total_earned=?
      WHERE guild_id=? AND user_id=?`)
      .run(acct.wallet, acct.bank, acct.last_daily_date, acct.daily_streak,
        acct.daily_count, acct.last_work_ts, acct.work_count,
        acct.purchase_count, acct.transfer_sent_total, acct.total_earned,
        acct.guild_id, acct.user_id);
  }

  addCoins(guildId, userId, amount, { kind = 'grant', username = '', detail = '' } = {}) {
    const value = validateAmount(amount);
    const acct = this.getAccount(guildId, userId, username);
    acct.wallet += value;
    acct.total_earned += value;
    this.save(acct);
    this.log(guildId, userId, kind, value, detail);
    return this.getAccount(guildId, userId);
  }

  claimDaily(guildId, userId, { username = '', today = null, base = DEFAULT_DAILY_AMOUNT } = {}) {
    const day = today || new Date().toISOString().slice(0, 10);
    const acct = this.getAccount(guildId, userId, username);
    if (acct.last_daily_date === day) {
      throw new Error('Daily already claimed today (UTC) - come back tomorrow');
    }
    let streak = 1;
    if (acct.last_daily_date) {
      const diff = (Date.parse(`${day}T00:00:00Z`)
        - Date.parse(`${acct.last_daily_date}T00:00:00Z`)) / 86400000;
      if (diff === 1) streak = acct.daily_streak + 1;
    }
    const amount = dailyReward(streak, base);
    acct.wallet += amount;
    acct.total_earned += amount;
    acct.last_daily_date = day;
    acct.daily_streak = streak;
    acct.daily_count += 1;
    this.save(acct);
    this.log(guildId, userId, 'daily', amount, `streak ${streak}`);
    return { amount, streak, account: this.getAccount(guildId, userId) };
  }

  work(guildId, userId, {
    username = '', now = null,
    cooldownSeconds = DEFAULT_WORK_COOLDOWN_SECONDS,
    jobIndex = null, reward = null, rng = null,
  } = {}) {
    const ts = now === null || now === undefined ? Date.now() / 1000 : Number(now);
    const acct = this.getAccount(guildId, userId, username);
    const wait = acct.last_work_ts + cooldownSeconds - ts;
    if (wait > 0) throw new Error(`You are tired - work again in ${Math.floor(wait / 60) + 1} minute(s)`);
    const { job, amount } = pickJob(jobIndex, reward, rng);
    acct.wallet += amount;
    acct.total_earned += amount;
    acct.last_work_ts = ts;
    acct.work_count += 1;
    this.save(acct);
    this.log(guildId, userId, 'work', amount, job);
    return { job, amount, account: this.getAccount(guildId, userId) };
  }

  deposit(guildId, userId, amount, username = '') {
    const acct = this.getAccount(guildId, userId, username);
    const value = parseAmountOrAll(amount, acct.wallet);
    if (value > acct.wallet) throw new Error(`You only have ${acct.wallet.toLocaleString('en-US')} in your wallet`);
    acct.wallet -= value;
    acct.bank += value;
    this.save(acct);
    this.log(guildId, userId, 'deposit', value);
    return this.getAccount(guildId, userId);
  }

  withdraw(guildId, userId, amount, username = '') {
    const acct = this.getAccount(guildId, userId, username);
    const value = parseAmountOrAll(amount, acct.bank);
    if (value > acct.bank) throw new Error(`You only have ${acct.bank.toLocaleString('en-US')} in your bank`);
    acct.bank -= value;
    acct.wallet += value;
    this.save(acct);
    this.log(guildId, userId, 'withdraw', value);
    return this.getAccount(guildId, userId);
  }

  transfer(guildId, fromId, toId, amount, { fromName = '', toName = '' } = {}) {
    if (String(fromId) === String(toId)) throw new Error('You cannot transfer coins to yourself');
    const value = validateAmount(amount);
    const sender = this.getAccount(guildId, fromId, fromName);
    if (value > sender.wallet) {
      throw new Error(`You only have ${sender.wallet.toLocaleString('en-US')} in your wallet (withdraw from bank first)`);
    }
    const receiver = this.getAccount(guildId, toId, toName);
    sender.wallet -= value;
    sender.transfer_sent_total += value;
    receiver.wallet += value;
    this.save(sender);
    this.save(receiver);
    this.log(guildId, fromId, 'transfer_out', -value, String(toId));
    this.log(guildId, toId, 'transfer_in', value, String(fromId));
    return {
      sender: this.getAccount(guildId, fromId),
      receiver: this.getAccount(guildId, toId), amount: value,
    };
  }

  leaderboard(guildId, limit = 10) {
    return this.db.prepare(`SELECT *, (wallet + bank) AS net_worth
      FROM economy_accounts WHERE guild_id=?
      ORDER BY net_worth DESC, wallet DESC LIMIT ?`).all(String(guildId), Number(limit));
  }

  addShopItem({ guildId, name, price, description = '', roleId = null, stock = -1, createdBy = '' }) {
    const cleanName = String(name || '').trim();
    if (!cleanName || cleanName.length > 100) throw new Error('Shop item name must be 1-100 characters');
    const value = validateAmount(price, 'Price');
    if (value > MAX_SHOP_PRICE) throw new Error('Price is too large');
    const stockValue = Math.trunc(Number(stock));
    if (stockValue < -1 || stockValue === 0) throw new Error('Stock must be -1 (unlimited) or 1+');
    const count = this.db.prepare('SELECT COUNT(*) c FROM shop_items WHERE guild_id=? AND active=1')
      .get(String(guildId)).c;
    if (count >= MAX_SHOP_ITEMS) throw new Error(`Shop is full (${MAX_SHOP_ITEMS} items)`);
    const info = this.db.prepare(`INSERT INTO shop_items
      (guild_id, name, description, price, role_id, stock, created_by, created_ts)
      VALUES (?,?,?,?,?,?,?,?)`)
      .run(String(guildId), cleanName, String(description || '').slice(0, 500), value,
        roleId ? String(roleId) : null, stockValue, String(createdBy || ''),
        new Date().toISOString());
    return this.getShopItem(Number(info.lastInsertRowid));
  }

  getShopItem(itemId) {
    return this.db.prepare('SELECT * FROM shop_items WHERE id=?').get(Number(itemId)) || null;
  }

  listShopItems(guildId, limit = 25) {
    return this.db.prepare(`SELECT * FROM shop_items WHERE guild_id=? AND active=1
      ORDER BY price, id LIMIT ?`).all(String(guildId), Number(limit));
  }

  removeShopItem(guildId, itemId) {
    const changes = this.db.prepare(`UPDATE shop_items SET active=0
      WHERE id=? AND guild_id=? AND active=1`).run(Number(itemId), String(guildId)).changes;
    if (!changes) throw new Error('Shop item not found');
    return true;
  }

  buyItem(guildId, userId, itemId, { qty = 1, username = '' } = {}) {
    const quantity = validateAmount(qty, 'Quantity');
    if (quantity > 100) throw new Error('Quantity must be 100 or less');
    const item = this.getShopItem(itemId);
    if (!item || String(item.guild_id) !== String(guildId) || !item.active) {
      throw new Error('Shop item not found');
    }
    if (item.stock !== -1 && item.stock < quantity) throw new Error(`Only ${item.stock} left in stock`);
    const total = item.price * quantity;
    const acct = this.getAccount(guildId, userId, username);
    if (total > acct.wallet) {
      throw new Error(`That costs ${total.toLocaleString('en-US')} but your wallet has ${acct.wallet.toLocaleString('en-US')} (withdraw from bank first)`);
    }
    acct.wallet -= total;
    acct.purchase_count += quantity;
    this.save(acct);
    if (item.stock !== -1) {
      this.db.prepare('UPDATE shop_items SET stock=stock-? WHERE id=?').run(quantity, Number(itemId));
    }
    this.db.prepare(`INSERT INTO inventory (guild_id, user_id, item_id, qty)
      VALUES (?,?,?,?) ON CONFLICT(guild_id, user_id, item_id)
      DO UPDATE SET qty=qty+excluded.qty`)
      .run(String(guildId), String(userId), Number(itemId), quantity);
    this.log(guildId, userId, 'shop_buy', -total, item.name);
    return {
      item: this.getShopItem(itemId), qty: quantity, total,
      account: this.getAccount(guildId, userId),
    };
  }

  listInventory(guildId, userId) {
    return this.db.prepare(`SELECT i.qty, s.* FROM inventory i
      JOIN shop_items s ON s.id = i.item_id
      WHERE i.guild_id=? AND i.user_id=? AND i.qty > 0 ORDER BY s.name`)
      .all(String(guildId), String(userId));
  }

  getProfile(guildId, userId) {
    return this.db.prepare('SELECT * FROM profiles WHERE guild_id=? AND user_id=?')
      .get(String(guildId), String(userId))
      || { guild_id: String(guildId), user_id: String(userId), bio: '', color: '', updated_ts: '' };
  }

  setProfile(guildId, userId, { bio = null, color = null } = {}) {
    const profile = this.getProfile(guildId, userId);
    if (bio !== null && bio !== undefined) profile.bio = cleanBio(bio);
    if (color !== null && color !== undefined) profile.color = cleanProfileColor(color);
    this.db.prepare(`INSERT INTO profiles (guild_id, user_id, bio, color, updated_ts)
      VALUES (?,?,?,?,?) ON CONFLICT(guild_id, user_id) DO UPDATE SET
      bio=excluded.bio, color=excluded.color, updated_ts=excluded.updated_ts`)
      .run(String(guildId), String(userId), profile.bio, profile.color,
        new Date().toISOString());
    return this.getProfile(guildId, userId);
  }

  statsFor(guildId, userId, username = '') {
    const acct = this.getAccount(guildId, userId, username);
    return {
      net_worth: acct.net_worth, wallet: acct.wallet, bank: acct.bank,
      work_count: acct.work_count, daily_streak: acct.daily_streak,
      daily_count: acct.daily_count, purchase_count: acct.purchase_count,
      transfer_sent_total: acct.transfer_sent_total,
      total_earned: acct.total_earned,
    };
  }

  evaluateAchievements(guildId, userId, username = '') {
    const progress = achievementProgress(this.statsFor(guildId, userId, username));
    const already = new Set(this.db.prepare(`SELECT achievement_key
      FROM user_achievements WHERE guild_id=? AND user_id=?`)
      .all(String(guildId), String(userId)).map((r) => r.achievement_key));
    const newly = [];
    for (const item of progress) {
      item.unlocked = item.unlocked || already.has(item.key);
      if (item.unlocked && !already.has(item.key)) {
        this.db.prepare(`INSERT OR IGNORE INTO user_achievements
          (guild_id, user_id, achievement_key, unlocked_ts) VALUES (?,?,?,?)`)
          .run(String(guildId), String(userId), item.key, new Date().toISOString());
        newly.push(item);
      }
    }
    return { progress, newly };
  }
}

module.exports = {
  DEFAULT_DAILY_AMOUNT, DAILY_STREAK_BONUS, MAX_DAILY_STREAK_BONUS_DAYS,
  DEFAULT_WORK_COOLDOWN_SECONDS, MAX_AMOUNT, MAX_SHOP_PRICE, MAX_SHOP_ITEMS,
  MAX_BIO, JOBS, ACHIEVEMENTS, validateAmount, parseAmountOrAll,
  dailyReward, pickJob, cleanBio, cleanProfileColor, achievementProgress,
  V6Phase2Store,
};
