/**
 * v6_phase6.js - dashboard bundle, setup checklist, searchable help
 * (v6 Phase 6). Mirrors v6_phase6.py exactly. No discord.js import.
 */
const { DatabaseSync } = require('node:sqlite');


const V5_COMMANDS = [["help", "Overview"], ["activity", "Overview"], ["top", "People"], ["channels", "Channels"], ["heatmap", "Overview"], ["member", "People"], ["activity_scan", "Mod"], ["activity_report", "Mod"], ["activity_export", "Mod"], ["health", "Overview"], ["trend", "Overview"], ["streaks", "People"], ["engagement", "Overview"], ["voice_top", "People"], ["reactions_top", "People"], ["dead_channels", "Channels"], ["inactive", "Mod"], ["retention", "People"], ["segments", "Overview"], ["dashboard_export", "Mod"], ["warn", "Moderation"], ["warnings", "Moderation"], ["clear_warnings", "Moderation"], ["kick", "Moderation"], ["ban", "Moderation"], ["unban", "Moderation"], ["timeout", "Moderation"], ["untimeout", "Moderation"], ["purge", "Moderation"], ["slowmode", "Moderation"], ["lock", "Moderation"], ["unlock", "Moderation"], ["modlog", "Moderation"], ["antinuke_status", "Anti-nuke"], ["antinuke_whitelist_add", "Anti-nuke"], ["antinuke_whitelist_remove", "Anti-nuke"], ["antinuke_whitelist", "Anti-nuke"], ["lockdown", "Anti-nuke"], ["unlockdown", "Anti-nuke"], ["antinuke_test", "Anti-nuke"], ["set_welcome", "Welcome"], ["set_goodbye", "Welcome"], ["welcome_test", "Welcome"], ["goodbye_test", "Welcome"], ["autorole", "Welcome"], ["welcome_config", "Welcome"], ["set_levelup", "Leveling"], ["rank", "Leveling"], ["levels_top", "Leveling"], ["ping", "Utility"], ["serverinfo", "Utility"], ["userinfo", "Utility"], ["avatar", "Utility"], ["botinfo", "Utility"], ["poll", "Community"], ["suggest", "Community"], ["set_suggestions", "Community"], ["afk", "Community"], ["remind", "Community"], ["eightball", "Fun"], ["coinflip", "Fun"], ["roll", "Fun"]];
const V6_GROUPS = {"ticket": ["Tickets", ["setup", "panel", "open", "claim", "close", "add", "remove", "list", "transcript"], "support help private channel transcript"], "giveaway": ["Giveaways", ["create", "enter", "end", "reroll", "cancel", "list"], "prize winner raffle contest"], "roles": ["Roles", ["create", "add", "remove", "list", "post", "delete"], "button reaction self assign panel colour"], "economy": ["Economy", ["balance", "daily", "work", "deposit", "withdraw", "transfer", "leaderboard"], "coins money wallet bank rich"], "shop": ["Shop", ["list", "add", "remove", "buy", "inventory"], "buy item role store"], "profile": ["Profile", ["view", "bio", "color", "achievements"], "card badge unlock"], "starboard": ["Starboard", ["setup", "config", "top"], "star best messages highlight"], "birthday": ["Birthdays", ["setup", "set", "remove", "list", "upcoming"], "cake celebrate age"], "tempvoice": ["Temp voice", ["setup", "name", "limit", "lock", "unlock", "claim"], "join create voice channel owner"], "invites": ["Invites", ["view", "leaderboard", "reset"], "invite tracker who invited"], "game": ["Games", ["rps", "slots", "trivia", "guess_start", "guess", "hangman", "hangman_guess", "stats", "leaderboard", "joke", "fact"], "fun play points quiz"], "tools": ["Tools", ["calc", "timestamp", "color", "choose", "todo_add", "todo_list", "todo_done", "todo_remove"], "calculator utility todo list picker"], "automod": ["AutoMod", ["config", "set", "word_add", "word_remove", "word_list", "exempt_role"], "spam filter blocked words caps mentions"], "rewards": ["Level rewards", ["add", "remove", "list", "check"], "level role xp grant"], "dashboard": ["Dashboard", ["summary", "export"], "json bundle stats web"], "setup": ["Setup", ["check", "apply", "guide"], "wizard configure install checklist"]};
const KEYWORDS = {"activity": "stats overview messages", "health": "score grade", "rank": "level xp profile", "levels_top": "xp leaderboard", "warn": "warning strike", "timeout": "mute", "purge": "clear delete messages", "lockdown": "raid emergency", "autorole": "join role", "set_welcome": "join greeting", "poll": "vote", "remind": "reminder timer", "dashboard_export": "json bundle web"};
const SETUP_ITEMS = [["welcome", "Welcome channel", "/set_welcome or /setup apply"], ["suggestions", "Suggestions channel", "/set_suggestions or /setup apply"], ["mod_log", "Mod-log channel", "create #mod-log or /setup apply"], ["tickets", "Tickets configured", "/ticket setup + /ticket panel"], ["starboard", "Starboard channel", "/starboard setup"], ["birthdays", "Birthday channel", "/birthday setup"], ["tempvoice", "Temp-voice hub", "/tempvoice setup"], ["automod", "AutoMod tuned", "/automod set"], ["rewards", "Level rewards", "/rewards add"], ["shop", "Shop items", "/shop add"], ["role_panels", "Role panels", "/roles create + /roles add"], ["autorole", "Autorole for new members", "/autorole"]];
const SETUP_GUIDES = {"start": "\ud83d\ude80 **Getting started**\n1. Run `/setup check` to see what is missing.\n2. Run `/setup apply confirm:True` (Manage Server) to create the standard channels safely \u2014 existing ones are kept.\n3. Run `/activity_scan` once to backfill activity.\n4. Configure tickets, starboard and rewards (see other guides).", "tickets": "\ud83c\udfab **Tickets**\n1. `/ticket setup category:#Tickets support_role:@Support log_channel:#ticket-logs max_open:3`\n2. `/ticket panel` in your support channel.\n3. I need **Manage Channels**. Transcripts post to the log channel and DM the opener on close.", "giveaways": "\ud83c\udf89 **Giveaways**\n`/giveaway create prize:Nitro minutes:1440 winners:1` (Manage Messages). Members tap Enter; it auto-ends, or use `/giveaway end` / `/giveaway reroll`.", "economy": "\ud83e\ude99 **Economy + shop**\nMembers earn with `/economy daily` and `/economy work`. Add prizes with `/shop add name:VIP price:1000 role:@VIP` \u2014 buying grants the role automatically.", "roles": "\ud83c\udfad **Role panels**\n1. `/roles create title:Colours`\n2. `/roles add panel_id:<id> role:@Red emoji:\ud83d\udd34`\nButtons toggle roles; reactions add/remove too. My role must be **above** panel roles with Manage Roles.", "safety": "\ud83d\udee1\ufe0f **Safety**\nAutoMod: `/automod config`, tune with `/automod set`, block words with `/automod word_add`. Anti-nuke defaults to **alert only** \u2014 check `/antinuke_status`, whitelist trusted admins, test on a test server first."};

function commandCatalog() {
  const catalog = [];
  for (const [name, category] of V5_COMMANDS) {
    catalog.push({ invocation: `/${name}`, name, group: null, category,
      keywords: KEYWORDS[name] || '' });
  }
  for (const [group, [category, subs, keywords]] of Object.entries(V6_GROUPS)) {
    for (const sub of subs) {
      catalog.push({ invocation: `/${group} ${sub}`, name: sub, group,
        category, keywords });
    }
  }
  return catalog;
}

function catalogCounts() {
  const catalog = commandCatalog();
  return {
    actions: catalog.length,
    top_level: V5_COMMANDS.length + Object.keys(V6_GROUPS).length,
    v5_top_level: V5_COMMANDS.length,
    v6_groups: Object.keys(V6_GROUPS).length,
    v6_subcommands: catalog.length - V5_COMMANDS.length,
  };
}

function searchCommands(query, limit = 15) {
  const catalog = commandCatalog();
  const text = String(query || '').trim().toLowerCase().replace(/^\//, '');
  if (!text) return catalog.slice(0, Number(limit));
  const tokens = text.split(/\s+/);
  const scored = [];
  for (const entry of catalog) {
    const haystack = `${entry.invocation} ${entry.category} ${entry.keywords}`.toLowerCase();
    const invocation = entry.invocation.toLowerCase().replace(/^\//, '');
    let score = 0;
    if (invocation === text) score += 100;
    if (invocation.startsWith(text)) score += 50;
    for (const token of tokens) {
      if (invocation.includes(token)) score += 20;
      if (entry.category.toLowerCase().includes(token)) score += 10;
      if (entry.keywords.includes(token)) score += 5;
    }
    if (score && tokens.every((token) => haystack.includes(token) || invocation.includes(token))) {
      scored.push([score, entry]);
    }
  }
  scored.sort((a, b) => b[0] - a[0] || a[1].invocation.localeCompare(b[1].invocation));
  return scored.slice(0, Number(limit)).map((pair) => pair[1]);
}

function evaluateSetup(state) {
  const items = SETUP_ITEMS.map(([key, label, fix]) => ({
    key, label, fix, done: Boolean((state || {})[key]),
  }));
  const done = items.filter((i) => i.done).length;
  return {
    items, done, total: items.length,
    pct: items.length ? Math.round((done / items.length) * 100) : 100,
    next: items.filter((i) => !i.done).slice(0, 3),
  };
}

function setupGuide(topic = null) {
  const key = String(topic || 'start').trim().toLowerCase();
  if (!(key in SETUP_GUIDES)) {
    throw new Error(`Guide topics: ${Object.keys(SETUP_GUIDES).sort().join(', ')}`);
  }
  return SETUP_GUIDES[key];
}

const COUNT_QUERIES = {
  tickets_open: "SELECT COUNT(*) AS c FROM tickets WHERE guild_id=? AND status != 'closed'",
  tickets_total: 'SELECT COUNT(*) AS c FROM tickets WHERE guild_id=?',
  giveaways_active: "SELECT COUNT(*) AS c FROM giveaways WHERE guild_id=? AND status='active'",
  role_panels: 'SELECT COUNT(*) AS c FROM role_panels WHERE guild_id=?',
  economy_accounts: 'SELECT COUNT(*) AS c FROM economy_accounts WHERE guild_id=?',
  coins_in_circulation: 'SELECT COALESCE(SUM(wallet+bank),0) AS c FROM economy_accounts WHERE guild_id=?',
  shop_items: 'SELECT COUNT(*) AS c FROM shop_items WHERE guild_id=? AND active=1',
  starboard_posts: 'SELECT COUNT(*) AS c FROM starboard_posts WHERE guild_id=?',
  birthdays_saved: 'SELECT COUNT(*) AS c FROM birthdays WHERE guild_id=?',
  tempvoice_active: 'SELECT COUNT(*) AS c FROM tempvoice_channels WHERE guild_id=?',
  invites_tracked: 'SELECT COALESCE(SUM(invites),0) AS c FROM invite_credits WHERE guild_id=?',
  game_points_total: 'SELECT COALESCE(SUM(points),0) AS c FROM game_stats WHERE guild_id=?',
  level_rewards: 'SELECT COUNT(*) AS c FROM level_rewards WHERE guild_id=?',
  todos_open: 'SELECT COUNT(*) AS c FROM todos WHERE guild_id=? AND done=0',
};

function guildCounts(dbPath, guildId) {
  const counts = {};
  const db = new DatabaseSync(dbPath);
  try {
    for (const [key, query] of Object.entries(COUNT_QUERIES)) {
      try { counts[key] = db.prepare(query).get(String(guildId)).c; }
      catch { counts[key] = 0; }
    }
  } finally { db.close(); }
  return counts;
}

function buildDashboardBundle(baseBundle, guildId, counts, setup,
  { version = '6.0.0', generatedAt = null } = {}) {
  const bundle = { ...(baseBundle || {}) };
  bundle.universal_bot = {
    version,
    guild_id: String(guildId),
    generated_at: generatedAt || new Date().toISOString(),
    commands: catalogCounts(),
    counts: { ...(counts || {}) },
    setup: {
      done: (setup || {}).done || 0,
      total: (setup || {}).total || 0,
      pct: (setup || {}).pct || 0,
    },
  };
  return bundle;
}

module.exports = {
  V5_COMMANDS, V6_GROUPS, SETUP_ITEMS, SETUP_GUIDES, commandCatalog,
  catalogCounts, searchCommands, evaluateSetup, setupGuide, guildCounts,
  buildDashboardBundle,
};
