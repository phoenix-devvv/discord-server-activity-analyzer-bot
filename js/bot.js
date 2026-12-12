/**
 * Universal Bot - JS version (discord.js v14), v5 welcome/goodbye + leveling + community
 * One bot for any server. Mirrors bot.py exactly: same 62 slash commands,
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
const { ActionRowBuilder, AttachmentBuilder, AuditLogEvent, ButtonBuilder, ButtonStyle, ChannelType, Client, EmbedBuilder, GatewayIntentBits, PermissionFlagsBits, REST, Routes, SlashCommandBuilder } = require('discord.js');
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
const BOT_VERSION = '5.0.0';
const COMMAND_COUNT = 62;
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
    description: '**62 commands, one bot for any server.** Activity commands take an optional `days` (7, 14, 30 or 90; default 30). `/activity`, `/health` and `/trend` have period buttons; leaderboards paginate with Prev/Next.',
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
  new SlashCommandBuilder().setName('help').setDescription('All 62 Universal Bot commands, grouped'),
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
});

client.once('ready', async () => {
  console.log(`Logged in as ${client.user.tag} - Universal Bot (JS) v${BOT_VERSION} ready`);
  startReminderLoop();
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
});
client.on('guildMemberRemove', async (member) => {
  store.logMemberEvent(member.guild.id, member.id, String(member.user), 'leave');
  try { await sendGoodbye(member); } catch (e) { console.error(`Goodbye error: ${e.message}`); }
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
  if (!config.AUTOMOD_ENABLED || !message.guild) return false;
  const member = message.member;
  const perms = member?.permissions;
  if (perms?.has(PermissionFlagsBits.Administrator)
    || perms?.has(PermissionFlagsBits.ManageMessages)) return false;
  const now = Date.now() / 1000;
  const key = `${message.guild.id}:${message.author.id}`;
  const recent = (recentMessages.get(key) || []).filter((t) => now - t <= 10);
  recent.push(now);
  recentMessages.set(key, recent);
  const violations = checkMessage(message.content, recent,
    { blockedWords: config.AUTOMOD_BLOCKED_WORDS });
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
    if (interaction.commandName === 'help') {
      await interaction.reply({ embeds: [helpEmbed()] });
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
