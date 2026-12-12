/**
 * Discord Server Activity Analyzer Bot - JS version (discord.js v14), v3 UI redesign
 * Mirrors bot.py exactly: same 20 slash commands, same tracking, same SQLite data.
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
 * /dashboard_export (mod).
 *
 * Setup: see README.md in this folder. Needs Message Content + Server
 * Members + Voice States intents, and a token in .env. Never share it.
 */
const { ActionRowBuilder, AttachmentBuilder, ButtonBuilder, ButtonStyle, Client, EmbedBuilder, GatewayIntentBits, PermissionFlagsBits, REST, Routes, SlashCommandBuilder } = require('discord.js');
const config = require('./config');
const { ActivityStore } = require('./activity');

const TOKEN = config.DISCORD_TOKEN;
const GUILD_ID = config.GUILD_ID;
const VALID_DAYS = [7, 14, 30, 90];
const PAGE_SIZE = 10;

// ---------- Embed design system (mirrored in bot.py) ----------
const BLURPLE = 0x5865f2;
const GREEN = 0x57f287;
const ORANGE = 0xfee75c;
const RED = 0xed4245;
const AUTHOR = 'Activity Analyzer';
const FOOTER_TAG = 'Tracked live in your server';

const store = new ActivityStore(config.DB_PATH);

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
  return baseEmbed('📖 Activity Analyzer — help', {
    description: 'Every command takes an optional `days` (7, 14, 30 or 90; default 30). `/activity`, `/health` and `/trend` have period buttons; leaderboards paginate with Prev/Next.',
  }).addFields(
    { name: '📊 Overview', value: '`/activity` — server overview\n`/health` — health score, grade + tips\n`/trend` — daily trend, spikes, forecast\n`/heatmap` — peak hour + busiest weekday\n`/engagement` — reactions/message, per-member ratios\n`/segments` — power / regular / casual / silent', inline: false },
    { name: '👥 People', value: '`/top` — most active members\n`/member @user` — one member\'s stats\n`/streaks` — active-day streaks\n`/voice_top` — voice leaderboard\n`/reactions_top` — reactions + top emojis\n`/retention` — new joiners who posted', inline: false },
    { name: '📺 Channels', value: '`/channels` — most active channels\n`/dead_channels` — quiet channels to revive or archive', inline: false },
    { name: '🔒 Mod only', value: '`/activity_scan` — backfill from channel history (run first)\n`/activity_report` — post a summary embed\n`/activity_export` — daily CSV download\n`/inactive` — members who posted nothing\n`/dashboard_export` — JSON bundle for the web dashboard', inline: false },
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
  new SlashCommandBuilder().setName('help').setDescription('All Activity Analyzer commands, grouped'),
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
].map((c) => c.toJSON());

const client = new Client({
  intents: [
    GatewayIntentBits.Guilds,
    GatewayIntentBits.GuildMessages,
    GatewayIntentBits.MessageContent,
    GatewayIntentBits.GuildMembers,
    GatewayIntentBits.GuildVoiceStates,
    GatewayIntentBits.GuildMessageReactions,
  ],
});

client.once('ready', async () => {
  console.log(`Logged in as ${client.user.tag} - Activity Analyzer Bot (JS) v3 ready`);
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

client.on('guildMemberAdd', (member) => {
  store.logMemberEvent(member.guild.id, member.id, String(member.user), 'join');
});
client.on('guildMemberRemove', (member) => {
  store.logMemberEvent(member.guild.id, member.id, String(member.user), 'leave');
});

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
      if (parts[0] === 'period') {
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
