/**
 * Universal Bot - JS version (discord.js v14), v6: tickets/giveaways/roles/
 * economy/shop/starboard/birthdays/temp voice/invites/games/tools/AutoMod
 * config/level rewards/dashboard/setup wizard/searchable help.
 * One bot for any server. Mirrors bot.py exactly: same 150 slash actions
 * (62 v5 top-level + 88 v6 subcommands in 16 groups = 78 top-level),
 * same tracking, same SQLite data. (Repo name is unchanged.)
 *
 * UI v3: every reply is a designed embed (shared author / footer /
 * timestamp / colour system, progress bars, medal badges, sparklines).
 * /activity, /health and /trend have 7/14/30/90-day period buttons
 * (customId "period:<command>:<days>") that re-render in place.
 * List commands are paginated ranked embeds with Prev/Next buttons
 * (customId "page:<command>:<days>:<limit>:<page>"). /help is grouped.
 *
 * Commands: /help, /activity, /top, /channels, /heatmap, /member,
 * /activity_scan (mod), /activity_report (mod), /activity_export (mod),
 * /health, /trend, /streaks, /engagement, /voice_top, /reactions_top,
 * /dead_channels, /inactive (mod), /retention, /segments,
 * /dashboard_export (mod), moderation (/warn /warnings
 * /clear_warnings /kick /ban /unban /timeout /untimeout /purge
 * /slowmode /lock /unlock /modlog + AutoMod), anti-nuke
 * (/antinuke_status /antinuke_whitelist_add /antinuke_whitelist_remove
 * /antinuke_whitelist /lockdown /unlockdown /antinuke_test;
 * alert-only by default), welcome/goodbye (/set_welcome /set_goodbye
 * /welcome_test /goodbye_test /autorole /welcome_config /set_levelup),
 * leveling (/rank /levels_top), utility (/ping /serverinfo /userinfo
 * /avatar /botinfo), community (/poll /suggest /set_suggestions /afk
 * /remind) and fun (/eightball /coinflip /roll).
 *
 * Setup: see README.md in this folder. Needs Message Content + Server
 * Members + Voice States intents, and a token in .env. Welcome/goodbye
 * need Server Members; autorole needs Manage Roles above the role.
 * Never share the token.
 */
const { ActionRowBuilder, AttachmentBuilder, AuditLogEvent, ButtonBuilder, ButtonStyle, ChannelType, Client, EmbedBuilder, GatewayIntentBits, Partials, PermissionFlagsBits, REST, Routes, SlashCommandBuilder } = require('discord.js');
const config = require('./config');
const { ActivityStore } = require('./activity');
const { ModerationStore, checkMessage, escalationFor } = require('./moderation');
const { AntiNukeStore, DEFAULT_THRESHOLDS } = require('./antinuke');
const {
  GuildSettingsStore, buildGoodbyeEmbedData, buildWelcomeEmbedData,
  formatDuration, isValidColor, parseColor,
} = require('./welcome');
const {
  UniversalStore, coinflip, createPoll, eightball, pollResults, rollDice, votePoll,
} = require('./universal');
const {
  DEFAULT_MAX_OPEN_TICKETS, V6Phase1Store, canAssignRole, canCloseTicket,
  formatTranscript, isGiveawayManager, isTicketStaff, ticketChannelName,
  validateMaxOpenTickets,
} = require('./v6_phase1');
const { V6Phase2Store } = require('./v6_phase2');
const {
  V6Phase3Store, birthdayText, canManageTempvoice, daysUntilBirthday,
  findUsedInvite, renderTempvoiceName, starboardAction, validateVoiceLimit,
} = require('./v6_phase3');
const {
  RPS_EMOJI, V6Phase4Store, guessNumber, hangmanDisplay, hangmanGuess,
  newGuessGame, newHangman, pickFact, pickJoke, pickRps, pickTrivia,
  rpsResult, slotsSpin, triviaAnswer,
} = require('./v6_phase4');
const {
  V6Phase5Store, calculate, chooseOption, colorInfo,
  discordTimestampFormats, parseTimestamp,
} = require('./v6_phase5');
const {
  buildDashboardBundle, evaluateSetup, guildCounts, searchCommands, setupGuide,
} = require('./v6_phase6');

const TOKEN = config.DISCORD_TOKEN;
const GUILD_ID = config.GUILD_ID;
const VALID_DAYS = [7, 14, 30, 90];
const PAGE_SIZE = 10;

// ---------- Embed design system (mirrored in bot.py) ----------
const BLURPLE = 0x5865f2;
const GREEN = 0x57f287;
const ORANGE = 0xfee75c;
const RED = 0xed4245;
const AUTHOR = 'Universal Bot';
const FOOTER_TAG = 'Universal Bot • Tracked live in your server';

const store = new ActivityStore(config.DB_PATH);
const modStore = new ModerationStore(config.DB_PATH);
const nukeStore = new AntiNukeStore(config.DB_PATH);
const settingsStore = new GuildSettingsStore(config.DB_PATH);
const universalStore = new UniversalStore(config.DB_PATH);
const phase1Store = new V6Phase1Store(config.DB_PATH);
const phase2Store = new V6Phase2Store(config.DB_PATH);
const phase3Store = new V6Phase3Store(config.DB_PATH);
const phase4Store = new V6Phase4Store(config.DB_PATH);
const phase5Store = new V6Phase5Store(config.DB_PATH);
const BOT_VERSION = '6.0.0';
// Selectable actions = v5 62 + v6 subcommands; top-level stays <100.
const COMMAND_COUNT = 150;
const TOP_LEVEL_COMMAND_COUNT = 78;
const START_TIME = Date.now();
const recentMessages = new Map(); // AutoMod spam tracking

function snapDays(value) {
  const v = Math.max(1, value || config.DEFAULT_DAYS);
  return VALID_DAYS.reduce((best, d) => (Math.abs(d - v) < Math.abs(best - v) ? d : best));
}

function baseEmbed(title, { description, days, colour = BLURPLE, page, totalPages, footerExtra } = {}) {
  const embed = new EmbedBuilder()
    .setTitle(title)
    .setColor(colour)
    .setAuthor({ name: AUTHOR })
    .setTimestamp(new Date());
  if (description) embed.setDescription(description);
  const parts = [];
  if (days !== undefined && days !== null) parts.push(`Last ${days} days`);
  if (page && totalPages) parts.push(`Page ${page} of ${totalPages}`);
  if (footerExtra) parts.push(footerExtra);
  parts.push(FOOTER_TAG);
  embed.setFooter({ text: parts.join(' • ') });
  return embed;
}

function emptyEmbed(title, message, days) {
  return baseEmbed(title, { description: message, days, colour: ORANGE });
}

function bar(value, peak, width = 10) {
  if (!peak || peak <= 0) return '▱'.repeat(width);
  const filled = value ? Math.min(width, Math.max(1, Math.round((value / peak) * width))) : 0;
  return '▰'.repeat(filled) + '▱'.repeat(width - filled);
}

function pctBar(pct, width = 10) {
  if (pct === null || pct === undefined) return '▱'.repeat(width);
  const filled = Math.min(width, Math.max(0, Math.round((pct / 100) * width)));
  return '▰'.repeat(filled) + '▱'.repeat(width - filled);
}

function rankBadge(i) {
  return ['🥇', '🥈', '🥉'][i - 1] || `\`#${i}\``;
}

function deltaText(delta) {
  if (delta === null || delta === undefined) return '— no previous period';
  return `${delta >= 0 ? '▲' : '▼'} ${Math.abs(delta)}% vs previous period`;
}

function fmt(n) { return Number(n).toLocaleString('en-US'); }

function sparkline(values) {
  const blocks = '▁▂▃▄▅▆▇█';
  const peak = Math.max(...values, 0);
  if (!values.length || peak === 0) return blocks[0].repeat(values.length);
  return values.map((v) => blocks[Math.min(7, Math.floor((v / peak) * 7.999))]).join('');
}

function totalPages(count, perPage = PAGE_SIZE) {
  return Math.max(1, Math.ceil(count / perPage));
}

function pageSlice(rows, page, perPage = PAGE_SIZE) {
  const clamped = Math.max(1, Math.min(page, totalPages(rows.length, perPage)));
  const start = (clamped - 1) * perPage;
  return { rows: rows.slice(start, start + perPage), page: clamped, start };
}

// ---------- Interactive components ----------

function periodRow(command, activeDays) {
  return new ActionRowBuilder().addComponents(
    VALID_DAYS.map((d) => new ButtonBuilder()
      .setCustomId(`period:${command}:${d}`)
      .setLabel(`${d}d`)
      .setStyle(d === activeDays ? ButtonStyle.Primary : ButtonStyle.Secondary)
      .setDisabled(d === activeDays)),
  );
}

function pageRow(command, days, limit, page, pages) {
  return new ActionRowBuilder().addComponents(
    new ButtonBuilder()
      .setCustomId(`page:${command}:${days}:${limit}:${page - 1}`)
      .setLabel('◀ Prev')
      .setStyle(ButtonStyle.Secondary)
      .setDisabled(page <= 1),
    new ButtonBuilder()
      .setCustomId(`page:${command}:${days}:${limit}:${page}:current`)
      .setLabel(`Page ${page} of ${pages}`)
      .setStyle(ButtonStyle.Secondary)
      .setDisabled(true),
    new ButtonBuilder()
      .setCustomId(`page:${command}:${days}:${limit}:${page + 1}`)
      .setLabel('Next ▶')
      .setStyle(ButtonStyle.Secondary)
      .setDisabled(page >= pages),
  );
}

async function replyPaged(interaction, command, days, limit, builder, totalRows) {
  const pages = totalPages(totalRows);
  const payload = { embeds: [builder(1)] };
  if (pages > 1) payload.components = [pageRow(command, days, limit, 1, pages)];
  await interaction.reply(payload);
}

async function replyPeriod(interaction, command, builder, guildId, days, totalMembers) {
  await interaction.reply({
    embeds: [builder(guildId, days, totalMembers)],
    components: [periodRow(command, days)],
  });
}

// ---------- Embed builders (shared by commands + buttons) ----------

function activityEmbed(guildId, days) {
  const d = store.getOverview(guildId, days);
  const dailyValues = Object.keys(d.daily).sort().map((k) => d.daily[k]);
  const description = dailyValues.length
    ? `\`${sparkline(dailyValues)}\`\n${deltaText(d.messagesDeltaPct)}`
    : 'No activity tracked yet — run `/activity_scan` to backfill.';
  return baseEmbed('📊 Server activity', { description, days })
    .addFields(
      { name: '💬 Messages', value: `**${fmt(d.messages)}**`, inline: true },
      { name: '👥 Active members', value: `**${fmt(d.activeMembers)}**`, inline: true },
      { name: '🎙️ Voice minutes', value: `**${fmt(d.voiceMinutes)}**`, inline: true },
      { name: '❤️ Reactions', value: `**${fmt(d.reactions)}**`, inline: true },
      { name: '📈 Growth', value: `**${d.netGrowth >= 0 ? '+' : ''}${d.netGrowth}** net\n+${d.joins} joins · −${d.leaves} leaves`, inline: true },
      { name: '🏆 Top channel', value: d.topChannel[0] ? `**#${d.topChannel[0]}**\n${fmt(d.topChannel[1])} msgs` : 'No data yet', inline: true },
      { name: '🥇 Top member', value: d.topMember[0] ? `**${d.topMember[0]}**\n${fmt(d.topMember[1])} msgs` : 'No data yet', inline: true },
      { name: '🔎 Dig deeper', value: '`/top` · `/channels` · `/heatmap` · `/health` · `/trend`', inline: true },
    );
}

function healthEmbed(guildId, days, totalMembers) {
  const d = store.getHealth(guildId, days, totalMembers);
  const colour = d.score >= 70 ? GREEN : d.score >= 40 ? ORANGE : RED;
  const labels = { activity: '💬 Activity volume', activeRatio: '👥 Active ratio', growth: '📈 Growth', diversity: '📺 Channel diversity', engagement: '❤️ Engagement' };
  const embed = baseEmbed('🩺 Server health', {
    description: `**${d.score}/100 — Grade ${d.grade}**\n\`${pctBar(d.score, 20)}\`\n${d.messagesPerDay} msgs/day${d.activeRatioPct !== null ? ` · ${d.activeRatioPct}% of members active` : ''}`,
    days, colour,
  }).addFields(Object.entries(labels).map(([key, label]) => ({
    name: label, value: `\`${bar(d.components[key], 20)}\` **${d.components[key]}**/20`, inline: false,
  })));
  if (d.tips.length) {
    embed.addFields({ name: '💡 Improve it', value: d.tips.map((t) => `• ${t}`).join('\n').slice(0, 1000), inline: false });
  }
  return embed;
}

function trendEmbed(guildId, days) {
  const d = store.getTrend(guildId, days);
  const colour = d.slopePerDay > 0 ? GREEN : d.slopePerDay < 0 ? RED : BLURPLE;
  const embed = baseEmbed('📈 Activity trend', {
    description: `\`${sparkline(d.daily.map((x) => x.messages))}\``, days, colour,
  }).addFields(
    { name: '📊 Average', value: `**${d.meanPerDay}** msgs/day\n${deltaText(d.messagesDeltaPct)}`, inline: true },
    { name: '🔺 Peak day', value: `**${d.peakDay.day}**\n${fmt(d.peakDay.messages)} msgs`, inline: true },
    { name: '🔻 Quietest day', value: `**${d.quietestDay.day}**\n${fmt(d.quietestDay.messages)} msgs`, inline: true },
    { name: '🧭 Direction', value: `**${d.slopePerDay >= 0 ? '+' : ''}${d.slopePerDay.toFixed(2)}** msgs/day`, inline: true },
    { name: '🔮 Forecast', value: `**~${fmt(d.forecastNext7Days)}** msgs\nnext 7 days`, inline: true },
  );
  if (d.spikes.length) {
    embed.addFields({ name: '🔥 Spike days', value: d.spikes.slice(0, 5).map((s) => `${s.day} (${fmt(s.messages)})`).join(', '), inline: false });
  }
  return embed;
}

function helpEmbed() {
  return baseEmbed('📖 Universal Bot — help', {
    description: '**150 commands, one bot for any server.** Activity commands take an optional `days` (7, 14, 30 or 90; default 30). `/activity`, `/health` and `/trend` have period buttons; leaderboards paginate with Prev/Next.',
  }).addFields(
    { name: '📊 Overview', value: '`/activity` — server overview\n`/health` — health score, grade + tips\n`/trend` — daily trend, spikes, forecast\n`/heatmap` — peak hour + busiest weekday\n`/engagement` — reactions/message, per-member ratios\n`/segments` — power / regular / casual / silent', inline: false },
    { name: '👥 People', value: '`/top` — most active members\n`/member @user` — one member\'s stats\n`/streaks` — active-day streaks\n`/voice_top` — voice leaderboard\n`/reactions_top` — reactions + top emojis\n`/retention` — new joiners who posted', inline: false },
    { name: '📺 Channels', value: '`/channels` — most active channels\n`/dead_channels` — quiet channels to revive or archive', inline: false },
    { name: '🔒 Mod only', value: '`/activity_scan` — backfill from channel history (run first)\n`/activity_report` — post a summary embed\n`/activity_export` — daily CSV download\n`/inactive` — members who posted nothing\n`/dashboard_export` — JSON bundle for the web dashboard', inline: false },
    { name: '🛡️ Moderation', value: '`/warn` · `/warnings` · `/clear_warnings` — warning system\n`/kick` · `/ban` · `/unban` — remove members\n`/timeout` · `/untimeout` — timeouts\n`/purge` · `/slowmode` · `/lock` · `/unlock` — channel control\n`/modlog` — recent mod actions\nAutoMod deletes spam/invites/mention spam/caps automatically', inline: false },
    { name: '🚨 Anti-nuke', value: '`/antinuke_status` — mode, thresholds, recent events\n`/antinuke_whitelist_add` · `/antinuke_whitelist_remove` · `/antinuke_whitelist`\n`/lockdown` · `/unlockdown` — lock/unlock all channels (admin)\n`/antinuke_test` — simulate thresholds, harms nobody\nDefault mode is **alert only** — nobody is auto-banned', inline: false },
    { name: '👋 Welcome & goodbye', value: 'Welcome/goodbye embeds post automatically on join/leave\n`/set_welcome` · `/set_goodbye` — channel, message, colour (Manage Server)\n`/welcome_test` · `/goodbye_test` — preview the embed\n`/autorole` — role given to new members · `/welcome_config` — current setup\nPlaceholders: `{user}` `{username}` `{server}` `{member_count}`', inline: false },
    { name: '⭐ Leveling', value: '`/rank [@user]` — level, XP, progress bar, rank #\n`/levels_top` — XP leaderboard\n`/set_levelup` — where level-up embeds post (Manage Server)\n15–25 XP per message, 60s cooldown', inline: false },
    { name: '🧰 Utility', value: '`/ping` · `/serverinfo` · `/userinfo [@user]` · `/avatar [@user]` · `/botinfo`', inline: false },
    { name: '🗳️ Community', value: '`/poll <question> [options]` — vote with buttons, one vote each\n`/suggest <text>` — suggestion embed with 👍/👎 · `/set_suggestions` (Manage Server)\n`/afk [reason]` — toggle AFK; mentioning you shows your reason\n`/remind <minutes> <text>` — reminder ping when due', inline: false },
    { name: '🎫 Tickets · 🎉 Giveaways · 🎭 Roles (v6)', value: '`/ticket open` · `/ticket close` · `/ticket claim` · `/ticket add/remove`\n`/ticket list` · `/ticket transcript` · `/ticket setup/panel` (Manage Server)\n`/giveaway create` (mod) · `/giveaway enter/end/reroll/cancel/list`\n`/roles create/add/remove/list/post/delete` — button + reaction roles', inline: false },
    { name: '🪙 Economy · Shop · Profile (v6)', value: '`/economy balance/daily/work/deposit/withdraw/transfer/leaderboard`\n`/shop list/buy/inventory` · `/shop add/remove` (Manage Server)\n`/profile view/bio/color/achievements`', inline: false },
    { name: '⭐ Starboard · 🎂 Birthdays · 🎙️ Temp voice · ✉️ Invites (v6)', value: '`/starboard setup/config/top` · `/birthday set/remove/list/upcoming`\n`/birthday setup` (Manage Server) · `/tempvoice setup/name/limit/lock/unlock/claim`\n`/invites view/leaderboard` · `/invites reset` (Manage Server)', inline: false },
    { name: '🎮 Games (v6)', value: '`/game rps/slots/trivia/guess_start/guess/hangman/hangman_guess`\n`/game stats/leaderboard/joke/fact` — game points, not coins', inline: false },
    { name: '🧰 Tools · 🤖 AutoMod config · ⭐ Rewards (v6)', value: '`/tools calc/timestamp/color/choose/todo_add/todo_list/todo_done/todo_remove`\n`/automod config/set/word_add/word_remove/word_list/exempt_role`\n`/rewards add/remove/list/check` — roles for leveling up', inline: false },
    { name: '📊 Dashboard · 🧭 Setup (v6)', value: '`/dashboard summary/export` · `/setup check/apply/guide`\n`/help query:<word>` — search all 150 commands', inline: false },
    { name: '🎲 Fun', value: '`/eightball <question>` · `/coinflip` · `/roll [2d6]`', inline: false },
  );
}

// Ranked-embed builders. Each takes (guildId, days, limit, page, guild)
// and returns an embed, or null when there is no data. The same builders
// serve the slash command (page 1) and the Prev/Next buttons.
const rankedBuilders = {
  top(guildId, days, limit, page) {
    const rows = store.getTopMembers(guildId, days, limit);
    if (!rows.length) return null;
    const peak = rows[0].messages;
    const { rows: pageRows, page: p, start } = pageSlice(rows, page);
    const lines = pageRows.map((r, i) => `${rankBadge(start + i + 1)} **${r.username}**\n\`${bar(r.messages, peak)}\` ${fmt(r.messages)} msgs · ${r.sharePct}%`);
    return { embed: baseEmbed('🏆 Top members', { description: lines.join('\n'), days, page: p, totalPages: totalPages(rows.length) }), total: rows.length };
  },
  channels(guildId, days, limit, page) {
    const rows = store.getTopChannels(guildId, days, 30);
    if (!rows.length) return null;
    const peak = rows[0].messages;
    const { rows: pageRows, page: p, start } = pageSlice(rows, page);
    const lines = pageRows.map((r, i) => `${rankBadge(start + i + 1)} **#${r.channelName}**\n\`${bar(r.messages, peak)}\` ${fmt(r.messages)} msgs · ${r.sharePct}%`);
    return { embed: baseEmbed('📺 Top channels', { description: lines.join('\n'), days, page: p, totalPages: totalPages(rows.length) }), total: rows.length };
  },
  streaks(guildId, days, limit, page) {
    const rows = store.getStreaks(guildId, days, limit);
    if (!rows.length) return null;
    const peak = rows[0].longestStreak;
    const { rows: pageRows, page: p, start } = pageSlice(rows, page);
    const lines = pageRows.map((r, i) => `${rankBadge(start + i + 1)} **${r.username}**\n\`${bar(r.longestStreak, peak)}\` longest **${r.longestStreak}d** · current **${r.currentStreak}d** · active ${r.activeDays}d`);
    return { embed: baseEmbed('🔥 Activity streaks', { description: lines.join('\n'), days, colour: ORANGE, page: p, totalPages: totalPages(rows.length) }), total: rows.length };
  },
  voice_top(guildId, days, limit, page) {
    const rows = store.getVoiceTop(guildId, days, 30);
    if (!rows.length) return null;
    const peak = rows[0].voiceMinutes;
    const { rows: pageRows, page: p, start } = pageSlice(rows, page);
    const lines = pageRows.map((r, i) => `${rankBadge(start + i + 1)} **${r.username}**\n\`${bar(r.voiceMinutes, peak)}\` ${fmt(r.voiceMinutes)} min · ${r.sessions} sessions`);
    return { embed: baseEmbed('🎙️ Voice leaderboard', { description: lines.join('\n'), days, page: p, totalPages: totalPages(rows.length) }), total: rows.length };
  },
  reactions_top(guildId, days, limit, page) {
    const d = store.getReactionsTop(guildId, days, 30);
    const rows = d.members;
    if (!rows.length) return null;
    const peak = rows[0].reactions;
    const { rows: pageRows, page: p, start } = pageSlice(rows, page);
    const lines = pageRows.map((r, i) => `${rankBadge(start + i + 1)} **${r.username}**\n\`${bar(r.reactions, peak)}\` ${fmt(r.reactions)} reactions given`);
    const embed = baseEmbed('❤️ Reactions leaderboard', { description: lines.join('\n'), days, page: p, totalPages: totalPages(rows.length) });
    if (d.emojis.length) {
      embed.addFields({ name: '✨ Top emojis', value: d.emojis.slice(0, 10).map((e) => `${e.emoji} ×${e.count}`).join('  '), inline: false });
    }
    return { embed, total: rows.length };
  },
  dead_channels(guildId, days, limit, page, guild) {
    const all = guild ? [...guild.channels.cache.values()].filter((c) => c.isTextBased()).map((c) => ({ id: c.id, name: c.name })) : null;
    const rows = store.getDeadChannels(guildId, days, all);
    if (!rows.length) return null;
    const { rows: pageRows, page: p } = pageSlice(rows, page);
    const lines = pageRows.map((r) => `💀 **#${r.channelName}** — ${fmt(r.messages)} msgs · ${r.sharePct}%`);
    return {
      embed: baseEmbed(`💀 Dead / quiet channels (${rows.length})`, {
        description: `${lines.join('\n')}\n\nRevive them with a topic, merge them, or archive them.`,
        days, colour: RED, page: p, totalPages: totalPages(rows.length),
      }),
      total: rows.length,
    };
  },
};

const periodBuilders = { activity: activityEmbed, health: healthEmbed, trend: trendEmbed };

const commands = [
  new SlashCommandBuilder().setName('help').setDescription('All 150 Universal Bot commands, grouped or searched')
    .addStringOption((o) => o.setName('query').setDescription('Search commands, e.g. ticket, coins, starboard')),
  new SlashCommandBuilder().setName('activity').setDescription('Server activity overview for the last 7, 14, 30 or 90 days')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days (7, 14, 30 or 90)')),
  new SlashCommandBuilder().setName('top').setDescription('Most active members in the last 7, 14, 30 or 90 days')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days'))
    .addIntegerOption((o) => o.setName('limit').setDescription('How many members to show (max 20)')),
  new SlashCommandBuilder().setName('channels').setDescription('Most active channels in the last 7, 14, 30 or 90 days')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days')),
  new SlashCommandBuilder().setName('heatmap').setDescription('When is the server most active? Peak hour and busiest weekday')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days')),
  new SlashCommandBuilder().setName('member').setDescription("One member's activity: messages, voice, reactions, rank")
    .addUserOption((o) => o.setName('user').setDescription('Member to check').setRequired(true))
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days')),
  new SlashCommandBuilder().setName('activity_scan').setDescription('Backfill activity from recent channel history (mod only)')
    .addIntegerOption((o) => o.setName('limit').setDescription('Messages per channel to scan (max 200)')),
  new SlashCommandBuilder().setName('activity_report').setDescription('Post a server activity summary to a channel (mod only)')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days'))
    .addChannelOption((o) => o.setName('channel').setDescription('Channel to post in (optional)')),
  new SlashCommandBuilder().setName('activity_export').setDescription('Download a daily activity CSV (mod only)')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days')),
  new SlashCommandBuilder().setName('health').setDescription('Server health score 0-100 with grade and tips')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days')),
  new SlashCommandBuilder().setName('trend').setDescription('Daily activity trend, spikes and 7-day forecast')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days')),
  new SlashCommandBuilder().setName('streaks').setDescription('Longest and current active-day streaks')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days'))
    .addIntegerOption((o) => o.setName('limit').setDescription('How many members to show (max 20)')),
  new SlashCommandBuilder().setName('engagement').setDescription('Engagement ratios and most engaging channels')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days')),
  new SlashCommandBuilder().setName('voice_top').setDescription('Voice activity leaderboard')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days')),
  new SlashCommandBuilder().setName('reactions_top').setDescription('Reactions leaderboard and top emojis')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days')),
  new SlashCommandBuilder().setName('dead_channels').setDescription('Zero or low-activity channels to revive or remove')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days')),
  new SlashCommandBuilder().setName('inactive').setDescription('Members with no messages in the period (mod only)')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days')),
  new SlashCommandBuilder().setName('retention').setDescription('New joiners who posted, and time to first post')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days')),
  new SlashCommandBuilder().setName('segments').setDescription('Power, regular, casual and silent member segments')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days')),
  new SlashCommandBuilder().setName('dashboard_export').setDescription('Download a JSON bundle for the web dashboard (mod only)')
    .addIntegerOption((o) => o.setName('days').setDescription('Period in days')),
  new SlashCommandBuilder().setName('warn').setDescription('Warn a member (mod only)')
    .addUserOption((o) => o.setName('user').setDescription('Member to warn').setRequired(true))
    .addStringOption((o) => o.setName('reason').setDescription('Reason for the warning').setRequired(true)),
  new SlashCommandBuilder().setName('warnings').setDescription("List a member's warnings (mod only)")
    .addUserOption((o) => o.setName('user').setDescription('Member to check').setRequired(true)),
  new SlashCommandBuilder().setName('clear_warnings').setDescription('Clear all warnings for a member (mod only)')
    .addUserOption((o) => o.setName('user').setDescription('Member to clear').setRequired(true)),
  new SlashCommandBuilder().setName('kick').setDescription('Kick a member (Kick Members)')
    .addUserOption((o) => o.setName('user').setDescription('Member to kick').setRequired(true))
    .addStringOption((o) => o.setName('reason').setDescription('Reason')),
  new SlashCommandBuilder().setName('ban').setDescription('Ban a member (Ban Members)')
    .addUserOption((o) => o.setName('user').setDescription('Member to ban').setRequired(true))
    .addStringOption((o) => o.setName('reason').setDescription('Reason'))
    .addIntegerOption((o) => o.setName('delete_days').setDescription('Days of messages to delete (0-7)')),
  new SlashCommandBuilder().setName('unban').setDescription('Unban by user ID (Ban Members)')
    .addStringOption((o) => o.setName('user_id').setDescription('Discord user ID to unban').setRequired(true))
    .addStringOption((o) => o.setName('reason').setDescription('Reason')),
  new SlashCommandBuilder().setName('timeout').setDescription('Timeout a member (Moderate Members)')
    .addUserOption((o) => o.setName('user').setDescription('Member to timeout').setRequired(true))
    .addIntegerOption((o) => o.setName('minutes').setDescription('Timeout length in minutes (max 40320)').setRequired(true))
    .addStringOption((o) => o.setName('reason').setDescription('Reason')),
  new SlashCommandBuilder().setName('untimeout').setDescription("Remove a member's timeout (Moderate Members)")
    .addUserOption((o) => o.setName('user').setDescription('Member to untimeout').setRequired(true)),
  new SlashCommandBuilder().setName('purge').setDescription('Bulk-delete recent messages (Manage Messages, max 100)')
    .addIntegerOption((o) => o.setName('amount').setDescription('Messages to delete (1-100)').setRequired(true)),
  new SlashCommandBuilder().setName('slowmode').setDescription('Set channel slowmode seconds, 0 = off (Manage Channels)')
    .addIntegerOption((o) => o.setName('seconds').setDescription('Slowmode seconds (0-21600)').setRequired(true)),
  new SlashCommandBuilder().setName('lock').setDescription('Lock this channel for @everyone (Manage Channels)'),
  new SlashCommandBuilder().setName('unlock').setDescription('Unlock this channel for @everyone (Manage Channels)'),
  new SlashCommandBuilder().setName('modlog').setDescription('Recent moderation actions (mod only)')
    .addIntegerOption((o) => o.setName('limit').setDescription('How many actions to show (max 25)')),
  new SlashCommandBuilder().setName('antinuke_status').setDescription('Anti-nuke status, thresholds and recent events'),
  new SlashCommandBuilder().setName('antinuke_whitelist_add').setDescription('Whitelist a trusted user from anti-nuke (admin)')
    .addUserOption((o) => o.setName('user').setDescription('Trusted user who should never trigger anti-nuke').setRequired(true)),
  new SlashCommandBuilder().setName('antinuke_whitelist_remove').setDescription('Remove a user from the anti-nuke whitelist (admin)')
    .addUserOption((o) => o.setName('user').setDescription('User to remove from the whitelist').setRequired(true)),
  new SlashCommandBuilder().setName('antinuke_whitelist').setDescription('List anti-nuke whitelisted users (admin)'),
  new SlashCommandBuilder().setName('lockdown').setDescription('Lock ALL text channels for @everyone (Administrator)'),
  new SlashCommandBuilder().setName('unlockdown').setDescription('Unlock all text channels after a lockdown (Administrator)'),
  new SlashCommandBuilder().setName('antinuke_test').setDescription('Simulate anti-nuke thresholds — harms nobody (admin)'),
  new SlashCommandBuilder().setName('set_welcome').setDescription('Set welcome channel/message/colour/image (Manage Server)')
    .addChannelOption((o) => o.setName('channel').setDescription('Channel for welcome embeds').addChannelTypes(ChannelType.GuildText).setRequired(true))
    .addStringOption((o) => o.setName('message').setDescription('Template with {user} {username} {server} {member_count}'))
    .addStringOption((o) => o.setName('color').setDescription('Hex colour like #5865F2'))
    .addStringOption((o) => o.setName('image_url').setDescription('Banner image URL for the welcome embed')),
  new SlashCommandBuilder().setName('set_goodbye').setDescription('Set goodbye channel/message/colour (Manage Server)')
    .addChannelOption((o) => o.setName('channel').setDescription('Channel for goodbye embeds').addChannelTypes(ChannelType.GuildText).setRequired(true))
    .addStringOption((o) => o.setName('message').setDescription('Template with {user} {username} {server} {member_count}'))
    .addStringOption((o) => o.setName('color').setDescription('Hex colour like #99AAB5')),
  new SlashCommandBuilder().setName('welcome_test').setDescription('Preview the welcome embed for yourself (Manage Server)'),
  new SlashCommandBuilder().setName('goodbye_test').setDescription('Preview the goodbye embed for yourself (Manage Server)'),
  new SlashCommandBuilder().setName('autorole').setDescription('Set/clear the role given to new members (Manage Server)')
    .addRoleOption((o) => o.setName('role').setDescription('Role to give on join — omit to clear the autorole')),
  new SlashCommandBuilder().setName('welcome_config').setDescription('Show welcome/goodbye/autorole setup (Manage Server)'),
  new SlashCommandBuilder().setName('set_levelup').setDescription('Set/clear the level-up announcement channel (Manage Server)')
    .addChannelOption((o) => o.setName('channel').setDescription('Channel for level-up embeds — omit to use the message channel').addChannelTypes(ChannelType.GuildText)),
  new SlashCommandBuilder().setName('rank').setDescription('Your level, XP, progress and rank')
    .addUserOption((o) => o.setName('user').setDescription('Member to check (default: you)')),
  new SlashCommandBuilder().setName('levels_top').setDescription('XP leaderboard — top members by level'),
  new SlashCommandBuilder().setName('ping').setDescription('Bot latency'),
  new SlashCommandBuilder().setName('serverinfo').setDescription('Server information'),
  new SlashCommandBuilder().setName('userinfo').setDescription('Member information')
    .addUserOption((o) => o.setName('user').setDescription('Member to check (default: you)')),
  new SlashCommandBuilder().setName('avatar').setDescription("Show a member's avatar, full size")
    .addUserOption((o) => o.setName('user').setDescription('Member (default: you)')),
  new SlashCommandBuilder().setName('botinfo').setDescription('About this Universal Bot'),
  new SlashCommandBuilder().setName('poll').setDescription('Start a poll with vote buttons')
    .addStringOption((o) => o.setName('question').setDescription('Poll question').setRequired(true))
    .addStringOption((o) => o.setName('options').setDescription('Comma-separated options, max 5 (default Yes, No)')),
  new SlashCommandBuilder().setName('suggest').setDescription('Send a suggestion to the suggestions channel')
    .addStringOption((o) => o.setName('text').setDescription('Your suggestion').setRequired(true)),
  new SlashCommandBuilder().setName('set_suggestions').setDescription('Set the suggestions channel (Manage Server)')
    .addChannelOption((o) => o.setName('channel').setDescription('Channel where /suggest posts').addChannelTypes(ChannelType.GuildText).setRequired(true)),
  new SlashCommandBuilder().setName('afk').setDescription('Toggle AFK status with an optional reason')
    .addStringOption((o) => o.setName('reason').setDescription('Why you are away (shown when someone mentions you)')),
  new SlashCommandBuilder().setName('remind').setDescription('Set a reminder (1 minute to 30 days)')
    .addIntegerOption((o) => o.setName('minutes').setDescription('Minutes from now (1-43200)').setRequired(true))
    .addStringOption((o) => o.setName('text').setDescription('What to remind you about').setRequired(true)),
  new SlashCommandBuilder().setName('eightball').setDescription('Ask the magic 8-ball')
    .addStringOption((o) => o.setName('question').setDescription('Your yes/no question').setRequired(true)),
  new SlashCommandBuilder().setName('coinflip').setDescription('Flip a coin'),
  new SlashCommandBuilder().setName('roll').setDescription('Roll dice, e.g. 2d6 or d20')
    .addStringOption((o) => o.setName('dice').setDescription('Dice like 2d6, d20, 3d8 (default 1d6)')),
  // v6 Phase 1: 3 top-level groups, 21 subcommands (83 actions total).
  new SlashCommandBuilder().setName('ticket').setDescription('Support tickets: open, claim, close, transcripts')
    .addSubcommand((s) => s.setName('setup').setDescription('Set ticket category/support role/log/max (Manage Server)')
      .addChannelOption((o) => o.setName('category').setDescription('Category new ticket channels go under').addChannelTypes(ChannelType.GuildCategory))
      .addRoleOption((o) => o.setName('support_role').setDescription('Role that can see and claim tickets'))
      .addChannelOption((o) => o.setName('log_channel').setDescription('Channel for closed-ticket transcripts').addChannelTypes(ChannelType.GuildText))
      .addIntegerOption((o) => o.setName('max_open').setDescription('Max open tickets per member (1-10)')))
    .addSubcommand((s) => s.setName('panel').setDescription('Post an Open Ticket button panel (Manage Server)')
      .addChannelOption((o) => o.setName('channel').setDescription('Channel to post the panel in (default: here)').addChannelTypes(ChannelType.GuildText))
      .addStringOption((o) => o.setName('title').setDescription('Panel title'))
      .addStringOption((o) => o.setName('message').setDescription('Panel message')))
    .addSubcommand((s) => s.setName('open').setDescription('Open a private support ticket')
      .addStringOption((o) => o.setName('subject').setDescription('What do you need help with?')))
    .addSubcommand((s) => s.setName('claim').setDescription('Claim this ticket as staff (in the ticket channel)')
      .addIntegerOption((o) => o.setName('ticket_id').setDescription("Ticket ID (default: this channel's ticket)")))
    .addSubcommand((s) => s.setName('close').setDescription('Close this ticket and save its transcript')
      .addStringOption((o) => o.setName('reason').setDescription('Why is it being closed?'))
      .addIntegerOption((o) => o.setName('ticket_id').setDescription("Ticket ID (default: this channel's ticket)")))
    .addSubcommand((s) => s.setName('add').setDescription('Add a member to this ticket channel')
      .addUserOption((o) => o.setName('user').setDescription('Member to add').setRequired(true))
      .addIntegerOption((o) => o.setName('ticket_id').setDescription("Ticket ID (default: this channel's ticket)")))
    .addSubcommand((s) => s.setName('remove').setDescription('Remove an added member from this ticket (staff)')
      .addUserOption((o) => o.setName('user').setDescription('Member to remove').setRequired(true))
      .addIntegerOption((o) => o.setName('ticket_id').setDescription("Ticket ID (default: this channel's ticket)")))
    .addSubcommand((s) => s.setName('list').setDescription('List tickets (staff: all, members: yours)')
      .addStringOption((o) => o.setName('status').setDescription('Filter by status')
        .addChoices({ name: 'open', value: 'open' }, { name: 'claimed', value: 'claimed' },
          { name: 'closed', value: 'closed' }, { name: 'all', value: 'all' })))
    .addSubcommand((s) => s.setName('transcript').setDescription('Download a ticket transcript (opener or staff)')
      .addIntegerOption((o) => o.setName('ticket_id').setDescription("Ticket ID (default: this channel's ticket)"))),
  new SlashCommandBuilder().setName('giveaway').setDescription('Giveaways: create, enter, end, reroll')
    .addSubcommand((s) => s.setName('create').setDescription('Start a giveaway (Manage Messages)')
      .addStringOption((o) => o.setName('prize').setDescription('What is being given away?').setRequired(true))
      .addIntegerOption((o) => o.setName('minutes').setDescription('Length in minutes (1 to 43200 = 30 days)').setRequired(true))
      .addIntegerOption((o) => o.setName('winners').setDescription('How many winners (1-20)'))
      .addChannelOption((o) => o.setName('channel').setDescription('Channel to post in (default: here)').addChannelTypes(ChannelType.GuildText)))
    .addSubcommand((s) => s.setName('enter').setDescription('Enter a giveaway by ID')
      .addIntegerOption((o) => o.setName('giveaway_id').setDescription('Giveaway ID from its embed').setRequired(true)))
    .addSubcommand((s) => s.setName('end').setDescription('End a giveaway now and pick winners (host/mod)')
      .addIntegerOption((o) => o.setName('giveaway_id').setDescription('Giveaway ID').setRequired(true)))
    .addSubcommand((s) => s.setName('reroll').setDescription('Pick new winner(s), excluding past winners (host/mod)')
      .addIntegerOption((o) => o.setName('giveaway_id').setDescription('Giveaway ID (must be ended)').setRequired(true)))
    .addSubcommand((s) => s.setName('cancel').setDescription('Cancel an active giveaway (host/mod)')
      .addIntegerOption((o) => o.setName('giveaway_id').setDescription('Giveaway ID').setRequired(true)))
    .addSubcommand((s) => s.setName('list').setDescription('List giveaways in this server')
      .addStringOption((o) => o.setName('status').setDescription('Filter by status (default: active)')
        .addChoices({ name: 'active', value: 'active' }, { name: 'ended', value: 'ended' },
          { name: 'cancelled', value: 'cancelled' }, { name: 'all', value: 'all' }))),
  new SlashCommandBuilder().setName('roles').setDescription('Self-assignable button/reaction role panels')
    .addSubcommand((s) => s.setName('create').setDescription('Create a role panel (Manage Server)')
      .addStringOption((o) => o.setName('title').setDescription('Panel title').setRequired(true))
      .addStringOption((o) => o.setName('description').setDescription('Panel description'))
      .addChannelOption((o) => o.setName('channel').setDescription('Channel to post in (default: here)').addChannelTypes(ChannelType.GuildText)))
    .addSubcommand((s) => s.setName('add').setDescription('Add a role button/reaction to a panel (Manage Server)')
      .addIntegerOption((o) => o.setName('panel_id').setDescription('Panel ID').setRequired(true))
      .addRoleOption((o) => o.setName('role').setDescription('Role members can self-assign').setRequired(true))
      .addStringOption((o) => o.setName('label').setDescription('Button label (default: role name)'))
      .addStringOption((o) => o.setName('emoji').setDescription('Optional emoji for reaction-role use')))
    .addSubcommand((s) => s.setName('remove').setDescription('Remove a role from a panel (Manage Server)')
      .addIntegerOption((o) => o.setName('panel_id').setDescription('Panel ID').setRequired(true))
      .addRoleOption((o) => o.setName('role').setDescription('Role to remove').setRequired(true)))
    .addSubcommand((s) => s.setName('list').setDescription('List role panels in this server'))
    .addSubcommand((s) => s.setName('post').setDescription('Repost a role panel message (Manage Server)')
      .addIntegerOption((o) => o.setName('panel_id').setDescription('Panel ID').setRequired(true))
      .addChannelOption((o) => o.setName('channel').setDescription('Channel to post in (default: here)').addChannelTypes(ChannelType.GuildText)))
    .addSubcommand((s) => s.setName('delete').setDescription('Delete a role panel (Manage Server)')
      .addIntegerOption((o) => o.setName('panel_id').setDescription('Panel ID').setRequired(true))),
  // v6 Phase 2: 3 groups, 16 subcommands (99 actions, 68 top-level).
  new SlashCommandBuilder().setName('economy').setDescription('Server coins: daily, work, bank, transfer')
    .addSubcommand((s) => s.setName('balance').setDescription('Your wallet, bank and net worth')
      .addUserOption((o) => o.setName('user').setDescription('Member to check (default: you)')))
    .addSubcommand((s) => s.setName('daily').setDescription('Claim your daily coins (UTC)'))
    .addSubcommand((s) => s.setName('work').setDescription('Work a shift for coins (1h cooldown)'))
    .addSubcommand((s) => s.setName('deposit').setDescription('Move wallet coins to your bank')
      .addStringOption((o) => o.setName('amount').setDescription("Amount, or 'all'").setRequired(true)))
    .addSubcommand((s) => s.setName('withdraw').setDescription('Move bank coins to your wallet')
      .addStringOption((o) => o.setName('amount').setDescription("Amount, or 'all'").setRequired(true)))
    .addSubcommand((s) => s.setName('transfer').setDescription('Send wallet coins to a member')
      .addUserOption((o) => o.setName('user').setDescription('Member to pay').setRequired(true))
      .addIntegerOption((o) => o.setName('amount').setDescription('Coins to send').setRequired(true)))
    .addSubcommand((s) => s.setName('leaderboard').setDescription('Richest members in this server')),
  new SlashCommandBuilder().setName('shop').setDescription('Server shop: buy items and roles with coins')
    .addSubcommand((s) => s.setName('list').setDescription('Items for sale in this server'))
    .addSubcommand((s) => s.setName('add').setDescription('Add a shop item (Manage Server)')
      .addStringOption((o) => o.setName('name').setDescription('Item name').setRequired(true))
      .addIntegerOption((o) => o.setName('price').setDescription('Price in coins').setRequired(true))
      .addStringOption((o) => o.setName('description').setDescription('Item description'))
      .addRoleOption((o) => o.setName('role').setDescription('Optional role granted on purchase'))
      .addIntegerOption((o) => o.setName('stock').setDescription('Stock count, -1 = unlimited (default)')))
    .addSubcommand((s) => s.setName('remove').setDescription('Remove a shop item (Manage Server)')
      .addIntegerOption((o) => o.setName('item_id').setDescription('Item ID from /shop list').setRequired(true)))
    .addSubcommand((s) => s.setName('buy').setDescription('Buy a shop item with wallet coins')
      .addIntegerOption((o) => o.setName('item_id').setDescription('Item ID from /shop list').setRequired(true))
      .addIntegerOption((o) => o.setName('qty').setDescription('Quantity')))
    .addSubcommand((s) => s.setName('inventory').setDescription('Items you own')
      .addUserOption((o) => o.setName('user').setDescription('Member to check (default: you)'))),
  new SlashCommandBuilder().setName('profile').setDescription('Member profiles, bios and achievements')
    .addSubcommand((s) => s.setName('view').setDescription('View a member profile card')
      .addUserOption((o) => o.setName('user').setDescription('Member to view (default: you)')))
    .addSubcommand((s) => s.setName('bio').setDescription('Set your profile bio')
      .addStringOption((o) => o.setName('text').setDescription('Your bio (max 300 chars)')))
    .addSubcommand((s) => s.setName('color').setDescription('Set your profile card colour')
      .addStringOption((o) => o.setName('color').setDescription('Hex colour like #FF0000')))
    .addSubcommand((s) => s.setName('achievements').setDescription('Achievement progress and unlocks')
      .addUserOption((o) => o.setName('user').setDescription('Member to check (default: you)'))),
  // v6 Phase 3: 4 groups, 17 subcommands (116 actions, 72 top-level).
  new SlashCommandBuilder().setName('starboard').setDescription('Starboard: best messages, pinned by reactions')
    .addSubcommand((s) => s.setName('setup').setDescription('Set starboard channel/threshold/emoji (Manage Server)')
      .addChannelOption((o) => o.setName('channel').setDescription('Channel starred messages post to').addChannelTypes(ChannelType.GuildText))
      .addIntegerOption((o) => o.setName('threshold').setDescription('Reactions needed (1-50, default 3)'))
      .addStringOption((o) => o.setName('emoji').setDescription('Reaction emoji (default ⭐)')))
    .addSubcommand((s) => s.setName('config').setDescription('Show starboard setup'))
    .addSubcommand((s) => s.setName('top').setDescription('Most-starred messages')),
  new SlashCommandBuilder().setName('birthday').setDescription("Birthdays: set yours, celebrate everyone's")
    .addSubcommand((s) => s.setName('setup').setDescription('Set birthday announcement channel (Manage Server)')
      .addChannelOption((o) => o.setName('channel').setDescription('Channel birthday wishes post to').addChannelTypes(ChannelType.GuildText).setRequired(true)))
    .addSubcommand((s) => s.setName('set').setDescription('Set your birthday')
      .addIntegerOption((o) => o.setName('month').setDescription('Month (1-12)').setRequired(true))
      .addIntegerOption((o) => o.setName('day').setDescription('Day of month').setRequired(true))
      .addIntegerOption((o) => o.setName('year').setDescription('Optional birth year (shows age)')))
    .addSubcommand((s) => s.setName('remove').setDescription('Remove your birthday'))
    .addSubcommand((s) => s.setName('list').setDescription('All saved birthdays'))
    .addSubcommand((s) => s.setName('upcoming').setDescription('Next birthdays coming up')),
  new SlashCommandBuilder().setName('tempvoice').setDescription('Join-to-create temporary voice channels')
    .addSubcommand((s) => s.setName('setup').setDescription('Set join-to-create hub (Manage Server)')
      .addChannelOption((o) => o.setName('hub').setDescription('Voice channel members join to spawn their own').addChannelTypes(ChannelType.GuildVoice))
      .addChannelOption((o) => o.setName('category').setDescription("Category for temp channels (default: hub's)").addChannelTypes(ChannelType.GuildCategory))
      .addStringOption((o) => o.setName('name_template').setDescription('Name template, {user} = member name'))
      .addIntegerOption((o) => o.setName('default_limit').setDescription('Default user limit, 0 = unlimited')))
    .addSubcommand((s) => s.setName('name').setDescription('Rename your temp voice channel')
      .addStringOption((o) => o.setName('name').setDescription('New channel name').setRequired(true)))
    .addSubcommand((s) => s.setName('limit').setDescription('Set your temp channel user limit')
      .addIntegerOption((o) => o.setName('limit').setDescription('0 = unlimited, max 99').setRequired(true)))
    .addSubcommand((s) => s.setName('lock').setDescription('Lock your temp channel (no new joins)'))
    .addSubcommand((s) => s.setName('unlock').setDescription('Unlock your temp channel'))
    .addSubcommand((s) => s.setName('claim').setDescription('Claim ownership if the owner left')),
  new SlashCommandBuilder().setName('invites').setDescription('Invite tracker: who invited whom')
    .addSubcommand((s) => s.setName('view').setDescription("A member's invite stats")
      .addUserOption((o) => o.setName('user').setDescription('Member to check (default: you)')))
    .addSubcommand((s) => s.setName('leaderboard').setDescription('Top inviters'))
    .addSubcommand((s) => s.setName('reset').setDescription('Reset invite counts (Manage Server)')
      .addUserOption((o) => o.setName('user').setDescription('Member to reset (default: everyone)'))),
  // v6 Phase 4: 1 group, 11 subcommands (127 actions, 73 top-level).
  new SlashCommandBuilder().setName('game').setDescription('Games: rps, slots, trivia, guess, hangman')
    .addSubcommand((s) => s.setName('rps').setDescription('Rock paper scissors vs the bot')
      .addStringOption((o) => o.setName('choice').setDescription('Your throw').setRequired(true)
        .addChoices({ name: '🪨 Rock', value: 'rock' }, { name: '📄 Paper', value: 'paper' },
          { name: '✂️ Scissors', value: 'scissors' })))
    .addSubcommand((s) => s.setName('slots').setDescription('Spin the slots for game points'))
    .addSubcommand((s) => s.setName('trivia').setDescription('Trivia question — first correct answer wins'))
    .addSubcommand((s) => s.setName('guess_start').setDescription('Start a guess-the-number game (1-100)'))
    .addSubcommand((s) => s.setName('guess').setDescription('Guess the secret number')
      .addIntegerOption((o) => o.setName('number').setDescription('Your guess (1-100)').setRequired(true)))
    .addSubcommand((s) => s.setName('hangman').setDescription('Start a hangman game'))
    .addSubcommand((s) => s.setName('hangman_guess').setDescription('Guess a hangman letter')
      .addStringOption((o) => o.setName('letter').setDescription('A single letter').setRequired(true)))
    .addSubcommand((s) => s.setName('stats').setDescription('Your game stats and points')
      .addUserOption((o) => o.setName('user').setDescription('Member to check (default: you)')))
    .addSubcommand((s) => s.setName('leaderboard').setDescription('Top game points'))
    .addSubcommand((s) => s.setName('joke').setDescription('A random joke'))
    .addSubcommand((s) => s.setName('fact').setDescription('A random fun fact')),
  // v6 Phase 5: 3 groups, 18 subcommands (145 actions, 76 top-level).
  new SlashCommandBuilder().setName('tools').setDescription('Utility: calculator, timestamp, colour, todos')
    .addSubcommand((s) => s.setName('calc').setDescription('Safe calculator (+ - * / % parentheses)')
      .addStringOption((o) => o.setName('expression').setDescription('e.g. (12 + 8) * 3 / 2').setRequired(true)))
    .addSubcommand((s) => s.setName('timestamp').setDescription('Discord timestamp formats for a date/time')
      .addStringOption((o) => o.setName('value').setDescription('Unix timestamp or ISO date (UTC)').setRequired(true)))
    .addSubcommand((s) => s.setName('color').setDescription('Colour info for a hex code')
      .addStringOption((o) => o.setName('color').setDescription('Hex colour like #5865F2').setRequired(true)))
    .addSubcommand((s) => s.setName('choose').setDescription('Pick one option at random')
      .addStringOption((o) => o.setName('options').setDescription('Comma-separated options').setRequired(true)))
    .addSubcommand((s) => s.setName('todo_add').setDescription('Add a personal todo')
      .addStringOption((o) => o.setName('text').setDescription('What needs doing?').setRequired(true)))
    .addSubcommand((s) => s.setName('todo_list').setDescription('Your open todos'))
    .addSubcommand((s) => s.setName('todo_done').setDescription('Mark a todo done')
      .addIntegerOption((o) => o.setName('todo_id').setDescription('Todo ID from /tools todo_list').setRequired(true)))
    .addSubcommand((s) => s.setName('todo_remove').setDescription('Delete a todo')
      .addIntegerOption((o) => o.setName('todo_id').setDescription('Todo ID from /tools todo_list').setRequired(true))),
  new SlashCommandBuilder().setName('automod').setDescription('AutoMod configuration for this server')
    .addSubcommand((s) => s.setName('config').setDescription('Show AutoMod settings'))
    .addSubcommand((s) => s.setName('set').setDescription('Change AutoMod settings (Manage Server)')
      .addBooleanOption((o) => o.setName('enabled').setDescription('Turn AutoMod on/off'))
      .addIntegerOption((o) => o.setName('spam_limit').setDescription('Messages allowed in the spam window (2-50)'))
      .addIntegerOption((o) => o.setName('spam_window').setDescription('Spam window seconds (1-60)'))
      .addIntegerOption((o) => o.setName('mention_limit').setDescription('Max mentions per message (1-50)'))
      .addIntegerOption((o) => o.setName('caps_percent').setDescription('Caps % that triggers (10-100)'))
      .addBooleanOption((o) => o.setName('block_invites').setDescription('Block Discord invite links')))
    .addSubcommand((s) => s.setName('word_add').setDescription('Block a word (Manage Server)')
      .addStringOption((o) => o.setName('word').setDescription('Word/phrase to block (case-insensitive)').setRequired(true)))
    .addSubcommand((s) => s.setName('word_remove').setDescription('Unblock a word (Manage Server)')
      .addStringOption((o) => o.setName('word').setDescription('Word to unblock').setRequired(true)))
    .addSubcommand((s) => s.setName('word_list').setDescription('List blocked words'))
    .addSubcommand((s) => s.setName('exempt_role').setDescription('Role exempt from AutoMod (Manage Server)')
      .addRoleOption((o) => o.setName('role').setDescription('Exempt role (omit to clear)'))),
  new SlashCommandBuilder().setName('rewards').setDescription('Level-up role rewards')
    .addSubcommand((s) => s.setName('add').setDescription('Set role reward for a level (Manage Server)')
      .addIntegerOption((o) => o.setName('level').setDescription('Level that earns the role').setRequired(true))
      .addRoleOption((o) => o.setName('role').setDescription('Role granted on reaching the level').setRequired(true)))
    .addSubcommand((s) => s.setName('remove').setDescription('Remove a level reward (Manage Server)')
      .addIntegerOption((o) => o.setName('level').setDescription('Level to remove the reward from').setRequired(true)))
    .addSubcommand((s) => s.setName('list').setDescription('List level role rewards'))
    .addSubcommand((s) => s.setName('check').setDescription('Claim any level rewards you have earned')),
  // v6 Phase 6: 2 groups, 5 subcommands (150 actions, 78 top-level).
  new SlashCommandBuilder().setName('dashboard').setDescription('Server dashboard summary and export')
    .addSubcommand((s) => s.setName('summary').setDescription('v6 feature counts + setup progress'))
    .addSubcommand((s) => s.setName('export').setDescription('Download upgraded dashboard JSON (mod only)')
      .addIntegerOption((o) => o.setName('days').setDescription('Activity period in days (7, 14, 30 or 90)'))),
  new SlashCommandBuilder().setName('setup').setDescription('Setup wizard: check, apply, guides')
    .addSubcommand((s) => s.setName('check').setDescription('Setup checklist for this server'))
    .addSubcommand((s) => s.setName('apply').setDescription('Create standard channels safely (Manage Server)')
      .addBooleanOption((o) => o.setName('confirm').setDescription('Must be true — creates missing standard channels, keeps existing')))
    .addSubcommand((s) => s.setName('guide').setDescription('Step-by-step setup guides')
      .addStringOption((o) => o.setName('topic').setDescription('Guide topic')
        .addChoices(
          { name: '🚀 Getting started', value: 'start' },
          { name: '🎫 Tickets', value: 'tickets' },
          { name: '🎉 Giveaways', value: 'giveaways' },
          { name: '🪙 Economy + shop', value: 'economy' },
          { name: '🎭 Role panels', value: 'roles' },
          { name: '🛡️ Safety', value: 'safety' }))),
].map((c) => c.toJSON());

const client = new Client({
  intents: [
    GatewayIntentBits.Guilds,
    GatewayIntentBits.GuildMessages,
    GatewayIntentBits.MessageContent,
    GatewayIntentBits.GuildMembers,
    GatewayIntentBits.GuildVoiceStates,
    GatewayIntentBits.GuildMessageReactions,
    GatewayIntentBits.GuildModeration,
  ],
  // Reaction roles must work on panel messages sent before a restart.
  partials: [Partials.Message, Partials.Reaction, Partials.User, Partials.Channel],
});

client.once('ready', async () => {
  console.log(`Logged in as ${client.user.tag} - Universal Bot (JS) v${BOT_VERSION} ready`);
  startReminderLoop();
  startGiveawayLoop();
  startBirthdayLoop();
  for (const guild of client.guilds.cache.values()) await snapshotInvites(guild);
  try {
    const rest = new REST({ version: '10' }).setToken(TOKEN);
    if (GUILD_ID) {
      await rest.put(Routes.applicationGuildCommands(client.user.id, GUILD_ID), { body: commands });
    } else {
      await rest.put(Routes.applicationCommands(client.user.id), { body: commands });
    }
    console.log('Slash commands synced');
  } catch (e) {
    console.log(`Sync failed: ${e.message}`);
  }
});

client.on('messageCreate', async (message) => {
  if (message.author.bot || !message.guild) return;
  store.logMessage({
    guildId: message.guild.id,
    channelId: message.channel.id,
    channelName: message.channel.name || String(message.channel),
    userId: message.author.id,
    username: String(message.author),
    ts: message.createdAt.toISOString(),
    hasAttachment: message.attachments.size > 0,
  });
  // AutoMod runs after tracking and can never break it.
  let automodViolation = false;
  try { automodViolation = await runAutomod(message); } catch (e) { console.error(`AutoMod error (tracking unaffected): ${e.message}`); }
  // AFK + XP leveling also run after tracking, fully guarded.
  try { await handleMessageUniversal(message, automodViolation); } catch (e) { console.error(`Universal message handler error (tracking unaffected): ${e.message}`); }
});

client.on('messageReactionAdd', async (reaction, user) => {
  try {
    if (reaction.partial) await reaction.fetch();
    if (user.partial) await user.fetch();
  } catch { return; }
  if (user.bot || !reaction.message.guild) return;
  store.logReaction({
    guildId: reaction.message.guild.id,
    channelId: reaction.message.channel.id,
    userId: user.id,
    username: String(user),
    emoji: String(reaction.emoji),
    ts: reaction.message.createdAt.toISOString(),
  });
});

client.on('voiceStateUpdate', (oldState, newState) => {
  const member = newState.member || oldState.member;
  if (!member || member.user.bot || !member.guild) return;
  if (!oldState.channel && newState.channel) {
    store.logVoiceJoin({ guildId: member.guild.id, channelId: newState.channel.id, channelName: newState.channel.name, userId: member.id, username: String(member.user) });
  } else if (oldState.channel && !newState.channel) {
    store.logVoiceLeave(member.guild.id, member.id);
  } else if (oldState.channel && newState.channel && oldState.channel.id !== newState.channel.id) {
    store.logVoiceLeave(member.guild.id, member.id);
    store.logVoiceJoin({ guildId: member.guild.id, channelId: newState.channel.id, channelName: newState.channel.name, userId: member.id, username: String(member.user) });
  }
});

client.on('guildMemberAdd', async (member) => {
  store.logMemberEvent(member.guild.id, member.id, String(member.user), 'join');
  try { await sendWelcome(member); } catch (e) { console.error(`Welcome error: ${e.message}`); }
  try { await detectInvite(member); } catch (e) { console.error(`Invite tracking error: ${e.message}`); }
});
client.on('guildMemberRemove', async (member) => {
  store.logMemberEvent(member.guild.id, member.id, String(member.user), 'leave');
  try { await sendGoodbye(member); } catch (e) { console.error(`Goodbye error: ${e.message}`); }
  phase3Store.recordMemberLeft(member.guild.id, member.id);
  // Kick detection is best-effort via audit log (no kick event exists).
  try {
    const actor = await auditActor(member.guild, AuditLogEvent.MemberKick, member.id);
    if (actor && actor.id !== client.user?.id) {
      await handleAntinuke(member.guild, 'kick', member.id, String(member.user), actor);
    }
  } catch (e) { console.error(`Kick detection error: ${e.message}`); }
});

// Anti-nuke destructive-action events (actor via audit log, best effort).
client.on('channelDelete', async (channel) => {
  if (!channel.guild) return;
  const actor = await auditActor(channel.guild, AuditLogEvent.ChannelDelete, channel.id);
  await handleAntinuke(channel.guild, 'channel_delete', channel.id, channel.name || '', actor);
});
client.on('channelCreate', async (channel) => {
  if (!channel.guild) return;
  const actor = await auditActor(channel.guild, AuditLogEvent.ChannelCreate, channel.id);
  await handleAntinuke(channel.guild, 'channel_create', channel.id, channel.name || '', actor);
});
client.on('guildRoleDelete', async (role) => {
  const actor = await auditActor(role.guild, AuditLogEvent.RoleDelete, role.id);
  await handleAntinuke(role.guild, 'role_delete', role.id, role.name, actor);
});
client.on('guildRoleCreate', async (role) => {
  const actor = await auditActor(role.guild, AuditLogEvent.RoleCreate, role.id);
  await handleAntinuke(role.guild, 'role_create', role.id, role.name, actor);
});
client.on('guildRoleUpdate', async (oldRole, newRole) => {
  if (oldRole.permissions.bitfield === newRole.permissions.bitfield) return;
  const actor = await auditActor(newRole.guild, AuditLogEvent.RoleUpdate, newRole.id);
  await handleAntinuke(newRole.guild, 'permission_change', newRole.id, newRole.name, actor);
});
client.on('guildBanAdd', async (ban) => {
  const actor = await auditActor(ban.guild, AuditLogEvent.MemberBanAdd, ban.user.id);
  if (actor && actor.id === client.user?.id) return; // ignore our own /ban
  await handleAntinuke(ban.guild, 'ban', ban.user.id, String(ban.user), actor);
});
client.on('webhookUpdate', async (channel) => {
  if (!channel.guild) return;
  const actor = await auditActor(channel.guild, AuditLogEvent.WebhookCreate);
  await handleAntinuke(channel.guild, 'webhook_create', channel.id, channel.name || '', actor);
});


// ---------- Moderation + anti-nuke (v4, mirrors bot.py) ----------

async function requirePerm(interaction, flag, label) {
  if (interaction.memberPermissions?.has(flag)) return true;
  await interaction.reply({
    embeds: [emptyEmbed('🔒 Permission needed', `You need the **${label}** permission to use this command.`)],
    ephemeral: true,
  });
  return false;
}

async function requireAdmin(interaction) {
  if (interaction.memberPermissions?.has(PermissionFlagsBits.Administrator)
    || interaction.memberPermissions?.has(PermissionFlagsBits.ManageGuild)) return true;
  await interaction.reply({
    embeds: [emptyEmbed('🔒 Admins only', 'You need **Administrator** or **Manage Server** to use this command.')],
    ephemeral: true,
  });
  return false;
}

function modLogChannel(guild) {
  if (!guild) return null;
  if (config.MOD_LOG_CHANNEL_ID) {
    const ch = guild.channels.cache.get(config.MOD_LOG_CHANNEL_ID);
    if (ch) return ch;
  }
  return guild.channels.cache.find((c) => c.name === config.MOD_LOG_CHANNEL_NAME) || null;
}

async function postModLog(guild, embed) {
  const ch = modLogChannel(guild);
  if (ch) await ch.send({ embeds: [embed] }).catch(() => {});
}

async function dmUser(user, embed) {
  if (user?.send) await user.send({ embeds: [embed] }).catch(() => {});
}

function modEmbed(title, { target, moderator, reason, colour = ORANGE, extra = [] } = {}) {
  const embed = baseEmbed(title, { colour, footerExtra: 'Moderation' });
  const fields = [];
  if (target) fields.push({ name: '👤 Target', value: `**${target}**`, inline: true });
  if (moderator) fields.push({ name: '🛡️ Moderator', value: `**${moderator}**`, inline: true });
  if (reason) fields.push({ name: '📝 Reason', value: String(reason).slice(0, 1000), inline: false });
  for (const [name, value] of extra) fields.push({ name, value: String(value).slice(0, 1000), inline: false });
  if (fields.length) embed.addFields(fields);
  return embed;
}

async function finishMod(interaction, action, target, targetId, reason, title, { colour = ORANGE, extra = [], dm = true } = {}) {
  modStore.logAction({
    guildId: String(interaction.guildId), action, targetId: String(targetId),
    targetName: String(target), moderatorId: String(interaction.user.id),
    moderatorName: String(interaction.user), reason: reason || '',
  });
  const embed = modEmbed(title, { target, moderator: interaction.user, reason, colour, extra });
  await postModLog(interaction.guild, embed);
  if (dm && target?.send) await dmUser(target, embed);
  await interaction.reply({ embeds: [embed], ephemeral: true });
}

async function runAutomod(message) {
  if (!message.guild) return false;
  // Per-guild /automod config (v6 Phase 5); .env defaults until set.
  const automodCfg = phase5Store.automodCheckConfig(message.guild.id);
  if (!automodCfg.configured) {
    automodCfg.enabled = config.AUTOMOD_ENABLED;
    automodCfg.blockedWords = config.AUTOMOD_BLOCKED_WORDS;
  }
  if (!automodCfg.enabled) return false;
  const member = message.member;
  const perms = member?.permissions;
  if (perms?.has(PermissionFlagsBits.Administrator)
    || perms?.has(PermissionFlagsBits.ManageMessages)) return false;
  if (automodCfg.exemptRoleId
      && member?.roles?.cache?.has(String(automodCfg.exemptRoleId))) return false;
  const now = Date.now() / 1000;
  const key = `${message.guild.id}:${message.author.id}`;
  const window = Math.max(automodCfg.spamWindowSeconds, 1);
  const recent = (recentMessages.get(key) || []).filter((t) => now - t <= window);
  recent.push(now);
  recentMessages.set(key, recent);
  const violations = checkMessage(message.content, recent, automodCfg);
  if (!violations.length) return false;
  const kinds = violations.map((v) => v.kind).join(', ');
  await message.delete().catch(() => {});
  const count = modStore.warn({
    guildId: String(message.guild.id), userId: String(message.author.id),
    username: String(message.author), moderatorId: String(client.user?.id || 'automod'),
    moderatorName: 'AutoMod', reason: `AutoMod: ${kinds}`,
  });
  modStore.logAction({
    guildId: String(message.guild.id), action: 'automod',
    targetId: String(message.author.id), targetName: String(message.author),
    moderatorId: 'automod', moderatorName: 'AutoMod',
    reason: `${kinds} (warning #${count})`,
  });
  const action = escalationFor(count);
  // AutoMod only ever auto-applies timeouts, never kick/ban.
  if ((action === 'timeout_10m' || action === 'timeout_60m') && member?.timeout) {
    const minutes = action === 'timeout_10m' ? 10 : 60;
    await member.timeout(minutes * 60 * 1000, `AutoMod escalation: ${kinds}`).catch(() => {});
  }
  const embed = baseEmbed('🤖 AutoMod action', {
    description: `**${message.author}** — message removed (${kinds}).\nWarning **#${count}** · escalation: \`${action}\``
      + (action === 'kick' || action === 'ban' ? '\n⚠️ Mods: review for kick/ban.' : ''),
    colour: ORANGE, footerExtra: 'AutoMod',
  });
  await postModLog(message.guild, embed);
  try {
    const notice = await message.channel.send({
      embeds: [baseEmbed('🤖 Message removed', {
        description: `${message.author}, your message was removed by AutoMod (${kinds}). Warning #${count}.`,
        colour: ORANGE, footerExtra: 'AutoMod',
      })],
    });
    setTimeout(() => notice.delete().catch(() => {}), 8000);
  } catch { /* channel may not be writable */ }
  return true;
}

async function auditActor(guild, type, targetId) {
  try {
    const logs = await guild.fetchAuditLogs({ limit: 5, type });
    for (const entry of logs.entries.values()) {
      if (!targetId || String(entry.target?.id || '') === String(targetId)) return entry.executor;
    }
  } catch { /* no View Audit Log permission: actor stays unknown */ }
  return null;
}

async function handleAntinuke(guild, kind, targetId = '', targetName = '', actor = null) {
  if (!config.ANTI_NUKE_ENABLED || !guild) return;
  try {
    const actorId = actor ? String(actor.id) : '';
    const actorName = actor ? String(actor) : 'unknown';
    const result = nukeStore.recordEvent({
      guildId: String(guild.id), actorId: actorId || 'unknown', kind,
      targetId: String(targetId), targetName: String(targetName), actorName,
      windowSeconds: config.ANTI_NUKE_WINDOW_SECONDS,
      ownerId: guild.ownerId ? String(guild.ownerId) : null,
      extraTrustedIds: config.ANTI_NUKE_TRUSTED_IDS,
    });
    if (!result.triggered) return;
    const mode = config.ANTI_NUKE_ACTION;
    let actionTaken = 'Alert only (default safe mode)';
    const member = actor ? guild.members.cache.get(actor.id) : null;
    if (!actor) {
      actionTaken = 'Unknown actor — alert only, nobody punished';
    } else if (mode === 'quarantine' && member) {
      try {
        const roles = member.roles.cache.filter((r) => r.name !== '@everyone');
        if (roles.size) await member.roles.remove(roles, 'Anti-nuke quarantine');
        await member.timeout(60 * 60 * 1000, 'Anti-nuke quarantine');
        actionTaken = 'Quarantined: roles stripped + 1h timeout';
      } catch (e) { actionTaken = `Quarantine failed: ${e.message}`; }
    } else if (mode === 'ban' && member) {
      try {
        await member.ban({ reason: 'Anti-nuke trigger' });
        actionTaken = 'Banned (ANTI_NUKE_ACTION=ban)';
      } catch (e) { actionTaken = `Ban failed: ${e.message}`; }
    }
    const embed = baseEmbed('🚨 ANTI-NUKE TRIGGERED', {
      description: `**${actorName}** — ${result.reason}\nTarget: **${targetName || targetId || 'unknown'}**\nAction: **${actionTaken}**`,
      colour: RED, footerExtra: 'Anti-nuke',
    });
    modStore.logAction({
      guildId: String(guild.id), action: `antinuke_${kind}`, targetId: actorId,
      targetName: actorName, moderatorId: 'antinuke', moderatorName: 'Anti-nuke',
      reason: `${result.reason} · ${actionTaken}`,
    });
    const channel = modLogChannel(guild);
    if (channel) await channel.send({ embeds: [embed] }).catch(() => {});
  } catch (e) {
    console.error(`Anti-nuke handler error: ${e.message}`);
  }
}

async function setLockdown(guild, locked) {
  const everyone = guild.roles.everyone;
  let changed = 0; let failed = 0;
  for (const channel of guild.channels.cache.values()) {
    if (!channel.isTextBased()) continue;
    try {
      await channel.permissionOverwrites.edit(everyone,
        { SendMessages: locked ? false : null });
      changed++;
    } catch { failed++; }
  }
  return { changed, failed };
}

async function handleModCommand(interaction, guildId) {
  const name = interaction.commandName;
  const user = interaction.options.getUser?.('user');
  const member = interaction.options.getMember?.('user');
  const reason = interaction.options.getString?.('reason') || 'No reason given';

  if (name === 'warn') {
    if (!await requireMod(interaction)) return;
    const count = modStore.warn({
      guildId, userId: String(user.id), username: String(user),
      moderatorId: String(interaction.user.id),
      moderatorName: String(interaction.user), reason,
    });
    await finishMod(interaction, 'warn', user, user.id, reason, '⚠️ Warning issued',
      { extra: [['🔢 Total warnings', `**${count}** — next escalation: \`${escalationFor(count)}\``]] });
  } else if (name === 'warnings') {
    if (!await requireMod(interaction)) return;
    const rows = modStore.listWarnings(guildId, String(user.id), 20);
    if (!rows.length) {
      await interaction.reply({ embeds: [baseEmbed('✅ No warnings', { description: `**${user}** has a clean record.`, colour: GREEN, footerExtra: 'Moderation' })], ephemeral: true });
      return;
    }
    const lines = rows.map((r, i) => `**${i + 1}.** ${r.reason || 'No reason'} — by ${r.moderator_name} · ${r.ts.slice(0, 10)}`);
    await interaction.reply({
      embeds: [baseEmbed(`⚠️ Warnings — ${user}`, {
        description: `**${rows.length}** warning(s) · escalation: \`${escalationFor(rows.length)}\`\n\n${lines.join('\n')}`.slice(0, 3800),
        colour: ORANGE, footerExtra: 'Moderation',
      })], ephemeral: true,
    });
  } else if (name === 'clear_warnings') {
    if (!await requireMod(interaction)) return;
    const removed = modStore.clearWarnings(guildId, String(user.id));
    await finishMod(interaction, 'clear_warnings', user, user.id, '', '🧹 Warnings cleared',
      { colour: GREEN, extra: [['Removed', `**${removed}** warning(s)`]], dm: false });
  } else if (name === 'kick') {
    if (!await requirePerm(interaction, PermissionFlagsBits.KickMembers, 'Kick Members')) return;
    const embed = modEmbed('👢 Member kicked', { target: user, moderator: interaction.user, reason, colour: RED });
    await dmUser(user, embed);
    try { await member.kick(reason); } catch (e) {
      await interaction.reply({ embeds: [emptyEmbed('⚠️ Kick failed', `Could not kick **${user}**: ${e.message}`)], ephemeral: true });
      return;
    }
    modStore.logAction({ guildId, action: 'kick', targetId: String(user.id), targetName: String(user), moderatorId: String(interaction.user.id), moderatorName: String(interaction.user), reason });
    await postModLog(interaction.guild, embed);
    await interaction.reply({ embeds: [embed], ephemeral: true });
  } else if (name === 'ban') {
    if (!await requirePerm(interaction, PermissionFlagsBits.BanMembers, 'Ban Members')) return;
    const deleteDays = Math.max(0, Math.min(interaction.options.getInteger('delete_days') ?? 0, 7));
    const embed = modEmbed('🔨 Member banned', { target: user, moderator: interaction.user, reason, colour: RED, extra: [['🗑️ Message history deleted', `**${deleteDays}** day(s)`]] });
    await dmUser(user, embed);
    try { await member.ban({ reason, deleteMessageSeconds: deleteDays * 86400 }); } catch (e) {
      await interaction.reply({ embeds: [emptyEmbed('⚠️ Ban failed', `Could not ban **${user}**: ${e.message}`)], ephemeral: true });
      return;
    }
    modStore.logAction({ guildId, action: 'ban', targetId: String(user.id), targetName: String(user), moderatorId: String(interaction.user.id), moderatorName: String(interaction.user), reason });
    await postModLog(interaction.guild, embed);
    await interaction.reply({ embeds: [embed], ephemeral: true });
  } else if (name === 'unban') {
    if (!await requirePerm(interaction, PermissionFlagsBits.BanMembers, 'Ban Members')) return;
    const userId = interaction.options.getString('user_id');
    try {
      const bannedUser = await client.users.fetch(userId);
      await interaction.guild.members.unban(bannedUser, reason);
      await finishMod(interaction, 'unban', bannedUser, bannedUser.id, reason, '🔓 Member unbanned', { colour: GREEN, dm: false });
    } catch (e) {
      await interaction.reply({ embeds: [emptyEmbed('⚠️ Unban failed', `Could not unban \`${userId}\`: ${e.message}`)], ephemeral: true });
    }
  } else if (name === 'timeout') {
    if (!await requirePerm(interaction, PermissionFlagsBits.ModerateMembers, 'Moderate Members')) return;
    const minutes = Math.max(1, Math.min(interaction.options.getInteger('minutes') ?? 10, 40320));
    try { await member.timeout(minutes * 60 * 1000, reason); } catch (e) {
      await interaction.reply({ embeds: [emptyEmbed('⚠️ Timeout failed', `Could not timeout **${user}**: ${e.message}`)], ephemeral: true });
      return;
    }
    await finishMod(interaction, 'timeout', user, user.id, reason, '⏳ Member timed out',
      { extra: [['Duration', `**${minutes}** minute(s)`]] });
  } else if (name === 'untimeout') {
    if (!await requirePerm(interaction, PermissionFlagsBits.ModerateMembers, 'Moderate Members')) return;
    try { await member.timeout(null); } catch (e) {
      await interaction.reply({ embeds: [emptyEmbed('⚠️ Untimeout failed', `Could not untimeout **${user}**: ${e.message}`)], ephemeral: true });
      return;
    }
    await finishMod(interaction, 'untimeout', user, user.id, '', '✅ Timeout removed', { colour: GREEN });
  } else if (name === 'purge') {
    if (!await requireMod(interaction)) return;
    const amount = Math.max(1, Math.min(interaction.options.getInteger('amount') ?? 10, 100));
    await interaction.deferReply({ ephemeral: true });
    try {
      const deleted = await interaction.channel.bulkDelete(amount, true);
      modStore.logAction({ guildId, action: 'purge', targetId: String(interaction.channelId), targetName: `#${interaction.channel.name || 'channel'}`, moderatorId: String(interaction.user.id), moderatorName: String(interaction.user), reason: `${deleted.size} messages` });
      const embed = baseEmbed('🧹 Messages purged', { description: `Deleted **${deleted.size}** message(s) in <#${interaction.channelId}>.`, colour: GREEN, footerExtra: 'Moderation' });
      await postModLog(interaction.guild, embed);
      await interaction.followUp({ embeds: [embed], ephemeral: true });
    } catch (e) {
      await interaction.followUp({ embeds: [emptyEmbed('⚠️ Purge failed', e.message)], ephemeral: true });
    }
  } else if (name === 'slowmode') {
    if (!await requirePerm(interaction, PermissionFlagsBits.ManageChannels, 'Manage Channels')) return;
    const seconds = Math.max(0, Math.min(interaction.options.getInteger('seconds') ?? 0, 21600));
    try { await interaction.channel.setRateLimitPerUser(seconds); } catch (e) {
      await interaction.reply({ embeds: [emptyEmbed('⚠️ Slowmode failed', e.message)], ephemeral: true });
      return;
    }
    await finishMod(interaction, 'slowmode', interaction.channel, interaction.channelId, `${seconds}s`, '🐌 Slowmode updated',
      { colour: BLURPLE, dm: false, extra: [['Slowmode', seconds ? `**${seconds}** second(s)` : '**Off**']] });
  } else if (name === 'lock' || name === 'unlock') {
    if (!await requirePerm(interaction, PermissionFlagsBits.ManageChannels, 'Manage Channels')) return;
    const locked = name === 'lock';
    try {
      await interaction.channel.permissionOverwrites.edit(
        interaction.guild.roles.everyone, { SendMessages: locked ? false : null });
    } catch (e) {
      await interaction.reply({ embeds: [emptyEmbed(`⚠️ ${locked ? 'Lock' : 'Unlock'} failed`, e.message)], ephemeral: true });
      return;
    }
    await finishMod(interaction, name, interaction.channel, interaction.channelId, '',
      locked ? '🔒 Channel locked' : '🔓 Channel unlocked',
      { colour: locked ? RED : GREEN, dm: false });
  } else if (name === 'modlog') {
    if (!await requireMod(interaction)) return;
    const limit = Math.max(1, Math.min(interaction.options.getInteger('limit') ?? 15, 25));
    const rows = modStore.listModActions(guildId, limit);
    if (!rows.length) {
      await interaction.reply({ embeds: [baseEmbed('📋 Mod log', { description: 'No moderation actions logged yet.', footerExtra: 'Moderation' })], ephemeral: true });
      return;
    }
    const icons = { warn: '⚠️', kick: '👢', ban: '🔨', unban: '🔓', timeout: '⏳', untimeout: '✅', purge: '🧹', automod: '🤖', lock: '🔒', unlock: '🔓', lockdown: '🚨', unlockdown: '✅' };
    const lines = rows.map((r) => `${icons[r.action] || '•'} **${r.action}** — ${r.target_name || r.target_id} by ${r.moderator_name}${r.reason ? ` · ${r.reason}` : ''} · ${r.ts.slice(0, 10)}`);
    await interaction.reply({
      embeds: [baseEmbed('📋 Mod log — recent actions', { description: lines.join('\n').slice(0, 3800), footerExtra: 'Moderation' })],
      ephemeral: true,
    });
  } else if (name === 'antinuke_status') {
    const whitelist = nukeStore.whitelistList(guildId);
    const recent = nukeStore.recentEvents(guildId, 5);
    const embed = baseEmbed('🛡️ Anti-nuke status', {
      description: `**${config.ANTI_NUKE_ENABLED ? 'Enabled' : 'Disabled'}** · action mode: \`${config.ANTI_NUKE_ACTION}\``
        + (config.ANTI_NUKE_ACTION === 'alert' ? ' (alert only — nobody is auto-punished)' : '')
        + `\nWindow: **${config.ANTI_NUKE_WINDOW_SECONDS}s** · whitelisted: **${whitelist.length}** + ${config.ANTI_NUKE_TRUSTED_IDS.length} trusted ID(s) in config`,
      colour: config.ANTI_NUKE_ENABLED ? GREEN : RED, footerExtra: 'Anti-nuke',
    }).addFields({
      name: '🎚️ Thresholds (events per window)',
      value: Object.entries(DEFAULT_THRESHOLDS).map(([k, v]) => `\`${k}\` — **${v}**`).join('\n'),
      inline: false,
    });
    if (recent.length) {
      embed.addFields({
        name: '🕒 Recent events',
        value: recent.map((e) => `${e.triggered ? '🚨' : '•'} \`${e.kind}\` by ${e.actor_name || e.actor_id || 'unknown'} · ${e.ts.slice(0, 16).replace('T', ' ')}`).join('\n').slice(0, 1000),
        inline: false,
      });
    }
    await interaction.reply({ embeds: [embed], ephemeral: true });
  } else if (name === 'antinuke_whitelist_add') {
    if (!await requireAdmin(interaction)) return;
    nukeStore.whitelistAdd(guildId, String(user.id), String(user), String(interaction.user.id));
    modStore.logAction({ guildId, action: 'antinuke_whitelist_add', targetId: String(user.id), targetName: String(user), moderatorId: String(interaction.user.id), moderatorName: String(interaction.user), reason: '' });
    const embed = baseEmbed('🛡️ Whitelisted', { description: `**${user}** will never trigger anti-nuke.`, colour: GREEN, footerExtra: 'Anti-nuke' });
    await postModLog(interaction.guild, embed);
    await interaction.reply({ embeds: [embed], ephemeral: true });
  } else if (name === 'antinuke_whitelist_remove') {
    if (!await requireAdmin(interaction)) return;
    const removed = nukeStore.whitelistRemove(guildId, String(user.id));
    modStore.logAction({ guildId, action: 'antinuke_whitelist_remove', targetId: String(user.id), targetName: String(user), moderatorId: String(interaction.user.id), moderatorName: String(interaction.user), reason: '' });
    await interaction.reply({
      embeds: [baseEmbed('🛡️ Whitelist updated', {
        description: `**${user}** ${removed ? 'removed from' : 'was not on'} the anti-nuke whitelist.`,
        colour: removed ? ORANGE : BLURPLE, footerExtra: 'Anti-nuke',
      })], ephemeral: true,
    });
  } else if (name === 'antinuke_whitelist') {
    if (!await requireAdmin(interaction)) return;
    const rows = nukeStore.whitelistList(guildId);
    const lines = rows.map((r) => `• **${r.username || r.user_id}** (\`${r.user_id}\`)`)
      .concat(config.ANTI_NUKE_TRUSTED_IDS.map((uid) => `• \`${uid}\` (trusted ID in config)`));
    await interaction.reply({
      embeds: [baseEmbed('🛡️ Anti-nuke whitelist', {
        description: lines.length ? lines.join('\n')
          : 'Nobody is whitelisted yet. The server owner is always exempt. Add trusted admins with `/antinuke_whitelist_add`.',
        footerExtra: 'Anti-nuke',
      })], ephemeral: true,
    });
  } else if (name === 'lockdown' || name === 'unlockdown') {
    if (!interaction.memberPermissions?.has(PermissionFlagsBits.Administrator)) {
      await interaction.reply({ embeds: [emptyEmbed('🔒 Administrators only', 'You need **Administrator** to use lockdown.')], ephemeral: true });
      return;
    }
    const locked = name === 'lockdown';
    await interaction.deferReply({ ephemeral: true });
    const { changed, failed } = await setLockdown(interaction.guild, locked);
    modStore.logAction({ guildId, action: name, targetId: '', targetName: 'all channels', moderatorId: String(interaction.user.id), moderatorName: String(interaction.user), reason: `${changed} ${locked ? 'locked' : 'unlocked'}, ${failed} failed` });
    const embed = baseEmbed(locked ? '🚨 Server lockdown' : '✅ Lockdown lifted', {
      description: `${locked ? 'Locked' : 'Unlocked'} **${changed}** text channel(s) for @everyone`
        + (failed ? ` · ${failed} could not be changed` : '')
        + (locked ? '.\nRun `/unlockdown` to restore.' : '.'),
      colour: locked ? RED : GREEN, footerExtra: 'Anti-nuke',
    });
    await postModLog(interaction.guild, embed);
    await interaction.followUp({ embeds: [embed], ephemeral: true });
  } else if (name === 'antinuke_test') {
    if (!await requireAdmin(interaction)) return;
    const lines = Object.keys(DEFAULT_THRESHOLDS).map((kind) => {
      const result = nukeStore.evaluate({
        guildId, actorId: String(interaction.user.id), kind,
        windowSeconds: config.ANTI_NUKE_WINDOW_SECONDS,
        whitelist: config.ANTI_NUKE_TRUSTED_IDS,
        ownerId: interaction.guild?.ownerId ? String(interaction.guild.ownerId) : null,
      });
      return `\`${kind}\` — threshold **${result.threshold}**/${config.ANTI_NUKE_WINDOW_SECONDS}s · you are at **${result.count - 1}** recent event(s)${result.exempt ? ' · **exempt**' : ''}`;
    });
    await interaction.reply({
      embeds: [baseEmbed('🧪 Anti-nuke test (simulation only)', {
        description: 'Nothing was deleted, kicked or banned. One more event of a kind triggers when its count reaches the threshold:\n\n'
          + lines.join('\n')
          + `\n\nAction mode: \`${config.ANTI_NUKE_ACTION}\``
          + (config.ANTI_NUKE_ACTION === 'alert'
            ? ' — alert embed only, nobody is auto-punished.'
            : ' — this mode WILL punish a non-exempt actor. Test on a test server first.'),
        colour: BLURPLE, footerExtra: 'Anti-nuke',
      })], ephemeral: true,
    });
  }
}

// ---------- Universal Bot (v5): welcome, leveling, utility, community, fun ----------

const polls = new Map(); // messageId -> { poll, authorName } (in-memory)
let reminderTimer = null;

function settingsDefaults() {
  return {
    welcome_message: config.WELCOME_MESSAGE,
    goodbye_message: config.GOODBYE_MESSAGE,
    welcome_color: config.WELCOME_COLOR,
    goodbye_color: config.GOODBYE_COLOR,
    welcome_image_url: config.WELCOME_IMAGE_URL || '',
    dm_welcome: config.DM_WELCOME ? 'true' : 'false',
    autorole_id: config.AUTOROLE_ID || '',
  };
}

function guildSettings(guild) {
  return settingsStore.getAll(String(guild.id), settingsDefaults());
}

function truthy(value) {
  return ['1', 'true', 'yes', 'on'].includes(String(value || '').trim().toLowerCase());
}

function resolveChannel(guild, channelId, channelName) {
  if (!guild) return null;
  if (channelId) {
    const ch = guild.channels.cache.get(String(channelId));
    if (ch) return ch;
  }
  if (channelName) {
    return guild.channels.cache.find(
      (c) => c.name === channelName && c.isTextBased()) || null;
  }
  return null;
}

function welcomeChannel(guild, settings) {
  return resolveChannel(guild, settings.welcome_channel_id, config.WELCOME_CHANNEL_NAME);
}

function goodbyeChannel(guild, settings) {
  // Only a configured/found goodbye channel — no fallback to welcome.
  return resolveChannel(guild, settings.goodbye_channel_id, config.GOODBYE_CHANNEL_NAME);
}

function suggestionsChannel(guild, settings) {
  return resolveChannel(guild, settings.suggestions_channel_id, config.SUGGESTIONS_CHANNEL_NAME);
}

function embedFromData(data, footerExtra) {
  const embed = baseEmbed(data.title, {
    description: data.description, colour: data.color, footerExtra,
  });
  embed.setFooter({
    text: [data.footer, footerExtra, FOOTER_TAG].filter(Boolean).join(' • '),
  });
  if (data.fields.length) embed.addFields(data.fields);
  if (data.thumbnailUrl) embed.setThumbnail(data.thumbnailUrl);
  if (data.imageUrl) embed.setImage(data.imageUrl);
  return embed;
}

function welcomeDataFor(member, settings) {
  return buildWelcomeEmbedData({
    username: String(member.user),
    serverName: member.guild.name,
    memberCount: member.guild.memberCount,
    userMention: `<@${member.id}>`,
    avatarUrl: member.user.displayAvatarURL({ size: 256 }),
    accountCreatedAt: member.user.createdAt,
    joinedAt: member.joinedAt,
    messageTemplate: settings.welcome_message,
    color: settings.welcome_color,
    imageUrl: settings.welcome_image_url || null,
  });
}

function goodbyeDataFor(member, settings) {
  return buildGoodbyeEmbedData({
    username: String(member.user),
    serverName: member.guild.name,
    memberCount: member.guild.memberCount,
    userMention: `<@${member.id}>`,
    avatarUrl: member.user.displayAvatarURL({ size: 256 }),
    joinedAt: member.joinedAt,
    messageTemplate: settings.goodbye_message,
    color: settings.goodbye_color,
  });
}

async function sendWelcome(member) {
  if (!member.guild || member.user.bot) return;
  const settings = guildSettings(member.guild);
  const embed = embedFromData(welcomeDataFor(member, settings), 'Welcome');
  const channel = welcomeChannel(member.guild, settings);
  if (channel) {
    await channel.send({ content: `<@${member.id}>`, embeds: [embed] }).catch(() => {});
  }
  if (truthy(settings.dm_welcome)) await dmUser(member.user, embed);
  if (settings.autorole_id) {
    const role = member.guild.roles.cache.get(String(settings.autorole_id));
    if (role) await member.roles.add(role, 'Universal Bot autorole').catch(() => {});
  }
}

async function sendGoodbye(member) {
  if (!member.guild || member.user.bot) return;
  const settings = guildSettings(member.guild);
  const channel = goodbyeChannel(member.guild, settings);
  if (!channel) return;
  await channel.send({
    embeds: [embedFromData(goodbyeDataFor(member, settings), 'Goodbye')],
  }).catch(() => {});
}

async function handleMessageUniversal(message, automodViolation = false) {
  const guildId = String(message.guild.id);
  const author = message.author;

  // Speaking clears your own AFK.
  if (universalStore.getAfk(guildId, String(author.id))) {
    universalStore.clearAfk(guildId, String(author.id));
    try {
      const notice = await message.channel.send({
        embeds: [baseEmbed('👋 Welcome back!', {
          description: `${author}, your AFK status was cleared.`,
          colour: GREEN, footerExtra: 'AFK',
        })],
      });
      setTimeout(() => notice.delete().catch(() => {}), 8000);
    } catch { /* channel may not be writable */ }
  }

  // Mentioning an AFK member shows their reason + since when.
  for (const mentioned of message.mentions.users.values()) {
    if (mentioned.bot || mentioned.id === author.id) continue;
    const afk = universalStore.getAfk(guildId, String(mentioned.id));
    if (afk) {
      await message.channel.send({
        embeds: [baseEmbed('💤 AFK', {
          description: `**${mentioned}** is AFK: ${afk.reason}\nSince \`${String(afk.ts).slice(0, 16).replace('T', ' ')} UTC\``,
          colour: ORANGE, footerExtra: 'AFK',
        })],
      }).catch(() => {});
    }
  }

  // XP leveling (not for AutoMod-removed messages).
  if (!config.LEVELING_ENABLED || automodViolation) return;
  const result = universalStore.addXp({
    guildId,
    userId: String(author.id),
    username: String(author),
    cooldownSeconds: config.XP_COOLDOWN_SECONDS,
  });
  if (result.leveledUp) {
    const settings = guildSettings(message.guild);
    const channel = resolveChannel(message.guild, settings.levelup_channel_id, null)
      || message.channel;
    const embed = baseEmbed('⭐ Level up!', {
      description: `${author} reached **level ${result.level}**! (${fmt(result.xp)} XP total)`,
      colour: GREEN, footerExtra: 'Leveling',
    }).setThumbnail(author.displayAvatarURL({ size: 256 }));
    const granted = message.member
      ? await grantLevelRewards(message.guild, message.member, result.level) : [];
    if (granted.length) {
      embed.addFields({ name: '🎁 Level reward', value: granted.map((r) => `<@&${r.id}>`).join(', '), inline: false });
    }
    await channel.send({ embeds: [embed] }).catch(() => {});
  }
}

async function checkReminders() {
  for (const reminder of universalStore.listDueReminders()) {
    universalStore.markReminderDone(reminder.id); // first: never loop forever
    const guild = client.guilds.cache.get(String(reminder.guild_id));
    const channel = guild?.channels.cache.get(String(reminder.channel_id));
    if (!channel) continue;
    await channel.send({
      content: `<@${reminder.user_id}>`,
      embeds: [baseEmbed('⏰ Reminder', {
        description: `<@${reminder.user_id}>, you asked me to remind you: **${reminder.text}**`,
        footerExtra: 'Reminders',
      })],
    }).catch(() => {});
  }
}

function startReminderLoop() {
  if (reminderTimer) return;
  checkReminders().catch((e) => console.error(`Reminder loop error: ${e.message}`));
  reminderTimer = setInterval(() => {
    checkReminders().catch((e) => console.error(`Reminder loop error: ${e.message}`));
  }, 30000);
}

function dateText(date) {
  if (!date) return 'unknown';
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
    'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  return `${String(date.getUTCDate()).padStart(2, '0')} ${months[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
}

function pollEmbed(poll, authorName) {
  const results = pollResults(poll);
  const lines = poll.options.map((option, i) => (
    `**${i + 1}. ${option}**\n\`${pctBar(results.percentages[i])}\` `
    + `${results.counts[i]} vote(s) · ${results.percentages[i]}%`
  ));
  return baseEmbed(`🗳️ ${poll.question.slice(0, 240)}`, {
    description: `${lines.join('\n')}\n\n**${results.total}** total vote(s) — `
      + 'tap a button to vote. One vote per member; tapping another option moves your vote.',
    footerExtra: `Poll by ${authorName}`,
  });
}

function pollRow(poll) {
  return new ActionRowBuilder().addComponents(
    poll.options.map((option, i) => new ButtonBuilder()
      .setCustomId(`poll:${i}`)
      .setLabel(`${i + 1}. ${option}`.slice(0, 80))
      .setStyle(ButtonStyle.Primary)),
  );
}

async function handleUniversalCommand(interaction, guildId) {
  const name = interaction.commandName;
  const guild = interaction.guild;
  const manageServer = () => requirePerm(interaction, PermissionFlagsBits.ManageGuild, 'Manage Server');

  if (name === 'set_welcome') {
    if (!await manageServer()) return;
    const channel = interaction.options.getChannel('channel');
    const message = interaction.options.getString('message');
    const color = interaction.options.getString('color');
    const imageUrl = interaction.options.getString('image_url');
    if (message && message.length > 1000) {
      await interaction.reply({ embeds: [emptyEmbed('💬 Message too long', 'Welcome message must be 1000 characters or less.')], ephemeral: true });
      return;
    }
    if (color && !isValidColor(color)) {
      await interaction.reply({ embeds: [emptyEmbed('🎨 Invalid colour', 'Use a hex colour like `#5865F2`.')], ephemeral: true });
      return;
    }
    if (imageUrl && !/^https?:\/\//.test(imageUrl)) {
      await interaction.reply({ embeds: [emptyEmbed('🖼️ Invalid image URL', 'The image URL must start with http:// or https://.')], ephemeral: true });
      return;
    }
    settingsStore.setSetting(guildId, 'welcome_channel_id', channel.id);
    if (message) settingsStore.setSetting(guildId, 'welcome_message', message);
    if (color) settingsStore.setSetting(guildId, 'welcome_color', color);
    if (imageUrl) settingsStore.setSetting(guildId, 'welcome_image_url', imageUrl);
    await interaction.reply({
      embeds: [baseEmbed('👋 Welcome set up', {
        description: `Welcome embeds will post in ${channel} when a member joins. Preview with \`/welcome_test\`.`,
        colour: GREEN, footerExtra: 'Welcome',
      })],
      ephemeral: true,
    });
  } else if (name === 'set_goodbye') {
    if (!await manageServer()) return;
    const channel = interaction.options.getChannel('channel');
    const message = interaction.options.getString('message');
    const color = interaction.options.getString('color');
    if (message && message.length > 1000) {
      await interaction.reply({ embeds: [emptyEmbed('💬 Message too long', 'Goodbye message must be 1000 characters or less.')], ephemeral: true });
      return;
    }
    if (color && !isValidColor(color)) {
      await interaction.reply({ embeds: [emptyEmbed('🎨 Invalid colour', 'Use a hex colour like `#99AAB5`.')], ephemeral: true });
      return;
    }
    settingsStore.setSetting(guildId, 'goodbye_channel_id', channel.id);
    if (message) settingsStore.setSetting(guildId, 'goodbye_message', message);
    if (color) settingsStore.setSetting(guildId, 'goodbye_color', color);
    await interaction.reply({
      embeds: [baseEmbed('👋 Goodbye set up', {
        description: `Goodbye embeds will post in ${channel} when a member leaves. Preview with \`/goodbye_test\`.`,
        colour: GREEN, footerExtra: 'Goodbye',
      })],
      ephemeral: true,
    });
  } else if (name === 'welcome_test' || name === 'goodbye_test') {
    if (!await manageServer()) return;
    const settings = guildSettings(guild);
    const isWelcome = name === 'welcome_test';
    const data = isWelcome
      ? welcomeDataFor(interaction.member, settings)
      : goodbyeDataFor(interaction.member, settings);
    await interaction.reply({
      content: isWelcome
        ? 'Preview only — this is what new members will see:'
        : 'Preview only — this is what posts when a member leaves:',
      embeds: [embedFromData(data, isWelcome ? 'Welcome test' : 'Goodbye test')],
      ephemeral: true,
    });
  } else if (name === 'autorole') {
    if (!await manageServer()) return;
    const role = interaction.options.getRole('role');
    if (!role) {
      settingsStore.setSetting(guildId, 'autorole_id', null);
      await interaction.reply({
        embeds: [baseEmbed('🎭 Autorole cleared', {
          description: 'New members will not get an automatic role.',
          colour: GREEN, footerExtra: 'Welcome',
        })],
        ephemeral: true,
      });
      return;
    }
    if (role.id === guild.id) {
      await interaction.reply({ embeds: [emptyEmbed('🎭 Pick a real role', 'The autorole cannot be @everyone.')], ephemeral: true });
      return;
    }
    settingsStore.setSetting(guildId, 'autorole_id', role.id);
    await interaction.reply({
      embeds: [baseEmbed('🎭 Autorole set', {
        description: `New members will get ${role} automatically.\nThe bot needs **Manage Roles** and its role must be **above** ${role} in Server Settings > Roles, or Discord blocks it.`,
        colour: GREEN, footerExtra: 'Welcome',
      })],
      ephemeral: true,
    });
  } else if (name === 'welcome_config') {
    if (!await manageServer()) return;
    const settings = guildSettings(guild);
    const welcomeCh = welcomeChannel(guild, settings);
    const goodbyeCh = goodbyeChannel(guild, settings);
    const suggestionsCh = suggestionsChannel(guild, settings);
    const levelupCh = resolveChannel(guild, settings.levelup_channel_id, null);
    const autorole = settings.autorole_id
      ? guild.roles.cache.get(String(settings.autorole_id)) : null;
    const hex = (v, fb) => `#${parseColor(v, fb).toString(16).toUpperCase().padStart(6, '0')}`;
    const embed = baseEmbed('👋 Welcome configuration', {
      description: 'Per-guild settings override `.env` defaults. Change them with `/set_welcome`, `/set_goodbye`, `/autorole`, `/set_suggestions`, `/set_levelup`.',
      footerExtra: 'Welcome',
    }).addFields(
      { name: '👋 Welcome channel', value: welcomeCh ? `${welcomeCh}` : `none found (create #${config.WELCOME_CHANNEL_NAME} or /set_welcome)`, inline: true },
      { name: '🚪 Goodbye channel', value: goodbyeCh ? `${goodbyeCh}` : `none found (create #${config.GOODBYE_CHANNEL_NAME} or /set_goodbye)`, inline: true },
      { name: '🎭 Autorole', value: autorole ? `${autorole}` : 'not set', inline: true },
      { name: '💬 Welcome message', value: `\`${String(settings.welcome_message).slice(0, 500)}\``, inline: false },
      { name: '💬 Goodbye message', value: `\`${String(settings.goodbye_message).slice(0, 500)}\``, inline: false },
      { name: '🎨 Colours', value: `Welcome \`${hex(settings.welcome_color)}\` · Goodbye \`${hex(settings.goodbye_color, 0x99aab5)}\``, inline: true },
      { name: '✉️ DM welcome', value: truthy(settings.dm_welcome) ? 'on' : 'off', inline: true },
      { name: '🖼️ Welcome image', value: settings.welcome_image_url || 'not set', inline: true },
      { name: '💡 Suggestions channel', value: suggestionsCh ? `${suggestionsCh}` : 'not set', inline: true },
      { name: '⭐ Level-up channel', value: levelupCh ? `${levelupCh}` : 'same channel as the message', inline: true },
    );
    await interaction.reply({ embeds: [embed], ephemeral: true });
  } else if (name === 'set_levelup') {
    if (!await manageServer()) return;
    const channel = interaction.options.getChannel('channel');
    settingsStore.setSetting(guildId, 'levelup_channel_id', channel ? channel.id : null);
    await interaction.reply({
      embeds: [baseEmbed(channel ? '⭐ Level-up channel set' : '⭐ Level-up channel cleared', {
        description: channel
          ? `Level-up embeds will post in ${channel}.`
          : 'Level-up embeds will post in the channel where the member leveled up.',
        colour: GREEN, footerExtra: 'Leveling',
      })],
      ephemeral: true,
    });
  } else if (name === 'rank') {
    const target = interaction.options.getMember('user') || interaction.member;
    const data = universalStore.getRank(guildId, String(target.id));
    const embed = baseEmbed(`⭐ ${target.user} — level ${data.level}`, {
      description: `\`${pctBar(data.pct, 20)}\` ${data.pct}%\n`
        + `${fmt(data.intoLevel)} / ${fmt(data.nextLevelXp - data.currentLevelXp)} XP `
        + `to level ${data.level + 1} (${fmt(data.neededForNext)} XP to go)`,
      colour: data.xp ? GREEN : ORANGE, footerExtra: 'Leveling',
    }).addFields(
      { name: '✨ Total XP', value: `**${fmt(data.xp)}**`, inline: true },
      {
        name: '🏅 Rank',
        value: data.rank ? `**#${data.rank}** of ${data.totalRanked}` : 'unranked — send a message to earn XP',
        inline: true,
      },
      { name: '💬 Messages counted', value: `**${fmt(data.messages)}**`, inline: true },
    ).setThumbnail(target.user.displayAvatarURL({ size: 256 }));
    await interaction.reply({ embeds: [embed] });
  } else if (name === 'levels_top') {
    const rows = universalStore.topLevels(guildId, 10);
    if (!rows.length) {
      await interaction.reply({
        embeds: [emptyEmbed('⭐ No XP yet', 'Nobody has earned XP yet — send a message to start leveling.')],
        ephemeral: true,
      });
      return;
    }
    const peak = rows[0].xp;
    const lines = rows.map((row, i) => (
      `${rankBadge(i + 1)} **${row.username}** — level **${row.level}**\n`
      + `\`${bar(row.xp, peak)}\` ${fmt(row.xp)} XP · ${fmt(row.messages)} msgs`
    ));
    await interaction.reply({
      embeds: [baseEmbed('⭐ XP leaderboard', { description: lines.join('\n'), footerExtra: 'Leveling' })],
    });
  } else if (name === 'ping') {
    await interaction.reply({
      embeds: [baseEmbed('🏓 Pong!', {
        description: `Gateway latency: **${Math.round(client.ws.ping)} ms**`,
        colour: GREEN, footerExtra: 'Utility',
      })],
    });
  } else if (name === 'serverinfo') {
    const textCount = guild.channels.cache.filter((c) => c.type === 0).size;
    const voiceCount = guild.channels.cache.filter((c) => c.type === 2).size;
    const embed = baseEmbed(`🏠 ${guild.name}`, {
      description: `Created **${dateText(guild.createdAt)}**`, footerExtra: 'Utility',
    }).addFields(
      { name: '👑 Owner', value: `<@${guild.ownerId}>`, inline: true },
      { name: '👥 Members', value: guild.memberCount ? `**${fmt(guild.memberCount)}**` : '—', inline: true },
      { name: '📺 Channels', value: `**${textCount}** text · **${voiceCount}** voice`, inline: true },
      { name: '🎭 Roles', value: `**${guild.roles.cache.size}**`, inline: true },
      { name: '🚀 Boosts', value: `**${guild.premiumSubscriptionCount || 0}** (level ${guild.premiumTier})`, inline: true },
      { name: '🆔 Server ID', value: `\`${guild.id}\``, inline: true },
    );
    if (guild.iconURL()) embed.setThumbnail(guild.iconURL());
    await interaction.reply({ embeds: [embed] });
  } else if (name === 'userinfo') {
    const target = interaction.options.getMember('user') || interaction.member;
    const roles = [...target.roles.cache.values()]
      .filter((r) => r.id !== guild.id).map((r) => `${r}`);
    const embed = baseEmbed(`👤 ${target.user}`, { footerExtra: 'Utility' }).addFields(
      { name: '🆔 User ID', value: `\`${target.id}\``, inline: true },
      { name: '📅 Account created', value: dateText(target.user.createdAt), inline: true },
      { name: '🕐 Joined server', value: dateText(target.joinedAt), inline: true },
      { name: '🤖 Bot', value: target.user.bot ? 'yes' : 'no', inline: true },
      { name: '🎭 Roles', value: roles.length ? roles.slice(0, 15).join(', ').slice(0, 1000) : 'none', inline: false },
    ).setThumbnail(target.user.displayAvatarURL({ size: 256 }));
    await interaction.reply({ embeds: [embed] });
  } else if (name === 'avatar') {
    const target = interaction.options.getMember('user') || interaction.member;
    const url = target.user.displayAvatarURL({ size: 1024 });
    await interaction.reply({
      embeds: [baseEmbed(`🖼️ ${target.user}'s avatar`, {
        description: `[Open full size](${url})`, footerExtra: 'Utility',
      }).setImage(url)],
    });
  } else if (name === 'botinfo') {
    const embed = baseEmbed('🤖 Universal Bot', {
      description: 'One bot for any server: activity analytics, moderation, AutoMod, anti-nuke, welcome/goodbye, leveling, utility, polls, suggestions, AFK, reminders and fun.',
      footerExtra: 'Utility',
    }).addFields(
      { name: '🏷️ Version', value: `**${BOT_VERSION}**`, inline: true },
      { name: '⌨️ Commands', value: `**${COMMAND_COUNT}**`, inline: true },
      { name: '⏱️ Uptime', value: formatDuration((Date.now() - START_TIME) / 1000), inline: true },
      { name: '🏠 Servers', value: `**${client.guilds.cache.size}**`, inline: true },
      { name: '🏓 Latency', value: `**${Math.round(client.ws.ping)} ms**`, inline: true },
      { name: '📖 Help', value: '`/help` lists every command', inline: true },
    );
    if (client.user) embed.setThumbnail(client.user.displayAvatarURL({ size: 256 }));
    await interaction.reply({ embeds: [embed] });
  } else if (name === 'poll') {
    const question = interaction.options.getString('question');
    const options = interaction.options.getString('options');
    let poll;
    try {
      poll = createPoll(question, options ? options.split(',') : null);
    } catch (e) {
      await interaction.reply({ embeds: [emptyEmbed('🗳️ Poll not created', e.message)], ephemeral: true });
      return;
    }
    const authorName = String(interaction.user);
    const message = await interaction.reply({
      embeds: [pollEmbed(poll, authorName)],
      components: [pollRow(poll)],
      fetchReply: true,
    });
    polls.set(message.id, { poll, authorName });
  } else if (name === 'suggest') {
    const text = interaction.options.getString('text');
    const channel = suggestionsChannel(guild, guildSettings(guild));
    if (!channel) {
      await interaction.reply({
        embeds: [emptyEmbed('💡 No suggestions channel',
          `Ask a mod to create **#${config.SUGGESTIONS_CHANNEL_NAME}** or run \`/set_suggestions\`.`)],
        ephemeral: true,
      });
      return;
    }
    const embed = baseEmbed('💡 Suggestion', {
      description: text.slice(0, 2000), footerExtra: 'Suggestions',
    }).addFields(
      { name: '👤 Suggested by', value: `${interaction.user}`, inline: true },
      { name: '🗳️ Vote', value: 'React 👍 or 👎 below', inline: true },
    ).setThumbnail(interaction.user.displayAvatarURL({ size: 256 }));
    try {
      const message = await channel.send({ embeds: [embed] });
      await message.react('👍');
      await message.react('👎');
    } catch {
      await interaction.reply({
        embeds: [emptyEmbed('💡 Could not post', `I cannot post in ${channel} — check my permissions.`)],
        ephemeral: true,
      });
      return;
    }
    await interaction.reply({
      embeds: [baseEmbed('💡 Suggestion sent', {
        description: `Posted in ${channel} for 👍/👎 voting.`,
        colour: GREEN, footerExtra: 'Suggestions',
      })],
      ephemeral: true,
    });
  } else if (name === 'set_suggestions') {
    if (!await manageServer()) return;
    const channel = interaction.options.getChannel('channel');
    settingsStore.setSetting(guildId, 'suggestions_channel_id', channel.id);
    await interaction.reply({
      embeds: [baseEmbed('💡 Suggestions channel set', {
        description: `\`/suggest\` will post in ${channel}.`,
        colour: GREEN, footerExtra: 'Suggestions',
      })],
      ephemeral: true,
    });
  } else if (name === 'afk') {
    const reason = interaction.options.getString('reason');
    const userId = String(interaction.user.id);
    if (universalStore.getAfk(guildId, userId)) {
      universalStore.clearAfk(guildId, userId);
      await interaction.reply({
        embeds: [baseEmbed('👋 Welcome back!', {
          description: 'Your AFK status was cleared.', colour: GREEN, footerExtra: 'AFK',
        })],
        ephemeral: true,
      });
      return;
    }
    universalStore.setAfk({
      guildId, userId, username: String(interaction.user), reason: reason || 'AFK',
    });
    await interaction.reply({
      embeds: [baseEmbed('💤 You are now AFK', {
        description: `Reason: **${reason || 'AFK'}**\nAnyone who mentions you will see this. Run \`/afk\` again or send a message to clear it.`,
        colour: ORANGE, footerExtra: 'AFK',
      })],
      ephemeral: true,
    });
  } else if (name === 'remind') {
    const minutes = interaction.options.getInteger('minutes');
    const text = interaction.options.getString('text');
    if (minutes < 1 || minutes > 43200) {
      await interaction.reply({
        embeds: [emptyEmbed('⏰ Invalid time', 'Minutes must be between 1 and 43200 (30 days).')],
        ephemeral: true,
      });
      return;
    }
    const dueTs = Date.now() / 1000 + minutes * 60;
    universalStore.addReminder({
      guildId,
      channelId: String(interaction.channelId),
      userId: String(interaction.user.id),
      text: text.slice(0, 500),
      dueTs,
      username: String(interaction.user),
    });
    await interaction.reply({
      embeds: [baseEmbed('⏰ Reminder set', {
        description: `I will ping you in this channel <t:${Math.floor(dueTs)}:R>: **${text.slice(0, 500)}**\nReminders fire while the bot is online; overdue ones fire on restart.`,
        colour: GREEN, footerExtra: 'Reminders',
      })],
      ephemeral: true,
    });
  } else if (name === 'eightball') {
    const question = interaction.options.getString('question');
    await interaction.reply({
      embeds: [baseEmbed('🎱 Magic 8-ball', {
        description: `**Q:** ${question.slice(0, 500)}\n**A:** ${eightball()}`,
        footerExtra: 'Fun',
      })],
    });
  } else if (name === 'coinflip') {
    await interaction.reply({
      embeds: [baseEmbed('🪙 Coin flip', {
        description: `It landed on **${coinflip()}**!`, footerExtra: 'Fun',
      })],
    });
  } else if (name === 'roll') {
    const dice = interaction.options.getString('dice') || '1d6';
    let result;
    try {
      result = rollDice(dice);
    } catch (e) {
      await interaction.reply({
        embeds: [emptyEmbed('🎲 Invalid dice', `${e.message}. Try \`/roll dice:2d6\`.`)],
        ephemeral: true,
      });
      return;
    }
    await interaction.reply({
      embeds: [baseEmbed(`🎲 Rolled ${result.spec}`, {
        description: `**${result.total}**${result.count > 1 ? `  (${result.rolls.join(' + ')})` : ''}`,
        footerExtra: 'Fun',
      })],
    });
  }
}


// ---------- Universal Bot v6 Phase 1: tickets/giveaways/roles ----------
// 3 top-level groups, 21 subcommands. Stable customIds survive restarts.

let giveawayTimer = null;

function v6Rows(buttons) {
  const rows = [];
  for (let i = 0; i < buttons.length; i += 5) {
    rows.push(new ActionRowBuilder().addComponents(
      buttons.slice(i, i + 5).map(([label, customId, style, emoji]) => {
        const b = new ButtonBuilder().setCustomId(customId)
          .setLabel(String(label).slice(0, 80)).setStyle(style);
        if (emoji) b.setEmoji(emoji);
        return b;
      })));
  }
  return rows;
}

async function v6Error(interaction, title, message) {
  const payload = { embeds: [emptyEmbed(title, message)], ephemeral: true };
  if (interaction.deferred || interaction.replied) await interaction.followUp(payload);
  else await interaction.reply(payload);
}

function ticketCfg(guildId) {
  const cfg = { ...phase1Store.getTicketConfig(String(guildId)) };
  if (!cfg.configured) {
    cfg.category_id = config.TICKET_CATEGORY_ID;
    cfg.support_role_id = config.TICKET_SUPPORT_ROLE_ID;
    cfg.log_channel_id = config.TICKET_LOG_CHANNEL_ID;
    try { cfg.max_open_per_user = validateMaxOpenTickets(config.TICKET_MAX_OPEN_PER_USER); }
    catch { cfg.max_open_per_user = DEFAULT_MAX_OPEN_TICKETS; }
  } else {
    cfg.category_id = cfg.category_id || config.TICKET_CATEGORY_ID;
    cfg.support_role_id = cfg.support_role_id || config.TICKET_SUPPORT_ROLE_ID;
    cfg.log_channel_id = cfg.log_channel_id || config.TICKET_LOG_CHANNEL_ID;
  }
  return cfg;
}

function isTicketStaffMember(member, guildId, ticket = null) {
  const perms = member?.permissions;
  const supportId = ticketCfg(guildId).support_role_id;
  const hasSupport = Boolean(supportId) && Boolean(member?.roles?.cache?.has(String(supportId)));
  const manage = Boolean(perms?.has(PermissionFlagsBits.ManageMessages));
  if (!ticket) return manage || hasSupport;
  return isTicketStaff(member.id, ticket, manage, hasSupport);
}

async function ticketTranscriptText(guild, ticket) {
  if (ticket.transcript) return ticket.transcript;
  const channel = ticket.channel_id ? guild.channels.cache.get(String(ticket.channel_id)) : null;
  const messages = [];
  if (channel?.messages) {
    try {
      let before;
      const batches = [];
      while (batches.flat().length < 500) {
        const batch = await channel.messages.fetch({ limit: 100, ...(before ? { before } : {}) });
        if (!batch.size) break;
        batches.push([...batch.values()]);
        before = batch.last().id;
        if (batch.size < 100) break;
      }
      for (const msg of batches.flat().reverse().slice(-500)) {
        messages.push({
          ts: msg.createdAt.toISOString(), author: String(msg.author),
          content: msg.content,
          attachments: [...msg.attachments.values()].map((a) => a.name).join(', '),
        });
      }
    } catch { /* no history access: header-only transcript */ }
  }
  return formatTranscript(ticket, messages);
}

async function openTicketFor(interaction, subject = null) {
  const guild = interaction.guild;
  if (!guild) { await v6Error(interaction, '🎫 Tickets', 'Use this in a server.'); return; }
  const me = guild.members.me;
  if (!me?.permissions.has(PermissionFlagsBits.ManageChannels)) {
    await v6Error(interaction, '🎫 Missing permission',
      'I need **Manage Channels** to create ticket channels. Ask an admin to fix my role, then try again.');
    return;
  }
  const cfg = ticketCfg(guild.id);
  let ticket;
  try {
    ticket = phase1Store.createTicket({
      guildId: guild.id, openerId: interaction.user.id,
      openerName: String(interaction.user), subject: subject || '',
      maxOpen: cfg.max_open_per_user,
    });
  } catch (e) { await v6Error(interaction, '🎫 Ticket not opened', e.message); return; }
  await interaction.deferReply({ ephemeral: true });
  const allow = [PermissionFlagsBits.ViewChannel, PermissionFlagsBits.SendMessages,
    PermissionFlagsBits.ReadMessageHistory, PermissionFlagsBits.AttachFiles];
  const overwrites = [
    { id: guild.roles.everyone.id, deny: [PermissionFlagsBits.ViewChannel] },
    { id: interaction.user.id, allow },
    { id: me.id, allow: [...allow, PermissionFlagsBits.ManageMessages] },
  ];
  const supportRole = cfg.support_role_id ? guild.roles.cache.get(String(cfg.support_role_id)) : null;
  if (supportRole) overwrites.push({ id: supportRole.id, allow });
  const category = cfg.category_id ? guild.channels.cache.get(String(cfg.category_id)) : null;
  let channel;
  try {
    channel = await guild.channels.create({
      name: ticketChannelName(ticket.number, String(interaction.user)),
      type: ChannelType.GuildText,
      parent: category?.type === ChannelType.GuildCategory ? category.id : undefined,
      topic: `Ticket #${ticket.number} opened by ${interaction.user}`,
      permissionOverwrites: overwrites,
      reason: `Universal Bot ticket #${ticket.number}`,
    });
  } catch (e) {
    phase1Store.deleteTicket(ticket.id);
    await interaction.followUp({ embeds: [emptyEmbed('🎫 Ticket not opened',
      `Discord refused the channel (${e.message}). Check my Manage Channels permission and the category permissions.`)], ephemeral: true });
    return;
  }
  ticket = phase1Store.setTicketChannel(ticket.id, channel.id);
  const embed = baseEmbed(`🎫 Ticket #${ticket.number}`, {
    description: `<@${interaction.user.id}> opened this ticket`
      + (ticket.subject ? `: **${ticket.subject}**` : '.')
      + '\nStaff will reply here. Use the buttons or `/ticket claim` / `/ticket close`.',
    colour: GREEN, footerExtra: 'Tickets',
  });
  if (supportRole) embed.addFields({ name: '🛡️ Support', value: `<@&${supportRole.id}>`, inline: true });
  await channel.send({
    content: `<@${interaction.user.id}>${supportRole ? ` <@&${supportRole.id}>` : ''}`,
    embeds: [embed],
    components: v6Rows([
      ['Claim', `v6ticket:claim:${ticket.id}`, ButtonStyle.Primary, '🙋'],
      ['Close', `v6ticket:close:${ticket.id}`, ButtonStyle.Danger, '🔒'],
    ]),
  }).catch(() => {});
  await interaction.followUp({ embeds: [baseEmbed('🎫 Ticket opened', {
    description: `Your ticket is ready: <#${channel.id}> (#${ticket.number}).`,
    colour: GREEN, footerExtra: 'Tickets',
  })], ephemeral: true });
}

function resolveTicket(interaction, ticketId = null) {
  if (ticketId !== null && ticketId !== undefined) {
    const ticket = phase1Store.getTicket(ticketId);
    return ticket && String(ticket.guild_id) === String(interaction.guildId) ? ticket : null;
  }
  return phase1Store.getTicketByChannel(String(interaction.channelId));
}

async function performCloseTicket(guild, ticket, closer, reason = null) {
  const transcript = await ticketTranscriptText(guild, ticket);
  const closed = phase1Store.closeTicket(ticket.id, closer.id, reason || '', transcript);
  const cfg = ticketCfg(guild.id);
  const embed = baseEmbed(`🎫 Ticket #${ticket.number} closed`, {
    description: `Opened by <@${ticket.opener_id}> · closed by <@${closer.id}>`
      + (reason ? `\nReason: **${reason}**` : '')
      + `\nTranscript attached. Also available with \`/ticket transcript ticket_id:${ticket.id}\`.`,
    colour: ORANGE, footerExtra: 'Tickets',
  });
  const file = () => new AttachmentBuilder(Buffer.from(transcript, 'utf-8'),
    { name: `ticket-${ticket.number}-transcript.txt` });
  const logChannel = (cfg.log_channel_id && guild.channels.cache.get(String(cfg.log_channel_id)))
    || modLogChannel(guild);
  if (logChannel) await logChannel.send({ embeds: [embed], files: [file()] }).catch(() => {});
  const opener = guild.members.cache.get(String(ticket.opener_id));
  if (opener) await opener.send({ embeds: [embed], files: [file()] }).catch(() => {});
  return closed;
}

async function closeTicketFlow(interaction, ticket, reason = null) {
  const guild = interaction.guild;
  const supportId = ticketCfg(guild.id).support_role_id;
  const hasSupport = Boolean(supportId) && Boolean(interaction.member?.roles?.cache?.has(String(supportId)));
  const manage = Boolean(interaction.memberPermissions?.has(PermissionFlagsBits.ManageMessages));
  if (!canCloseTicket(interaction.user.id, ticket, manage, hasSupport)) {
    await v6Error(interaction, '🎫 Cannot close',
      'Only the ticket opener or staff (Manage Messages / support role / claimer) can close this ticket.');
    return;
  }
  await interaction.deferReply({ ephemeral: true });
  let closed;
  try {
    closed = await performCloseTicket(guild, ticket, interaction.user, reason);
  } catch (e) {
    await interaction.followUp({ embeds: [emptyEmbed('🎫 Cannot close', e.message)], ephemeral: true });
    return;
  }
  await interaction.followUp({ embeds: [baseEmbed(`🎫 Ticket #${closed.number} closed`, {
    description: 'Transcript saved. This channel will now be deleted.',
    colour: GREEN, footerExtra: 'Tickets',
  })], ephemeral: true });
  const channel = ticket.channel_id ? guild.channels.cache.get(String(ticket.channel_id)) : null;
  if (channel) await channel.delete(`Ticket #${ticket.number} closed by ${interaction.user}`).catch(() => {});
}

function giveawayEmbed(giveaway, entries = null, winners = null) {
  const count = entries === null ? phase1Store.giveawayEntryCount(giveaway.id) : entries;
  const colour = giveaway.status === 'active' ? GREEN : giveaway.status === 'ended' ? ORANGE : RED;
  const embed = baseEmbed(`🎉 Giveaway #${giveaway.id}: ${giveaway.prize}`, {
    description: giveaway.status === 'active'
      ? `Tap **Enter** below, or use \`/giveaway enter giveaway_id:${giveaway.id}\`.`
      : `This giveaway is **${giveaway.status}**.`,
    colour, footerExtra: 'Giveaways',
  }).addFields(
    { name: '🏆 Winners', value: String(giveaway.winner_count), inline: true },
    { name: '🎟️ Entries', value: String(count), inline: true },
    { name: '👤 Host', value: `<@${giveaway.host_id}>`, inline: true },
  );
  if (giveaway.status === 'active') {
    embed.addFields({ name: '⏰ Ends', value: `<t:${Math.trunc(giveaway.ends_ts)}:R> (<t:${Math.trunc(giveaway.ends_ts)}:f>)`, inline: false });
  }
  if (winners?.length) {
    embed.addFields({ name: '🎊 Winner(s)', value: winners.map((w) => `<@${w.user_id}>`).join(', '), inline: false });
  }
  return embed;
}

async function announceGiveawayResult(guild, giveaway, winners, reroll = false) {
  const channel = giveaway.channel_id ? guild.channels.cache.get(String(giveaway.channel_id)) : null;
  if (!channel) return;
  const embed = giveawayEmbed(giveaway, null, winners);
  const text = winners.length
    ? `🎊 ${reroll ? 'Reroll! ' : ''}Congratulations ${winners.map((w) => `<@${w.user_id}>`).join(', ')} — you won **${giveaway.prize}**! Host <@${giveaway.host_id}> will contact you.`
    : `🎉 Giveaway **${giveaway.prize}** ended with no entries, so there is no winner.`;
  await channel.send({ content: text, embeds: [embed] }).catch(() => {});
  if (giveaway.message_id && !reroll) {
    const message = await channel.messages.fetch(String(giveaway.message_id)).catch(() => null);
    if (message) await message.edit({ embeds: [embed], components: [] }).catch(() => {});
  }
}

async function endGiveawayFlow(guild, giveawayId) {
  const { giveaway, winners } = phase1Store.endGiveaway(giveawayId);
  await announceGiveawayResult(guild, giveaway, winners);
  return { giveaway, winners };
}

async function checkGiveaways() {
  for (const giveaway of phase1Store.listDueGiveaways()) {
    const guild = client.guilds.cache.get(String(giveaway.guild_id));
    try {
      if (guild) await endGiveawayFlow(guild, giveaway.id);
      else phase1Store.endGiveaway(giveaway.id); // never loop forever
    } catch { /* already ended/cancelled */ }
  }
}

function startGiveawayLoop() {
  if (giveawayTimer) return;
  checkGiveaways().catch((e) => console.error(`Giveaway loop error: ${e.message}`));
  giveawayTimer = setInterval(() => {
    checkGiveaways().catch((e) => console.error(`Giveaway loop error: ${e.message}`));
  }, 30000);
}

async function enterGiveawayFlow(interaction, giveawayId) {
  let result;
  try {
    result = phase1Store.enterGiveaway(giveawayId, interaction.user.id, String(interaction.user));
  } catch (e) { await v6Error(interaction, '🎟️ Cannot enter', e.message); return; }
  const giveaway = phase1Store.getGiveaway(giveawayId);
  await interaction.reply({ embeds: [baseEmbed(result.entered ? "🎟️ You're in!" : '🎟️ Already entered', {
    description: `**${giveaway.prize}** — ${result.total} entr${result.total === 1 ? 'y' : 'ies'} so far. Ends <t:${Math.trunc(giveaway.ends_ts)}:R>.`,
    colour: GREEN, footerExtra: 'Giveaways',
  })], ephemeral: true });
}

function rolePanelEmbed(panel) {
  const lines = panel.items.map((i) => `${i.emoji ? `${i.emoji} ` : ''}**${i.label}** — <@&${i.role_id}>`);
  let description = panel.description || 'Tap a button to get the role; tap again to remove it.';
  description += lines.length ? `\n\n${lines.join('\n')}` : '\n\n_No roles yet — a mod adds them with `/roles add`._';
  return baseEmbed(`🎭 ${panel.title}`, {
    description: description.slice(0, 4000), footerExtra: `Role panel #${panel.id}`,
  });
}

function rolePanelRows(panel) {
  return v6Rows(panel.items.map((i) => [
    i.label, `v6role:${panel.id}:${i.role_id}`, ButtonStyle.Primary, i.emoji || null,
  ]));
}

async function refreshRolePanel(guild, panel) {
  if (!panel.channel_id || !panel.message_id) return false;
  const channel = guild.channels.cache.get(String(panel.channel_id));
  if (!channel) return false;
  const message = await channel.messages.fetch(String(panel.message_id)).catch(() => null);
  if (!message) return false;
  await message.edit({ embeds: [rolePanelEmbed(panel)], components: rolePanelRows(panel) }).catch(() => {});
  for (const item of panel.items) {
    if (item.emoji) await message.react(item.emoji).catch(() => {});
  }
  return true;
}

async function togglePanelRole(interaction, panelId, roleId) {
  const guild = interaction.guild;
  const panel = phase1Store.getRolePanel(panelId);
  if (!panel || String(panel.guild_id) !== String(guild.id)
      || !panel.items.some((i) => String(i.role_id) === String(roleId))) {
    await v6Error(interaction, '🎭 Panel expired', 'That role is no longer on this panel.');
    return;
  }
  const role = guild.roles.cache.get(String(roleId));
  if (!role) { await v6Error(interaction, '🎭 Role missing', 'That role no longer exists in this server.'); return; }
  const me = guild.members.me;
  const check = canAssignRole(role.position, me?.roles.highest.position,
    role.id === guild.id, role.managed);
  if (!check.ok || !me?.permissions.has(PermissionFlagsBits.ManageRoles)) {
    await v6Error(interaction, '🎭 Cannot assign',
      check.reason || 'I need **Manage Roles** (above that role) to do this.');
    return;
  }
  const member = interaction.member;
  try {
    if (member.roles.cache.has(role.id)) {
      await member.roles.remove(role, 'Universal Bot role panel');
      await interaction.reply({ embeds: [baseEmbed('🎭 Role updated', {
        description: `Removed **${role.name}** from you.`, colour: GREEN, footerExtra: 'Role panels',
      })], ephemeral: true });
    } else {
      await member.roles.add(role, 'Universal Bot role panel');
      await interaction.reply({ embeds: [baseEmbed('🎭 Role updated', {
        description: `You now have **${role.name}**. Tap again to remove it.`,
        colour: GREEN, footerExtra: 'Role panels',
      })], ephemeral: true });
    }
  } catch (e) { await v6Error(interaction, '🎭 Cannot assign', `Discord said: ${e.message}`); }
}

async function handlePhase1Command(interaction, guildId) {
  const group = interaction.commandName;
  const sub = interaction.options.getSubcommand();
  const guild = interaction.guild;
  const manageServer = () => requirePerm(interaction, PermissionFlagsBits.ManageGuild, 'Manage Server');
  const reply = (title, description, colour = GREEN, footerExtra = 'Tickets') => interaction.reply({
    embeds: [baseEmbed(title, { description, colour, footerExtra })], ephemeral: true,
  });

  if (group === 'ticket' && sub === 'setup') {
    if (!await manageServer()) return;
    const category = interaction.options.getChannel('category');
    const supportRole = interaction.options.getRole('support_role');
    const logChannel = interaction.options.getChannel('log_channel');
    const maxOpen = interaction.options.getInteger('max_open');
    if (!category && !supportRole && !logChannel && maxOpen === null) {
      const cfg = ticketCfg(guildId);
      await interaction.reply({ embeds: [baseEmbed('🎫 Ticket setup', { footerExtra: 'Tickets' }).addFields(
        { name: '📁 Category', value: cfg.category_id ? `<#${cfg.category_id}>` : 'Not set (channels at top level)', inline: false },
        { name: '🛡️ Support role', value: cfg.support_role_id ? `<@&${cfg.support_role_id}>` : 'Not set (Manage Messages = staff)', inline: false },
        { name: '📜 Log channel', value: cfg.log_channel_id ? `<#${cfg.log_channel_id}>` : 'Not set (falls back to mod-log)', inline: false },
        { name: '🔢 Max open per member', value: String(cfg.max_open_per_user), inline: true },
        { name: '⚙️ Change it', value: '`/ticket setup category:… support_role:… log_channel:… max_open:3`\nThen post an open button with `/ticket panel`. I need **Manage Channels**.', inline: false },
      )], ephemeral: true });
      return;
    }
    try {
      const cfg = phase1Store.setTicketConfig(guildId, {
        categoryId: category?.id, supportRoleId: supportRole?.id,
        logChannelId: logChannel?.id, maxOpenPerUser: maxOpen,
      });
      await reply('🎫 Ticket setup saved',
        `Category: ${category ? `<#${category.id}>` : 'unchanged'} · Support: ${supportRole ? `<@&${supportRole.id}>` : 'unchanged'} · Log: ${logChannel ? `<#${logChannel.id}>` : 'unchanged'} · Max open: **${cfg.max_open_per_user}**\nPost an open button with \`/ticket panel\`.`);
    } catch (e) { await v6Error(interaction, '🎫 Invalid setup', e.message); }
  } else if (group === 'ticket' && sub === 'panel') {
    if (!await manageServer()) return;
    const target = interaction.options.getChannel('channel') || interaction.channel;
    const embed = baseEmbed(interaction.options.getString('title') || '🎫 Need help?', {
      description: interaction.options.getString('message')
        || 'Tap **Open ticket** and a private channel will be created for you and the support team.',
      footerExtra: 'Tickets',
    });
    try {
      await target.send({ embeds: [embed], components: v6Rows([['Open ticket', 'v6ticket:open', ButtonStyle.Primary, '🎫']]) });
    } catch { await v6Error(interaction, '🎫 Could not post', `I cannot post in <#${target.id}>.`); return; }
    await reply('🎫 Ticket panel posted', `Posted in <#${target.id}>.`);
  } else if (group === 'ticket' && sub === 'open') {
    await openTicketFor(interaction, interaction.options.getString('subject'));
  } else if (group === 'ticket' && sub === 'claim') {
    const ticket = resolveTicket(interaction, interaction.options.getInteger('ticket_id'));
    if (!ticket) { await v6Error(interaction, '🎫 No ticket', 'Run this inside a ticket channel, or pass a ticket_id.'); return; }
    if (!isTicketStaffMember(interaction.member, guildId)) {
      await v6Error(interaction, '🎫 Staff only', 'You need Manage Messages or the support role to claim.'); return;
    }
    try {
      const claimed = phase1Store.claimTicket(ticket.id, interaction.user.id, String(interaction.user));
      await interaction.reply({ embeds: [baseEmbed(`🙋 Ticket #${claimed.number} claimed`, {
        description: `<@${interaction.user.id}> is handling this ticket.`, colour: GREEN, footerExtra: 'Tickets',
      })] });
    } catch (e) { await v6Error(interaction, '🎫 Cannot claim', e.message); }
  } else if (group === 'ticket' && sub === 'close') {
    const ticket = resolveTicket(interaction, interaction.options.getInteger('ticket_id'));
    if (!ticket) { await v6Error(interaction, '🎫 No ticket', 'Run this inside a ticket channel, or pass a ticket_id.'); return; }
    await closeTicketFlow(interaction, ticket, interaction.options.getString('reason'));
  } else if (group === 'ticket' && (sub === 'add' || sub === 'remove')) {
    const ticket = resolveTicket(interaction, interaction.options.getInteger('ticket_id'));
    if (!ticket) { await v6Error(interaction, '🎫 No ticket', 'No ticket found here.'); return; }
    const user = interaction.options.getUser('user');
    const member = interaction.options.getMember('user');
    const staff = isTicketStaffMember(interaction.member, guildId, ticket);
    if (sub === 'add' && String(interaction.user.id) !== String(ticket.opener_id) && !staff) {
      await v6Error(interaction, '🎫 Not allowed', 'Only the opener or staff can add members.'); return;
    }
    if (sub === 'remove' && !staff) {
      await v6Error(interaction, '🎫 Staff only', 'Only staff can remove members from a ticket.'); return;
    }
    try {
      const channel = ticket.channel_id ? guild.channels.cache.get(String(ticket.channel_id)) : null;
      if (sub === 'add') {
        const added = phase1Store.addTicketParticipant(ticket.id, user.id, String(user));
        if (channel && member) {
          await channel.permissionOverwrites.edit(member, {
            ViewChannel: true, SendMessages: true, ReadMessageHistory: true, AttachFiles: true,
          }).catch(() => {});
        }
        await reply(added ? '🎫 Member added' : '🎫 Already in ticket',
          `<@${user.id}> can now see ticket #${ticket.number}.`);
      } else {
        const removed = phase1Store.removeTicketParticipant(ticket.id, user.id);
        if (channel && member && removed) {
          await channel.permissionOverwrites.delete(member).catch(() => {});
        }
        await reply(removed ? '🎫 Member removed' : '🎫 Not a participant',
          `<@${user.id}> ${removed ? 'was removed from' : 'is not an added participant in'} ticket #${ticket.number}.`,
          removed ? GREEN : ORANGE);
      }
    } catch (e) { await v6Error(interaction, '🎫 Cannot update', e.message); }
  } else if (group === 'ticket' && sub === 'list') {
    const value = interaction.options.getString('status') || 'all';
    let rows = phase1Store.listTickets(guildId, value, 25);
    if (!isTicketStaffMember(interaction.member, guildId)) {
      rows = rows.filter((r) => String(r.opener_id) === String(interaction.user.id));
    }
    if (!rows.length) {
      await interaction.reply({ embeds: [emptyEmbed('🎫 Tickets', `No ${value} tickets found.`)], ephemeral: true });
      return;
    }
    const lines = rows.slice(0, 20).map((r) => `**#${r.number}** \`${r.status}\` ${r.channel_id && r.status !== 'closed' ? `<#${r.channel_id}>` : '—'} · <@${r.opener_id}> · ${r.subject || 'Support ticket'} (id ${r.id})`);
    await interaction.reply({ embeds: [baseEmbed(`🎫 Tickets (${value})`, {
      description: lines.join('\n').slice(0, 4000), footerExtra: 'Tickets',
    })], ephemeral: true });
  } else if (group === 'ticket' && sub === 'transcript') {
    const ticket = resolveTicket(interaction, interaction.options.getInteger('ticket_id'));
    if (!ticket) { await v6Error(interaction, '🎫 No ticket', 'No ticket found.'); return; }
    if (String(interaction.user.id) !== String(ticket.opener_id)
        && !isTicketStaffMember(interaction.member, guildId, ticket)) {
      await v6Error(interaction, '🎫 Not allowed', 'Only the opener or staff can read this transcript.'); return;
    }
    await interaction.deferReply({ ephemeral: true });
    const text = await ticketTranscriptText(guild, ticket);
    await interaction.followUp({
      embeds: [baseEmbed(`📜 Ticket #${ticket.number} transcript`, {
        description: 'Attached as a text file.', colour: GREEN, footerExtra: 'Tickets',
      })],
      files: [new AttachmentBuilder(Buffer.from(text, 'utf-8'), { name: `ticket-${ticket.number}-transcript.txt` })],
      ephemeral: true,
    });
  } else if (group === 'giveaway' && sub === 'create') {
    if (!await requirePerm(interaction, PermissionFlagsBits.ManageMessages, 'Manage Messages')) return;
    const target = interaction.options.getChannel('channel') || interaction.channel;
    let giveaway;
    try {
      giveaway = phase1Store.createGiveaway({
        guildId, hostId: interaction.user.id,
        prize: interaction.options.getString('prize'),
        minutes: interaction.options.getInteger('minutes'),
        winnerCount: interaction.options.getInteger('winners') ?? 1,
        hostName: String(interaction.user), channelId: target.id,
      });
    } catch (e) { await v6Error(interaction, '🎉 Giveaway not created', e.message); return; }
    let message;
    try {
      message = await target.send({
        embeds: [giveawayEmbed(giveaway, 0)],
        components: v6Rows([['Enter giveaway', `v6giveaway:enter:${giveaway.id}`, ButtonStyle.Success, '🎟️']]),
      });
    } catch {
      phase1Store.deleteGiveaway(giveaway.id);
      await v6Error(interaction, '🎉 Could not post', `I cannot post in <#${target.id}>.`);
      return;
    }
    phase1Store.setGiveawayMessage(giveaway.id, target.id, message.id);
    await reply('🎉 Giveaway started',
      `**${giveaway.prize}** in <#${target.id}>, ends <t:${Math.trunc(giveaway.ends_ts)}:R>. ID **${giveaway.id}**.`,
      GREEN, 'Giveaways');
  } else if (group === 'giveaway' && sub === 'enter') {
    const giveawayId = interaction.options.getInteger('giveaway_id');
    const giveaway = phase1Store.getGiveaway(giveawayId);
    if (!giveaway || String(giveaway.guild_id) !== String(guildId)) {
      await v6Error(interaction, '🎟️ Not found', 'No giveaway with that ID in this server.'); return;
    }
    await enterGiveawayFlow(interaction, giveawayId);
  } else if (group === 'giveaway' && ['end', 'reroll', 'cancel'].includes(sub)) {
    const giveawayId = interaction.options.getInteger('giveaway_id');
    const giveaway = phase1Store.getGiveaway(giveawayId);
    if (!giveaway || String(giveaway.guild_id) !== String(guildId)) {
      await v6Error(interaction, '🎉 Not found', 'No giveaway with that ID in this server.'); return;
    }
    const manager = isGiveawayManager(interaction.user.id, giveaway,
      Boolean(interaction.memberPermissions?.has(PermissionFlagsBits.ManageMessages)),
      Boolean(interaction.memberPermissions?.has(PermissionFlagsBits.ManageGuild)));
    if (!manager) { await v6Error(interaction, '🎉 Host/mods only', 'Only the host or a mod can do that.'); return; }
    try {
      if (sub === 'end') {
        await interaction.deferReply({ ephemeral: true });
        const { winners } = await endGiveawayFlow(guild, giveawayId);
        await interaction.followUp({ embeds: [baseEmbed('🎉 Giveaway ended', {
          description: winners.length ? `Winner(s): ${winners.map((w) => `<@${w.user_id}>`).join(', ')}` : 'No entries, so no winner.',
          colour: GREEN, footerExtra: 'Giveaways',
        })], ephemeral: true });
      } else if (sub === 'reroll') {
        await interaction.deferReply({ ephemeral: true });
        const result = phase1Store.rerollGiveaway(giveawayId);
        await announceGiveawayResult(guild, result.giveaway, result.winners, true);
        await interaction.followUp({ embeds: [baseEmbed('🎉 Rerolled', {
          description: `New winner(s): ${result.winners.map((w) => `<@${w.user_id}>`).join(', ')}`,
          colour: GREEN, footerExtra: 'Giveaways',
        })], ephemeral: true });
      } else {
        const cancelled = phase1Store.cancelGiveaway(giveawayId);
        const channel = cancelled.channel_id ? guild.channels.cache.get(String(cancelled.channel_id)) : null;
        if (channel) {
          await channel.send({ embeds: [giveawayEmbed(cancelled)] }).catch(() => {});
          if (cancelled.message_id) {
            const message = await channel.messages.fetch(String(cancelled.message_id)).catch(() => null);
            if (message) await message.edit({ embeds: [giveawayEmbed(cancelled)], components: [] }).catch(() => {});
          }
        }
        await reply('🎉 Giveaway cancelled', `**${cancelled.prize}** was cancelled.`, ORANGE, 'Giveaways');
      }
    } catch (e) { await v6Error(interaction, '🎉 Cannot do that', e.message); }
  } else if (group === 'giveaway' && sub === 'list') {
    const value = interaction.options.getString('status') || 'active';
    const rows = phase1Store.listGiveaways(guildId, value, 20);
    if (!rows.length) {
      await interaction.reply({ embeds: [emptyEmbed('🎉 Giveaways',
        `No ${value} giveaways. A mod can start one with \`/giveaway create\`.`)], ephemeral: true });
      return;
    }
    const lines = rows.map((g) => `**#${g.id} ${g.prize}** — ${phase1Store.giveawayEntryCount(g.id)} entries · ${g.winner_count} winner(s) · ${g.status === 'active' ? `ends <t:${Math.trunc(g.ends_ts)}:R>` : g.status} · host <@${g.host_id}>`);
    await interaction.reply({ embeds: [baseEmbed(`🎉 Giveaways (${value})`, {
      description: lines.join('\n').slice(0, 4000), footerExtra: 'Giveaways',
    })], ephemeral: true });
  } else if (group === 'roles' && sub === 'create') {
    if (!await manageServer()) return;
    const target = interaction.options.getChannel('channel') || interaction.channel;
    let panel;
    try {
      panel = phase1Store.createRolePanel({
        guildId, title: interaction.options.getString('title'),
        description: interaction.options.getString('description') || '',
        createdBy: interaction.user.id, channelId: target.id,
      });
    } catch (e) { await v6Error(interaction, '🎭 Panel not created', e.message); return; }
    let message;
    try { message = await target.send({ embeds: [rolePanelEmbed(panel)] }); }
    catch {
      phase1Store.deleteRolePanel(panel.id);
      await v6Error(interaction, '🎭 Could not post', `I cannot post in <#${target.id}>.`);
      return;
    }
    phase1Store.setRolePanelMessage(panel.id, target.id, message.id);
    await reply('🎭 Role panel created',
      `Panel **#${panel.id}** posted in <#${target.id}>. Add roles with \`/roles add panel_id:${panel.id} role:@Role emoji:🔴\`. I need **Manage Roles** above every panel role.`,
      GREEN, 'Role panels');
  } else if (group === 'roles' && sub === 'add') {
    if (!await manageServer()) return;
    const panelId = interaction.options.getInteger('panel_id');
    const role = interaction.options.getRole('role');
    const panel = phase1Store.getRolePanel(panelId);
    if (!panel || String(panel.guild_id) !== String(guildId)) {
      await v6Error(interaction, '🎭 Not found', 'No role panel with that ID in this server.'); return;
    }
    const me = guild.members.me;
    const check = canAssignRole(role.position, me?.roles.highest.position, role.id === guild.id, role.managed);
    if (!check.ok) { await v6Error(interaction, '🎭 Cannot add role', check.reason); return; }
    if (!me?.permissions.has(PermissionFlagsBits.ManageRoles)) {
      await v6Error(interaction, '🎭 Missing permission', 'I need **Manage Roles** above that role.'); return;
    }
    try {
      const updated = phase1Store.addRolePanelItem(panelId, {
        roleId: role.id, label: interaction.options.getString('label'),
        roleName: role.name, emoji: interaction.options.getString('emoji') || '',
      });
      const refreshed = await refreshRolePanel(guild, updated);
      await reply('🎭 Role added',
        `**${role.name}** is now on panel #${panelId}${interaction.options.getString('emoji') ? ' (button + reaction)' : ' (button)'}.`
        + (refreshed ? '' : `\n⚠️ I could not edit the panel message — repost it with \`/roles post panel_id:${panelId}\`.`),
        GREEN, 'Role panels');
    } catch (e) { await v6Error(interaction, '🎭 Cannot add role', e.message); }
  } else if (group === 'roles' && sub === 'remove') {
    if (!await manageServer()) return;
    const panelId = interaction.options.getInteger('panel_id');
    const role = interaction.options.getRole('role');
    const panel = phase1Store.getRolePanel(panelId);
    if (!panel || String(panel.guild_id) !== String(guildId)) {
      await v6Error(interaction, '🎭 Not found', 'No role panel with that ID in this server.'); return;
    }
    try {
      const updated = phase1Store.removeRolePanelItem(panelId, role.id);
      await refreshRolePanel(guild, updated);
      await reply('🎭 Role removed',
        `**${role.name}** was removed from panel #${panelId}. Members who already have it keep it.`,
        GREEN, 'Role panels');
    } catch (e) { await v6Error(interaction, '🎭 Cannot remove', e.message); }
  } else if (group === 'roles' && sub === 'list') {
    const panels = phase1Store.listRolePanels(guildId);
    if (!panels.length) {
      await interaction.reply({ embeds: [emptyEmbed('🎭 Role panels',
        'No panels yet. A mod creates one with `/roles create`.')], ephemeral: true });
      return;
    }
    const lines = panels.map((panel) => `**#${panel.id} ${panel.title}** in ${panel.channel_id ? `<#${panel.channel_id}>` : '—'}\n${panel.items.map((i) => `<@&${i.role_id}>`).join(', ') || 'no roles yet'}`);
    await interaction.reply({ embeds: [baseEmbed('🎭 Role panels', {
      description: lines.join('\n\n').slice(0, 4000), footerExtra: 'Role panels',
    })], ephemeral: true });
  } else if (group === 'roles' && sub === 'post') {
    if (!await manageServer()) return;
    const panelId = interaction.options.getInteger('panel_id');
    const panel = phase1Store.getRolePanel(panelId);
    if (!panel || String(panel.guild_id) !== String(guildId)) {
      await v6Error(interaction, '🎭 Not found', 'No role panel with that ID in this server.'); return;
    }
    const target = interaction.options.getChannel('channel') || interaction.channel;
    let message;
    try {
      message = await target.send({ embeds: [rolePanelEmbed(panel)], components: rolePanelRows(panel) });
      for (const item of panel.items) if (item.emoji) await message.react(item.emoji).catch(() => {});
    } catch { await v6Error(interaction, '🎭 Could not post', `I cannot post in <#${target.id}>.`); return; }
    phase1Store.setRolePanelMessage(panelId, target.id, message.id);
    await reply('🎭 Panel reposted',
      `Panel #${panelId} is now in <#${target.id}>. Reaction roles work on this new message; old buttons still toggle too.`,
      GREEN, 'Role panels');
  } else if (group === 'roles' && sub === 'delete') {
    if (!await manageServer()) return;
    const panelId = interaction.options.getInteger('panel_id');
    const panel = phase1Store.getRolePanel(panelId);
    if (!panel || String(panel.guild_id) !== String(guildId)) {
      await v6Error(interaction, '🎭 Not found', 'No role panel with that ID in this server.'); return;
    }
    if (panel.channel_id && panel.message_id) {
      const channel = guild.channels.cache.get(String(panel.channel_id));
      const message = channel ? await channel.messages.fetch(String(panel.message_id)).catch(() => null) : null;
      if (message) await message.delete().catch(() => {});
    }
    phase1Store.deleteRolePanel(panelId);
    await reply('🎭 Panel deleted',
      `Panel #${panelId} deleted. Members keep roles they already have.`, GREEN, 'Role panels');
  }
}

async function handlePhase1Button(interaction) {
  const parts = interaction.customId.split(':');
  try {
    if (parts[0] === 'v6ticket' && parts[1] === 'open') {
      await openTicketFor(interaction);
    } else if (parts[0] === 'v6ticket' && parts[1] === 'claim') {
      const ticket = phase1Store.getTicket(Number(parts[2]));
      if (!ticket) await v6Error(interaction, '🎫 No ticket', 'That ticket no longer exists.');
      else if (!isTicketStaffMember(interaction.member, interaction.guildId)) {
        await v6Error(interaction, '🎫 Staff only', 'You need Manage Messages or the support role to claim.');
      } else {
        const claimed = phase1Store.claimTicket(ticket.id, interaction.user.id, String(interaction.user));
        await interaction.reply({ embeds: [baseEmbed(`🙋 Ticket #${claimed.number} claimed`, {
          description: `<@${interaction.user.id}> is handling this ticket.`, colour: GREEN, footerExtra: 'Tickets',
        })] });
      }
    } else if (parts[0] === 'v6ticket' && parts[1] === 'close') {
      const ticket = phase1Store.getTicket(Number(parts[2]));
      if (!ticket) await v6Error(interaction, '🎫 No ticket', 'That ticket no longer exists.');
      else await closeTicketFlow(interaction, ticket);
    } else if (parts[0] === 'v6giveaway' && parts[1] === 'enter') {
      await enterGiveawayFlow(interaction, Number(parts[2]));
    } else if (parts[0] === 'v6role') {
      await togglePanelRole(interaction, Number(parts[1]), parts[2]);
    }
  } catch (e) {
    await v6Error(interaction, '⚠️ Not done', e.message).catch(() => {});
  }
}

async function reactionRole(reaction, user, add) {
  try {
    if (reaction.partial) await reaction.fetch();
    if (user.partial) await user.fetch();
  } catch { return; }
  if (user.bot || !reaction.message.guild) return;
  const item = phase1Store.findRoleByMessageEmoji(reaction.message.id, reaction.emoji.toString());
  if (!item || String(item.guild_id) !== String(reaction.message.guild.id)) return;
  const guild = reaction.message.guild;
  const member = await guild.members.fetch(user.id).catch(() => null);
  const role = guild.roles.cache.get(String(item.role_id));
  const me = guild.members.me;
  if (!member || !role || !me?.permissions.has(PermissionFlagsBits.ManageRoles)) return;
  const check = canAssignRole(role.position, me.roles.highest.position, role.id === guild.id, role.managed);
  if (!check.ok) return;
  if (add && !member.roles.cache.has(role.id)) {
    await member.roles.add(role, 'Universal Bot reaction role').catch(() => {});
  } else if (!add && member.roles.cache.has(role.id)) {
    await member.roles.remove(role, 'Universal Bot reaction role removed').catch(() => {});
  }
}

client.on('messageReactionAdd', async (reaction, user) => { await reactionRole(reaction, user, true); await starboardCheck(reaction, user).catch(() => {}); });
client.on('messageReactionRemove', async (reaction, user) => { await reactionRole(reaction, user, false); await starboardCheck(reaction, user).catch(() => {}); });


// ---------- Universal Bot v6 Phase 2: economy/shop/profile ----------

function coins(amount) {
  return `🪙 **${fmt(amount)}** ${config.ECONOMY_CURRENCY_NAME}`;
}

function achievementsText(guildId, userId, username = '') {
  const { newly } = phase2Store.evaluateAchievements(guildId, userId, username);
  return newly.length
    ? `\n🏆 Achievement unlocked: ${newly.map((a) => `**${a.name}**`).join(', ')}` : '';
}

async function handlePhase2Command(interaction, guildId) {
  const group = interaction.commandName;
  const sub = interaction.options.getSubcommand();
  const guild = interaction.guild;
  const manageServer = () => requirePerm(interaction, PermissionFlagsBits.ManageGuild, 'Manage Server');
  const reply = (title, description, colour = GREEN, footerExtra = 'Economy', ephemeral = false) => interaction.reply({
    embeds: [baseEmbed(title, { description, colour, footerExtra })], ephemeral,
  });

  if (group === 'economy' && sub === 'balance') {
    const member = interaction.options.getMember('user') || interaction.member;
    const account = phase2Store.getAccount(guildId, member.id, String(member.user));
    const embed = baseEmbed(`🪙 ${member.user}'s balance`, { footerExtra: 'Economy' })
      .addFields(
        { name: '👛 Wallet', value: coins(account.wallet), inline: true },
        { name: '🏦 Bank', value: coins(account.bank), inline: true },
        { name: '💎 Net worth', value: coins(account.net_worth), inline: true },
        { name: '📅 Daily streak', value: `${account.daily_streak} day(s)`, inline: true },
        { name: '💼 Shifts worked', value: String(account.work_count), inline: true },
      )
      .setThumbnail(member.user.displayAvatarURL({ size: 256 }));
    await interaction.reply({ embeds: [embed] });
  } else if (group === 'economy' && sub === 'daily') {
    try {
      const result = phase2Store.claimDaily(guildId, interaction.user.id, {
        username: String(interaction.user), base: config.ECONOMY_DAILY_AMOUNT,
      });
      await reply('🪙 Daily claimed',
        `You claimed ${coins(result.amount)} (streak: **${result.streak}** day(s)).\nWallet: ${coins(result.account.wallet)}`
        + achievementsText(guildId, interaction.user.id, String(interaction.user)));
    } catch (e) { await v6Error(interaction, '🪙 Daily', e.message); }
  } else if (group === 'economy' && sub === 'work') {
    try {
      const result = phase2Store.work(guildId, interaction.user.id, {
        username: String(interaction.user),
        cooldownSeconds: config.ECONOMY_WORK_COOLDOWN_SECONDS,
      });
      await reply('💼 Shift complete',
        `You worked as **${result.job}** and earned ${coins(result.amount)}.\nWallet: ${coins(result.account.wallet)}`
        + achievementsText(guildId, interaction.user.id, String(interaction.user)));
    } catch (e) { await v6Error(interaction, '💼 Work', e.message); }
  } else if (group === 'economy' && (sub === 'deposit' || sub === 'withdraw')) {
    try {
      const amount = interaction.options.getString('amount');
      const account = sub === 'deposit'
        ? phase2Store.deposit(guildId, interaction.user.id, amount, String(interaction.user))
        : phase2Store.withdraw(guildId, interaction.user.id, amount, String(interaction.user));
      let text = `Wallet ${coins(account.wallet)} · Bank ${coins(account.bank)}`;
      if (sub === 'deposit') text += achievementsText(guildId, interaction.user.id, String(interaction.user));
      await reply(sub === 'deposit' ? '🏦 Deposited' : '🏦 Withdrawn', text, GREEN, 'Economy', true);
    } catch (e) { await v6Error(interaction, '🏦 Bank', e.message); }
  } else if (group === 'economy' && sub === 'transfer') {
    const user = interaction.options.getUser('user');
    const amount = interaction.options.getInteger('amount');
    if (user.bot) { await v6Error(interaction, '🪙 Transfer', 'Bots cannot hold coins.'); return; }
    try {
      phase2Store.transfer(guildId, interaction.user.id, user.id, amount,
        { fromName: String(interaction.user), toName: String(user) });
      await reply('🎁 Coins sent',
        `<@${interaction.user.id}> sent ${coins(amount)} to <@${user.id}>.`
        + achievementsText(guildId, interaction.user.id, String(interaction.user)));
    } catch (e) { await v6Error(interaction, '🪙 Transfer', e.message); }
  } else if (group === 'economy' && sub === 'leaderboard') {
    const rows = phase2Store.leaderboard(guildId, 10);
    if (!rows.length || rows[0].net_worth === 0) {
      await interaction.reply({ embeds: [emptyEmbed('🪙 Rich list', 'Nobody has coins yet — try `/economy daily`.')], ephemeral: true });
      return;
    }
    const lines = rows.map((r, i) => `${rankBadge(i + 1)} <@${r.user_id}> — ${coins(r.net_worth)} (wallet ${fmt(r.wallet)} · bank ${fmt(r.bank)})`);
    await interaction.reply({ embeds: [baseEmbed('🪙 Rich list', { description: lines.join('\n'), footerExtra: 'Economy' })] });
  } else if (group === 'shop' && sub === 'list') {
    const items = phase2Store.listShopItems(guildId);
    if (!items.length) {
      await interaction.reply({ embeds: [emptyEmbed('🛒 Shop', 'The shop is empty. A mod adds items with `/shop add`.')], ephemeral: true });
      return;
    }
    const lines = items.map((item) => `**#${item.id} ${item.name}** — ${coins(item.price)} · ${item.stock === -1 ? 'unlimited' : `${item.stock} left`}${item.role_id ? ` · grants <@&${item.role_id}>` : ''}${item.description ? `\n${item.description}` : ''}`);
    await interaction.reply({ embeds: [baseEmbed('🛒 Server shop', {
      description: `${lines.join('\n').slice(0, 3800)}\n\nBuy with \`/shop buy item_id:<id>\`.`, footerExtra: 'Shop',
    })] });
  } else if (group === 'shop' && sub === 'add') {
    if (!await manageServer()) return;
    const role = interaction.options.getRole('role');
    if (role) {
      const me = guild.members.me;
      const check = canAssignRole(role.position, me?.roles.highest.position, role.id === guild.id, role.managed);
      if (!check.ok) { await v6Error(interaction, '🛒 Cannot add item', check.reason); return; }
    }
    try {
      const item = phase2Store.addShopItem({
        guildId, name: interaction.options.getString('name'),
        price: interaction.options.getInteger('price'),
        description: interaction.options.getString('description') || '',
        roleId: role?.id || null,
        stock: interaction.options.getInteger('stock') ?? -1,
        createdBy: interaction.user.id,
      });
      await reply('🛒 Item added',
        `**#${item.id} ${item.name}** — ${coins(item.price)}${role ? `, grants <@&${role.id}>` : ''}.`,
        GREEN, 'Shop', true);
    } catch (e) { await v6Error(interaction, '🛒 Cannot add item', e.message); }
  } else if (group === 'shop' && sub === 'remove') {
    if (!await manageServer()) return;
    const itemId = interaction.options.getInteger('item_id');
    try {
      phase2Store.removeShopItem(guildId, itemId);
      await reply('🛒 Item removed',
        `Item #${itemId} is no longer for sale. Owners keep it in their inventory.`,
        GREEN, 'Shop', true);
    } catch (e) { await v6Error(interaction, '🛒 Cannot remove', e.message); }
  } else if (group === 'shop' && sub === 'buy') {
    const itemId = interaction.options.getInteger('item_id');
    const item = phase2Store.getShopItem(itemId);
    let role = null;
    if (item?.role_id) {
      role = guild.roles.cache.get(String(item.role_id));
      const me = guild.members.me;
      if (!role || !me?.permissions.has(PermissionFlagsBits.ManageRoles)) {
        await v6Error(interaction, '🛒 Cannot buy',
          'That item grants a role I cannot assign right now (missing role or Manage Roles). No coins were taken.');
        return;
      }
      const check = canAssignRole(role.position, me.roles.highest.position, role.id === guild.id, role.managed);
      if (!check.ok) { await v6Error(interaction, '🛒 Cannot buy', `${check.reason} No coins were taken.`); return; }
    }
    try {
      const result = phase2Store.buyItem(guildId, interaction.user.id, itemId, {
        qty: interaction.options.getInteger('qty') ?? 1,
        username: String(interaction.user),
      });
      let roleText = '';
      if (role) {
        try {
          await interaction.member.roles.add(role, 'Universal Bot shop purchase');
          roleText = `\nYou received the <@&${role.id}> role.`;
        } catch {
          roleText = '\n⚠️ Coins were taken but the role grant failed — ask a mod to grant it manually.';
        }
      }
      await reply('🛒 Purchase complete',
        `You bought **${result.qty}× ${result.item.name}** for ${coins(result.total)}.${roleText}\nWallet: ${coins(result.account.wallet)}`
        + achievementsText(guildId, interaction.user.id, String(interaction.user)),
        GREEN, 'Shop');
    } catch (e) { await v6Error(interaction, '🛒 Cannot buy', e.message); }
  } else if (group === 'shop' && sub === 'inventory') {
    const member = interaction.options.getMember('user') || interaction.member;
    const rows = phase2Store.listInventory(guildId, member.id);
    if (!rows.length) {
      await interaction.reply({ embeds: [emptyEmbed('🎒 Inventory', `<@${member.id}> owns nothing yet. See \`/shop list\`.`)], ephemeral: true });
      return;
    }
    await interaction.reply({ embeds: [baseEmbed(`🎒 ${member.user}'s inventory`, {
      description: rows.map((r) => `**${r.qty}× ${r.name}** (#${r.id})`).join('\n'), footerExtra: 'Shop',
    })] });
  } else if (group === 'profile' && sub === 'view') {
    const member = interaction.options.getMember('user') || interaction.member;
    const profile = phase2Store.getProfile(guildId, member.id);
    const account = phase2Store.getAccount(guildId, member.id, String(member.user));
    const { progress } = phase2Store.evaluateAchievements(guildId, member.id, String(member.user));
    const unlocked = progress.filter((a) => a.unlocked);
    const rank = universalStore.getRank(guildId, member.id);
    const embed = baseEmbed(`👤 ${member.user}`, {
      description: profile.bio || '_No bio yet — set one with `/profile bio`._',
      colour: profile.color ? parseColor(profile.color) : BLURPLE, footerExtra: 'Profile',
    }).setThumbnail(member.user.displayAvatarURL({ size: 256 })).addFields(
      { name: '⭐ Level', value: `**${rank.level}** (${fmt(rank.xp)} XP)`, inline: true },
      { name: '🪙 Net worth', value: coins(account.net_worth), inline: true },
      { name: '🏆 Achievements', value: `**${unlocked.length}/${progress.length}**`, inline: true },
    );
    if (unlocked.length) {
      embed.addFields({ name: '🏅 Unlocked', value: unlocked.map((a) => a.name).join(', '), inline: false });
    }
    if (member.joinedAt) embed.addFields({ name: '📅 Joined', value: dateText(member.joinedAt), inline: true });
    await interaction.reply({ embeds: [embed] });
  } else if (group === 'profile' && sub === 'bio') {
    try {
      const profile = phase2Store.setProfile(guildId, interaction.user.id,
        { bio: interaction.options.getString('text') || '' });
      await reply('👤 Bio updated', profile.bio || 'Your bio was cleared.', GREEN, 'Profile', true);
    } catch (e) { await v6Error(interaction, '👤 Bio', e.message); }
  } else if (group === 'profile' && sub === 'color') {
    try {
      const profile = phase2Store.setProfile(guildId, interaction.user.id,
        { color: interaction.options.getString('color') || '' });
      await interaction.reply({ embeds: [baseEmbed('🎨 Colour updated', {
        description: `Profile colour: **${profile.color || 'default'}**`,
        colour: profile.color ? parseColor(profile.color) : GREEN, footerExtra: 'Profile',
      })], ephemeral: true });
    } catch (e) { await v6Error(interaction, '🎨 Colour', e.message); }
  } else if (group === 'profile' && sub === 'achievements') {
    const member = interaction.options.getMember('user') || interaction.member;
    const { progress } = phase2Store.evaluateAchievements(guildId, member.id, String(member.user));
    const lines = progress.map((a) => {
      const pct = a.threshold ? Math.round((a.current / a.threshold) * 100) : 100;
      return `${a.unlocked ? '✅' : '⬜'} **${a.name}** — ${a.description}\n\`${pctBar(pct)}\` ${fmt(a.current)}/${fmt(a.threshold)}`;
    });
    await interaction.reply({ embeds: [baseEmbed(`🏆 ${member.user}'s achievements`, {
      description: lines.join('\n'), footerExtra: 'Profile',
    })] });
  }
}


// ---------- Universal Bot v6 Phase 3: starboard/birthdays/tempvoice/invites ----------

let birthdayTimer = null;

async function starboardCheck(reaction, user) {
  try {
    if (reaction.partial) await reaction.fetch();
    if (user.partial) await user.fetch();
  } catch { return; }
  const message = reaction.message;
  if (!message.guild || message.author?.bot) return;
  const cfg = phase3Store.getStarboardConfig(message.guild.id);
  if (!cfg.enabled || !cfg.channel_id) return;
  if (reaction.emoji.toString() !== cfg.emoji) return;
  if (String(message.channelId) === String(cfg.channel_id)) return;
  const starChannel = message.guild.channels.cache.get(String(cfg.channel_id));
  if (!starChannel) return;
  const full = await message.channel.messages.fetch(message.id).catch(() => null);
  if (!full || full.author.bot) return;
  let count = 0;
  for (const r of full.reactions.cache.values()) {
    if (r.emoji.toString() === cfg.emoji) { count = r.count; break; }
  }
  const existing = phase3Store.getStarboardPost(message.guild.id, full.id);
  const action = starboardAction(count, cfg.threshold, Boolean(existing));
  if (action === 'none') return;
  if (action === 'delete') {
    const posted = await starChannel.messages.fetch(String(existing.starboard_message_id)).catch(() => null);
    if (posted) await posted.delete().catch(() => {});
    phase3Store.deleteStarboardPost(message.guild.id, full.id);
    return;
  }
  const embed = baseEmbed(`${cfg.emoji} ${count} · Starboard`, {
    description: (full.content || '').slice(0, 2000) || '_No text (attachment/embed)_',
    colour: ORANGE, footerExtra: 'Starboard',
  }).setAuthor({ name: String(full.author), iconURL: full.author.displayAvatarURL() })
    .addFields({ name: '🔗 Original', value: `[Jump to message](${full.url}) in <#${full.channelId}>`, inline: false });
  const image = [...full.attachments.values()].find((a) => (a.contentType || '').startsWith('image/'));
  if (image) embed.setImage(image.url);
  if (action === 'post') {
    const posted = await starChannel.send({ embeds: [embed] }).catch(() => null);
    if (posted) {
      phase3Store.recordStarboardPost({
        guildId: message.guild.id, sourceChannelId: full.channelId,
        sourceMessageId: full.id, starboardMessageId: posted.id,
        authorId: full.author.id, starCount: count,
      });
    }
  } else {
    phase3Store.updateStarCount(message.guild.id, full.id, count);
    const posted = await starChannel.messages.fetch(String(existing.starboard_message_id)).catch(() => null);
    if (posted) await posted.edit({ embeds: [embed] }).catch(() => {});
  }
}

async function checkBirthdays() {
  for (const row of phase3Store.birthdaysToday()) {
    const guild = client.guilds.cache.get(String(row.guild_id));
    if (!guild) continue;
    const cfg = phase3Store.getBirthdayConfig(row.guild_id);
    if (!cfg.enabled || !cfg.channel_id) continue;
    const channel = guild.channels.cache.get(String(cfg.channel_id));
    if (!channel) continue;
    const age = row.year ? ` Turning **${new Date().getUTCFullYear() - row.year}**!` : '';
    try {
      await channel.send({
        content: `🎂 <@${row.user_id}>`,
        embeds: [baseEmbed('🎂 Happy birthday!', {
          description: `Happy birthday <@${row.user_id}>!${age} Have an amazing day 🎉`,
          colour: GREEN, footerExtra: 'Birthdays',
        })],
      });
      phase3Store.markBirthdayAnnounced(row.guild_id, row.user_id);
    } catch { /* retry next check */ }
  }
}

function startBirthdayLoop() {
  if (birthdayTimer) return;
  checkBirthdays().catch((e) => console.error(`Birthday loop error: ${e.message}`));
  birthdayTimer = setInterval(() => {
    checkBirthdays().catch((e) => console.error(`Birthday loop error: ${e.message}`));
  }, 1800000);
}

async function snapshotInvites(guild) {
  let invites;
  try { invites = await guild.invites.fetch(); } catch { return null; }
  const rows = [...invites.values()].map((inv) => ({
    code: inv.code, uses: inv.uses || 0,
    inviter_id: inv.inviter ? String(inv.inviter.id) : '',
  }));
  phase3Store.replaceInviteSnapshot(guild.id, rows);
  return rows;
}

async function detectInvite(member) {
  const guild = member.guild;
  const before = {};
  for (const [code, row] of Object.entries(phase3Store.getInviteSnapshot(guild.id))) {
    before[code] = row.uses;
  }
  const rows = await snapshotInvites(guild);
  if (!rows) {
    phase3Store.creditInvite({ guildId: guild.id, inviterId: '', memberId: member.id });
    return;
  }
  const after = {};
  for (const r of rows) after[r.code] = r.uses;
  const code = findUsedInvite(before, after);
  let inviterId = '';
  let inviterName = '';
  if (code) {
    const match = rows.find((r) => r.code === code);
    if (match?.inviter_id) {
      inviterId = match.inviter_id;
      inviterName = String(guild.members.cache.get(inviterId)?.user || '');
    }
  }
  phase3Store.creditInvite({
    guildId: guild.id, inviterId, inviterName, memberId: member.id, code: code || '',
  });
}

async function tempvoiceUpdate(oldState, newState) {
  const member = newState.member || oldState.member;
  if (!member || member.user.bot || !member.guild) return;
  const guild = member.guild;
  const cfg = phase3Store.getTempvoiceConfig(guild.id);
  if (newState.channel && cfg.hub_channel_id
      && String(newState.channel.id) === String(cfg.hub_channel_id)) {
    const me = guild.members.me;
    if (me?.permissions.has(PermissionFlagsBits.ManageChannels)) {
      const category = (cfg.category_id && guild.channels.cache.get(String(cfg.category_id)))
        || newState.channel.parent;
      try {
        const channel = await guild.channels.create({
          name: renderTempvoiceName(cfg.name_template, member.displayName),
          type: ChannelType.GuildVoice,
          parent: category?.id,
          userLimit: cfg.default_limit || 0,
          reason: `Temp voice for ${member.user}`,
        });
        phase3Store.registerTempvoice(channel.id, guild.id, member.id);
        await member.voice.setChannel(channel);
      } catch { /* missing Move Members etc. */ }
    }
  }
  if (oldState.channel && oldState.channelId !== newState.channelId) {
    const row = phase3Store.getTempvoice(oldState.channel.id);
    if (row && oldState.channel.members.size === 0) {
      phase3Store.removeTempvoice(oldState.channel.id);
      await oldState.channel.delete('Temp voice empty').catch(() => {});
    }
  }
}

client.on('voiceStateUpdate', async (oldState, newState) => {
  try { await tempvoiceUpdate(oldState, newState); }
  catch (e) { console.error(`Temp voice error: ${e.message}`); }
});

function tempvoiceForOwner(interaction) {
  let row = phase3Store.getTempvoice(String(interaction.channelId));
  if (!row && interaction.member?.voice?.channel) {
    row = phase3Store.getTempvoice(interaction.member.voice.channel.id);
  }
  if (!row || String(row.guild_id) !== String(interaction.guildId)) {
    return { error: 'Join your temp voice channel first, then run this command.' };
  }
  const manage = Boolean(interaction.memberPermissions?.has(PermissionFlagsBits.ManageChannels));
  if (!canManageTempvoice(interaction.user.id, row, manage)) {
    return { error: 'Only the channel owner (or Manage Channels) can do that.' };
  }
  const channel = interaction.guild.channels.cache.get(String(row.channel_id));
  if (!channel) return { error: 'That temp channel no longer exists.' };
  return { row, channel };
}

async function handlePhase3Command(interaction, guildId) {
  const group = interaction.commandName;
  const sub = interaction.options.getSubcommand();
  const guild = interaction.guild;
  const manageServer = () => requirePerm(interaction, PermissionFlagsBits.ManageGuild, 'Manage Server');
  const reply = (title, description, colour = GREEN, footerExtra = 'Starboard', ephemeral = true) => interaction.reply({
    embeds: [baseEmbed(title, { description, colour, footerExtra })], ephemeral,
  });

  if (group === 'starboard' && sub === 'setup') {
    if (!await manageServer()) return;
    try {
      const channel = interaction.options.getChannel('channel');
      const cfg = phase3Store.setStarboardConfig(guildId, {
        channelId: channel?.id,
        threshold: interaction.options.getInteger('threshold'),
        emoji: interaction.options.getString('emoji'),
      });
      await reply('⭐ Starboard set up',
        `Messages with **${cfg.threshold}× ${cfg.emoji}** post to ${cfg.channel_id ? `<#${cfg.channel_id}>` : '— set a channel to enable posting'}.`);
    } catch (e) { await v6Error(interaction, '⭐ Starboard', e.message); }
  } else if (group === 'starboard' && sub === 'config') {
    const cfg = phase3Store.getStarboardConfig(guildId);
    await reply('⭐ Starboard config',
      `Channel: ${cfg.channel_id ? `<#${cfg.channel_id}>` : 'not set'}\nThreshold: **${cfg.threshold}** · Emoji: ${cfg.emoji} · Enabled: **${cfg.enabled ? 'yes' : 'no'}**`,
      BLURPLE);
  } else if (group === 'starboard' && sub === 'top') {
    const rows = phase3Store.topStarred(guildId, 10);
    if (!rows.length) {
      await interaction.reply({ embeds: [emptyEmbed('⭐ Starboard', 'Nothing starred yet. React to a great message to start.')], ephemeral: true });
      return;
    }
    const cfg = phase3Store.getStarboardConfig(guildId);
    const lines = rows.map((r, i) => `${rankBadge(i + 1)} ${cfg.emoji} **${r.star_count}** · <@${r.author_id}> · [message](https://discord.com/channels/${guildId}/${r.source_channel_id}/${r.source_message_id})`);
    await interaction.reply({ embeds: [baseEmbed('⭐ Top starred', { description: lines.join('\n'), footerExtra: 'Starboard' })] });
  } else if (group === 'birthday' && sub === 'setup') {
    if (!await manageServer()) return;
    const channel = interaction.options.getChannel('channel');
    phase3Store.setBirthdayConfig(guildId, { channelId: channel.id });
    await reply('🎂 Birthdays set up',
      `Birthday wishes will post in <#${channel.id}> (UTC date). Members set theirs with \`/birthday set\`.`,
      GREEN, 'Birthdays');
  } else if (group === 'birthday' && sub === 'set') {
    try {
      const row = phase3Store.setBirthday(guildId, interaction.user.id, {
        month: interaction.options.getInteger('month'),
        day: interaction.options.getInteger('day'),
        year: interaction.options.getInteger('year'),
        username: String(interaction.user),
      });
      await reply('🎂 Birthday saved',
        `Your birthday: **${birthdayText(row.month, row.day, row.year)}** (in ${daysUntilBirthday(row.month, row.day)} day(s)).`,
        GREEN, 'Birthdays');
    } catch (e) { await v6Error(interaction, '🎂 Birthday', e.message); }
  } else if (group === 'birthday' && sub === 'remove') {
    const removed = phase3Store.removeBirthday(guildId, interaction.user.id);
    await reply(removed ? '🎂 Birthday removed' : '🎂 No birthday set',
      removed ? 'Your birthday was removed.' : 'You have no birthday saved in this server.',
      removed ? GREEN : ORANGE, 'Birthdays');
  } else if (group === 'birthday' && (sub === 'list' || sub === 'upcoming')) {
    const rows = phase3Store.listBirthdays(guildId, null, sub === 'list' ? 25 : 10);
    if (!rows.length) {
      await interaction.reply({ embeds: [emptyEmbed('🎂 Birthdays', 'No birthdays saved yet — `/birthday set`.')], ephemeral: true });
      return;
    }
    const lines = sub === 'list'
      ? rows.map((r) => `🎂 <@${r.user_id}> — ${birthdayText(r.month, r.day)} (${r.days_until === 0 ? 'today! 🎉' : `in ${r.days_until}d`})`)
      : rows.map((r) => `${r.days_until === 0 ? '🎉 **Today**' : `In **${r.days_until}d**`} — <@${r.user_id}> (${birthdayText(r.month, r.day)})`);
    await interaction.reply({ embeds: [baseEmbed(sub === 'list' ? '🎂 Birthdays' : '🎂 Upcoming birthdays', {
      description: lines.join('\n'), footerExtra: 'Birthdays',
    })] });
  } else if (group === 'tempvoice' && sub === 'setup') {
    if (!await manageServer()) return;
    const hub = interaction.options.getChannel('hub');
    const category = interaction.options.getChannel('category');
    const nameTemplate = interaction.options.getString('name_template');
    const defaultLimit = interaction.options.getInteger('default_limit');
    if (!hub && !category && !nameTemplate && defaultLimit === null) {
      const cfg = phase3Store.getTempvoiceConfig(guildId);
      await reply('🎙️ Temp voice setup',
        `Hub: ${cfg.hub_channel_id ? `<#${cfg.hub_channel_id}>` : 'not set'}\nName: \`${cfg.name_template}\` · Default limit: **${cfg.default_limit || 'unlimited'}**\nSet with \`/tempvoice setup hub:#join-to-create\`. I need **Manage Channels** + **Move Members**.`,
        BLURPLE, 'Temp voice');
      return;
    }
    try {
      const cfg = phase3Store.setTempvoiceConfig(guildId, {
        hubChannelId: hub?.id, categoryId: category?.id, nameTemplate, defaultLimit,
      });
      await reply('🎙️ Temp voice set up',
        `Join <#${cfg.hub_channel_id}> to spawn your own channel (\`${cfg.name_template}\`). Empty channels delete themselves. Owners: \`/tempvoice name/limit/lock/unlock\`.`,
        GREEN, 'Temp voice');
    } catch (e) { await v6Error(interaction, '🎙️ Temp voice', e.message); }
  } else if (group === 'tempvoice' && ['name', 'limit', 'lock', 'unlock'].includes(sub)) {
    const { row, channel, error } = tempvoiceForOwner(interaction);
    if (error) { await v6Error(interaction, '🎙️ Temp voice', error); return; }
    try {
      if (sub === 'name') {
        const clean = renderTempvoiceName(interaction.options.getString('name'), interaction.member.displayName);
        await channel.edit({ name: clean });
        await reply('🎙️ Renamed', `Your channel is now **${clean}**.`, GREEN, 'Temp voice');
      } else if (sub === 'limit') {
        const limit = validateVoiceLimit(interaction.options.getInteger('limit'));
        await channel.edit({ userLimit: limit });
        await reply('🎙️ Limit set', `User limit: **${limit || 'unlimited'}**.`, GREEN, 'Temp voice');
      } else if (sub === 'lock') {
        await channel.permissionOverwrites.edit(guild.roles.everyone, { Connect: false });
        phase3Store.setTempvoiceLocked(row.channel_id, true);
        await reply('🔒 Locked', 'Nobody new can join your channel. `/tempvoice unlock` to reopen.', GREEN, 'Temp voice');
      } else {
        await channel.permissionOverwrites.delete(guild.roles.everyone).catch(() => {});
        phase3Store.setTempvoiceLocked(row.channel_id, false);
        await reply('🔓 Unlocked', 'Anyone can join your channel again.', GREEN, 'Temp voice');
      }
    } catch (e) { await v6Error(interaction, '🎙️ Temp voice', e.message); }
  } else if (group === 'tempvoice' && sub === 'claim') {
    const voiceChannel = interaction.member?.voice?.channel;
    if (!voiceChannel) { await v6Error(interaction, '🎙️ Temp voice', 'Join the temp voice channel first.'); return; }
    const row = phase3Store.getTempvoice(voiceChannel.id);
    if (!row) { await v6Error(interaction, '🎙️ Temp voice', 'That is not a temp channel.'); return; }
    if (String(row.owner_id) === String(interaction.user.id)) {
      await v6Error(interaction, '🎙️ Temp voice', 'You already own this channel.'); return;
    }
    if (voiceChannel.members.has(String(row.owner_id))) {
      await v6Error(interaction, '🎙️ Temp voice', 'The owner is still in the channel.'); return;
    }
    phase3Store.setTempvoiceOwner(row.channel_id, interaction.user.id);
    await interaction.reply({ embeds: [baseEmbed('🎙️ Claimed', {
      description: `<@${interaction.user.id}> now owns this channel.`, colour: GREEN, footerExtra: 'Temp voice',
    })] });
  } else if (group === 'invites' && sub === 'view') {
    const member = interaction.options.getMember('user') || interaction.member;
    const stats = phase3Store.getInviteStats(guildId, member.id);
    const embed = baseEmbed(`✉️ ${member.user}'s invites`, { footerExtra: 'Invites' })
      .addFields(
        { name: '✅ Invites', value: String(stats.invites), inline: true },
        { name: '🚪 Left', value: String(stats.left_count), inline: true },
        { name: '📊 Net', value: String(stats.net), inline: true },
      );
    if (stats.invited_by) embed.addFields({ name: '👤 Invited by', value: `<@${stats.invited_by}>`, inline: true });
    embed.setFooter({ text: 'Tracking needs my Manage Server permission to read invite uses • Universal Bot' });
    await interaction.reply({ embeds: [embed] });
  } else if (group === 'invites' && sub === 'leaderboard') {
    const rows = phase3Store.inviteLeaderboard(guildId, 10);
    if (!rows.length || rows[0].invites === 0) {
      await interaction.reply({ embeds: [emptyEmbed('✉️ Invite leaderboard',
        'No invites tracked yet. Tracking starts when I can read invite uses (Manage Server) and members join.')], ephemeral: true });
      return;
    }
    const lines = rows.map((r, i) => `${rankBadge(i + 1)} <@${r.user_id}> — **${r.net}** net (${r.invites} invited · ${r.left_count} left)`);
    await interaction.reply({ embeds: [baseEmbed('✉️ Invite leaderboard', { description: lines.join('\n'), footerExtra: 'Invites' })] });
  } else if (group === 'invites' && sub === 'reset') {
    if (!await manageServer()) return;
    const user = interaction.options.getUser('user');
    const count = phase3Store.resetInvites(guildId, user?.id || null);
    await reply('✉️ Invites reset',
      `Reset ${user ? `<@${user.id}>` : 'everyone'} (${count} record(s) cleared).`,
      GREEN, 'Invites');
  }
}


// ---------- Universal Bot v6 Phase 4: games/fun ----------

async function triviaButton(interaction, sessionId, optionIndex) {
  const session = phase4Store.getSession(sessionId);
  if (!session || session.done || String(session.guild_id) !== String(interaction.guildId)) {
    await v6Error(interaction, '🧠 Trivia', 'That trivia round is over. Start `/game trivia`.');
    return;
  }
  const data = session.data;
  const wrongUsers = data.wrong_users || [];
  if (wrongUsers.includes(String(interaction.user.id))) {
    await v6Error(interaction, '🧠 Trivia', 'You already used your one try this round.');
    return;
  }
  const question = pickTrivia(data.index);
  if (triviaAnswer(data.index, optionIndex)) {
    phase4Store.updateSession(sessionId, data, { done: true });
    phase4Store.recordResult(interaction.guildId, interaction.user.id, 'trivia',
      { result: 'win', points: 50, username: String(interaction.user) });
    const embed = baseEmbed('🧠 Trivia — correct! 🎉', {
      description: `**${question.question}**\nAnswer: **${'ABCD'[question.correct]}. ${question.options[question.correct]}**\n<@${interaction.user.id}> wins **50** game points!`,
      colour: GREEN, footerExtra: 'Games',
    });
    await interaction.update({ embeds: [embed], components: [] }).catch(async () => {
      await interaction.reply({ embeds: [embed], ephemeral: true }).catch(() => {});
    });
  } else {
    wrongUsers.push(String(interaction.user.id));
    data.wrong_users = wrongUsers;
    phase4Store.updateSession(sessionId, data);
    phase4Store.recordResult(interaction.guildId, interaction.user.id, 'trivia',
      { result: 'lose', points: 0, username: String(interaction.user) });
    await v6Error(interaction, '🧠 Wrong answer', 'Not that one — others can still try!');
  }
}

async function handlePhase4Command(interaction, guildId) {
  const sub = interaction.options.getSubcommand();
  if (sub === 'rps') {
    const choice = interaction.options.getString('choice');
    const botChoice = pickRps();
    const result = rpsResult(choice, botChoice);
    const points = { win: 30, draw: 10, lose: 0 }[result];
    phase4Store.recordResult(guildId, interaction.user.id, 'rps',
      { result, points, username: String(interaction.user) });
    const headline = { win: '🎉 You win!', draw: '🤝 Draw!', lose: '😅 Bot wins!' }[result];
    await interaction.reply({ embeds: [baseEmbed(`✂️ Rock paper scissors — ${headline}`, {
      description: `You: ${RPS_EMOJI[choice]} **${choice}** · Bot: ${RPS_EMOJI[botChoice]} **${botChoice}**\n+**${points}** game points.`,
      colour: result === 'win' ? GREEN : ORANGE, footerExtra: 'Games',
    })] });
  } else if (sub === 'slots') {
    const spin = slotsSpin();
    phase4Store.recordResult(guildId, interaction.user.id, 'slots',
      { result: spin.payout ? 'win' : 'lose', points: spin.payout, username: String(interaction.user) });
    const headline = { triple: '🎰 JACKPOT — three of a kind!', pair: '🎰 A pair!', none: '🎰 No match' }[spin.kind];
    await interaction.reply({ embeds: [baseEmbed(headline, {
      description: `**${spin.reels.join(' | ')}**\n${spin.payout ? `You won **${spin.payout}** game points!` : 'Better luck next spin.'}`,
      colour: spin.payout ? GREEN : ORANGE, footerExtra: 'Games',
    })] });
  } else if (sub === 'trivia') {
    const question = pickTrivia();
    const session = phase4Store.createSession({
      guildId, userId: interaction.user.id, kind: 'trivia',
      data: { index: question.index, wrong_users: [] },
      channelId: interaction.channelId, ttlSeconds: 600,
    });
    const embed = baseEmbed('🧠 Trivia', {
      description: `**${question.question}**\n\n${question.options.map((opt, i) => `**${'ABCD'[i]}.** ${opt}`).join('\n')}\n\nFirst correct tap wins **50** points. One try each!`,
      footerExtra: 'Games',
    });
    await interaction.reply({
      embeds: [embed],
      components: v6Rows(question.options.map((opt, i) => [
        `${'ABCD'[i]}. ${opt}`, `v6game:trivia:${session.id}:${i}`, ButtonStyle.Primary, null,
      ])),
    });
    const message = await interaction.fetchReply();
    phase4Store.updateSession(session.id, session.data, { messageId: message.id });
  } else if (sub === 'guess_start') {
    phase4Store.createSession({
      guildId, userId: interaction.user.id, kind: 'guess',
      data: newGuessGame(), channelId: interaction.channelId,
    });
    await interaction.reply({ embeds: [baseEmbed('🔢 Guess the number', {
      description: 'I picked a number **1-100**. Guess with `/game guess number:<n>`. 10 attempts — fewer guesses, more points!',
      footerExtra: 'Games',
    })], ephemeral: true });
  } else if (sub === 'guess') {
    const session = phase4Store.activeSession(guildId, interaction.user.id, 'guess');
    if (!session) { await v6Error(interaction, '🔢 No game', 'Start with `/game guess_start` first.'); return; }
    const number = interaction.options.getInteger('number');
    try {
      const result = guessNumber(session.data, number);
      const game = result.game;
      phase4Store.updateSession(session.id, game, { done: game.done });
      let text; let colour;
      if (result.result === 'correct') {
        phase4Store.recordResult(guildId, interaction.user.id, 'guess',
          { result: 'win', points: result.points, username: String(interaction.user) });
        text = `🎉 Correct! The number was **${game.secret}** — ${game.attempts} attempt(s), +**${result.points}** points.`;
        colour = GREEN;
      } else if (result.result === 'out') {
        phase4Store.recordResult(guildId, interaction.user.id, 'guess',
          { result: 'lose', points: 0, username: String(interaction.user) });
        text = `😅 Out of attempts! The number was **${game.secret}**. Start again with \`/game guess_start\`.`;
        colour = RED;
      } else {
        text = `**${number}** is too ${result.result} — go ${result.result === 'low' ? 'higher ⬆️' : 'lower ⬇️'}. Attempt ${game.attempts}/10.`;
        colour = ORANGE;
      }
      await interaction.reply({ embeds: [baseEmbed('🔢 Guess the number', {
        description: text, colour, footerExtra: 'Games',
      })], ephemeral: true });
    } catch (e) { await v6Error(interaction, '🔢 Guess', e.message); }
  } else if (sub === 'hangman') {
    const game = newHangman();
    phase4Store.createSession({
      guildId, userId: interaction.user.id, kind: 'hangman',
      data: game, channelId: interaction.channelId,
    });
    await interaction.reply({ embeds: [baseEmbed('🪢 Hangman', {
      description: `Word: **\`${hangmanDisplay(game)}\`** (${game.word.length} letters)\nGuess with \`/game hangman_guess letter:<a-z>\`. 6 wrong guesses allowed.`,
      footerExtra: 'Games',
    })], ephemeral: true });
  } else if (sub === 'hangman_guess') {
    const session = phase4Store.activeSession(guildId, interaction.user.id, 'hangman');
    if (!session) { await v6Error(interaction, '🪢 No game', 'Start with `/game hangman` first.'); return; }
    try {
      const result = hangmanGuess(session.data, interaction.options.getString('letter'));
      const game = result.game;
      phase4Store.updateSession(session.id, game, { done: game.done });
      const lives = '❤️'.repeat(6 - game.wrong) + '🖤'.repeat(game.wrong);
      let text; let colour;
      if (result.result === 'won') {
        phase4Store.recordResult(guildId, interaction.user.id, 'hangman',
          { result: 'win', points: result.points, username: String(interaction.user) });
        text = `🎉 You got it: **${game.word}**! +**${result.points}** points.`;
        colour = GREEN;
      } else if (result.result === 'lost') {
        phase4Store.recordResult(guildId, interaction.user.id, 'hangman',
          { result: 'lose', points: 0, username: String(interaction.user) });
        text = `😅 Out of lives! The word was **${game.word}**.`;
        colour = RED;
      } else {
        const label = { hit: '✅ Hit!', miss: '❌ Miss.', repeat: '↩️ Already guessed.' }[result.result];
        text = `${label}\nWord: **\`${result.display}\`**\nLives: ${lives}\nGuessed: ${game.guessed.join(', ') || '—'}`;
        colour = ORANGE;
      }
      await interaction.reply({ embeds: [baseEmbed('🪢 Hangman', {
        description: text, colour, footerExtra: 'Games',
      })], ephemeral: true });
    } catch (e) { await v6Error(interaction, '🪢 Hangman', e.message); }
  } else if (sub === 'stats') {
    const member = interaction.options.getMember('user') || interaction.member;
    const rows = phase4Store.getStats(guildId, member.id);
    const total = phase4Store.totalPoints(guildId, member.id);
    if (!rows.length) {
      await interaction.reply({ embeds: [emptyEmbed('🎮 Game stats', `<@${member.id}> has not played yet — try \`/game rps\`.`)], ephemeral: true });
      return;
    }
    const lines = rows.map((r) => `**${r.game}** — ${r.played} played · ${r.wins}W/${r.losses}L/${r.draws}D · **${r.points}** pts`);
    await interaction.reply({ embeds: [baseEmbed(`🎮 ${member.user}'s game stats`, {
      description: `${lines.join('\n')}\n\n🏆 Total: **${total}** game points`, footerExtra: 'Games',
    })] });
  } else if (sub === 'leaderboard') {
    const rows = phase4Store.leaderboard(guildId, 10);
    if (!rows.length || rows[0].points === 0) {
      await interaction.reply({ embeds: [emptyEmbed('🎮 Game leaderboard', 'No points yet — play `/game trivia`.')], ephemeral: true });
      return;
    }
    const lines = rows.map((r, i) => `${rankBadge(i + 1)} <@${r.user_id}> — **${r.points}** pts (${r.wins} wins · ${r.played} played)`);
    await interaction.reply({ embeds: [baseEmbed('🎮 Game leaderboard', { description: lines.join('\n'), footerExtra: 'Games' })] });
  } else if (sub === 'joke') {
    await interaction.reply({ embeds: [baseEmbed('😂 Joke', { description: pickJoke(), colour: ORANGE, footerExtra: 'Fun' })] });
  } else if (sub === 'fact') {
    await interaction.reply({ embeds: [baseEmbed('💡 Fun fact', { description: pickFact(), footerExtra: 'Fun' })] });
  }
}


// ---------- Universal Bot v6 Phase 5: tools/automod/rewards ----------

function automodConfigEmbed(guildId) {
  const cfg = phase5Store.getAutomodConfig(guildId);
  const words = cfg.blocked_words;
  const embed = baseEmbed('🤖 AutoMod config', { footerExtra: 'AutoMod' }).addFields(
    { name: '⚙️ Enabled', value: cfg.enabled ? '**yes**' : '**no**', inline: true },
    { name: '🔁 Spam', value: `>${cfg.spam_limit} msgs / ${cfg.spam_window_seconds}s`, inline: true },
    { name: '📣 Mentions', value: `max ${cfg.mention_limit}`, inline: true },
    { name: '🔠 Caps', value: `>${cfg.caps_percent}% caps, ${cfg.caps_min_length}+ chars`, inline: true },
    { name: '🔗 Invite links', value: cfg.block_invites ? 'blocked' : 'allowed', inline: true },
    { name: '🛡️ Exempt role', value: cfg.exempt_role_id ? `<@&${cfg.exempt_role_id}>` : 'none (mods exempt)', inline: true },
    { name: `🚫 Blocked words (${words.length})`, value: words.length ? words.slice(0, 30).map((w) => `\`${w}\``).join(', ').slice(0, 1000) : 'none — `/automod word_add`', inline: false },
  );
  if (!cfg.configured) {
    embed.addFields({ name: 'ℹ️ Defaults', value: 'Using .env/default settings until a mod runs `/automod set`.', inline: false });
  }
  return embed;
}

async function grantLevelRewards(guild, member, level) {
  const granted = [];
  const me = guild.members.me;
  if (!me?.permissions.has(PermissionFlagsBits.ManageRoles)) return granted;
  for (const row of phase5Store.rewardsUpTo(guild.id, level)) {
    const role = guild.roles.cache.get(String(row.role_id));
    if (!role || member.roles.cache.has(role.id)) continue;
    const check = canAssignRole(role.position, me.roles.highest.position, role.id === guild.id, role.managed);
    if (!check.ok) continue;
    try {
      await member.roles.add(role, `Level ${row.level} reward`);
      granted.push(role);
    } catch { /* hierarchy changed */ }
  }
  return granted;
}

async function handlePhase5Command(interaction, guildId) {
  const group = interaction.commandName;
  const sub = interaction.options.getSubcommand();
  const guild = interaction.guild;
  const manageServer = () => requirePerm(interaction, PermissionFlagsBits.ManageGuild, 'Manage Server');
  const reply = (title, description, colour = GREEN, footerExtra = 'Tools', ephemeral = true) => interaction.reply({
    embeds: [baseEmbed(title, { description, colour, footerExtra })], ephemeral,
  });

  if (group === 'tools' && sub === 'calc') {
    const expression = interaction.options.getString('expression');
    try {
      await interaction.reply({ embeds: [baseEmbed('🧮 Calculator', {
        description: `\`${expression.slice(0, 200)}\` = **${calculate(expression)}**`, footerExtra: 'Tools',
      })] });
    } catch (e) { await v6Error(interaction, '🧮 Calculator', e.message); }
  } else if (group === 'tools' && sub === 'timestamp') {
    try {
      const f = discordTimestampFormats(parseTimestamp(interaction.options.getString('value')));
      const lines = [
        `Relative ${f.relative} — \`${f.relative}\``,
        `Short ${f.short} — \`${f.short}\``,
        `Long ${f.long} — \`${f.long}\``,
        `Date ${f.date} — \`${f.date}\``,
        `Time ${f.time} — \`${f.time}\``,
        `Epoch: \`${f.epoch}\``,
      ];
      await interaction.reply({ embeds: [baseEmbed('🕐 Discord timestamp', { description: lines.join('\n'), footerExtra: 'Tools' })] });
    } catch (e) { await v6Error(interaction, '🕐 Timestamp', e.message); }
  } else if (group === 'tools' && sub === 'color') {
    try {
      const info = colorInfo(interaction.options.getString('color'));
      await interaction.reply({ embeds: [baseEmbed(`🎨 ${info.hex}`, {
        description: `RGB: **${info.rgb}**\nInteger: **${info.int}**\nLuminance: **${info.luminance}** · readable text on it: **${info.text_on_it}**`,
        colour: info.int, footerExtra: 'Tools',
      })] });
    } catch (e) { await v6Error(interaction, '🎨 Colour', e.message); }
  } else if (group === 'tools' && sub === 'choose') {
    try {
      const picked = chooseOption(interaction.options.getString('options').split(','));
      await interaction.reply({ embeds: [baseEmbed('🎯 I choose…', { description: `**${picked}**`, colour: GREEN, footerExtra: 'Tools' })] });
    } catch (e) { await v6Error(interaction, '🎯 Choose', e.message); }
  } else if (group === 'tools' && sub === 'todo_add') {
    try {
      const todo = phase5Store.addTodo(guildId, interaction.user.id, interaction.options.getString('text'));
      await reply('📝 Todo added', `**#${todo.id}** ${todo.text}`);
    } catch (e) { await v6Error(interaction, '📝 Todo', e.message); }
  } else if (group === 'tools' && sub === 'todo_list') {
    const rows = phase5Store.listTodos(guildId, interaction.user.id);
    if (!rows.length) {
      await interaction.reply({ embeds: [emptyEmbed('📝 Todos', 'Nothing open. Add one with `/tools todo_add`.')], ephemeral: true });
      return;
    }
    await reply('📝 Your todos',
      `${rows.map((r) => `⬜ **#${r.id}** ${r.text}`).join('\n').slice(0, 3800)}\n\nFinish with \`/tools todo_done todo_id:<id>\`.`,
      BLURPLE);
  } else if (group === 'tools' && (sub === 'todo_done' || sub === 'todo_remove')) {
    const todoId = interaction.options.getInteger('todo_id');
    try {
      if (sub === 'todo_done') phase5Store.completeTodo(guildId, interaction.user.id, todoId);
      else phase5Store.removeTodo(guildId, interaction.user.id, todoId);
      await reply(sub === 'todo_done' ? '✅ Todo done' : '🗑️ Todo removed',
        sub === 'todo_done' ? `Todo #${todoId} complete. Nice work!` : `Todo #${todoId} deleted.`);
    } catch (e) { await v6Error(interaction, '📝 Todo', e.message); }
  } else if (group === 'automod' && sub === 'config') {
    await interaction.reply({ embeds: [automodConfigEmbed(guildId)], ephemeral: true });
  } else if (group === 'automod' && sub === 'set') {
    if (!await manageServer()) return;
    try {
      phase5Store.setAutomodConfig(guildId, {
        enabled: interaction.options.getBoolean('enabled'),
        spam_limit: interaction.options.getInteger('spam_limit'),
        spam_window_seconds: interaction.options.getInteger('spam_window'),
        mention_limit: interaction.options.getInteger('mention_limit'),
        caps_percent: interaction.options.getInteger('caps_percent'),
        block_invites: interaction.options.getBoolean('block_invites'),
      });
      await interaction.reply({ embeds: [automodConfigEmbed(guildId)], ephemeral: true });
    } catch (e) { await v6Error(interaction, '🤖 AutoMod', e.message); }
  } else if (group === 'automod' && (sub === 'word_add' || sub === 'word_remove')) {
    if (!await manageServer()) return;
    const word = interaction.options.getString('word');
    try {
      const cfg = sub === 'word_add'
        ? phase5Store.addBlockedWord(guildId, word)
        : phase5Store.removeBlockedWord(guildId, word);
      await reply(sub === 'word_add' ? '🚫 Word blocked' : '✅ Word unblocked',
        `\`${word.trim().toLowerCase()}\` ${sub === 'word_add' ? 'blocked' : 'removed'} (${cfg.blocked_words.length} word(s) total).`,
        GREEN, 'AutoMod');
    } catch (e) { await v6Error(interaction, '🤖 AutoMod', e.message); }
  } else if (group === 'automod' && sub === 'word_list') {
    const cfg = phase5Store.getAutomodConfig(guildId);
    await reply(`🚫 Blocked words (${cfg.blocked_words.length})`,
      cfg.blocked_words.length
        ? cfg.blocked_words.map((w) => `\`${w}\``).join(', ').slice(0, 4000)
        : 'No blocked words. A mod adds them with `/automod word_add`.',
      BLURPLE, 'AutoMod');
  } else if (group === 'automod' && sub === 'exempt_role') {
    if (!await manageServer()) return;
    const role = interaction.options.getRole('role');
    phase5Store.setAutomodConfig(guildId, { exempt_role_id: role ? role.id : '' });
    await reply('🛡️ AutoMod exemption',
      role ? `<@&${role.id}> is now exempt from AutoMod.` : 'Exempt role cleared (mods/admins are still exempt).',
      GREEN, 'AutoMod');
  } else if (group === 'rewards' && sub === 'add') {
    if (!await manageServer()) return;
    const level = interaction.options.getInteger('level');
    const role = interaction.options.getRole('role');
    const me = guild.members.me;
    const check = canAssignRole(role.position, me?.roles.highest.position, role.id === guild.id, role.managed);
    if (!check.ok) { await v6Error(interaction, '⭐ Level rewards', check.reason); return; }
    try {
      phase5Store.setLevelReward(guildId, level, role.id);
      await reply('⭐ Level reward set',
        `Reaching **level ${level}** grants <@&${role.id}>. Members already past it can claim with \`/rewards check\`.`,
        GREEN, 'Level rewards');
    } catch (e) { await v6Error(interaction, '⭐ Level rewards', e.message); }
  } else if (group === 'rewards' && sub === 'remove') {
    if (!await manageServer()) return;
    const level = interaction.options.getInteger('level');
    try {
      phase5Store.removeLevelReward(guildId, level);
      await reply('⭐ Level reward removed',
        `Level ${level} no longer grants a role. Members keep roles they already earned.`,
        GREEN, 'Level rewards');
    } catch (e) { await v6Error(interaction, '⭐ Level rewards', e.message); }
  } else if (group === 'rewards' && sub === 'list') {
    const rows = phase5Store.listLevelRewards(guildId);
    if (!rows.length) {
      await interaction.reply({ embeds: [emptyEmbed('⭐ Level rewards', 'No rewards yet. A mod sets them with `/rewards add`.')], ephemeral: true });
      return;
    }
    await interaction.reply({ embeds: [baseEmbed('⭐ Level rewards', {
      description: rows.map((r) => `**Level ${r.level}** → <@&${r.role_id}>`).join('\n'),
      footerExtra: 'Level rewards',
    })] });
  } else if (group === 'rewards' && sub === 'check') {
    const rank = universalStore.getRank(guildId, interaction.user.id);
    const granted = await grantLevelRewards(guild, interaction.member, rank.level);
    await reply('⭐ Level rewards',
      granted.length
        ? `Granted: ${granted.map((r) => `<@&${r.id}>`).join(', ')} (you are level **${rank.level}**).`
        : `You are level **${rank.level}** and already hold every reward up to your level (or none are set).`,
      GREEN, 'Level rewards');
  }
}


// ---------- Universal Bot v6 Phase 6: dashboard/setup/help ----------

function setupState(guild) {
  const settings = guildSettings(guild);
  const ticketCfgValue = ticketCfg(guild.id);
  return {
    welcome: Boolean(welcomeChannel(guild, settings)),
    suggestions: Boolean(suggestionsChannel(guild, settings)),
    mod_log: Boolean(modLogChannel(guild)),
    tickets: Boolean(ticketCfgValue.category_id || ticketCfgValue.support_role_id),
    starboard: Boolean(phase3Store.getStarboardConfig(guild.id).channel_id),
    birthdays: Boolean(phase3Store.getBirthdayConfig(guild.id).channel_id),
    tempvoice: Boolean(phase3Store.getTempvoiceConfig(guild.id).hub_channel_id),
    automod: phase5Store.getAutomodConfig(guild.id).configured,
    rewards: phase5Store.listLevelRewards(guild.id).length > 0,
    shop: phase2Store.listShopItems(guild.id, 1).length > 0,
    role_panels: phase1Store.listRolePanels(guild.id, 1).length > 0,
    autorole: Boolean(settings.autorole_id),
  };
}

async function handlePhase6Command(interaction, guildId) {
  const group = interaction.commandName;
  const sub = interaction.options.getSubcommand();
  const guild = interaction.guild;
  const manageServer = () => requirePerm(interaction, PermissionFlagsBits.ManageGuild, 'Manage Server');

  if (group === 'dashboard' && sub === 'summary') {
    const counts = guildCounts(config.DB_PATH, guildId);
    const setup = evaluateSetup(setupState(guild));
    const embed = baseEmbed('📊 Dashboard summary', {
      description: `Setup: \`${pctBar(setup.pct, 20)}\` **${setup.pct}%** (${setup.done}/${setup.total}) — \`/setup check\` for details.`,
      footerExtra: 'Dashboard',
    }).addFields([
      ['🎫 Open tickets', counts.tickets_open],
      ['🎉 Active giveaways', counts.giveaways_active],
      ['🎭 Role panels', counts.role_panels],
      ['🪙 Coins in circulation', fmt(counts.coins_in_circulation)],
      ['🛒 Shop items', counts.shop_items],
      ['⭐ Starboard posts', counts.starboard_posts],
      ['🎂 Birthdays saved', counts.birthdays_saved],
      ['🎙️ Temp voice active', counts.tempvoice_active],
      ['✉️ Invites tracked', counts.invites_tracked],
      ['🎮 Game points', fmt(counts.game_points_total)],
      ['⭐ Level rewards', counts.level_rewards],
      ['📝 Open todos', counts.todos_open],
    ].map(([name, value]) => ({ name, value: `**${value}**`, inline: true })));
    await interaction.reply({ embeds: [embed] });
  } else if (group === 'dashboard' && sub === 'export') {
    if (!await requireMod(interaction)) return;
    const days = snapDays(interaction.options.getInteger('days') ?? config.DEFAULT_DAYS);
    const base = store.getDashboardBundle(guildId, days, guild?.memberCount || null);
    const bundle = buildDashboardBundle(base, guildId,
      guildCounts(config.DB_PATH, guildId),
      evaluateSetup(setupState(guild)), { version: BOT_VERSION });
    const file = new AttachmentBuilder(Buffer.from(JSON.stringify(bundle, null, 2), 'utf-8'),
      { name: `dashboard-bundle-v6-${days}d.json` });
    await interaction.reply({
      embeds: [baseEmbed('⬇️ Dashboard export (v6)', {
        description: 'JSON bundle attached: activity analytics plus a `universal_bot` section with v6 counts, setup progress and command totals.',
        days, colour: GREEN, footerExtra: 'Dashboard',
      })],
      files: [file], ephemeral: true,
    });
  } else if (group === 'setup' && sub === 'check') {
    const setup = evaluateSetup(setupState(guild));
    const lines = setup.items.map((item) => `${item.done ? '✅' : '⬜'} **${item.label}**${item.done ? '' : ` — ${item.fix}`}`);
    const embed = baseEmbed('🧭 Setup checklist', {
      description: `\`${pctBar(setup.pct, 20)}\` **${setup.pct}%** (${setup.done}/${setup.total})\n\n${lines.join('\n')}`,
      colour: setup.pct === 100 ? GREEN : ORANGE, footerExtra: 'Setup wizard',
    });
    if (setup.next.length) {
      embed.addFields({ name: '👉 Next steps', value: setup.next.map((i) => `• ${i.label}: ${i.fix}`).join('\n'), inline: false });
    }
    await interaction.reply({ embeds: [embed], ephemeral: true });
  } else if (group === 'setup' && sub === 'apply') {
    if (!await manageServer()) return;
    if (!interaction.options.getBoolean('confirm')) {
      await v6Error(interaction, '🧭 Setup apply',
        'Nothing created. Re-run with `confirm:true` to create any missing standard channels (existing ones are kept and nothing is deleted).');
      return;
    }
    const me = guild.members.me;
    if (!me?.permissions.has(PermissionFlagsBits.ManageChannels)) {
      await v6Error(interaction, '🧭 Setup apply', 'I need **Manage Channels** to create channels.');
      return;
    }
    await interaction.deferReply({ ephemeral: true });
    const created = [];
    const kept = [];
    const ensureText = async (name) => {
      const existing = guild.channels.cache.find((c) => c.name === name && c.isTextBased());
      if (existing) { kept.push(`#${name}`); return existing; }
      const channel = await guild.channels.create({
        name, type: ChannelType.GuildText, reason: 'Universal Bot setup wizard',
      });
      created.push(`#${name}`);
      return channel;
    };
    let welcome; let suggestions; let starboard; let birthdays; let category; let hub;
    try {
      welcome = await ensureText(config.WELCOME_CHANNEL_NAME);
      suggestions = await ensureText(config.SUGGESTIONS_CHANNEL_NAME);
      await ensureText(config.MOD_LOG_CHANNEL_NAME);
      starboard = await ensureText('starboard');
      birthdays = await ensureText('birthdays');
      category = guild.channels.cache.find((c) => c.name === 'Tickets' && c.type === ChannelType.GuildCategory);
      if (!category) {
        category = await guild.channels.create({
          name: 'Tickets', type: ChannelType.GuildCategory, reason: 'Universal Bot setup wizard',
        });
        created.push('📁 Tickets category');
      } else kept.push('📁 Tickets category');
      hub = guild.channels.cache.find((c) => c.name === 'join-to-create' && c.type === ChannelType.GuildVoice);
      if (!hub) {
        hub = await guild.channels.create({
          name: 'join-to-create', type: ChannelType.GuildVoice, reason: 'Universal Bot setup wizard',
        });
        created.push('🎙️ #join-to-create');
      } else kept.push('🎙️ #join-to-create');
    } catch (e) {
      await interaction.followUp({ embeds: [emptyEmbed('🧭 Setup apply stopped',
        `Discord refused a channel (${e.message}). Created so far: ${created.join(', ') || 'nothing'}`)], ephemeral: true });
      return;
    }
    const settings = guildSettings(guild);
    if (!settings.welcome_channel_id) settingsStore.setSetting(guildId, 'welcome_channel_id', welcome.id);
    if (!settings.suggestions_channel_id) settingsStore.setSetting(guildId, 'suggestions_channel_id', suggestions.id);
    if (!phase3Store.getStarboardConfig(guildId).channel_id) {
      phase3Store.setStarboardConfig(guildId, { channelId: starboard.id });
    }
    if (!phase3Store.getBirthdayConfig(guildId).channel_id) {
      phase3Store.setBirthdayConfig(guildId, { channelId: birthdays.id });
    }
    if (!phase1Store.getTicketConfig(guildId).category_id) {
      phase1Store.setTicketConfig(guildId, { categoryId: category.id });
    }
    if (!phase3Store.getTempvoiceConfig(guildId).hub_channel_id) {
      phase3Store.setTempvoiceConfig(guildId, { hubChannelId: hub.id });
    }
    const setup = evaluateSetup(setupState(guild));
    await interaction.followUp({ embeds: [baseEmbed('🧭 Setup applied', {
      description: `Created: ${created.length ? created.join(', ') : 'nothing new'}\nKept existing: ${kept.length ? kept.join(', ') : '—'}\nSetup is now **${setup.pct}%** — run \`/setup check\` for what is left (support role, rewards, shop, panels…).`,
      colour: GREEN, footerExtra: 'Setup wizard',
    })], ephemeral: true });
  } else if (group === 'setup' && sub === 'guide') {
    try {
      const text = setupGuide(interaction.options.getString('topic') || 'start');
      await interaction.reply({ embeds: [baseEmbed('🧭 Setup guide', {
        description: text, footerExtra: 'Setup wizard',
      })], ephemeral: true });
    } catch (e) { await v6Error(interaction, '🧭 Setup guide', e.message); }
  }
}


async function requireMod(interaction) {
  if (interaction.memberPermissions?.has(PermissionFlagsBits.ManageMessages)) return true;
  await interaction.reply({
    embeds: [emptyEmbed('🔒 Mods only', 'You need the **Manage Messages** permission to use this command.')],
    ephemeral: true,
  });
  return false;
}

client.on('interactionCreate', async (interaction) => {
  // Button interactions: period switchers + ranked pagination.
  if (interaction.isButton()) {
    try {
      const parts = interaction.customId.split(':');
      const guildId = String(interaction.guildId);
      if (parts[0] === 'poll') {
        const entry = polls.get(interaction.message.id);
        if (!entry) {
          await interaction.reply({
            embeds: [emptyEmbed('🗳️ Poll expired', 'This poll was created before the bot restarted, so its buttons no longer work. Start a new /poll.')],
            ephemeral: true,
          });
          return;
        }
        votePoll(entry.poll, String(interaction.user.id), parseInt(parts[1], 10));
        await interaction.update({
          embeds: [pollEmbed(entry.poll, entry.authorName)],
          components: [pollRow(entry.poll)],
        });
      } else if (parts[0] === 'period') {
        const [, command, daysStr] = parts;
        const days = snapDays(parseInt(daysStr, 10));
        const builder = periodBuilders[command];
        if (!builder) return;
        const total = interaction.guild?.memberCount || null;
        await interaction.update({
          embeds: [builder(guildId, days, total)],
          components: [periodRow(command, days)],
        });
      } else if (parts[0] === 'v6game') {
        await triviaButton(interaction, Number(parts[2]), Number(parts[3]));
      } else if (parts[0].startsWith('v6')) {
        await handlePhase1Button(interaction);
      } else if (parts[0] === 'page') {
        const [, command, daysStr, limitStr, pageStr] = parts;
        const builder = rankedBuilders[command];
        if (!builder) return;
        const days = snapDays(parseInt(daysStr, 10));
        const limit = parseInt(limitStr, 10) || 10;
        const page = Math.max(1, parseInt(pageStr, 10) || 1);
        const result = builder(guildId, days, limit, page, interaction.guild);
        if (!result) return;
        const pages = totalPages(result.total);
        const clamped = Math.max(1, Math.min(page, pages));
        const final = clamped === page ? result : builder(guildId, days, limit, clamped, interaction.guild);
        await interaction.update({
          embeds: [final.embed],
          components: pages > 1 ? [pageRow(command, days, limit, clamped, pages)] : [],
        });
      }
    } catch (e) {
      console.error(e);
    }
    return;
  }

  if (!interaction.isChatInputCommand()) return;
  const guildId = String(interaction.guildId);
  const days = snapDays(interaction.options.getInteger('days') ?? config.DEFAULT_DAYS);
  const totalMembers = interaction.guild?.memberCount || null;

  try {
    if (['ticket', 'giveaway', 'roles'].includes(interaction.commandName)) {
      await handlePhase1Command(interaction, guildId);
    } else if (['economy', 'shop', 'profile'].includes(interaction.commandName)) {
      await handlePhase2Command(interaction, guildId);
    } else if (['starboard', 'birthday', 'tempvoice', 'invites'].includes(interaction.commandName)) {
      await handlePhase3Command(interaction, guildId);
    } else if (interaction.commandName === 'game') {
      await handlePhase4Command(interaction, guildId);
    } else if (['tools', 'automod', 'rewards'].includes(interaction.commandName)) {
      await handlePhase5Command(interaction, guildId);
    } else if (['dashboard', 'setup'].includes(interaction.commandName)) {
      await handlePhase6Command(interaction, guildId);
    } else if (interaction.commandName === 'help') {
      const query = interaction.options.getString('query');
      if (query) {
        const results = searchCommands(query, 15);
        if (!results.length) {
          await interaction.reply({ embeds: [emptyEmbed('📖 No matches',
            `No commands match **${query}**. Try \`/help\` for the full grouped list.`)], ephemeral: true });
        } else {
          await interaction.reply({ embeds: [baseEmbed(`📖 Commands matching “${query}”`, {
            description: results.map((r) => `\`${r.invocation}\` — ${r.category}`).join('\n'),
            footerExtra: 'Help search',
          })] });
        }
      } else {
        await interaction.reply({ embeds: [helpEmbed()] });
      }
    } else if (interaction.commandName === 'activity') {
      await replyPeriod(interaction, 'activity', activityEmbed, guildId, days, totalMembers);
    } else if (interaction.commandName === 'health') {
      await replyPeriod(interaction, 'health', healthEmbed, guildId, days, totalMembers);
    } else if (interaction.commandName === 'trend') {
      await replyPeriod(interaction, 'trend', trendEmbed, guildId, days, totalMembers);
    } else if (['top', 'channels', 'streaks', 'voice_top', 'reactions_top', 'dead_channels'].includes(interaction.commandName)) {
      const name = interaction.commandName;
      const limit = (name === 'top' || name === 'streaks')
        ? Math.max(1, Math.min(interaction.options.getInteger('limit') ?? 10, 20))
        : 10;
      const result = rankedBuilders[name](guildId, days, limit, 1, interaction.guild);
      if (!result) {
        const emptyMessages = {
          top: ['🏆 Top members', 'No messages tracked yet. The bot only counts messages sent after it joins — a mod can run `/activity_scan` to backfill.'],
          channels: ['📺 Top channels', 'No channel activity tracked yet. A mod can run `/activity_scan` to backfill.'],
          streaks: ['🔥 Activity streaks', 'No streaks yet. A mod can run `/activity_scan` to backfill.'],
          voice_top: ['🎙️ Voice leaderboard', 'No voice activity tracked yet.'],
          reactions_top: ['❤️ Reactions leaderboard', 'No reactions tracked yet.'],
        };
        if (name === 'dead_channels') {
          await interaction.reply({ embeds: [baseEmbed('✅ No dead channels', { description: 'Every channel is active in this period. Nice.', days, colour: GREEN })] });
        } else {
          const [title, message] = emptyMessages[name];
          await interaction.reply({ embeds: [emptyEmbed(title, message, days)], ephemeral: true });
        }
        return;
      }
      await replyPaged(interaction, name, days, limit, (page) => rankedBuilders[name](guildId, days, limit, page, interaction.guild).embed, result.total);
    } else if (interaction.commandName === 'heatmap') {
      const d = store.getHeatmap(guildId, days);
      if (!d.total) {
        await interaction.reply({ embeds: [emptyEmbed('🕐 Activity heatmap', 'No activity tracked yet. A mod can run `/activity_scan` to backfill.', days)], ephemeral: true });
        return;
      }
      const peak = Math.max(...Object.values(d.hours));
      const left = [];
      const right = [];
      for (let h = 0; h < 12; h++) left.push(`${String(h).padStart(2, '0')}:00 ${bar(d.hours[h], peak, 8)} ${fmt(d.hours[h])}`);
      for (let h = 12; h < 24; h++) right.push(`${String(h).padStart(2, '0')}:00 ${bar(d.hours[h], peak, 8)} ${fmt(d.hours[h])}`);
      const chart = left.map((l, i) => `${l.padEnd(26)}${right[i]}`).join('\n');
      const bestDay = Object.entries(d.weekdays).sort((a, b) => b[1] - a[1])[0];
      const weekdayPeak = Math.max(...Object.values(d.weekdays)) || 1;
      const weekdayLines = Object.entries(d.weekdays)
        .map(([day, count]) => `**${day}** \`${bar(count, weekdayPeak, 8)}\` ${fmt(count)}`).join('\n');
      const embed = baseEmbed('🕐 Activity heatmap', { description: `\`\`\`\n${chart}\n\`\`\``, days })
        .addFields(
          { name: '🔺 Peak hour (UTC)', value: `**${String(d.peakHour).padStart(2, '0')}:00** · ${fmt(d.peakHourCount)} msgs`, inline: true },
          { name: '📅 Busiest day', value: `**${bestDay[0]}** · ${fmt(bestDay[1])} msgs`, inline: true },
          { name: '💬 Total', value: `**${fmt(d.total)}** msgs`, inline: true },
          { name: 'By weekday', value: weekdayLines, inline: false },
        );
      await interaction.reply({ embeds: [embed] });
    } else if (interaction.commandName === 'member') {
      const user = interaction.options.getUser('user');
      const d = store.getMemberStats(guildId, user.id, days);
      const badge = d.rank && d.rank <= 3 ? rankBadge(d.rank) : d.rank ? `#${d.rank}` : 'unranked';
      const embed = baseEmbed(`👤 ${user.username}`, {
        description: `Rank **${badge}** of ${d.totalRanked} ranked members`,
        days, colour: d.messages ? GREEN : ORANGE,
      }).addFields(
        { name: '💬 Messages', value: `**${fmt(d.messages)}**`, inline: true },
        { name: '🎙️ Voice', value: `**${fmt(d.voiceMinutes)}** min`, inline: true },
        { name: '❤️ Reactions given', value: `**${fmt(d.reactionsGiven)}**`, inline: true },
        { name: '📺 Favourite channel', value: d.favouriteChannel[0] ? `**#${d.favouriteChannel[0]}** · ${fmt(d.favouriteChannel[1])} msgs` : '—', inline: true },
        { name: '🏅 Rank', value: `**${badge}** / ${d.totalRanked}`, inline: true },
      );
      if (user.displayAvatarURL) embed.setThumbnail(user.displayAvatarURL());
      await interaction.reply({ embeds: [embed] });
    } else if (interaction.commandName === 'activity_scan') {
      if (!await requireMod(interaction)) return;
      await interaction.deferReply({ ephemeral: true });
      const limit = Math.max(1, Math.min(interaction.options.getInteger('limit') ?? 100, 200));
      let count = 0;
      for (const channel of interaction.guild.channels.cache.values()) {
        if (!channel.isTextBased()) continue;
        try {
          const messages = await channel.messages.fetch({ limit });
          for (const msg of messages.values()) {
            if (msg.author.bot) continue;
            store.logMessage({ guildId, channelId: channel.id, channelName: channel.name, userId: msg.author.id, username: String(msg.author), ts: msg.createdAt.toISOString(), hasAttachment: msg.attachments.size > 0 });
            count++;
          }
        } catch { /* no access to this channel, skip it */ }
      }
      await interaction.followUp({
        embeds: [baseEmbed('✅ Backfill complete', {
          description: `Logged **${fmt(count)}** messages from recent channel history.\nTry \`/activity\`, \`/health\` or \`/top\` now.`,
          colour: GREEN,
        })],
        ephemeral: true,
      });
    } else if (interaction.commandName === 'activity_report') {
      if (!await requireMod(interaction)) return;
      let target = interaction.options.getChannel('channel');
      if (!target && config.REPORT_CHANNEL_ID) target = interaction.guild.channels.cache.get(config.REPORT_CHANNEL_ID);
      if (!target) target = interaction.guild.channels.cache.find((c) => c.name === config.REPORT_CHANNEL_NAME);
      target = target || interaction.channel;
      const report = activityEmbed(guildId, days, totalMembers).setTitle('📊 Server activity report');
      await target.send({ embeds: [report] });
      await interaction.reply({
        embeds: [baseEmbed('✅ Report posted', { description: `Posted to **#${target.name}**.`, days, colour: GREEN })],
        ephemeral: true,
      });
    } else if (interaction.commandName === 'activity_export') {
      if (!await requireMod(interaction)) return;
      const rows = store.exportRows(guildId, days);
      const csv = ['day,messages,active_members', ...rows.map((r) => `${r.day},${r.messages},${r.active_members}`)].join('\n');
      const file = new AttachmentBuilder(Buffer.from(csv, 'utf-8'), { name: `activity-${days}d.csv` });
      await interaction.reply({
        embeds: [baseEmbed('⬇️ Activity export', { description: `Daily activity for **${rows.length} days** is attached as CSV.`, days, colour: GREEN })],
        files: [file], ephemeral: true,
      });
    } else if (interaction.commandName === 'engagement') {
      const d = store.getEngagement(guildId, days, totalMembers);
      const embed = baseEmbed('💡 Engagement', { days })
        .addFields(
          { name: '❤️ Reactions / message', value: `**${d.reactionsPerMessage}**`, inline: true },
          { name: '💬 Msgs / active member', value: `**${d.messagesPerActiveMember}**`, inline: true },
          { name: '🎙️ Voice min / active member', value: `**${d.voiceMinutesPerActiveMember}**`, inline: true },
        );
      if (d.activeRatioPct !== null) {
        embed.addFields({ name: '👥 Active ratio', value: `\`${pctBar(d.activeRatioPct)}\` **${d.activeRatioPct}%** of members`, inline: false });
      }
      if (d.channels.length) {
        const peak = Math.max(...d.channels.map((c) => c.reactionsPerMessage)) || 1;
        const lines = d.channels.slice(0, 5).map((c, i) => `${rankBadge(i + 1)} **#${c.channelName}**\n\`${bar(c.reactionsPerMessage, peak)}\` ${c.reactionsPerMessage} (${c.reactions} reactions / ${c.messages} msgs)`);
        embed.addFields({ name: '📺 Most engaging channels', value: lines.join('\n'), inline: false });
      }
      await interaction.reply({ embeds: [embed] });
    } else if (interaction.commandName === 'inactive') {
      if (!await requireMod(interaction)) return;
      await interaction.deferReply({ ephemeral: true });
      const fetched = await interaction.guild.members.fetch();
      const members = [...fetched.values()].filter((m) => !m.user.bot).map((m) => ({ id: m.id, username: String(m.user) }));
      const d = store.getInactiveMembers(guildId, days, members, 20);
      const colour = d.inactivePct >= 80 ? RED : d.inactivePct >= 50 ? ORANGE : GREEN;
      const embed = baseEmbed('😴 Inactive members', {
        description: `\`${pctBar(d.inactivePct, 20)}\` **${d.inactivePct}%** posted nothing`,
        days, colour,
      }).addFields(
        { name: '😴 Inactive', value: `**${fmt(d.inactiveMembers)}**`, inline: true },
        { name: '👥 Active', value: `**${fmt(d.activeMembers)}**`, inline: true },
        { name: '🧑‍🤝‍🧑 Total members', value: `**${fmt(d.totalMembers)}**`, inline: true },
      );
      if (d.sample.length) {
        embed.addFields({ name: 'Sample', value: d.sample.slice(0, 20).map((m) => m.username).join(', ').slice(0, 1000), inline: false });
      }
      await interaction.followUp({ embeds: [embed], ephemeral: true });
    } else if (interaction.commandName === 'retention') {
      const d = store.getRetention(guildId, days);
      if (!d.joins) {
        await interaction.reply({ embeds: [emptyEmbed('🌱 New member retention', 'No joins tracked in this period yet.', days)], ephemeral: true });
        return;
      }
      const pct = d.retentionPct || 0;
      const colour = pct >= 50 ? GREEN : pct >= 25 ? ORANGE : RED;
      const embed = baseEmbed('🌱 New member retention', {
        description: `\`${pctBar(pct, 20)}\` **${pct}%** of new joiners posted`,
        days, colour,
      }).addFields(
        { name: '🚪 Joined', value: `**${fmt(d.joins)}**`, inline: true },
        { name: '💬 Posted at least once', value: `**${fmt(d.retained)}**`, inline: true },
      );
      if (d.medianHoursToFirstPost !== null) {
        embed.addFields({ name: '⏱️ Median time to first post', value: `**${d.medianHoursToFirstPost} hours**`, inline: true });
      }
      await interaction.reply({ embeds: [embed] });
    } else if (interaction.commandName === 'segments') {
      const d = store.getSegments(guildId, days, totalMembers);
      const rows = [
        ['⚡ Power', '100+ msgs', d.power, d.powerPct],
        ['💬 Regular', '20–99 msgs', d.regular, d.regularPct],
        ['👋 Casual', '1–19 msgs', d.casual, d.casualPct],
      ];
      if (d.silent !== null) rows.push(['😴 Silent', '0 msgs', d.silent, d.silentPct]);
      const embed = baseEmbed('👥 Member segments', {
        description: `Active **${fmt(d.active)}** of **${fmt(d.total)}** members`, days,
      }).addFields(rows.map(([label, hint, count, pct]) => ({
        name: `${label} (${hint})`, value: `\`${pctBar(pct)}\` **${fmt(count)}** · ${pct}%`, inline: false,
      })));
      await interaction.reply({ embeds: [embed] });
    } else if (['warn', 'warnings', 'clear_warnings', 'kick', 'ban', 'unban', 'timeout', 'untimeout', 'purge', 'slowmode', 'lock', 'unlock', 'modlog',
      'antinuke_status', 'antinuke_whitelist_add', 'antinuke_whitelist_remove', 'antinuke_whitelist',
      'lockdown', 'unlockdown', 'antinuke_test'].includes(interaction.commandName)) {
      await handleModCommand(interaction, guildId);
    } else if (['set_welcome', 'set_goodbye', 'welcome_test', 'goodbye_test',
      'autorole', 'welcome_config', 'set_levelup', 'rank', 'levels_top',
      'ping', 'serverinfo', 'userinfo', 'avatar', 'botinfo', 'poll',
      'suggest', 'set_suggestions', 'afk', 'remind', 'eightball',
      'coinflip', 'roll'].includes(interaction.commandName)) {
      await handleUniversalCommand(interaction, guildId);
    } else if (interaction.commandName === 'dashboard_export') {
      if (!await requireMod(interaction)) return;
      const bundle = store.getDashboardBundle(guildId, days, totalMembers);
      const file = new AttachmentBuilder(Buffer.from(JSON.stringify(bundle, null, 2), 'utf-8'), { name: `dashboard-bundle-${days}d.json` });
      await interaction.reply({
        embeds: [baseEmbed('⬇️ Dashboard export', {
          description: 'JSON bundle attached — upload it to the web dashboard analyzer.\nIncludes overview, daily, members, channels, heatmap, health, trend, segments, retention and streaks.',
          days, colour: GREEN,
        })],
        files: [file], ephemeral: true,
      });
    }
  } catch (e) {
    console.error(e);
    const payload = { embeds: [emptyEmbed('⚠️ Something went wrong', 'That command hit an error. Please try again.')], ephemeral: true };
    if (interaction.deferred) {
      await interaction.followUp(payload).catch(() => {});
    } else if (!interaction.replied) {
      await interaction.reply(payload).catch(() => {});
    }
  }
});

if (!TOKEN) {
  console.error('Missing DISCORD_TOKEN in .env - see README.md');
  process.exit(1);
}
client.login(TOKEN);
