/**
 * Discord Server Activity Analyzer Bot - JS version (discord.js v14)
 * Mirrors bot.py exactly: same 8 slash commands, same tracking, same SQLite data.
 *
 * Commands:
 *  /activity [days] - overview embed
 *  /top [days] [limit] - most active members
 *  /channels [days] - most active channels
 *  /heatmap [days] - peak hour + busiest weekday, text chart
 *  /member [user] [days] - one member's activity
 *  /activity_scan [limit] - mod only, backfill from channel history
 *  /activity_report [days] [channel] - mod only, post a summary embed
 *  /activity_export [days] - mod only, daily CSV as a file
 *
 * Setup: see README.md in this folder. Needs Message Content + Server
 * Members + Voice States intents, and a token in .env. Never share it.
 */
const { AttachmentBuilder, Client, EmbedBuilder, GatewayIntentBits, PermissionFlagsBits, REST, Routes, SlashCommandBuilder } = require('discord.js');
const config = require('./config');
const { ActivityStore } = require('./activity');

const TOKEN = config.DISCORD_TOKEN;
const GUILD_ID = config.GUILD_ID;
const VALID_DAYS = [7, 14, 30, 90];

const store = new ActivityStore(config.DB_PATH);

function snapDays(value) {
  const v = Math.max(1, value || config.DEFAULT_DAYS);
  return VALID_DAYS.reduce((best, d) => (Math.abs(d - v) < Math.abs(best - v) ? d : best));
}

function bar(count, peak, width = 12) {
  if (peak <= 0) return '░'.repeat(width);
  const filled = count ? Math.max(1, Math.round((count / peak) * width)) : 0;
  return '█'.repeat(filled) + '░'.repeat(width - filled);
}

function deltaText(delta) {
  if (delta === null || delta === undefined) return 'no previous period to compare';
  return `${delta >= 0 ? '▲' : '▼'} ${Math.abs(delta)}% vs previous period`;
}

function fmt(n) { return Number(n).toLocaleString('en-US'); }

const commands = [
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
  console.log(`Logged in as ${client.user.tag} - Activity Analyzer Bot (JS) v1 ready`);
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

client.on('interactionCreate', async (interaction) => {
  if (!interaction.isChatInputCommand()) return;
  const guildId = String(interaction.guildId);
  const days = snapDays(interaction.options.getInteger('days') ?? config.DEFAULT_DAYS);

  try {
    if (interaction.commandName === 'activity') {
      const d = store.getOverview(guildId, days);
      const embed = new EmbedBuilder()
        .setTitle(`📊 Server activity — last ${days} days`)
        .setColor(0x5865f2)
        .addFields(
          { name: '💬 Messages', value: `**${fmt(d.messages)}**\n${deltaText(d.messagesDeltaPct)}`, inline: true },
          { name: '👥 Active members', value: `**${fmt(d.activeMembers)}**`, inline: true },
          { name: '🎙️ Voice minutes', value: `**${fmt(d.voiceMinutes)}**`, inline: true },
          { name: '❤️ Reactions', value: `**${fmt(d.reactions)}**`, inline: true },
          { name: '📈 Joins / Leaves', value: `**+${d.joins} / −${d.leaves}**\nNet: **${d.netGrowth >= 0 ? '+' : ''}${d.netGrowth}**`, inline: true },
          { name: '🏆 Top channel', value: d.topChannel[0] ? `#${d.topChannel[0]} (${fmt(d.topChannel[1])} msgs)` : 'No data yet', inline: true },
          { name: '🥇 Top member', value: d.topMember[0] ? `${d.topMember[0]} (${fmt(d.topMember[1])} msgs)` : 'No data yet', inline: true },
        )
        .setFooter({ text: 'Tracked live by the Activity Analyzer Bot. Use /top, /channels or /heatmap for detail.' });
      await interaction.reply({ embeds: [embed] });
    } else if (interaction.commandName === 'top') {
      const limit = Math.max(1, Math.min(interaction.options.getInteger('limit') ?? 10, 20));
      const rows = store.getTopMembers(guildId, days, limit);
      if (!rows.length) {
        await interaction.reply({ content: `No messages tracked in the last ${days} days yet. The bot only counts messages sent after it joins — run /activity_scan to backfill recent history.`, ephemeral: true });
        return;
      }
      const medals = ['🥇', '🥈', '🥉'];
      const lines = [`**🏆 Top ${rows.length} members — last ${days} days**\n`];
      rows.forEach((r, i) => lines.push(`${medals[i] || `${i + 1}.`} **${r.username}** — ${fmt(r.messages)} msgs (${r.sharePct}%)`));
      await interaction.reply(lines.join('\n').slice(0, 2000));
    } else if (interaction.commandName === 'channels') {
      const rows = store.getTopChannels(guildId, days, 10);
      if (!rows.length) {
        await interaction.reply({ content: 'No channel activity tracked yet. Run /activity_scan to backfill.', ephemeral: true });
        return;
      }
      const lines = [`**📺 Top channels — last ${days} days**\n`];
      rows.forEach((r, i) => lines.push(`${i + 1}. **#${r.channelName}** — ${fmt(r.messages)} msgs (${r.sharePct}%)`));
      await interaction.reply(lines.join('\n').slice(0, 2000));
    } else if (interaction.commandName === 'heatmap') {
      const d = store.getHeatmap(guildId, days);
      if (!d.total) {
        await interaction.reply({ content: 'No activity tracked yet. Run /activity_scan to backfill.', ephemeral: true });
        return;
      }
      const peak = Math.max(...Object.values(d.hours));
      const lines = [`**🕐 Activity by hour (UTC) — last ${days} days, ${fmt(d.total)} msgs**\n`, '```'];
      for (let h = 0; h < 24; h++) lines.push(`${String(h).padStart(2, '0')}:00 ${bar(d.hours[h], peak)} ${fmt(d.hours[h])}`);
      lines.push('```');
      const bestDay = Object.entries(d.weekdays).sort((a, b) => b[1] - a[1])[0];
      lines.push(`Peak hour: **${String(d.peakHour).padStart(2, '0')}:00 UTC** (${fmt(d.peakHourCount)} msgs)`);
      lines.push(`Busiest day: **${bestDay[0]}** (${fmt(bestDay[1])} msgs)`);
      await interaction.reply(lines.join('\n').slice(0, 2000));
    } else if (interaction.commandName === 'member') {
      const user = interaction.options.getUser('user');
      const d = store.getMemberStats(guildId, user.id, days);
      const embed = new EmbedBuilder()
        .setTitle(`👤 ${user.username} — last ${days} days`)
        .setColor(0x57f287)
        .addFields(
          { name: '💬 Messages', value: `**${fmt(d.messages)}**`, inline: true },
          { name: 'Rank', value: d.rank ? `**#${d.rank}** of ${d.totalRanked}` : 'Not ranked yet', inline: true },
          { name: '🎙️ Voice', value: `**${fmt(d.voiceMinutes)} min**`, inline: true },
          { name: '❤️ Reactions given', value: `**${fmt(d.reactionsGiven)}**`, inline: true },
          { name: 'Favourite channel', value: d.favouriteChannel[0] ? `#${d.favouriteChannel[0]} (${fmt(d.favouriteChannel[1])} msgs)` : '—', inline: true },
        );
      await interaction.reply({ embeds: [embed] });
    } else if (interaction.commandName === 'activity_scan') {
      if (!interaction.memberPermissions?.has(PermissionFlagsBits.ManageMessages)) {
        await interaction.reply({ content: 'You need Manage Messages to use this.', ephemeral: true });
        return;
      }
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
      await interaction.followUp({ content: `Scanned recent history and logged ${fmt(count)} messages. Try /activity now.`, ephemeral: true });
    } else if (interaction.commandName === 'activity_report') {
      if (!interaction.memberPermissions?.has(PermissionFlagsBits.ManageMessages)) {
        await interaction.reply({ content: 'You need Manage Messages to use this.', ephemeral: true });
        return;
      }
      const d = store.getOverview(guildId, days);
      let target = interaction.options.getChannel('channel');
      if (!target && config.REPORT_CHANNEL_ID) target = interaction.guild.channels.cache.get(config.REPORT_CHANNEL_ID);
      if (!target) target = interaction.guild.channels.cache.find((c) => c.name === config.REPORT_CHANNEL_NAME);
      target = target || interaction.channel;
      const embed = new EmbedBuilder()
        .setTitle(`📊 Server activity report — last ${days} days`)
        .setColor(0x5865f2)
        .addFields(
          { name: 'Messages', value: `${fmt(d.messages)}`, inline: true },
          { name: 'Active members', value: `${fmt(d.activeMembers)}`, inline: true },
          { name: 'Voice minutes', value: `${fmt(d.voiceMinutes)}`, inline: true },
          { name: 'Net growth', value: `${d.netGrowth >= 0 ? '+' : ''}${d.netGrowth} (${d.joins} joins, ${d.leaves} leaves)`, inline: true },
        );
      await target.send({ embeds: [embed] });
      await interaction.reply({ content: `Report posted to #${target.name}.`, ephemeral: true });
    } else if (interaction.commandName === 'activity_export') {
      if (!interaction.memberPermissions?.has(PermissionFlagsBits.ManageMessages)) {
        await interaction.reply({ content: 'You need Manage Messages to use this.', ephemeral: true });
        return;
      }
      const rows = store.exportRows(guildId, days);
      const csv = ['day,messages,active_members', ...rows.map((r) => `${r.day},${r.messages},${r.active_members}`)].join('\n');
      const file = new AttachmentBuilder(Buffer.from(csv, 'utf-8'), { name: `activity-${days}d.csv` });
      await interaction.reply({ content: `Daily activity for the last ${days} days (${rows.length} days):`, files: [file], ephemeral: true });
    }
  } catch (e) {
    console.error(e);
    if (!interaction.replied && !interaction.deferred) {
      await interaction.reply({ content: 'Something went wrong running that command.', ephemeral: true });
    }
  }
});

if (!TOKEN) {
  console.error('Missing DISCORD_TOKEN in .env - see README.md');
  process.exit(1);
}
client.login(TOKEN);
