"""
Universal Bot - v5 (welcome/goodbye + leveling + community)
One bot for any server: Activity Analytics + Moderation + AutoMod +
Anti-Nuke + Welcome/Goodbye + Leveling + Utility + Polls/Suggestions/
AFK/Reminders + Fun. (Repo name stays discord-server-activity-
analyzer-bot; the bot itself is now the Universal Bot.)

It tracks (in local SQLite, server_activity.db):
- every message: who, which channel, when
- reactions, voice time, joins / leaves

UI v3: every reply is a designed embed (shared author / footer /
timestamp / colour system, progress bars, medal badges, sparklines).
/activity, /health and /trend have 7/14/30/90-day period buttons that
re-render in place. List commands (/top, /channels, /streaks,
/voice_top, /reactions_top, /dead_channels) are paginated ranked
embeds with Prev/Next buttons. /help lists every command, grouped.

Commands (62): the 20 activity/UI commands below, moderation
(/warn /warnings /clear_warnings /kick /ban /unban /timeout
/untimeout /purge /slowmode /lock /unlock /modlog + AutoMod),
anti-nuke (/antinuke_status /antinuke_whitelist_add
/antinuke_whitelist_remove /antinuke_whitelist /lockdown
/unlockdown /antinuke_test; alert-only by default), welcome/goodbye
(/set_welcome /set_goodbye /welcome_test /goodbye_test /autorole
/welcome_config /set_levelup), leveling (/rank /levels_top),
utility (/ping /serverinfo /userinfo /avatar /botinfo), community
(/poll /suggest /set_suggestions /afk /remind) and fun
(/eightball /coinflip /roll).
- /help - grouped command list
- /activity [days] - overview, with period buttons
- /top [days] [limit] - most active members, paginated
- /channels [days] - most active channels, paginated
- /heatmap [days] - peak hour + busiest weekday, bar chart embed
- /member [user] [days] - one member's activity
- /activity_scan [limit] - mod only: backfill from recent channel history
- /activity_report [days] - mod only: post a summary embed to a channel
- /activity_export [days] - mod only: daily CSV export as a file
- /health [days] - server health score 0-100 with grade + tips, period buttons
- /trend [days] - daily sparkline, spikes, 7-day forecast, period buttons
- /streaks [days] - longest / current active-day streaks, paginated
- /engagement [days] - reactions per message, per-member ratios
- /voice_top [days] - voice leaderboard, paginated
- /reactions_top [days] - reactions leaderboard + top emojis, paginated
- /dead_channels [days] - zero / low-activity channels, paginated
- /inactive [days] - mod only: members with no messages in period
- /retention [days] - new joiners who posted, time to first post
- /segments [days] - power / regular / casual / silent members
- /dashboard_export [days] - mod only: JSON bundle for the web dashboard

Setup: see README.md. Needs Message Content + Server Members +
Voice States intents, a token in .env, and for moderation/anti-nuke/
autorole the bot role needs View Audit Log, Ban/Kick Members,
Moderate Members, Manage Messages, Manage Channels and Manage Roles
(above the autorole/moderated roles). Welcome/goodbye need the
Server Members intent (already required above).
Never share the token or paste it in chat.
"""
import asyncio
import csv
import io
import json
import math
from datetime import datetime, timedelta, timezone
import time

import discord
from discord import app_commands
from discord.ext import commands

import config
from activity import ActivityStore
from antinuke import DEFAULT_THRESHOLDS, AntiNukeStore
from moderation import ModerationStore, check_message, escalation_for
from universal import (UniversalStore, coinflip, create_poll, eightball,
                       poll_results, roll_dice, vote_poll)
from welcome import (GuildSettingsStore, build_goodbye_embed_data,
                     build_welcome_embed_data, format_duration,
                     is_valid_color, parse_color)

TOKEN = config.DISCORD_TOKEN
GUILD_ID = config.GUILD_ID

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.voice_states = True
intents.reactions = True
intents.moderation = True  # audit-log / ban events for anti-nuke
intents.guilds = True

bot = commands.Bot(command_prefix="!", intents=intents)
store = ActivityStore(config.DB_PATH)
mod_store = ModerationStore(config.DB_PATH)
nuke_store = AntiNukeStore(config.DB_PATH)
settings_store = GuildSettingsStore(config.DB_PATH)
universal_store = UniversalStore(config.DB_PATH)
BOT_VERSION = "5.0.0"
COMMAND_COUNT = 62
START_TIME = time.time()
_reminder_task = None
# AutoMod spam tracking: (guild_id, user_id) -> [epoch seconds]
_recent_messages = {}

VALID_DAYS = (7, 14, 30, 90)
PAGE_SIZE = 10

# ---------- Embed design system (mirrored in js/bot.js) ----------

BLURPLE = discord.Colour.blurple()
GREEN = discord.Colour.green()
ORANGE = discord.Colour.orange()
RED = discord.Colour.red()
AUTHOR = "Universal Bot"
FOOTER_TAG = "Universal Bot • Tracked live in your server"


def _days(value: int) -> int:
    """Snap a requested period to the nearest supported value."""
    return min(VALID_DAYS, key=lambda d: abs(d - max(1, value)))


def _embed(title, description=None, days=None, colour=BLURPLE,
           page=None, total_pages=None, footer_extra=None):
    """Shared embed shell: author, footer, timestamp, colour."""
    embed = discord.Embed(
        title=title, description=description, colour=colour,
        timestamp=datetime.now(timezone.utc))
    embed.set_author(name=AUTHOR)
    parts = []
    if days is not None:
        parts.append(f"Last {days} days")
    if page is not None and total_pages is not None:
        parts.append(f"Page {page} of {total_pages}")
    if footer_extra:
        parts.append(footer_extra)
    parts.append(FOOTER_TAG)
    embed.set_footer(text=" • ".join(parts))
    return embed


def _empty(title, message, days=None):
    return _embed(title, message, days=days, colour=ORANGE)


def _bar(value, peak, width=10) -> str:
    if peak is None or peak <= 0:
        return "▱" * width
    filled = max(1, round(value / peak * width)) if value else 0
    filled = min(width, filled)
    return "▰" * filled + "▱" * (width - filled)


def _pct_bar(pct, width=10) -> str:
    if pct is None:
        return "▱" * width
    filled = min(width, max(0, round(pct / 100 * width)))
    return "▰" * filled + "▱" * (width - filled)


def _rank(i: int) -> str:
    """1-based rank badge: medals for the podium, #n after that."""
    return ("🥇", "🥈", "🥉")[i - 1] if i <= 3 else f"`#{i}`"


def _delta_text(delta):
    if delta is None:
        return "— no previous period"
    arrow = "▲" if delta >= 0 else "▼"
    return f"{arrow} {abs(delta)}% vs previous period"


def _sparkline(values) -> str:
    blocks = "▁▂▃▄▅▆▇█"
    if not values or max(values) == 0:
        return blocks[0] * len(values)
    peak = max(values)
    return "".join(blocks[min(7, int(v / peak * 7.999))] for v in values)


def _total_pages(count, per_page=PAGE_SIZE):
    return max(1, math.ceil(count / per_page))


def _page(rows, page, per_page=PAGE_SIZE):
    page = max(1, min(page, _total_pages(len(rows), per_page)))
    start = (page - 1) * per_page
    return rows[start:start + per_page], page


# ---------- Interactive views ----------

class _BaseView(discord.ui.View):
    def __init__(self, timeout=600):
        super().__init__(timeout=timeout)
        self.message = None

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


class PeriodView(_BaseView):
    """7/14/30/90-day buttons. The active period is primary + disabled;
    tapping another re-renders the same embed in place."""

    def __init__(self, command, builder, guild_id, days, total_members=None):
        super().__init__()
        self.command = command
        self.builder = builder
        self.guild_id = guild_id
        self.days = days
        self.total_members = total_members
        for d in VALID_DAYS:
            active = d == days
            button = discord.ui.Button(
                label=f"{d}d",
                style=discord.ButtonStyle.primary if active else discord.ButtonStyle.secondary,
                disabled=active,
                custom_id=f"period:{command}:{d}")
            button.callback = self._make_callback(d)
            self.add_item(button)

    def _make_callback(self, new_days):
        async def callback(interaction: discord.Interaction):
            total = (interaction.guild.member_count
                     if interaction.guild else self.total_members)
            view = PeriodView(self.command, self.builder,
                              self.guild_id, new_days, total)
            view.message = interaction.message
            await interaction.response.edit_message(
                embed=self.builder(self.guild_id, new_days, total), view=view)
        return callback


class RankedView(_BaseView):
    """Prev / Page x of y / Next pagination for ranked embeds.
    builder(page) -> embed. Buttons disable at the bounds."""

    def __init__(self, builder, page, total_pages):
        super().__init__()
        self.builder = builder
        self.page = page
        self.total_pages = total_pages
        prev_btn = discord.ui.Button(
            label="◀ Prev", style=discord.ButtonStyle.secondary,
            disabled=page <= 1, custom_id="page:prev")
        prev_btn.callback = self._make_callback(page - 1)
        self.add_item(prev_btn)
        self.add_item(discord.ui.Button(
            label=f"Page {page} of {total_pages}",
            style=discord.ButtonStyle.secondary, disabled=True,
            custom_id="page:current"))
        next_btn = discord.ui.Button(
            label="Next ▶", style=discord.ButtonStyle.secondary,
            disabled=page >= total_pages, custom_id="page:next")
        next_btn.callback = self._make_callback(page + 1)
        self.add_item(next_btn)

    def _make_callback(self, new_page):
        async def callback(interaction: discord.Interaction):
            new_page_clamped = max(1, min(new_page, self.total_pages))
            view = RankedView(self.builder, new_page_clamped, self.total_pages)
            view.message = interaction.message
            await interaction.response.edit_message(
                embed=self.builder(new_page_clamped), view=view)
        return callback


async def _send_paged(interaction, builder, total_rows):
    """Send page 1 of a ranked embed, with pagination if needed."""
    total_pages = _total_pages(total_rows)
    if total_pages <= 1:
        await interaction.response.send_message(embed=builder(1))
        return
    view = RankedView(builder, 1, total_pages)
    await interaction.response.send_message(embed=builder(1), view=view)
    view.message = await interaction.original_response()


async def _send_period(interaction, command, builder, guild_id, days, total_members):
    view = PeriodView(command, builder, guild_id, days, total_members)
    await interaction.response.send_message(
        embed=builder(guild_id, days, total_members), view=view)
    view.message = await interaction.original_response()


async def _require_mod(interaction) -> bool:
    if interaction.user.guild_permissions.manage_messages:
        return True
    await interaction.response.send_message(
        embed=_empty("🔒 Mods only",
                     "You need the **Manage Messages** permission to use this command."),
        ephemeral=True)
    return False


# ---------- Embed builders (shared by commands + period buttons) ----------

def _activity_embed(guild_id, days, total_members=None):
    data = store.get_overview(str(guild_id), days)
    daily_values = [data["daily"][k] for k in sorted(data["daily"])]
    description = (f"`{_sparkline(daily_values)}`\n"
                   f"{_delta_text(data['messages_delta_pct'])}"
                   if daily_values else "No activity tracked yet — run `/activity_scan` to backfill.")
    embed = _embed("📊 Server activity", description, days=days)
    embed.add_field(name="💬 Messages", value=f"**{data['messages']:,}**", inline=True)
    embed.add_field(name="👥 Active members", value=f"**{data['active_members']:,}**", inline=True)
    embed.add_field(name="🎙️ Voice minutes", value=f"**{data['voice_minutes']:,}**", inline=True)
    embed.add_field(name="❤️ Reactions", value=f"**{data['reactions']:,}**", inline=True)
    embed.add_field(
        name="📈 Growth",
        value=f"**{data['net_growth']:+d}** net\n+{data['joins']} joins · −{data['leaves']} leaves",
        inline=True)
    top_ch, top_ch_n = data["top_channel"]
    top_m, top_m_n = data["top_member"]
    embed.add_field(
        name="🏆 Top channel",
        value=f"**#{top_ch}**\n{top_ch_n:,} msgs" if top_ch else "No data yet",
        inline=True)
    embed.add_field(
        name="🥇 Top member",
        value=f"**{top_m}**\n{top_m_n:,} msgs" if top_m else "No data yet",
        inline=True)
    embed.add_field(name="🔎 Dig deeper", value="`/top` · `/channels` · `/heatmap` · `/health` · `/trend`",
                    inline=True)
    return embed


def _health_embed(guild_id, days, total_members=None):
    data = store.get_health(str(guild_id), days, total_members)
    colour = GREEN if data["score"] >= 70 else ORANGE if data["score"] >= 40 else RED
    description = (f"**{data['score']}/100 — Grade {data['grade']}**\n"
                   f"`{_pct_bar(data['score'], width=20)}`\n"
                   f"{data['messages_per_day']} msgs/day"
                   + (f" · {data['active_ratio_pct']}% of members active"
                      if data["active_ratio_pct"] is not None else ""))
    embed = _embed("🩺 Server health", description, days=days, colour=colour)
    labels = {"activity": "💬 Activity volume", "active_ratio": "👥 Active ratio",
              "growth": "📈 Growth", "diversity": "📺 Channel diversity",
              "engagement": "❤️ Engagement"}
    for key, label in labels.items():
        pts = data["components"][key]
        embed.add_field(name=label, value=f"`{_bar(pts, 20)}` **{pts}**/20", inline=False)
    if data["tips"]:
        embed.add_field(name="💡 Improve it",
                        value="\n".join(f"• {t}" for t in data["tips"])[:1000],
                        inline=False)
    return embed


def _trend_embed(guild_id, days, total_members=None):
    data = store.get_trend(str(guild_id), days)
    values = [d["messages"] for d in data["daily"]]
    colour = GREEN if data["slope_per_day"] > 0 else RED if data["slope_per_day"] < 0 else BLURPLE
    embed = _embed("📈 Activity trend", f"`{_sparkline(values)}`", days=days, colour=colour)
    embed.add_field(name="📊 Average", value=f"**{data['mean_per_day']}** msgs/day\n{_delta_text(data['messages_delta_pct'])}", inline=True)
    embed.add_field(name="🔺 Peak day", value=f"**{data['peak_day']['day']}**\n{data['peak_day']['messages']:,} msgs", inline=True)
    embed.add_field(name="🔻 Quietest day", value=f"**{data['quietest_day']['day']}**\n{data['quietest_day']['messages']:,} msgs", inline=True)
    embed.add_field(name="🧭 Direction", value=f"**{data['slope_per_day']:+.2f}** msgs/day", inline=True)
    embed.add_field(name="🔮 Forecast", value=f"**~{data['forecast_next_7_days']:,}** msgs\nnext 7 days", inline=True)
    if data["spikes"]:
        embed.add_field(
            name="🔥 Spike days",
            value=", ".join(f"{s['day']} ({s['messages']:,})" for s in data["spikes"][:5]),
            inline=False)
    return embed


def _help_embed():
    embed = _embed(
        "📖 Universal Bot — help",
        "**62 commands, one bot for any server.** Activity commands take "
        "an optional `days` (7, 14, 30 or 90; default 30). "
        "`/activity`, `/health` and `/trend` have period buttons; "
        "leaderboards paginate with Prev/Next.")
    embed.add_field(name="📊 Overview", value=(
        "`/activity` — server overview\n"
        "`/health` — health score, grade + tips\n"
        "`/trend` — daily trend, spikes, forecast\n"
        "`/heatmap` — peak hour + busiest weekday\n"
        "`/engagement` — reactions/message, per-member ratios\n"
        "`/segments` — power / regular / casual / silent"), inline=False)
    embed.add_field(name="👥 People", value=(
        "`/top` — most active members\n"
        "`/member @user` — one member's stats\n"
        "`/streaks` — active-day streaks\n"
        "`/voice_top` — voice leaderboard\n"
        "`/reactions_top` — reactions + top emojis\n"
        "`/retention` — new joiners who posted"), inline=False)
    embed.add_field(name="📺 Channels", value=(
        "`/channels` — most active channels\n"
        "`/dead_channels` — quiet channels to revive or archive"), inline=False)
    embed.add_field(name="🔒 Mod only", value=(
        "`/activity_scan` — backfill from channel history (run first)\n"
        "`/activity_report` — post a summary embed\n"
        "`/activity_export` — daily CSV download\n"
        "`/inactive` — members who posted nothing\n"
        "`/dashboard_export` — JSON bundle for the web dashboard"), inline=False)
    embed.add_field(name="🛡️ Moderation", value=(
        "`/warn` · `/warnings` · `/clear_warnings` — warning system\n"
        "`/kick` · `/ban` · `/unban` — remove members\n"
        "`/timeout` · `/untimeout` — timeouts\n"
        "`/purge` · `/slowmode` · `/lock` · `/unlock` — channel control\n"
        "`/modlog` — recent mod actions\n"
        "AutoMod deletes spam/invites/mention spam/caps automatically"), inline=False)
    embed.add_field(name="🚨 Anti-nuke", value=(
        "`/antinuke_status` — mode, thresholds, recent events\n"
        "`/antinuke_whitelist_add` · `/antinuke_whitelist_remove` · `/antinuke_whitelist`\n"
        "`/lockdown` · `/unlockdown` — lock/unlock all channels (admin)\n"
        "`/antinuke_test` — simulate thresholds, harms nobody\n"
        "Default mode is **alert only** — nobody is auto-banned"), inline=False)
    embed.add_field(name="👋 Welcome & goodbye", value=(
        "Welcome/goodbye embeds post automatically on join/leave\n"
        "`/set_welcome` · `/set_goodbye` — channel, message, colour (Manage Server)\n"
        "`/welcome_test` · `/goodbye_test` — preview the embed\n"
        "`/autorole` — role given to new members · `/welcome_config` — current setup\n"
        "Placeholders: `{user}` `{username}` `{server}` `{member_count}`"), inline=False)
    embed.add_field(name="⭐ Leveling", value=(
        "`/rank [@user]` — level, XP, progress bar, rank #\n"
        "`/levels_top` — XP leaderboard\n"
        "`/set_levelup` — where level-up embeds post (Manage Server)\n"
        "15–25 XP per message, 60s cooldown"), inline=False)
    embed.add_field(name="🧰 Utility", value=(
        "`/ping` · `/serverinfo` · `/userinfo [@user]` · `/avatar [@user]` · `/botinfo`"),
        inline=False)
    embed.add_field(name="🗳️ Community", value=(
        "`/poll <question> [options]` — vote with buttons, one vote each\n"
        "`/suggest <text>` — suggestion embed with 👍/👎 · `/set_suggestions` (Manage Server)\n"
        "`/afk [reason]` — toggle AFK; mentioning you shows your reason\n"
        "`/remind <minutes> <text>` — reminder ping when due"), inline=False)
    embed.add_field(name="🎲 Fun", value=(
        "`/eightball <question>` · `/coinflip` · `/roll [2d6]`"), inline=False)
    return embed


# ---------- Events: tracking ----------

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} - Universal Bot v{BOT_VERSION} ready")
    global _reminder_task
    if _reminder_task is None or _reminder_task.done():
        _reminder_task = asyncio.create_task(_reminder_loop())
    try:
        if GUILD_ID:
            guild = discord.Object(id=int(GUILD_ID))
            bot.tree.copy_global_to(guild=guild)
            await bot.tree.sync(guild=guild)
        else:
            await bot.tree.sync()
        print("Slash commands synced")
    except Exception as e:
        print(f"Sync failed: {e}")


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot or not message.guild:
        return
    store.log_message(
        guild_id=message.guild.id,
        channel_id=message.channel.id,
        channel_name=getattr(message.channel, "name", str(message.channel)),
        user_id=message.author.id,
        username=str(message.author),
        ts=message.created_at.isoformat(),
        has_attachment=bool(message.attachments),
    )
    # AutoMod runs after tracking and can never break it.
    automod_violation = False
    try:
        automod_violation = await _run_automod(message)
    except Exception as e:
        print(f"AutoMod error (tracking unaffected): {e}")
    # AFK + XP leveling also run after tracking, fully guarded.
    try:
        await _handle_message_universal(message, automod_violation)
    except Exception as e:
        print(f"Universal message handler error (tracking unaffected): {e}")
    await bot.process_commands(message)


@bot.event
async def on_reaction_add(reaction, user):
    if user.bot or not reaction.message.guild:
        return
    store.log_reaction(
        guild_id=reaction.message.guild.id,
        channel_id=reaction.message.channel.id,
        user_id=user.id,
        username=str(user),
        emoji=str(reaction.emoji),
        ts=reaction.message.created_at.isoformat(),
    )


@bot.event
async def on_voice_state_update(member, before, after):
    if member.bot or not member.guild:
        return
    if before.channel is None and after.channel is not None:
        store.log_voice_join(member.guild.id, after.channel.id,
                             after.channel.name, member.id, str(member))
    elif before.channel is not None and after.channel is None:
        store.log_voice_leave(member.guild.id, member.id)
    elif (before.channel is not None and after.channel is not None
          and before.channel.id != after.channel.id):
        store.log_voice_leave(member.guild.id, member.id)
        store.log_voice_join(member.guild.id, after.channel.id,
                             after.channel.name, member.id, str(member))


@bot.event
async def on_member_join(member):
    if member.guild:
        store.log_member_event(member.guild.id, member.id, str(member), "join")
        try:
            await _send_welcome(member)
        except Exception as e:
            print(f"Welcome error: {e}")


@bot.event
async def on_member_remove(member):
    if member.guild:
        store.log_member_event(member.guild.id, member.id, str(member), "leave")
        # Kick detection is best-effort: Discord has no kick event, so we
        # check the audit log. A voluntary leave has no kick entry; if
        # the actor is unknown we alert only and punish nobody.
        try:
            await _send_goodbye(member)
        except Exception as e:
            print(f"Goodbye error: {e}")
        try:
            actor = await _audit_actor(member.guild, discord.AuditLogAction.kick, member.id)
            if actor is not None and not (bot.user and actor.id == bot.user.id):
                await _handle_antinuke(member.guild, "kick", member.id, str(member), actor)
        except Exception as e:
            print(f"Kick detection error: {e}")


# ---------- Slash commands ----------

@bot.tree.command(name="help", description="All 62 Universal Bot commands, grouped")
async def help_cmd(interaction: discord.Interaction):
    await interaction.response.send_message(embed=_help_embed())


@bot.tree.command(name="activity", description="Server activity overview for the last 7, 14, 30 or 90 days")
@app_commands.describe(days="Period in days (7, 14, 30 or 90)")
async def activity(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    total = interaction.guild.member_count if interaction.guild else None
    await _send_period(interaction, "activity", _activity_embed,
                       str(interaction.guild_id), days, total)


@bot.tree.command(name="top", description="Most active members in the last 7, 14, 30 or 90 days")
@app_commands.describe(days="Period in days", limit="How many members to show (max 20)")
async def top(interaction: discord.Interaction, days: int = 30, limit: int = 10):
    days = _days(days)
    limit = max(1, min(limit, 20))
    rows = store.get_top_members(str(interaction.guild_id), days, limit)
    if not rows:
        await interaction.response.send_message(
            embed=_empty("🏆 Top members",
                         "No messages tracked yet. The bot only counts messages sent "
                         "after it joins — a mod can run `/activity_scan` to backfill.",
                         days=days),
            ephemeral=True)
        return
    peak = rows[0]["messages"]

    def builder(page):
        page_rows, page = _page(rows, page)
        start = (page - 1) * PAGE_SIZE
        lines = [
            f"{_rank(start + i + 1)} **{r['username']}**\n"
            f"`{_bar(r['messages'], peak)}` {r['messages']:,} msgs · {r['share_pct']}%"
            for i, r in enumerate(page_rows)]
        return _embed("🏆 Top members", "\n".join(lines), days=days,
                      page=page, total_pages=_total_pages(len(rows)))

    await _send_paged(interaction, builder, len(rows))


@bot.tree.command(name="channels", description="Most active channels in the last 7, 14, 30 or 90 days")
@app_commands.describe(days="Period in days")
async def channels_cmd(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    rows = store.get_top_channels(str(interaction.guild_id), days, 30)
    if not rows:
        await interaction.response.send_message(
            embed=_empty("📺 Top channels",
                         "No channel activity tracked yet. A mod can run `/activity_scan` to backfill.",
                         days=days),
            ephemeral=True)
        return
    peak = rows[0]["messages"]

    def builder(page):
        page_rows, page = _page(rows, page)
        start = (page - 1) * PAGE_SIZE
        lines = [
            f"{_rank(start + i + 1)} **#{r['channel_name']}**\n"
            f"`{_bar(r['messages'], peak)}` {r['messages']:,} msgs · {r['share_pct']}%"
            for i, r in enumerate(page_rows)]
        return _embed("📺 Top channels", "\n".join(lines), days=days,
                      page=page, total_pages=_total_pages(len(rows)))

    await _send_paged(interaction, builder, len(rows))


@bot.tree.command(name="heatmap", description="When is the server most active? Peak hour and busiest weekday")
@app_commands.describe(days="Period in days")
async def heatmap(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    data = store.get_heatmap(str(interaction.guild_id), days)
    if not data["total"]:
        await interaction.response.send_message(
            embed=_empty("🕐 Activity heatmap",
                         "No activity tracked yet. A mod can run `/activity_scan` to backfill.",
                         days=days),
            ephemeral=True)
        return
    peak = max(data["hours"].values())
    # Two 12-hour columns so the chart stays compact on mobile.
    left = [f"{h:02d}:00 {_bar(data['hours'][h], peak, width=8)} {data['hours'][h]:,}"
            for h in range(12)]
    right = [f"{h:02d}:00 {_bar(data['hours'][h], peak, width=8)} {data['hours'][h]:,}"
             for h in range(12, 24)]
    chart = "\n".join(f"{l:<26}{r}" for l, r in zip(left, right))
    best_day = max(data["weekdays"], key=data["weekdays"].get)
    weekday_peak = max(data["weekdays"].values()) or 1
    weekday_lines = "\n".join(
        f"**{day}** `{_bar(count, weekday_peak, width=8)}` {count:,}"
        for day, count in data["weekdays"].items())
    embed = _embed("🕐 Activity heatmap",
                   f"```\n{chart}\n```", days=days)
    embed.add_field(name="🔺 Peak hour (UTC)",
                    value=f"**{data['peak_hour']:02d}:00** · {data['peak_hour_count']:,} msgs",
                    inline=True)
    embed.add_field(name="📅 Busiest day",
                    value=f"**{best_day}** · {data['weekdays'][best_day]:,} msgs",
                    inline=True)
    embed.add_field(name="💬 Total", value=f"**{data['total']:,}** msgs", inline=True)
    embed.add_field(name="By weekday", value=weekday_lines, inline=False)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="member", description="One member's activity: messages, voice, reactions, rank")
@app_commands.describe(user="Member to check", days="Period in days")
async def member_cmd(interaction: discord.Interaction, user: discord.Member, days: int = 30):
    days = _days(days)
    data = store.get_member_stats(str(interaction.guild_id), str(user.id), days)
    badge = _rank(data["rank"]) if data["rank"] and data["rank"] <= 3 else (
        f"#{data['rank']}" if data["rank"] else "unranked")
    embed = _embed(
        f"👤 {user.display_name}",
        f"Rank **{badge}** of {data['total_ranked']} ranked members",
        days=days, colour=GREEN if data["messages"] else ORANGE)
    if user.display_avatar:
        embed.set_thumbnail(url=user.display_avatar.url)
    embed.add_field(name="💬 Messages", value=f"**{data['messages']:,}**", inline=True)
    embed.add_field(name="🎙️ Voice", value=f"**{data['voice_minutes']:,}** min", inline=True)
    embed.add_field(name="❤️ Reactions given", value=f"**{data['reactions_given']:,}**", inline=True)
    fav, fav_n = data["favourite_channel"]
    embed.add_field(name="📺 Favourite channel",
                    value=f"**#{fav}** · {fav_n:,} msgs" if fav else "—", inline=True)
    embed.add_field(name="🏅 Rank", value=f"**{badge}** / {data['total_ranked']}", inline=True)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="activity_scan", description="Backfill activity from recent channel history (mod only)")
@app_commands.describe(limit="Messages per channel to scan (max 200)")
async def activity_scan(interaction: discord.Interaction, limit: int = 100):
    if not await _require_mod(interaction):
        return
    await interaction.response.defer(ephemeral=True)
    limit = max(1, min(limit, 200))
    count = 0
    for channel in interaction.guild.text_channels:
        try:
            async for msg in channel.history(limit=limit):
                if msg.author.bot:
                    continue
                store.log_message(interaction.guild_id, channel.id, channel.name,
                                  msg.author.id, str(msg.author),
                                  ts=msg.created_at.isoformat(),
                                  has_attachment=bool(msg.attachments))
                count += 1
        except discord.Forbidden:
            continue
    embed = _embed("✅ Backfill complete",
                   f"Logged **{count:,}** messages from recent channel history.\n"
                   "Try `/activity`, `/health` or `/top` now.",
                   colour=GREEN)
    await interaction.followup.send(embed=embed, ephemeral=True)


@bot.tree.command(name="activity_report", description="Post a server activity summary to a channel (mod only)")
@app_commands.describe(days="Period in days", channel="Channel to post in (optional)")
async def activity_report(interaction: discord.Interaction, days: int = 30,
                          channel: discord.TextChannel | None = None):
    if not await _require_mod(interaction):
        return
    days = _days(days)
    if channel is not None:
        target = channel
    elif config.REPORT_CHANNEL_ID:
        target = interaction.guild.get_channel(int(config.REPORT_CHANNEL_ID))
    else:
        target = None
    target = target or discord.utils.get(interaction.guild.text_channels,
                                         name=config.REPORT_CHANNEL_NAME) or interaction.channel
    total = interaction.guild.member_count if interaction.guild else None
    report = _activity_embed(str(interaction.guild_id), days, total)
    report.title = "📊 Server activity report"
    await target.send(embed=report)
    await interaction.response.send_message(
        embed=_embed("✅ Report posted", f"Posted to **#{target.name}**.",
                     days=days, colour=GREEN),
        ephemeral=True)


@bot.tree.command(name="activity_export", description="Download a daily activity CSV for the last 7, 14, 30 or 90 days (mod only)")
@app_commands.describe(days="Period in days")
async def activity_export(interaction: discord.Interaction, days: int = 30):
    if not await _require_mod(interaction):
        return
    days = _days(days)
    rows = store.export_rows(str(interaction.guild_id), days)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=["day", "messages", "active_members"])
    writer.writeheader()
    writer.writerows(rows)
    file = discord.File(io.BytesIO(buf.getvalue().encode("utf-8")),
                        filename=f"activity-{days}d.csv")
    embed = _embed("⬇️ Activity export",
                   f"Daily activity for **{len(rows)} days** is attached as CSV.",
                   days=days, colour=GREEN)
    await interaction.response.send_message(embed=embed, file=file, ephemeral=True)


# ---------- Advanced commands ----------

@bot.tree.command(name="health", description="Server health score 0-100 with grade and tips")
@app_commands.describe(days="Period in days")
async def health(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    total = interaction.guild.member_count if interaction.guild else None
    await _send_period(interaction, "health", _health_embed,
                       str(interaction.guild_id), days, total)


@bot.tree.command(name="trend", description="Daily activity trend, spikes and 7-day forecast")
@app_commands.describe(days="Period in days")
async def trend(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    total = interaction.guild.member_count if interaction.guild else None
    await _send_period(interaction, "trend", _trend_embed,
                       str(interaction.guild_id), days, total)


@bot.tree.command(name="streaks", description="Longest and current active-day streaks")
@app_commands.describe(days="Period in days", limit="How many members to show (max 20)")
async def streaks(interaction: discord.Interaction, days: int = 30, limit: int = 10):
    days = _days(days)
    rows = store.get_streaks(str(interaction.guild_id), days, max(1, min(limit, 20)))
    if not rows:
        await interaction.response.send_message(
            embed=_empty("🔥 Activity streaks",
                         "No streaks yet. A mod can run `/activity_scan` to backfill.",
                         days=days),
            ephemeral=True)
        return
    peak = rows[0]["longest_streak"]

    def builder(page):
        page_rows, page = _page(rows, page)
        start = (page - 1) * PAGE_SIZE
        lines = [
            f"{_rank(start + i + 1)} **{r['username']}**\n"
            f"`{_bar(r['longest_streak'], peak)}` longest **{r['longest_streak']}d** · "
            f"current **{r['current_streak']}d** · active {r['active_days']}d"
            for i, r in enumerate(page_rows)]
        return _embed("🔥 Activity streaks", "\n".join(lines), days=days,
                      colour=ORANGE, page=page, total_pages=_total_pages(len(rows)))

    await _send_paged(interaction, builder, len(rows))


@bot.tree.command(name="engagement", description="Engagement ratios and most engaging channels")
@app_commands.describe(days="Period in days")
async def engagement(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    total = interaction.guild.member_count if interaction.guild else None
    data = store.get_engagement(str(interaction.guild_id), days, total)
    embed = _embed("💡 Engagement", days=days)
    embed.add_field(name="❤️ Reactions / message",
                    value=f"**{data['reactions_per_message']}**", inline=True)
    embed.add_field(name="💬 Msgs / active member",
                    value=f"**{data['messages_per_active_member']}**", inline=True)
    embed.add_field(name="🎙️ Voice min / active member",
                    value=f"**{data['voice_minutes_per_active_member']}**", inline=True)
    if data["active_ratio_pct"] is not None:
        embed.add_field(
            name="👥 Active ratio",
            value=f"`{_pct_bar(data['active_ratio_pct'])}` **{data['active_ratio_pct']}%** of members",
            inline=False)
    if data["channels"]:
        peak = max(c["reactions_per_message"] for c in data["channels"]) or 1
        lines = [
            f"{_rank(i + 1)} **#{c['channel_name']}**\n"
            f"`{_bar(c['reactions_per_message'], peak)}` {c['reactions_per_message']} "
            f"({c['reactions']} reactions / {c['messages']} msgs)"
            for i, c in enumerate(data["channels"][:5])]
        embed.add_field(name="📺 Most engaging channels",
                        value="\n".join(lines), inline=False)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="voice_top", description="Voice activity leaderboard")
@app_commands.describe(days="Period in days")
async def voice_top(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    rows = store.get_voice_top(str(interaction.guild_id), days, 30)
    if not rows:
        await interaction.response.send_message(
            embed=_empty("🎙️ Voice leaderboard", "No voice activity tracked yet.", days=days),
            ephemeral=True)
        return
    peak = rows[0]["voice_minutes"]

    def builder(page):
        page_rows, page = _page(rows, page)
        start = (page - 1) * PAGE_SIZE
        lines = [
            f"{_rank(start + i + 1)} **{r['username']}**\n"
            f"`{_bar(r['voice_minutes'], peak)}` {r['voice_minutes']:,} min · {r['sessions']} sessions"
            for i, r in enumerate(page_rows)]
        return _embed("🎙️ Voice leaderboard", "\n".join(lines), days=days,
                      page=page, total_pages=_total_pages(len(rows)))

    await _send_paged(interaction, builder, len(rows))


@bot.tree.command(name="reactions_top", description="Reactions leaderboard and top emojis")
@app_commands.describe(days="Period in days")
async def reactions_top(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    data = store.get_reactions_top(str(interaction.guild_id), days, 30)
    rows = data["members"]
    if not rows:
        await interaction.response.send_message(
            embed=_empty("❤️ Reactions leaderboard", "No reactions tracked yet.", days=days),
            ephemeral=True)
        return
    peak = rows[0]["reactions"]

    def builder(page):
        page_rows, page = _page(rows, page)
        start = (page - 1) * PAGE_SIZE
        lines = [
            f"{_rank(start + i + 1)} **{r['username']}**\n"
            f"`{_bar(r['reactions'], peak)}` {r['reactions']:,} reactions given"
            for i, r in enumerate(page_rows)]
        embed = _embed("❤️ Reactions leaderboard", "\n".join(lines), days=days,
                       page=page, total_pages=_total_pages(len(rows)))
        if data["emojis"]:
            embed.add_field(
                name="✨ Top emojis",
                value="  ".join(f"{e['emoji']} ×{e['count']}" for e in data["emojis"][:10]),
                inline=False)
        return embed

    await _send_paged(interaction, builder, len(rows))


@bot.tree.command(name="dead_channels", description="Zero or low-activity channels to revive or remove")
@app_commands.describe(days="Period in days")
async def dead_channels(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    all_channels = [{"id": c.id, "name": c.name} for c in interaction.guild.text_channels] if interaction.guild else None
    rows = store.get_dead_channels(str(interaction.guild_id), days, all_channels)
    if not rows:
        await interaction.response.send_message(
            embed=_embed("✅ No dead channels",
                         "Every channel is active in this period. Nice.",
                         days=days, colour=GREEN))
        return

    def builder(page):
        page_rows, page = _page(rows, page)
        lines = [
            f"💀 **#{r['channel_name']}** — {r['messages']:,} msgs · {r['share_pct']}%"
            for r in page_rows]
        return _embed(
            f"💀 Dead / quiet channels ({len(rows)})",
            "\n".join(lines) + "\n\nRevive them with a topic, merge them, or archive them.",
            days=days, colour=RED, page=page, total_pages=_total_pages(len(rows)))

    await _send_paged(interaction, builder, len(rows))


@bot.tree.command(name="inactive", description="Members with no messages in the period (mod only)")
@app_commands.describe(days="Period in days")
async def inactive(interaction: discord.Interaction, days: int = 30):
    if not await _require_mod(interaction):
        return
    days = _days(days)
    await interaction.response.defer(ephemeral=True)
    members = [{"id": m.id, "username": str(m)} async for m in interaction.guild.fetch_members(limit=None) if not m.bot] \
        if interaction.guild else []
    data = store.get_inactive_members(str(interaction.guild_id), days, members, 20)
    colour = RED if data["inactive_pct"] >= 80 else ORANGE if data["inactive_pct"] >= 50 else GREEN
    embed = _embed(
        "😴 Inactive members",
        f"`{_pct_bar(data['inactive_pct'], width=20)}` **{data['inactive_pct']}%** posted nothing",
        days=days, colour=colour)
    embed.add_field(name="😴 Inactive", value=f"**{data['inactive_members']:,}**", inline=True)
    embed.add_field(name="👥 Active", value=f"**{data['active_members']:,}**", inline=True)
    embed.add_field(name="🧑‍🤝‍🧑 Total members", value=f"**{data['total_members']:,}**", inline=True)
    if data["sample"]:
        embed.add_field(name="Sample",
                        value=", ".join(m["username"] for m in data["sample"][:20])[:1000],
                        inline=False)
    await interaction.followup.send(embed=embed, ephemeral=True)


@bot.tree.command(name="retention", description="New joiners who posted, and time to first post")
@app_commands.describe(days="Period in days")
async def retention(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    data = store.get_retention(str(interaction.guild_id), days)
    if not data["joins"]:
        await interaction.response.send_message(
            embed=_empty("🌱 New member retention",
                         "No joins tracked in this period yet.", days=days),
            ephemeral=True)
        return
    pct = data["retention_pct"] or 0
    colour = GREEN if pct >= 50 else ORANGE if pct >= 25 else RED
    embed = _embed(
        "🌱 New member retention",
        f"`{_pct_bar(pct, width=20)}` **{pct}%** of new joiners posted",
        days=days, colour=colour)
    embed.add_field(name="🚪 Joined", value=f"**{data['joins']:,}**", inline=True)
    embed.add_field(name="💬 Posted at least once", value=f"**{data['retained']:,}**", inline=True)
    if data["median_hours_to_first_post"] is not None:
        embed.add_field(name="⏱️ Median time to first post",
                        value=f"**{data['median_hours_to_first_post']} hours**", inline=True)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="segments", description="Power, regular, casual and silent member segments")
@app_commands.describe(days="Period in days")
async def segments(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    total = interaction.guild.member_count if interaction.guild else None
    data = store.get_segments(str(interaction.guild_id), days, total)
    embed = _embed(
        "👥 Member segments",
        f"Active **{data['active']:,}** of **{data['total']:,}** members",
        days=days)
    rows = [
        ("⚡ Power", "100+ msgs", data["power"], data["power_pct"]),
        ("💬 Regular", "20–99 msgs", data["regular"], data["regular_pct"]),
        ("👋 Casual", "1–19 msgs", data["casual"], data["casual_pct"]),
    ]
    if data["silent"] is not None:
        rows.append(("😴 Silent", "0 msgs", data["silent"], data["silent_pct"]))
    for label, hint, count, pct in rows:
        embed.add_field(
            name=f"{label} ({hint})",
            value=f"`{_pct_bar(pct)}` **{count:,}** · {pct}%",
            inline=False)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="dashboard_export", description="Download a JSON bundle for the web dashboard (mod only)")
@app_commands.describe(days="Period in days")
async def dashboard_export(interaction: discord.Interaction, days: int = 30):
    if not await _require_mod(interaction):
        return
    days = _days(days)
    total = interaction.guild.member_count if interaction.guild else None
    bundle = store.get_dashboard_bundle(str(interaction.guild_id), days, total)
    payload = json.dumps(bundle, indent=2, default=str).encode("utf-8")
    file = discord.File(io.BytesIO(payload), filename=f"dashboard-bundle-{days}d.json")
    embed = _embed(
        "⬇️ Dashboard export",
        "JSON bundle attached — upload it to the web dashboard analyzer.\n"
        "Includes overview, daily, members, channels, heatmap, health, "
        "trend, segments, retention and streaks.",
        days=days, colour=GREEN)
    await interaction.response.send_message(embed=embed, file=file, ephemeral=True)



# ---------- AutoMod + anti-nuke event handling (v4) ----------

async def _run_automod(message):
    """Returns True if a violation was actioned (message removed)."""
    if not config.AUTOMOD_ENABLED or not message.guild:
        return False
    member = message.author
    perms = getattr(member, "guild_permissions", None)
    if perms is not None and (perms.administrator or perms.manage_messages):
        return False  # mods/admins are exempt from AutoMod
    now = time.time()
    key = (str(message.guild.id), str(member.id))
    recent = [t for t in _recent_messages.get(key, []) if now - t <= 10]
    recent.append(now)
    _recent_messages[key] = recent
    violations = check_message(
        message.content, recent,
        {"blocked_words": config.AUTOMOD_BLOCKED_WORDS})
    if not violations:
        return False
    kinds = ", ".join(v["kind"] for v in violations)
    try:
        await message.delete()
    except discord.HTTPException:
        pass
    count = mod_store.warn(str(message.guild.id), str(member.id), str(member),
                           str(bot.user.id) if bot.user else "automod",
                           "AutoMod", f"AutoMod: {kinds}")
    mod_store.log_action(str(message.guild.id), "automod", str(member.id),
                         str(member), "automod", "AutoMod",
                         f"{kinds} (warning #{count})")
    action = escalation_for(count)
    # AutoMod only ever auto-applies timeouts. Kick/ban are suggested to
    # mods in the log embed, never applied automatically.
    if action in ("timeout_10m", "timeout_60m") and hasattr(member, "timeout"):
        minutes = 10 if action == "timeout_10m" else 60
        try:
            await member.timeout(timedelta(minutes=minutes),
                                 reason=f"AutoMod escalation: {kinds}")
        except discord.HTTPException:
            pass
    embed = _embed(
        "🤖 AutoMod action",
        f"**{member}** — message removed ({kinds}).\n"
        f"Warning **#{count}** · escalation: `{action}`"
        + ("\n⚠️ Mods: review for kick/ban." if action in ("kick", "ban") else ""),
        colour=ORANGE, footer_extra="AutoMod")
    await _post_mod_log(message.guild, embed)
    try:
        notice = await message.channel.send(
            embed=_embed("🤖 Message removed",
                         f"{member.mention}, your message was removed by AutoMod ({kinds}). "
                         f"Warning #{count}.",
                         colour=ORANGE, footer_extra="AutoMod"))
        await notice.delete(delay=8)
    except discord.HTTPException:
        pass
    return True


async def _audit_actor(guild, action, target_id=None):
    """Best-effort actor lookup from the audit log. Returns a user or
    None. None means unknown actor: alert only, punish nobody."""
    try:
        async for entry in guild.audit_logs(limit=5, action=action):
            if target_id is None or str(getattr(entry.target, "id", "")) == str(target_id):
                return entry.user
    except (discord.HTTPException, discord.Forbidden):
        pass
    return None


async def _handle_antinuke(guild, kind, target_id="", target_name="",
                           actor=None):
    """Record + evaluate one destructive event. Alert by default;
    quarantine/ban only if ANTI_NUKE_ACTION explicitly says so, and
    never for the owner, whitelisted/trusted actors, or unknown actors."""
    if not config.ANTI_NUKE_ENABLED or guild is None:
        return
    try:
        actor_id = str(actor.id) if actor is not None else ""
        actor_name = str(actor) if actor is not None else "unknown"
        result = nuke_store.record_event(
            str(guild.id), actor_id or "unknown", kind,
            target_id=str(target_id), target_name=str(target_name),
            actor_name=actor_name,
            window_seconds=config.ANTI_NUKE_WINDOW_SECONDS,
            owner_id=str(guild.owner_id) if guild.owner_id else None,
            extra_trusted_ids=config.ANTI_NUKE_TRUSTED_IDS)
        if not result["triggered"]:
            return
        mode = config.ANTI_NUKE_ACTION
        action_taken = "Alert only (default safe mode)"
        member = guild.get_member(actor.id) if actor is not None else None
        if actor is None:
            action_taken = "Unknown actor — alert only, nobody punished"
        elif mode == "quarantine" and member is not None:
            try:
                roles = [r for r in member.roles if r.name != "@everyone"]
                if roles:
                    await member.remove_roles(*roles, reason="Anti-nuke quarantine")
                await member.timeout(timedelta(hours=1), reason="Anti-nuke quarantine")
                action_taken = "Quarantined: roles stripped + 1h timeout"
            except discord.HTTPException as e:
                action_taken = f"Quarantine failed: {e}"
        elif mode == "ban" and member is not None:
            try:
                await member.ban(reason="Anti-nuke trigger")
                action_taken = "Banned (ANTI_NUKE_ACTION=ban)"
            except discord.HTTPException as e:
                action_taken = f"Ban failed: {e}"
        embed = _embed(
            "🚨 ANTI-NUKE TRIGGERED",
            f"**{actor_name}** — {result['reason']}\n"
            f"Target: **{target_name or target_id or 'unknown'}**\n"
            f"Action: **{action_taken}**",
            colour=RED, footer_extra="Anti-nuke")
        mod_store.log_action(str(guild.id), f"antinuke_{kind}", actor_id,
                             actor_name, "antinuke", "Anti-nuke",
                             f"{result['reason']} · {action_taken}")
        channel = _mod_log_channel(guild)
        if channel is not None:
            await channel.send(embed=embed)
    except Exception as e:
        print(f"Anti-nuke handler error: {e}")


@bot.event
async def on_guild_channel_delete(channel):
    if channel.guild:
        actor = await _audit_actor(channel.guild, discord.AuditLogAction.channel_delete, channel.id)
        await _handle_antinuke(channel.guild, "channel_delete", channel.id,
                               getattr(channel, "name", ""), actor)


@bot.event
async def on_guild_channel_create(channel):
    if channel.guild:
        actor = await _audit_actor(channel.guild, discord.AuditLogAction.channel_create, channel.id)
        await _handle_antinuke(channel.guild, "channel_create", channel.id,
                               getattr(channel, "name", ""), actor)


@bot.event
async def on_guild_role_delete(role):
    actor = await _audit_actor(role.guild, discord.AuditLogAction.role_delete, role.id)
    await _handle_antinuke(role.guild, "role_delete", role.id, role.name, actor)


@bot.event
async def on_guild_role_create(role):
    actor = await _audit_actor(role.guild, discord.AuditLogAction.role_create, role.id)
    await _handle_antinuke(role.guild, "role_create", role.id, role.name, actor)


@bot.event
async def on_member_ban(guild, user):
    actor = await _audit_actor(guild, discord.AuditLogAction.ban, user.id)
    # Ignore bans done by this bot itself (e.g. /ban command) to avoid loops.
    if actor is not None and bot.user is not None and actor.id == bot.user.id:
        return
    await _handle_antinuke(guild, "ban", user.id, str(user), actor)


@bot.event
async def on_webhooks_update(channel):
    if channel.guild:
        actor = await _audit_actor(channel.guild, discord.AuditLogAction.webhook_create)
        await _handle_antinuke(channel.guild, "webhook_create", channel.id,
                               getattr(channel, "name", ""), actor)



# ---------- Moderation + anti-nuke (v4) ----------

async def _require_perm(interaction, perm_attr, label) -> bool:
    perms = interaction.user.guild_permissions if interaction.guild else None
    if perms is not None and getattr(perms, perm_attr, False):
        return True
    await interaction.response.send_message(
        embed=_empty("🔒 Permission needed",
                     f"You need the **{label}** permission to use this command."),
        ephemeral=True)
    return False


def _mod_log_channel(guild):
    if guild is None:
        return None
    if config.MOD_LOG_CHANNEL_ID:
        try:
            ch = guild.get_channel(int(config.MOD_LOG_CHANNEL_ID))
            if ch is not None:
                return ch
        except (TypeError, ValueError):
            pass
    return discord.utils.get(guild.text_channels, name=config.MOD_LOG_CHANNEL_NAME)


async def _post_mod_log(guild, embed):
    ch = _mod_log_channel(guild)
    if ch is not None:
        try:
            await ch.send(embed=embed)
        except discord.HTTPException:
            pass


async def _dm_user(user, embed):
    try:
        await user.send(embed=embed)
    except (discord.HTTPException, discord.Forbidden):
        pass


def _mod_embed(title, target=None, moderator=None, reason=None, colour=ORANGE, extra=None):
    embed = _embed(title, colour=colour, footer_extra="Moderation")
    if target is not None:
        embed.add_field(name="👤 Target", value=f"**{target}**", inline=True)
    if moderator is not None:
        embed.add_field(name="🛡️ Moderator", value=f"**{moderator}**", inline=True)
    if reason:
        embed.add_field(name="📝 Reason", value=str(reason)[:1000], inline=False)
    if extra:
        for name, value in extra:
            embed.add_field(name=name, value=str(value)[:1000], inline=False)
    return embed


async def _finish_mod(interaction, action, target, target_id, reason, title,
                      colour=ORANGE, extra=None, dm=True):
    """Log to DB + mod-log channel, DM target best-effort, reply embed."""
    mod_store.log_action(str(interaction.guild_id), action, str(target_id),
                         str(target), str(interaction.user.id),
                         str(interaction.user), reason or "")
    embed = _mod_embed(title, target, interaction.user, reason, colour, extra)
    await _post_mod_log(interaction.guild, embed)
    if dm and target is not None and hasattr(target, "send"):
        await _dm_user(target, embed)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="warn", description="Warn a member (mod only)")
@app_commands.describe(user="Member to warn", reason="Reason for the warning")
async def warn_cmd(interaction: discord.Interaction, user: discord.Member, reason: str):
    if not await _require_mod(interaction):
        return
    count = mod_store.warn(str(interaction.guild_id), str(user.id), str(user),
                           str(interaction.user.id), str(interaction.user), reason)
    await _finish_mod(
        interaction, "warn", user, user.id, reason, "⚠️ Warning issued",
        extra=[("🔢 Total warnings", f"**{count}** — next escalation: `{escalation_for(count)}`")])


@bot.tree.command(name="warnings", description="List a member's warnings (mod only)")
@app_commands.describe(user="Member to check")
async def warnings_cmd(interaction: discord.Interaction, user: discord.Member):
    if not await _require_mod(interaction):
        return
    rows = mod_store.list_warnings(str(interaction.guild_id), str(user.id), 20)
    if not rows:
        await interaction.response.send_message(
            embed=_embed("✅ No warnings", f"**{user}** has a clean record.",
                         colour=GREEN, footer_extra="Moderation"), ephemeral=True)
        return
    lines = [f"**{i}.** {r['reason'] or 'No reason'} — by {r['moderator_name']} · {r['ts'][:10]}"
             for i, r in enumerate(rows, start=1)]
    embed = _embed(f"⚠️ Warnings — {user}",
                   f"**{len(rows)}** warning(s) · escalation: `{escalation_for(len(rows))}`\n\n"
                   + "\n".join(lines)[:3500],
                   colour=ORANGE, footer_extra="Moderation")
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="clear_warnings", description="Clear all warnings for a member (mod only)")
@app_commands.describe(user="Member to clear")
async def clear_warnings_cmd(interaction: discord.Interaction, user: discord.Member):
    if not await _require_mod(interaction):
        return
    removed = mod_store.clear_warnings(str(interaction.guild_id), str(user.id))
    await _finish_mod(interaction, "clear_warnings", user, user.id, "",
                      "🧹 Warnings cleared", colour=GREEN,
                      extra=[("Removed", f"**{removed}** warning(s)")], dm=False)


@bot.tree.command(name="kick", description="Kick a member (Kick Members)")
@app_commands.describe(user="Member to kick", reason="Reason")
async def kick_cmd(interaction: discord.Interaction, user: discord.Member, reason: str = "No reason given"):
    if not await _require_perm(interaction, "kick_members", "Kick Members"):
        return
    embed = _mod_embed("👢 Member kicked", user, interaction.user, reason, RED)
    await _dm_user(user, embed)
    try:
        await user.kick(reason=reason)
    except discord.HTTPException as e:
        await interaction.response.send_message(
            embed=_empty("⚠️ Kick failed", f"Could not kick **{user}**: {e}"), ephemeral=True)
        return
    mod_store.log_action(str(interaction.guild_id), "kick", str(user.id), str(user),
                         str(interaction.user.id), str(interaction.user), reason)
    await _post_mod_log(interaction.guild, embed)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="ban", description="Ban a member (Ban Members)")
@app_commands.describe(user="Member to ban", reason="Reason",
                       delete_days="Days of messages to delete (0-7)")
async def ban_cmd(interaction: discord.Interaction, user: discord.Member,
                  reason: str = "No reason given", delete_days: int = 0):
    if not await _require_perm(interaction, "ban_members", "Ban Members"):
        return
    delete_days = max(0, min(delete_days, 7))
    embed = _mod_embed("🔨 Member banned", user, interaction.user, reason, RED,
                       extra=[("🗑️ Message history deleted", f"**{delete_days}** day(s)")])
    await _dm_user(user, embed)
    try:
        await user.ban(reason=reason, delete_message_days=delete_days)
    except discord.HTTPException as e:
        await interaction.response.send_message(
            embed=_empty("⚠️ Ban failed", f"Could not ban **{user}**: {e}"), ephemeral=True)
        return
    mod_store.log_action(str(interaction.guild_id), "ban", str(user.id), str(user),
                         str(interaction.user.id), str(interaction.user), reason)
    await _post_mod_log(interaction.guild, embed)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="unban", description="Unban by user ID (Ban Members)")
@app_commands.describe(user_id="Discord user ID to unban", reason="Reason")
async def unban_cmd(interaction: discord.Interaction, user_id: str, reason: str = "No reason given"):
    if not await _require_perm(interaction, "ban_members", "Ban Members"):
        return
    try:
        user = await bot.fetch_user(int(user_id))
        await interaction.guild.unban(user, reason=reason)
    except (ValueError, discord.HTTPException) as e:
        await interaction.response.send_message(
            embed=_empty("⚠️ Unban failed", f"Could not unban `{user_id}`: {e}"), ephemeral=True)
        return
    await _finish_mod(interaction, "unban", user, user.id, reason,
                      "🔓 Member unbanned", colour=GREEN, dm=False)


@bot.tree.command(name="timeout", description="Timeout a member (Moderate Members)")
@app_commands.describe(user="Member to timeout", minutes="Timeout length in minutes (max 40320)",
                       reason="Reason")
async def timeout_cmd(interaction: discord.Interaction, user: discord.Member,
                      minutes: int, reason: str = "No reason given"):
    if not await _require_perm(interaction, "moderate_members", "Moderate Members"):
        return
    minutes = max(1, min(minutes, 40320))
    try:
        await user.timeout(timedelta(minutes=minutes), reason=reason)
    except discord.HTTPException as e:
        await interaction.response.send_message(
            embed=_empty("⚠️ Timeout failed", f"Could not timeout **{user}**: {e}"), ephemeral=True)
        return
    await _finish_mod(interaction, "timeout", user, user.id, reason,
                      "⏳ Member timed out",
                      extra=[("Duration", f"**{minutes}** minute(s)")])


@bot.tree.command(name="untimeout", description="Remove a member's timeout (Moderate Members)")
@app_commands.describe(user="Member to untimeout")
async def untimeout_cmd(interaction: discord.Interaction, user: discord.Member):
    if not await _require_perm(interaction, "moderate_members", "Moderate Members"):
        return
    try:
        await user.timeout(None)
    except discord.HTTPException as e:
        await interaction.response.send_message(
            embed=_empty("⚠️ Untimeout failed", f"Could not untimeout **{user}**: {e}"), ephemeral=True)
        return
    await _finish_mod(interaction, "untimeout", user, user.id, "",
                      "✅ Timeout removed", colour=GREEN)


@bot.tree.command(name="purge", description="Bulk-delete recent messages (Manage Messages, max 100)")
@app_commands.describe(amount="Messages to delete (1-100)")
async def purge_cmd(interaction: discord.Interaction, amount: int):
    if not await _require_mod(interaction):
        return
    amount = max(1, min(amount, 100))
    await interaction.response.defer(ephemeral=True)
    try:
        deleted = await interaction.channel.purge(limit=amount)
    except discord.HTTPException as e:
        await interaction.followup.send(
            embed=_empty("⚠️ Purge failed", str(e)), ephemeral=True)
        return
    mod_store.log_action(str(interaction.guild_id), "purge",
                         str(interaction.channel_id),
                         f"#{getattr(interaction.channel, 'name', 'channel')}",
                         str(interaction.user.id), str(interaction.user),
                         f"{len(deleted)} messages")
    embed = _embed("🧹 Messages purged",
                   f"Deleted **{len(deleted)}** message(s) in {interaction.channel.mention}.",
                   colour=GREEN, footer_extra="Moderation")
    await _post_mod_log(interaction.guild, embed)
    await interaction.followup.send(embed=embed, ephemeral=True)


@bot.tree.command(name="slowmode", description="Set channel slowmode seconds, 0 = off (Manage Channels)")
@app_commands.describe(seconds="Slowmode seconds (0-21600)")
async def slowmode_cmd(interaction: discord.Interaction, seconds: int):
    if not await _require_perm(interaction, "manage_channels", "Manage Channels"):
        return
    seconds = max(0, min(seconds, 21600))
    try:
        await interaction.channel.edit(slowmode_delay=seconds)
    except discord.HTTPException as e:
        await interaction.response.send_message(
            embed=_empty("⚠️ Slowmode failed", str(e)), ephemeral=True)
        return
    await _finish_mod(interaction, "slowmode", interaction.channel,
                      interaction.channel_id, f"{seconds}s",
                      "🐌 Slowmode updated", colour=BLURPLE, dm=False,
                      extra=[("Slowmode", f"**{seconds}** second(s)" if seconds else "**Off**")])


async def _set_channel_lock(interaction, locked: bool):
    everyone = interaction.guild.default_role
    overwrite = interaction.channel.overwrites_for(everyone)
    overwrite.send_messages = False if locked else None
    await interaction.channel.set_permissions(everyone, overwrite=overwrite)


@bot.tree.command(name="lock", description="Lock this channel for @everyone (Manage Channels)")
async def lock_cmd(interaction: discord.Interaction):
    if not await _require_perm(interaction, "manage_channels", "Manage Channels"):
        return
    try:
        await _set_channel_lock(interaction, True)
    except discord.HTTPException as e:
        await interaction.response.send_message(
            embed=_empty("⚠️ Lock failed", str(e)), ephemeral=True)
        return
    await _finish_mod(interaction, "lock", interaction.channel,
                      interaction.channel_id, "", "🔒 Channel locked",
                      colour=RED, dm=False)


@bot.tree.command(name="unlock", description="Unlock this channel for @everyone (Manage Channels)")
async def unlock_cmd(interaction: discord.Interaction):
    if not await _require_perm(interaction, "manage_channels", "Manage Channels"):
        return
    try:
        await _set_channel_lock(interaction, False)
    except discord.HTTPException as e:
        await interaction.response.send_message(
            embed=_empty("⚠️ Unlock failed", str(e)), ephemeral=True)
        return
    await _finish_mod(interaction, "unlock", interaction.channel,
                      interaction.channel_id, "", "🔓 Channel unlocked",
                      colour=GREEN, dm=False)


@bot.tree.command(name="modlog", description="Recent moderation actions (mod only)")
@app_commands.describe(limit="How many actions to show (max 25)")
async def modlog_cmd(interaction: discord.Interaction, limit: int = 15):
    if not await _require_mod(interaction):
        return
    rows = mod_store.list_mod_actions(str(interaction.guild_id),
                                      max(1, min(limit, 25)))
    if not rows:
        await interaction.response.send_message(
            embed=_embed("📋 Mod log", "No moderation actions logged yet.",
                         footer_extra="Moderation"), ephemeral=True)
        return
    icons = {"warn": "⚠️", "kick": "👢", "ban": "🔨", "unban": "🔓",
             "timeout": "⏳", "untimeout": "✅", "purge": "🧹",
             "automod": "🤖", "lock": "🔒", "unlock": "🔓",
             "lockdown": "🚨", "unlockdown": "✅"}
    lines = [f"{icons.get(r['action'], '•')} **{r['action']}** — {r['target_name'] or r['target_id']}"
             f" by {r['moderator_name']}" + (f" · {r['reason']}" if r["reason"] else "")
             + f" · {r['ts'][:10]}" for r in rows]
    embed = _embed("📋 Mod log — recent actions", "\n".join(lines)[:3800],
                   footer_extra="Moderation")
    await interaction.response.send_message(embed=embed, ephemeral=True)


# ---------- Anti-nuke commands ----------

async def _require_admin(interaction) -> bool:
    perms = interaction.user.guild_permissions if interaction.guild else None
    if perms is not None and (perms.administrator or perms.manage_guild):
        return True
    await interaction.response.send_message(
        embed=_empty("🔒 Admins only",
                     "You need **Administrator** or **Manage Server** to use this command."),
        ephemeral=True)
    return False


@bot.tree.command(name="antinuke_status", description="Anti-nuke status, thresholds and recent events")
async def antinuke_status_cmd(interaction: discord.Interaction):
    guild_id = str(interaction.guild_id)
    whitelist = nuke_store.whitelist_list(guild_id)
    recent = nuke_store.recent_events(guild_id, 5)
    embed = _embed(
        "🛡️ Anti-nuke status",
        f"**{'Enabled' if config.ANTI_NUKE_ENABLED else 'Disabled'}** · "
        f"action mode: **`{config.ANTI_NUKE_ACTION}`**"
        + (" (alert only — nobody is auto-punished)" if config.ANTI_NUKE_ACTION == "alert" else "")
        + f"\nWindow: **{config.ANTI_NUKE_WINDOW_SECONDS}s** · "
        f"whitelisted: **{len(whitelist)}** + {len(config.ANTI_NUKE_TRUSTED_IDS)} trusted ID(s) in config",
        colour=GREEN if config.ANTI_NUKE_ENABLED else RED,
        footer_extra="Anti-nuke")
    embed.add_field(
        name="🎚️ Thresholds (events per window)",
        value="\n".join(f"`{k}` — **{v}**" for k, v in DEFAULT_THRESHOLDS.items()),
        inline=False)
    if recent:
        embed.add_field(
            name="🕒 Recent events",
            value="\n".join(
                f"{'🚨' if e['triggered'] else '•'} `{e['kind']}` by "
                f"{e['actor_name'] or e['actor_id'] or 'unknown'} · {e['ts'][:16].replace('T', ' ')}"
                for e in recent)[:1000],
            inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="antinuke_whitelist_add", description="Whitelist a trusted user from anti-nuke (admin)")
@app_commands.describe(user="Trusted user who should never trigger anti-nuke")
async def antinuke_whitelist_add_cmd(interaction: discord.Interaction, user: discord.Member):
    if not await _require_admin(interaction):
        return
    nuke_store.whitelist_add(str(interaction.guild_id), str(user.id), str(user),
                             str(interaction.user.id))
    mod_store.log_action(str(interaction.guild_id), "antinuke_whitelist_add",
                         str(user.id), str(user), str(interaction.user.id),
                         str(interaction.user), "")
    embed = _embed("🛡️ Whitelisted", f"**{user}** will never trigger anti-nuke.",
                   colour=GREEN, footer_extra="Anti-nuke")
    await _post_mod_log(interaction.guild, embed)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="antinuke_whitelist_remove", description="Remove a user from the anti-nuke whitelist (admin)")
@app_commands.describe(user="User to remove from the whitelist")
async def antinuke_whitelist_remove_cmd(interaction: discord.Interaction, user: discord.Member):
    if not await _require_admin(interaction):
        return
    removed = nuke_store.whitelist_remove(str(interaction.guild_id), str(user.id))
    mod_store.log_action(str(interaction.guild_id), "antinuke_whitelist_remove",
                         str(user.id), str(user), str(interaction.user.id),
                         str(interaction.user), "")
    embed = _embed("🛡️ Whitelist updated",
                   f"**{user}** {'removed from' if removed else 'was not on'} the anti-nuke whitelist.",
                   colour=ORANGE if removed else BLURPLE, footer_extra="Anti-nuke")
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="antinuke_whitelist", description="List anti-nuke whitelisted users (admin)")
async def antinuke_whitelist_cmd(interaction: discord.Interaction):
    if not await _require_admin(interaction):
        return
    rows = nuke_store.whitelist_list(str(interaction.guild_id))
    trusted = config.ANTI_NUKE_TRUSTED_IDS
    lines = [f"• **{r['username'] or r['user_id']}** (`{r['user_id']}`)" for r in rows]
    lines += [f"• `{uid}` (trusted ID in config)" for uid in trusted]
    embed = _embed("🛡️ Anti-nuke whitelist",
                   "\n".join(lines) if lines else "Nobody is whitelisted yet. "
                   "The server owner is always exempt. Add trusted admins with "
                   "`/antinuke_whitelist_add`.",
                   footer_extra="Anti-nuke")
    await interaction.response.send_message(embed=embed, ephemeral=True)


async def _set_lockdown(interaction, locked: bool):
    everyone = interaction.guild.default_role
    changed, failed = 0, 0
    for channel in interaction.guild.text_channels:
        try:
            overwrite = channel.overwrites_for(everyone)
            overwrite.send_messages = False if locked else None
            await channel.set_permissions(everyone, overwrite=overwrite)
            changed += 1
        except discord.HTTPException:
            failed += 1
    return changed, failed


@bot.tree.command(name="lockdown", description="Lock ALL text channels for @everyone (Administrator)")
async def lockdown_cmd(interaction: discord.Interaction):
    perms = interaction.user.guild_permissions if interaction.guild else None
    if not perms or not perms.administrator:
        await interaction.response.send_message(
            embed=_empty("🔒 Administrators only",
                         "You need **Administrator** to start a lockdown."),
            ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    changed, failed = await _set_lockdown(interaction, True)
    mod_store.log_action(str(interaction.guild_id), "lockdown", "", "all channels",
                         str(interaction.user.id), str(interaction.user),
                         f"{changed} locked, {failed} failed")
    embed = _embed("🚨 Server lockdown",
                   f"Locked **{changed}** text channel(s) for @everyone"
                   + (f" · {failed} could not be changed" if failed else "")
                   + ".\nRun `/unlockdown` to restore.",
                   colour=RED, footer_extra="Anti-nuke")
    await _post_mod_log(interaction.guild, embed)
    await interaction.followup.send(embed=embed, ephemeral=True)


@bot.tree.command(name="unlockdown", description="Unlock all text channels after a lockdown (Administrator)")
async def unlockdown_cmd(interaction: discord.Interaction):
    perms = interaction.user.guild_permissions if interaction.guild else None
    if not perms or not perms.administrator:
        await interaction.response.send_message(
            embed=_empty("🔒 Administrators only",
                         "You need **Administrator** to end a lockdown."),
            ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    changed, failed = await _set_lockdown(interaction, False)
    mod_store.log_action(str(interaction.guild_id), "unlockdown", "", "all channels",
                         str(interaction.user.id), str(interaction.user),
                         f"{changed} unlocked, {failed} failed")
    embed = _embed("✅ Lockdown lifted",
                   f"Unlocked **{changed}** text channel(s) for @everyone"
                   + (f" · {failed} could not be changed" if failed else "") + ".",
                   colour=GREEN, footer_extra="Anti-nuke")
    await _post_mod_log(interaction.guild, embed)
    await interaction.followup.send(embed=embed, ephemeral=True)


@bot.tree.command(name="antinuke_test", description="Simulate anti-nuke thresholds — harms nobody (admin)")
async def antinuke_test_cmd(interaction: discord.Interaction):
    if not await _require_admin(interaction):
        return
    guild_id = str(interaction.guild_id)
    lines = []
    for kind in DEFAULT_THRESHOLDS:
        result = nuke_store.evaluate(
            guild_id, str(interaction.user.id), kind,
            window_seconds=config.ANTI_NUKE_WINDOW_SECONDS,
            whitelist=config.ANTI_NUKE_TRUSTED_IDS,
            owner_id=str(interaction.guild.owner_id) if interaction.guild else None)
        lines.append(f"`{kind}` — threshold **{result['threshold']}**/"
                     f"{config.ANTI_NUKE_WINDOW_SECONDS}s · you are at "
                     f"**{result['count'] - 1}** recent event(s)"
                     + (" · **exempt**" if result["exempt"] else ""))
    embed = _embed(
        "🧪 Anti-nuke test (simulation only)",
        "Nothing was deleted, kicked or banned. One more event of a kind "
        "triggers when its count reaches the threshold:\n\n" + "\n".join(lines)
        + f"\n\nAction mode: **`{config.ANTI_NUKE_ACTION}`**"
        + (" — alert embed only, nobody is auto-punished."
           if config.ANTI_NUKE_ACTION == "alert" else
           " — this mode WILL punish a non-exempt actor. Test on a test server first."),
        colour=BLURPLE, footer_extra="Anti-nuke")
    await interaction.response.send_message(embed=embed, ephemeral=True)



# ---------- Universal Bot (v5): welcome, leveling, utility, community, fun ----------

def _settings_defaults():
    """Env/config defaults that per-guild /set_* settings override."""
    return {
        "welcome_message": config.WELCOME_MESSAGE,
        "goodbye_message": config.GOODBYE_MESSAGE,
        "welcome_color": config.WELCOME_COLOR,
        "goodbye_color": config.GOODBYE_COLOR,
        "welcome_image_url": config.WELCOME_IMAGE_URL or "",
        "dm_welcome": "true" if config.DM_WELCOME else "false",
        "autorole_id": config.AUTOROLE_ID or "",
    }


def _guild_settings(guild):
    return settings_store.get_all(str(guild.id), _settings_defaults())


def _truthy(value) -> bool:
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def _resolve_channel(guild, channel_id, channel_name):
    """Configured channel by ID first, then by name. None if not found."""
    if guild is None:
        return None
    if channel_id:
        try:
            ch = guild.get_channel(int(channel_id))
            if ch is not None:
                return ch
        except (TypeError, ValueError):
            pass
    if channel_name:
        return discord.utils.get(guild.text_channels, name=channel_name)
    return None


def _welcome_channel(guild, settings):
    return _resolve_channel(guild, settings.get("welcome_channel_id"),
                            config.WELCOME_CHANNEL_NAME)


def _goodbye_channel(guild, settings):
    # Only a configured/found goodbye channel — no fallback to welcome,
    # so servers that never set one up are not spammed with goodbyes.
    return _resolve_channel(guild, settings.get("goodbye_channel_id"),
                            config.GOODBYE_CHANNEL_NAME)


def _suggestions_channel(guild, settings):
    return _resolve_channel(guild, settings.get("suggestions_channel_id"),
                            config.SUGGESTIONS_CHANNEL_NAME)


def _embed_from_data(data, footer_extra=None):
    """welcome.py plain dict -> designed discord.Embed."""
    embed = _embed(data["title"], data["description"],
                   colour=discord.Colour(data["color"]),
                   footer_extra=footer_extra)
    # _embed puts the shared footer last; welcome data has its own
    # footer (server + member count), so it goes first.
    embed.set_footer(text=" • ".join(
        [data["footer"]] + ([footer_extra] if footer_extra else [])
        + [FOOTER_TAG]))
    for field in data["fields"]:
        embed.add_field(name=field["name"], value=field["value"],
                        inline=field["inline"])
    if data.get("thumbnail_url"):
        embed.set_thumbnail(url=data["thumbnail_url"])
    if data.get("image_url"):
        embed.set_image(url=data["image_url"])
    return embed


def _welcome_data_for(member, settings):
    guild = member.guild
    return build_welcome_embed_data(
        username=str(member), server_name=guild.name,
        member_count=guild.member_count, user_mention=member.mention,
        avatar_url=member.display_avatar.url,
        account_created_at=member.created_at,
        joined_at=getattr(member, "joined_at", None),
        message_template=settings.get("welcome_message"),
        color=settings.get("welcome_color"),
        image_url=settings.get("welcome_image_url") or None)


def _goodbye_data_for(member, settings):
    guild = member.guild
    return build_goodbye_embed_data(
        username=str(member), server_name=guild.name,
        member_count=guild.member_count, user_mention=member.mention,
        avatar_url=member.display_avatar.url,
        joined_at=getattr(member, "joined_at", None),
        message_template=settings.get("goodbye_message"),
        color=settings.get("goodbye_color"))


async def _send_welcome(member):
    """Welcome embed + optional DM + auto-role. Best-effort: every
    step is guarded so a missing channel/role never crashes the bot."""
    guild = member.guild
    if guild is None or member.bot:
        return
    settings = _guild_settings(guild)
    embed = _embed_from_data(_welcome_data_for(member, settings),
                             footer_extra="Welcome")
    channel = _welcome_channel(guild, settings)
    if channel is not None:
        try:
            await channel.send(content=member.mention, embed=embed)
        except discord.HTTPException:
            pass
    if _truthy(settings.get("dm_welcome")):
        await _dm_user(member, embed)
    autorole_id = settings.get("autorole_id")
    if autorole_id:
        try:
            role = guild.get_role(int(autorole_id))
            if role is not None:
                await member.add_roles(role, reason="Universal Bot autorole")
        except (discord.HTTPException, TypeError, ValueError):
            pass


async def _send_goodbye(member):
    guild = member.guild
    if guild is None or member.bot:
        return
    settings = _guild_settings(guild)
    channel = _goodbye_channel(guild, settings)
    if channel is None:
        return
    try:
        await channel.send(embed=_embed_from_data(
            _goodbye_data_for(member, settings), footer_extra="Goodbye"))
    except discord.HTTPException:
        pass


async def _handle_message_universal(message, automod_violation=False):
    """AFK clear/mention notices + XP leveling, after tracking."""
    guild = message.guild
    author = message.author
    guild_id = str(guild.id)

    # Speaking clears your own AFK.
    if universal_store.get_afk(guild_id, str(author.id)) is not None:
        universal_store.clear_afk(guild_id, str(author.id))
        try:
            notice = await message.channel.send(embed=_embed(
                "👋 Welcome back!",
                f"{author.mention}, your AFK status was cleared.",
                colour=GREEN, footer_extra="AFK"))
            await notice.delete(delay=8)
        except discord.HTTPException:
            pass

    # Mentioning an AFK member shows their reason + since when.
    for mentioned in message.mentions:
        if mentioned.bot or mentioned.id == author.id:
            continue
        afk = universal_store.get_afk(guild_id, str(mentioned.id))
        if afk is not None:
            try:
                await message.channel.send(embed=_embed(
                    "💤 AFK",
                    f"**{mentioned}** is AFK: {afk['reason']}\n"
                    f"Since `{afk['ts'][:16].replace('T', ' ')} UTC`",
                    colour=ORANGE, footer_extra="AFK"))
            except discord.HTTPException:
                pass

    # XP leveling (not for AutoMod-removed messages).
    if not config.LEVELING_ENABLED or automod_violation:
        return
    result = universal_store.add_xp(
        guild_id, str(author.id), str(author),
        cooldown_seconds=config.XP_COOLDOWN_SECONDS)
    if result["leveled_up"]:
        settings = _guild_settings(guild)
        channel = (_resolve_channel(guild, settings.get("levelup_channel_id"),
                                    None) or message.channel)
        embed = _embed(
            "⭐ Level up!",
            f"{author.mention} reached **level {result['level']}**! "
            f"({result['xp']:,} XP total)",
            colour=GREEN, footer_extra="Leveling")
        embed.set_thumbnail(url=author.display_avatar.url)
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            pass


async def _reminder_loop():
    """Post due reminders every 30s. Reminders only fire while the
    bot is online; overdue ones fire on the next start."""
    while True:
        try:
            for reminder in universal_store.list_due_reminders():
                # Mark done first so a missing channel cannot loop forever.
                universal_store.mark_reminder_done(reminder["id"])
                guild = bot.get_guild(int(reminder["guild_id"]))
                channel = (guild.get_channel(int(reminder["channel_id"]))
                           if guild is not None else None)
                if channel is None:
                    continue
                try:
                    await channel.send(
                        content=f"<@{reminder['user_id']}>",
                        embed=_embed(
                            "⏰ Reminder",
                            f"<@{reminder['user_id']}>, you asked me to "
                            f"remind you: **{reminder['text']}**",
                            colour=BLURPLE, footer_extra="Reminders"))
                except discord.HTTPException:
                    pass
        except Exception as e:
            print(f"Reminder loop error: {e}")
        await asyncio.sleep(30)


async def _require_manage_server(interaction) -> bool:
    return await _require_perm(interaction, "manage_guild", "Manage Server")


def _date_text(dt):
    return dt.strftime("%d %b %Y") if dt is not None else "unknown"


# ----- Welcome / goodbye setup commands -----

@bot.tree.command(name="set_welcome", description="Set welcome channel/message/colour/image (Manage Server)")
@app_commands.describe(channel="Channel for welcome embeds",
                       message="Template with {user} {username} {server} {member_count}",
                       color="Hex colour like #5865F2",
                       image_url="Banner image URL for the welcome embed")
async def set_welcome_cmd(interaction: discord.Interaction,
                          channel: discord.TextChannel,
                          message: str = None, color: str = None,
                          image_url: str = None):
    if not await _require_manage_server(interaction):
        return
    if message is not None and len(message) > 1000:
        await interaction.response.send_message(embed=_empty(
            "💬 Message too long",
            "Welcome message must be 1000 characters or less."), ephemeral=True)
        return
    if color is not None and not is_valid_color(color):
        await interaction.response.send_message(embed=_empty(
            "🎨 Invalid colour", "Use a hex colour like `#5865F2`."), ephemeral=True)
        return
    if image_url is not None and not image_url.startswith(("http://", "https://")):
        await interaction.response.send_message(embed=_empty(
            "🖼️ Invalid image URL", "The image URL must start with http:// or https://."),
            ephemeral=True)
        return
    guild_id = str(interaction.guild_id)
    settings_store.set_setting(guild_id, "welcome_channel_id", str(channel.id))
    if message is not None:
        settings_store.set_setting(guild_id, "welcome_message", message)
    if color is not None:
        settings_store.set_setting(guild_id, "welcome_color", color)
    if image_url is not None:
        settings_store.set_setting(guild_id, "welcome_image_url", image_url)
    embed = _embed("👋 Welcome set up",
                   f"Welcome embeds will post in {channel.mention} when a "
                   "member joins. Preview with `/welcome_test`.",
                   colour=GREEN, footer_extra="Welcome")
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="set_goodbye", description="Set goodbye channel/message/colour (Manage Server)")
@app_commands.describe(channel="Channel for goodbye embeds",
                       message="Template with {user} {username} {server} {member_count}",
                       color="Hex colour like #99AAB5")
async def set_goodbye_cmd(interaction: discord.Interaction,
                          channel: discord.TextChannel,
                          message: str = None, color: str = None):
    if not await _require_manage_server(interaction):
        return
    if message is not None and len(message) > 1000:
        await interaction.response.send_message(embed=_empty(
            "💬 Message too long",
            "Goodbye message must be 1000 characters or less."), ephemeral=True)
        return
    if color is not None and not is_valid_color(color):
        await interaction.response.send_message(embed=_empty(
            "🎨 Invalid colour", "Use a hex colour like `#99AAB5`."), ephemeral=True)
        return
    guild_id = str(interaction.guild_id)
    settings_store.set_setting(guild_id, "goodbye_channel_id", str(channel.id))
    if message is not None:
        settings_store.set_setting(guild_id, "goodbye_message", message)
    if color is not None:
        settings_store.set_setting(guild_id, "goodbye_color", color)
    embed = _embed("👋 Goodbye set up",
                   f"Goodbye embeds will post in {channel.mention} when a "
                   "member leaves. Preview with `/goodbye_test`.",
                   colour=GREEN, footer_extra="Goodbye")
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="welcome_test", description="Preview the welcome embed for yourself (Manage Server)")
async def welcome_test_cmd(interaction: discord.Interaction):
    if not await _require_manage_server(interaction):
        return
    settings = _guild_settings(interaction.guild)
    embed = _embed_from_data(_welcome_data_for(interaction.user, settings),
                             footer_extra="Welcome test")
    await interaction.response.send_message(
        content="Preview only — this is what new members will see:",
        embed=embed, ephemeral=True)


@bot.tree.command(name="goodbye_test", description="Preview the goodbye embed for yourself (Manage Server)")
async def goodbye_test_cmd(interaction: discord.Interaction):
    if not await _require_manage_server(interaction):
        return
    settings = _guild_settings(interaction.guild)
    embed = _embed_from_data(_goodbye_data_for(interaction.user, settings),
                             footer_extra="Goodbye test")
    await interaction.response.send_message(
        content="Preview only — this is what posts when a member leaves:",
        embed=embed, ephemeral=True)


@bot.tree.command(name="autorole", description="Set/clear the role given to new members (Manage Server)")
@app_commands.describe(role="Role to give on join — omit to clear the autorole")
async def autorole_cmd(interaction: discord.Interaction,
                       role: discord.Role = None):
    if not await _require_manage_server(interaction):
        return
    guild_id = str(interaction.guild_id)
    if role is None:
        settings_store.set_setting(guild_id, "autorole_id", None)
        await interaction.response.send_message(embed=_embed(
            "🎭 Autorole cleared", "New members will not get an automatic role.",
            colour=GREEN, footer_extra="Welcome"), ephemeral=True)
        return
    if role.is_default():
        await interaction.response.send_message(embed=_empty(
            "🎭 Pick a real role", "The autorole cannot be @everyone."), ephemeral=True)
        return
    settings_store.set_setting(guild_id, "autorole_id", str(role.id))
    await interaction.response.send_message(embed=_embed(
        "🎭 Autorole set",
        f"New members will get {role.mention} automatically.\n"
        "The bot needs **Manage Roles** and its role must be **above** "
        f"{role.mention} in Server Settings > Roles, or Discord blocks it.",
        colour=GREEN, footer_extra="Welcome"), ephemeral=True)


@bot.tree.command(name="welcome_config", description="Show welcome/goodbye/autorole setup (Manage Server)")
async def welcome_config_cmd(interaction: discord.Interaction):
    if not await _require_manage_server(interaction):
        return
    guild = interaction.guild
    settings = _guild_settings(guild)
    welcome_ch = _welcome_channel(guild, settings)
    goodbye_ch = _goodbye_channel(guild, settings)
    suggestions_ch = _suggestions_channel(guild, settings)
    levelup_ch = _resolve_channel(guild, settings.get("levelup_channel_id"), None)
    autorole = None
    if settings.get("autorole_id"):
        try:
            autorole = guild.get_role(int(settings["autorole_id"]))
        except (TypeError, ValueError):
            autorole = None
    embed = _embed("👋 Welcome configuration",
                   "Per-guild settings override `.env` defaults. Change them "
                   "with `/set_welcome`, `/set_goodbye`, `/autorole`, "
                   "`/set_suggestions`, `/set_levelup`.",
                   footer_extra="Welcome")
    embed.add_field(name="👋 Welcome channel",
                    value=welcome_ch.mention if welcome_ch else
                    f"none found (create #{config.WELCOME_CHANNEL_NAME} or /set_welcome)",
                    inline=True)
    embed.add_field(name="🚪 Goodbye channel",
                    value=goodbye_ch.mention if goodbye_ch else
                    f"none found (create #{config.GOODBYE_CHANNEL_NAME} or /set_goodbye)",
                    inline=True)
    embed.add_field(name="🎭 Autorole",
                    value=autorole.mention if autorole else "not set", inline=True)
    embed.add_field(name="💬 Welcome message",
                    value=f"`{str(settings.get('welcome_message'))[:500]}`", inline=False)
    embed.add_field(name="💬 Goodbye message",
                    value=f"`{str(settings.get('goodbye_message'))[:500]}`", inline=False)
    embed.add_field(name="🎨 Colours",
                    value=f"Welcome `#{parse_color(settings.get('welcome_color')):06X}` · "
                          f"Goodbye `#{parse_color(settings.get('goodbye_color'), 0x99AAB5):06X}`",
                    inline=True)
    embed.add_field(name="✉️ DM welcome",
                    value="on" if _truthy(settings.get("dm_welcome")) else "off",
                    inline=True)
    embed.add_field(name="🖼️ Welcome image",
                    value=settings.get("welcome_image_url") or "not set", inline=True)
    embed.add_field(name="💡 Suggestions channel",
                    value=suggestions_ch.mention if suggestions_ch else "not set",
                    inline=True)
    embed.add_field(name="⭐ Level-up channel",
                    value=levelup_ch.mention if levelup_ch else
                    "same channel as the message", inline=True)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="set_levelup", description="Set/clear the level-up announcement channel (Manage Server)")
@app_commands.describe(channel="Channel for level-up embeds — omit to use the message channel")
async def set_levelup_cmd(interaction: discord.Interaction,
                          channel: discord.TextChannel = None):
    if not await _require_manage_server(interaction):
        return
    settings_store.set_setting(str(interaction.guild_id),
                               "levelup_channel_id",
                               str(channel.id) if channel else None)
    await interaction.response.send_message(embed=_embed(
        "⭐ Level-up channel " + ("set" if channel else "cleared"),
        f"Level-up embeds will post in {channel.mention}." if channel else
        "Level-up embeds will post in the channel where the member leveled up.",
        colour=GREEN, footer_extra="Leveling"), ephemeral=True)


# ----- Leveling commands -----

@bot.tree.command(name="rank", description="Your level, XP, progress and rank")
@app_commands.describe(user="Member to check (default: you)")
async def rank_cmd(interaction: discord.Interaction,
                   user: discord.Member = None):
    target = user or interaction.user
    data = universal_store.get_rank(str(interaction.guild_id), str(target.id))
    rank_text = (f"**#{data['rank']}** of {data['total_ranked']}"
                 if data["rank"] else "unranked — send a message to earn XP")
    embed = _embed(
        f"⭐ {target} — level {data['level']}",
        f"`{_pct_bar(data['pct'], width=20)}` {data['pct']}%\n"
        f"{data['into_level']:,} / {data['next_level_xp'] - data['current_level_xp']:,} XP "
        f"to level {data['level'] + 1} ({data['needed_for_next']:,} XP to go)",
        colour=GREEN if data["xp"] else ORANGE, footer_extra="Leveling")
    embed.add_field(name="✨ Total XP", value=f"**{data['xp']:,}**", inline=True)
    embed.add_field(name="🏅 Rank", value=rank_text, inline=True)
    embed.add_field(name="💬 Messages counted",
                    value=f"**{data['messages']:,}**", inline=True)
    embed.set_thumbnail(url=target.display_avatar.url)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="levels_top", description="XP leaderboard — top members by level")
async def levels_top_cmd(interaction: discord.Interaction):
    rows = universal_store.top_levels(str(interaction.guild_id), 10)
    if not rows:
        await interaction.response.send_message(embed=_empty(
            "⭐ No XP yet", "Nobody has earned XP yet — send a message to start leveling."),
            ephemeral=True)
        return
    peak = rows[0]["xp"]
    lines = [
        f"{_rank(i + 1)} **{row['username']}** — level **{row['level']}**\n"
        f"`{_bar(row['xp'], peak)}` {row['xp']:,} XP · {row['messages']:,} msgs"
        for i, row in enumerate(rows)]
    await interaction.response.send_message(embed=_embed(
        "⭐ XP leaderboard", "\n".join(lines), footer_extra="Leveling"))


# ----- Utility commands -----

@bot.tree.command(name="ping", description="Bot latency")
async def ping_cmd(interaction: discord.Interaction):
    latency = bot.latency
    ms = f"{round(latency * 1000)} ms" if latency == latency else "unknown"
    await interaction.response.send_message(embed=_embed(
        "🏓 Pong!", f"Gateway latency: **{ms}**", colour=GREEN,
        footer_extra="Utility"))


@bot.tree.command(name="serverinfo", description="Server information")
async def serverinfo_cmd(interaction: discord.Interaction):
    guild = interaction.guild
    embed = _embed(f"🏠 {guild.name}",
                   f"Created **{_date_text(guild.created_at)}**",
                   footer_extra="Utility")
    embed.add_field(name="👑 Owner", value=f"<@{guild.owner_id}>", inline=True)
    embed.add_field(name="👥 Members",
                    value=f"**{guild.member_count:,}**" if guild.member_count else "—",
                    inline=True)
    embed.add_field(name="📺 Channels",
                    value=f"**{len(guild.text_channels)}** text · "
                          f"**{len(guild.voice_channels)}** voice", inline=True)
    embed.add_field(name="🎭 Roles", value=f"**{len(guild.roles)}**", inline=True)
    embed.add_field(name="🚀 Boosts",
                    value=f"**{guild.premium_subscription_count or 0}** "
                          f"(level {guild.premium_tier})", inline=True)
    embed.add_field(name="🆔 Server ID", value=f"`{guild.id}`", inline=True)
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="userinfo", description="Member information")
@app_commands.describe(user="Member to check (default: you)")
async def userinfo_cmd(interaction: discord.Interaction,
                       user: discord.Member = None):
    target = user or interaction.user
    roles = [r.mention for r in reversed(target.roles) if not r.is_default()]
    embed = _embed(f"👤 {target}", footer_extra="Utility")
    embed.add_field(name="🆔 User ID", value=f"`{target.id}`", inline=True)
    embed.add_field(name="📅 Account created",
                    value=_date_text(target.created_at), inline=True)
    embed.add_field(name="🕐 Joined server",
                    value=_date_text(getattr(target, "joined_at", None)), inline=True)
    embed.add_field(name="🤖 Bot", value="yes" if target.bot else "no", inline=True)
    embed.add_field(name="🎭 Roles",
                    value=", ".join(roles[:15])[:1000] if roles else "none",
                    inline=False)
    embed.set_thumbnail(url=target.display_avatar.url)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="avatar", description="Show a member's avatar, full size")
@app_commands.describe(user="Member (default: you)")
async def avatar_cmd(interaction: discord.Interaction,
                     user: discord.Member = None):
    target = user or interaction.user
    url = target.display_avatar.url
    embed = _embed(f"🖼️ {target}'s avatar", f"[Open full size]({url})",
                   footer_extra="Utility")
    embed.set_image(url=url)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="botinfo", description="About this Universal Bot")
async def botinfo_cmd(interaction: discord.Interaction):
    latency = bot.latency
    ms = f"{round(latency * 1000)} ms" if latency == latency else "unknown"
    embed = _embed(
        "🤖 Universal Bot",
        "One bot for any server: activity analytics, moderation, AutoMod, "
        "anti-nuke, welcome/goodbye, leveling, utility, polls, "
        "suggestions, AFK, reminders and fun.",
        footer_extra="Utility")
    embed.add_field(name="🏷️ Version", value=f"**{BOT_VERSION}**", inline=True)
    embed.add_field(name="⌨️ Commands", value=f"**{COMMAND_COUNT}**", inline=True)
    embed.add_field(name="⏱️ Uptime",
                    value=format_duration(time.time() - START_TIME), inline=True)
    embed.add_field(name="🏠 Servers", value=f"**{len(bot.guilds)}**", inline=True)
    embed.add_field(name="🏓 Latency", value=f"**{ms}**", inline=True)
    embed.add_field(name="📖 Help", value="`/help` lists every command", inline=True)
    if bot.user is not None:
        embed.set_thumbnail(url=bot.user.display_avatar.url)
    await interaction.response.send_message(embed=embed)


# ----- Community: polls, suggestions, AFK, reminders -----

def _poll_embed(poll, author_name):
    results = poll_results(poll)
    lines = []
    for i, option in enumerate(poll["options"]):
        lines.append(
            f"**{i + 1}. {option}**\n"
            f"`{_pct_bar(results['percentages'][i])}` "
            f"{results['counts'][i]} vote(s) · {results['percentages'][i]}%")
    return _embed(
        f"🗳️ {poll['question'][:240]}",
        "\n".join(lines) + f"\n\n**{results['total']}** total vote(s) — "
        "tap a button to vote. One vote per member; tapping another "
        "option moves your vote.",
        footer_extra=f"Poll by {author_name}")


class PollView(_BaseView):
    """Vote buttons for /poll. State lives in memory: after a bot
    restart old poll buttons stop working (documented in README)."""

    def __init__(self, poll, author_name):
        super().__init__(timeout=7 * 24 * 3600)
        self.poll = poll
        self.author_name = author_name
        for i, option in enumerate(poll["options"]):
            button = discord.ui.Button(
                label=f"{i + 1}. {option}"[:80],
                style=discord.ButtonStyle.primary,
                custom_id=f"poll:{i}")
            button.callback = self._make_callback(i)
            self.add_item(button)

    def _make_callback(self, index):
        async def callback(interaction: discord.Interaction):
            vote_poll(self.poll, str(interaction.user.id), index)
            await interaction.response.edit_message(
                embed=_poll_embed(self.poll, self.author_name), view=self)
        return callback


@bot.tree.command(name="poll", description="Start a poll with vote buttons")
@app_commands.describe(question="Poll question",
                       options="Comma-separated options, max 5 (default Yes, No)")
async def poll_cmd(interaction: discord.Interaction, question: str,
                   options: str = None):
    try:
        poll = create_poll(question,
                           options.split(",") if options else None)
    except ValueError as e:
        await interaction.response.send_message(
            embed=_empty("🗳️ Poll not created", str(e)), ephemeral=True)
        return
    view = PollView(poll, str(interaction.user))
    await interaction.response.send_message(
        embed=_poll_embed(poll, str(interaction.user)), view=view)
    view.message = await interaction.original_response()


@bot.tree.command(name="suggest", description="Send a suggestion to the suggestions channel")
@app_commands.describe(text="Your suggestion")
async def suggest_cmd(interaction: discord.Interaction, text: str):
    settings = _guild_settings(interaction.guild)
    channel = _suggestions_channel(interaction.guild, settings)
    if channel is None:
        await interaction.response.send_message(embed=_empty(
            "💡 No suggestions channel",
            f"Ask a mod to create **#{config.SUGGESTIONS_CHANNEL_NAME}** "
            "or run `/set_suggestions`."),
            ephemeral=True)
        return
    embed = _embed("💡 Suggestion", text[:2000], footer_extra="Suggestions")
    embed.add_field(name="👤 Suggested by",
                    value=f"{interaction.user.mention}", inline=True)
    embed.add_field(name="🗳️ Vote", value="React 👍 or 👎 below", inline=True)
    embed.set_thumbnail(url=interaction.user.display_avatar.url)
    try:
        message = await channel.send(embed=embed)
        await message.add_reaction("👍")
        await message.add_reaction("👎")
    except discord.HTTPException:
        await interaction.response.send_message(embed=_empty(
            "💡 Could not post",
            f"I cannot post in {channel.mention} — check my permissions."),
            ephemeral=True)
        return
    await interaction.response.send_message(embed=_embed(
        "💡 Suggestion sent",
        f"Posted in {channel.mention} for 👍/👎 voting.",
        colour=GREEN, footer_extra="Suggestions"), ephemeral=True)


@bot.tree.command(name="set_suggestions", description="Set the suggestions channel (Manage Server)")
@app_commands.describe(channel="Channel where /suggest posts")
async def set_suggestions_cmd(interaction: discord.Interaction,
                              channel: discord.TextChannel):
    if not await _require_manage_server(interaction):
        return
    settings_store.set_setting(str(interaction.guild_id),
                               "suggestions_channel_id", str(channel.id))
    await interaction.response.send_message(embed=_embed(
        "💡 Suggestions channel set",
        f"`/suggest` will post in {channel.mention}.",
        colour=GREEN, footer_extra="Suggestions"), ephemeral=True)


@bot.tree.command(name="afk", description="Toggle AFK status with an optional reason")
@app_commands.describe(reason="Why you are away (shown when someone mentions you)")
async def afk_cmd(interaction: discord.Interaction, reason: str = None):
    guild_id = str(interaction.guild_id)
    user_id = str(interaction.user.id)
    if universal_store.get_afk(guild_id, user_id) is not None:
        universal_store.clear_afk(guild_id, user_id)
        await interaction.response.send_message(embed=_embed(
            "👋 Welcome back!", "Your AFK status was cleared.",
            colour=GREEN, footer_extra="AFK"), ephemeral=True)
        return
    universal_store.set_afk(guild_id, user_id, str(interaction.user),
                            reason or "AFK")
    await interaction.response.send_message(embed=_embed(
        "💤 You are now AFK",
        f"Reason: **{reason or 'AFK'}**\nAnyone who mentions you will see "
        "this. Run `/afk` again or send a message to clear it.",
        colour=ORANGE, footer_extra="AFK"), ephemeral=True)


@bot.tree.command(name="remind", description="Set a reminder (1 minute to 30 days)")
@app_commands.describe(minutes="Minutes from now (1-43200)",
                       text="What to remind you about")
async def remind_cmd(interaction: discord.Interaction, minutes: int,
                     text: str):
    if not 1 <= minutes <= 43200:
        await interaction.response.send_message(embed=_empty(
            "⏰ Invalid time", "Minutes must be between 1 and 43200 (30 days)."),
            ephemeral=True)
        return
    due_ts = time.time() + minutes * 60
    universal_store.add_reminder(
        str(interaction.guild_id), str(interaction.channel_id),
        str(interaction.user.id), text[:500], due_ts,
        username=str(interaction.user))
    await interaction.response.send_message(embed=_embed(
        "⏰ Reminder set",
        f"I will ping you in this channel <t:{int(due_ts)}:R>: **{text[:500]}**\n"
        "Reminders fire while the bot is online; overdue ones fire on restart.",
        colour=GREEN, footer_extra="Reminders"), ephemeral=True)


# ----- Fun commands -----

@bot.tree.command(name="eightball", description="Ask the magic 8-ball")
@app_commands.describe(question="Your yes/no question")
async def eightball_cmd(interaction: discord.Interaction, question: str):
    await interaction.response.send_message(embed=_embed(
        "🎱 Magic 8-ball",
        f"**Q:** {question[:500]}\n**A:** {eightball()}",
        footer_extra="Fun"))


@bot.tree.command(name="coinflip", description="Flip a coin")
async def coinflip_cmd(interaction: discord.Interaction):
    await interaction.response.send_message(embed=_embed(
        "🪙 Coin flip", f"It landed on **{coinflip()}**!",
        footer_extra="Fun"))


@bot.tree.command(name="roll", description="Roll dice, e.g. 2d6 or d20")
@app_commands.describe(dice="Dice like 2d6, d20, 3d8 (default 1d6)")
async def roll_cmd(interaction: discord.Interaction, dice: str = "1d6"):
    try:
        result = roll_dice(dice)
    except ValueError as e:
        await interaction.response.send_message(
            embed=_empty("🎲 Invalid dice", f"{e}. Try `/roll dice:2d6`."),
            ephemeral=True)
        return
    rolls_text = " + ".join(str(r) for r in result["rolls"])
    await interaction.response.send_message(embed=_embed(
        f"🎲 Rolled {result['spec']}",
        f"**{result['total']}**" +
        (f"  ({rolls_text})" if result["count"] > 1 else ""),
        footer_extra="Fun"))



@bot.event
async def on_guild_role_update(before, after):
    if before.permissions != after.permissions:
        actor = await _audit_actor(after.guild, discord.AuditLogAction.role_update, after.id)
        await _handle_antinuke(after.guild, "permission_change", after.id, after.name, actor)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Missing DISCORD_TOKEN in .env - see README.md")
    bot.run(TOKEN)
