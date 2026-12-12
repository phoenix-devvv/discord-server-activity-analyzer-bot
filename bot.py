"""
Discord Server Activity Analyzer Bot - v4 (moderation + anti-nuke)
A standalone bot that lives in your server and answers activity
questions in Discord, instead of needing an uploaded export.

It tracks (in local SQLite, server_activity.db):
- every message: who, which channel, when
- reactions, voice time, joins / leaves

UI v3: every reply is a designed embed (shared author / footer /
timestamp / colour system, progress bars, medal badges, sparklines).
/activity, /health and /trend have 7/14/30/90-day period buttons that
re-render in place. List commands (/top, /channels, /streaks,
/voice_top, /reactions_top, /dead_channels) are paginated ranked
embeds with Prev/Next buttons. /help lists every command, grouped.

Commands (40): 20 activity/UI commands below, plus moderation
(/warn /warnings /clear_warnings /kick /ban /unban /timeout
/untimeout /purge /slowmode /lock /unlock /modlog + AutoMod) and
anti-nuke (/antinuke_status /antinuke_whitelist_add
/antinuke_whitelist_remove /antinuke_whitelist /lockdown
/unlockdown /antinuke_test). Anti-nuke defaults to ALERT ONLY.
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
Voice States intents, a token in .env, and for moderation/anti-nuke
the bot role needs View Audit Log, Ban/Kick Members, Moderate
Members, Manage Messages, Manage Channels and Manage Roles.
Never share the token or paste it in chat.
"""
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
# AutoMod spam tracking: (guild_id, user_id) -> [epoch seconds]
_recent_messages = {}

VALID_DAYS = (7, 14, 30, 90)
PAGE_SIZE = 10

# ---------- Embed design system (mirrored in js/bot.js) ----------

BLURPLE = discord.Colour.blurple()
GREEN = discord.Colour.green()
ORANGE = discord.Colour.orange()
RED = discord.Colour.red()
AUTHOR = "Activity Analyzer"
FOOTER_TAG = "Tracked live in your server"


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
        "📖 Activity Analyzer — help",
        "Every command takes an optional `days` (7, 14, 30 or 90; default 30). "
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
    return embed


# ---------- Events: tracking ----------

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} - Activity Analyzer Bot v4 ready")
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
    try:
        await _run_automod(message)
    except Exception as e:
        print(f"AutoMod error (tracking unaffected): {e}")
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


@bot.event
async def on_member_remove(member):
    if member.guild:
        store.log_member_event(member.guild.id, member.id, str(member), "leave")
        # Kick detection is best-effort: Discord has no kick event, so we
        # check the audit log. A voluntary leave has no kick entry; if
        # the actor is unknown we alert only and punish nobody.
        try:
            actor = await _audit_actor(member.guild, discord.AuditLogAction.kick, member.id)
            if actor is not None and not (bot.user and actor.id == bot.user.id):
                await _handle_antinuke(member.guild, "kick", member.id, str(member), actor)
        except Exception as e:
            print(f"Kick detection error: {e}")


# ---------- Slash commands ----------

@bot.tree.command(name="help", description="All Activity Analyzer commands, grouped")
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
    if not config.AUTOMOD_ENABLED or not message.guild:
        return
    member = message.author
    perms = getattr(member, "guild_permissions", None)
    if perms is not None and (perms.administrator or perms.manage_messages):
        return  # mods/admins are exempt from AutoMod
    now = time.time()
    key = (str(message.guild.id), str(member.id))
    recent = [t for t in _recent_messages.get(key, []) if now - t <= 10]
    recent.append(now)
    _recent_messages[key] = recent
    violations = check_message(
        message.content, recent,
        {"blocked_words": config.AUTOMOD_BLOCKED_WORDS})
    if not violations:
        return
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



@bot.event
async def on_guild_role_update(before, after):
    if before.permissions != after.permissions:
        actor = await _audit_actor(after.guild, discord.AuditLogAction.role_update, after.id)
        await _handle_antinuke(after.guild, "permission_change", after.id, after.name, actor)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Missing DISCORD_TOKEN in .env - see README.md")
    bot.run(TOKEN)
