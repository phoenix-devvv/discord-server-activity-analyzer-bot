"""
Universal Bot - v6 (tickets/giveaways/roles/economy/shop/starboard/
birthdays/temp voice/invites/games/tools/AutoMod config/level
rewards/dashboard/setup wizard/searchable help)
One bot for any server: Activity Analytics + Moderation + AutoMod +
Anti-Nuke + Welcome/Goodbye + Leveling + Utility + Polls/Suggestions/
AFK/Reminders + Fun + all v6 systems above. (Repo name stays
discord-server-activity-analyzer-bot; the bot is the Universal Bot.)
150 selectable slash actions: 62 v5 top-level commands + 88 v6
subcommands in 16 groups = 78 top-level (under Discord's 100 cap).
v6 logic lives in v6_phase1..6.py; /help query:<word> searches all.

It tracks (in local SQLite, server_activity.db):
- every message: who, which channel, when
- reactions, voice time, joins / leaves

UI v3: every reply is a designed embed (shared author / footer /
timestamp / colour system, progress bars, medal badges, sparklines).
/activity, /health and /trend have 7/14/30/90-day period buttons that
re-render in place. List commands (/top, /channels, /streaks,
/voice_top, /reactions_top, /dead_channels) are paginated ranked
embeds with Prev/Next buttons. /help lists every command, grouped.

v5 commands (62): the 20 activity/UI commands below, moderation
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
from v6_phase2 import V6Phase2Store
from v6_phase6 import (build_dashboard_bundle, evaluate_setup,
                       guild_counts, search_commands, setup_guide)
from v6_phase5 import (V6Phase5Store, calculate, choose_option, color_info,
                       discord_timestamp_formats, parse_timestamp)
from v6_phase4 import (RPS_EMOJI, V6Phase4Store, guess_number,
                       hangman_display, hangman_guess, new_guess_game,
                       new_hangman, pick_fact, pick_joke, pick_rps,
                       pick_trivia, rps_result, slots_spin, trivia_answer)
from v6_phase3 import (V6Phase3Store, birthday_text, can_manage_tempvoice,
                       days_until_birthday, find_used_invite,
                       render_tempvoice_name, starboard_action,
                       validate_voice_limit)
from v6_phase1 import (DEFAULT_MAX_OPEN_TICKETS, V6Phase1Store,
                       can_assign_role, can_close_ticket, format_transcript,
                       is_giveaway_manager, is_ticket_staff,
                       ticket_channel_name, validate_max_open_tickets)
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
phase1_store = V6Phase1Store(config.DB_PATH)
phase2_store = V6Phase2Store(config.DB_PATH)
phase3_store = V6Phase3Store(config.DB_PATH)
phase4_store = V6Phase4Store(config.DB_PATH)
phase5_store = V6Phase5Store(config.DB_PATH)
BOT_VERSION = "6.0.0"
# Selectable actions = v5 62 + v6 subcommands; top-level stays <100.
COMMAND_COUNT = 150
TOP_LEVEL_COMMAND_COUNT = 78
START_TIME = time.time()
_reminder_task = None
_giveaway_task = None
_birthday_task = None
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
        "**150 commands, one bot for any server.** Activity commands take "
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
    embed.add_field(name="🎫 Tickets · 🎉 Giveaways · 🎭 Roles (v6)", value=(
        "`/ticket open` · `/ticket close` · `/ticket claim` · `/ticket add/remove`\n"
        "`/ticket list` · `/ticket transcript` · `/ticket setup/panel` (Manage Server)\n"
        "`/giveaway create` (mod) · `/giveaway enter/end/reroll/cancel/list`\n"
        "`/roles create/add/remove/list/post/delete` — button + reaction roles"), inline=False)
    embed.add_field(name="🪙 Economy · Shop · Profile (v6)", value=(
        "`/economy balance/daily/work/deposit/withdraw/transfer/leaderboard`\n"
        "`/shop list/buy/inventory` · `/shop add/remove` (Manage Server)\n"
        "`/profile view/bio/color/achievements`"), inline=False)
    embed.add_field(name="⭐ Starboard · 🎂 Birthdays · 🎙️ Temp voice · ✉️ Invites (v6)", value=(
        "`/starboard setup/config/top` · `/birthday set/remove/list/upcoming`\n"
        "`/birthday setup` (Manage Server) · `/tempvoice setup/name/limit/lock/unlock/claim`\n"
        "`/invites view/leaderboard` · `/invites reset` (Manage Server)"), inline=False)
    embed.add_field(name="🎮 Games (v6)", value=(
        "`/game rps/slots/trivia/guess_start/guess/hangman/hangman_guess`\n"
        "`/game stats/leaderboard/joke/fact` — game points, not coins"), inline=False)
    embed.add_field(name="🧰 Tools · 🤖 AutoMod config · ⭐ Rewards (v6)", value=(
        "`/tools calc/timestamp/color/choose/todo_add/todo_list/todo_done/todo_remove`\n"
        "`/automod config/set/word_add/word_remove/word_list/exempt_role`\n"
        "`/rewards add/remove/list/check` — roles for leveling up"), inline=False)
    embed.add_field(name="📊 Dashboard · 🧭 Setup (v6)", value=(
        "`/dashboard summary/export` · `/setup check/apply/guide`\n"
        "`/help query:<word>` — search all 150 commands"), inline=False)
    embed.add_field(name="🎲 Fun", value=(
        "`/eightball <question>` · `/coinflip` · `/roll [2d6]`"), inline=False)
    return embed


# ---------- Events: tracking ----------

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} - Universal Bot v{BOT_VERSION} ready")
    global _reminder_task, _giveaway_task
    if _reminder_task is None or _reminder_task.done():
        _reminder_task = asyncio.create_task(_reminder_loop())
    if _giveaway_task is None or _giveaway_task.done():
        _giveaway_task = asyncio.create_task(_giveaway_loop())
    global _birthday_task
    if _birthday_task is None or _birthday_task.done():
        _birthday_task = asyncio.create_task(_birthday_loop())
    for guild in bot.guilds:
        await _snapshot_invites(guild)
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
    try:
        await _tempvoice_update(member, before, after)
    except Exception as e:
        print(f"Temp voice error: {e}")


@bot.event
async def on_member_join(member):
    if member.guild:
        store.log_member_event(member.guild.id, member.id, str(member), "join")
        try:
            await _send_welcome(member)
        except Exception as e:
            print(f"Welcome error: {e}")
        try:
            await _detect_invite(member)
        except Exception as e:
            print(f"Invite tracking error: {e}")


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
        phase3_store.record_member_left(str(member.guild.id), str(member.id))
        try:
            actor = await _audit_actor(member.guild, discord.AuditLogAction.kick, member.id)
            if actor is not None and not (bot.user and actor.id == bot.user.id):
                await _handle_antinuke(member.guild, "kick", member.id, str(member), actor)
        except Exception as e:
            print(f"Kick detection error: {e}")


# ---------- Slash commands ----------

@bot.tree.command(name="help", description="All 150 Universal Bot commands, grouped or searched")
@app_commands.describe(query="Search commands, e.g. ticket, coins, starboard")
async def help_cmd(interaction: discord.Interaction, query: str = None):
    if query:
        results = search_commands(query, 15)
        if not results:
            await interaction.response.send_message(embed=_empty(
                "📖 No matches",
                f"No commands match **{query}**. Try `/help` for the "
                "full grouped list."), ephemeral=True)
            return
        lines = [f"`{r['invocation']}` — {r['category']}"
                 for r in results]
        await interaction.response.send_message(embed=_embed(
            f"📖 Commands matching “{query}”",
            "\n".join(lines), footer_extra="Help search"))
        return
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
    if not message.guild:
        return False
    # Per-guild /automod config (v6 Phase 5); .env defaults until set.
    automod_cfg = phase5_store.automod_check_config(str(message.guild.id))
    if not automod_cfg["configured"]:
        automod_cfg["enabled"] = config.AUTOMOD_ENABLED
        automod_cfg["blocked_words"] = config.AUTOMOD_BLOCKED_WORDS
    if not automod_cfg["enabled"]:
        return False
    member = message.author
    perms = getattr(member, "guild_permissions", None)
    if perms is not None and (perms.administrator or perms.manage_messages):
        return False  # mods/admins are exempt from AutoMod
    exempt_id = automod_cfg.get("exempt_role_id")
    if exempt_id and any(str(r.id) == str(exempt_id)
                         for r in getattr(member, "roles", [])):
        return False
    now = time.time()
    key = (str(message.guild.id), str(member.id))
    window = max(automod_cfg["spam_window_seconds"], 1)
    recent = [t for t in _recent_messages.get(key, []) if now - t <= window]
    recent.append(now)
    _recent_messages[key] = recent
    violations = check_message(message.content, recent, automod_cfg)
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
        granted = await _grant_level_rewards(guild, author, result["level"])
        if granted:
            embed.add_field(
                name="🎁 Level reward",
                value=", ".join(r.mention for r in granted), inline=False)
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


# ---------- Universal Bot v6 Phase 1: tickets/giveaways/roles ----------
# 3 top-level groups (/ticket /giveaway /roles), 21 subcommands.
# Buttons use stable custom_ids (v6ticket:/v6giveaway:/v6role:) handled
# in on_interaction, so they keep working after a bot restart.

def _v6_view(buttons):
    """buttons: [(label, custom_id, style, emoji_or_None)] max 25."""
    view = discord.ui.View(timeout=None)
    for label, custom_id, style, emoji in buttons[:25]:
        view.add_item(discord.ui.Button(
            label=str(label)[:80], custom_id=custom_id, style=style,
            emoji=emoji))
    return view


async def _v6_error(interaction, title, message):
    embed = _empty(title, message)
    if interaction.response.is_done():
        await interaction.followup.send(embed=embed, ephemeral=True)
    else:
        await interaction.response.send_message(embed=embed, ephemeral=True)


def _ticket_cfg(guild_id):
    cfg = dict(phase1_store.get_ticket_config(str(guild_id)))
    if not cfg.get("configured"):
        cfg["category_id"] = config.TICKET_CATEGORY_ID
        cfg["support_role_id"] = config.TICKET_SUPPORT_ROLE_ID
        cfg["log_channel_id"] = config.TICKET_LOG_CHANNEL_ID
        try:
            cfg["max_open_per_user"] = validate_max_open_tickets(
                config.TICKET_MAX_OPEN_PER_USER)
        except ValueError:
            cfg["max_open_per_user"] = DEFAULT_MAX_OPEN_TICKETS
    else:
        cfg["category_id"] = cfg.get("category_id") or config.TICKET_CATEGORY_ID
        cfg["support_role_id"] = (cfg.get("support_role_id")
                                  or config.TICKET_SUPPORT_ROLE_ID)
        cfg["log_channel_id"] = (cfg.get("log_channel_id")
                                 or config.TICKET_LOG_CHANNEL_ID)
    return cfg


def _is_ticket_staff_member(member, guild_id, ticket=None):
    perms = getattr(member, "guild_permissions", None)
    support_id = _ticket_cfg(guild_id).get("support_role_id")
    has_support = bool(support_id) and any(
        str(r.id) == str(support_id) for r in getattr(member, "roles", []))
    if ticket is None:
        return bool(perms and perms.manage_messages) or has_support
    return is_ticket_staff(member.id, ticket,
                           bool(perms and perms.manage_messages), has_support)


async def _ticket_transcript_text(guild, ticket):
    if ticket.get("transcript"):
        return ticket["transcript"]
    channel = None
    if ticket.get("channel_id"):
        try:
            channel = guild.get_channel(int(ticket["channel_id"]))
        except (TypeError, ValueError):
            channel = None
    messages = []
    if channel is not None and hasattr(channel, "history"):
        try:
            async for msg in channel.history(limit=500, oldest_first=True):
                messages.append({
                    "ts": msg.created_at.isoformat(),
                    "author": str(msg.author),
                    "content": msg.content,
                    "attachments": ", ".join(
                        a.filename for a in msg.attachments),
                })
        except discord.HTTPException:
            pass
    return format_transcript(ticket, messages)


async def _open_ticket_for(interaction, subject=None):
    guild = interaction.guild
    if guild is None:
        await _v6_error(interaction, "🎫 Tickets", "Use this in a server.")
        return
    me = guild.me
    if me is None or not me.guild_permissions.manage_channels:
        await _v6_error(
            interaction, "🎫 Missing permission",
            "I need **Manage Channels** to create ticket channels. "
            "Ask an admin to fix my role, then try again.")
        return
    cfg = _ticket_cfg(guild.id)
    try:
        ticket = phase1_store.create_ticket(
            str(guild.id), str(interaction.user.id), str(interaction.user),
            subject or "", max_open=cfg["max_open_per_user"])
    except ValueError as e:
        await _v6_error(interaction, "🎫 Ticket not opened", str(e))
        return
    await interaction.response.defer(ephemeral=True)
    category = None
    if cfg.get("category_id"):
        try:
            found = guild.get_channel(int(cfg["category_id"]))
            if isinstance(found, discord.CategoryChannel):
                category = found
        except (TypeError, ValueError):
            category = None
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        interaction.user: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, read_message_history=True,
            attach_files=True),
        me: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, read_message_history=True,
            manage_messages=True),
    }
    support_role = None
    if cfg.get("support_role_id"):
        try:
            support_role = guild.get_role(int(cfg["support_role_id"]))
        except (TypeError, ValueError):
            support_role = None
    if support_role is not None:
        overwrites[support_role] = discord.PermissionOverwrite(
            view_channel=True, send_messages=True, read_message_history=True,
            attach_files=True)
    try:
        channel = await guild.create_text_channel(
            ticket_channel_name(ticket["number"], str(interaction.user)),
            category=category, overwrites=overwrites,
            topic=f"Ticket #{ticket['number']} opened by {interaction.user}",
            reason=f"Universal Bot ticket #{ticket['number']}")
    except discord.HTTPException as e:
        phase1_store.delete_ticket(ticket["id"])
        await interaction.followup.send(embed=_empty(
            "🎫 Ticket not opened",
            f"Discord refused the channel ({e}). Check my Manage Channels "
            "permission and the category permissions."), ephemeral=True)
        return
    ticket = phase1_store.set_ticket_channel(ticket["id"], str(channel.id))
    embed = _embed(
        f"🎫 Ticket #{ticket['number']}",
        f"{interaction.user.mention} opened this ticket"
        + (f": **{ticket['subject']}**" if ticket["subject"] else ".")
        + "\nStaff will reply here. Use the buttons or "
          "`/ticket claim` / `/ticket close`.",
        colour=GREEN, footer_extra="Tickets")
    if support_role is not None:
        embed.add_field(name="🛡️ Support", value=support_role.mention,
                        inline=True)
    view = _v6_view([
        ("Claim", f"v6ticket:claim:{ticket['id']}",
         discord.ButtonStyle.primary, "🙋"),
        ("Close", f"v6ticket:close:{ticket['id']}",
         discord.ButtonStyle.danger, "🔒"),
    ])
    try:
        await channel.send(
            content=interaction.user.mention
            + (f" {support_role.mention}" if support_role else ""),
            embed=embed, view=view)
    except discord.HTTPException:
        pass
    await interaction.followup.send(embed=_embed(
        "🎫 Ticket opened",
        f"Your ticket is ready: {channel.mention} "
        f"(#{ticket['number']}).", colour=GREEN, footer_extra="Tickets"),
        ephemeral=True)


def _resolve_ticket(interaction, ticket_id=None):
    if ticket_id is not None:
        ticket = phase1_store.get_ticket(ticket_id)
        if ticket is None or str(ticket["guild_id"]) != str(interaction.guild_id):
            return None
        return ticket
    return phase1_store.get_ticket_by_channel(str(interaction.channel_id))


async def _perform_close_ticket(guild, ticket, closer, reason=None):
    transcript = await _ticket_transcript_text(guild, ticket)
    closed = phase1_store.close_ticket(
        ticket["id"], str(closer.id), reason or "", transcript)
    cfg = _ticket_cfg(guild.id)
    file = discord.File(io.BytesIO(transcript.encode("utf-8")),
                        filename=f"ticket-{ticket['number']}-transcript.txt")
    embed = _embed(
        f"🎫 Ticket #{ticket['number']} closed",
        f"Opened by <@{ticket['opener_id']}> · closed by {closer.mention}"
        + (f"\nReason: **{reason}**" if reason else "")
        + "\nTranscript attached. Also available with "
          f"`/ticket transcript ticket_id:{ticket['id']}`.",
        colour=ORANGE, footer_extra="Tickets")
    log_channel = None
    if cfg.get("log_channel_id"):
        try:
            log_channel = guild.get_channel(int(cfg["log_channel_id"]))
        except (TypeError, ValueError):
            log_channel = None
    log_channel = log_channel or _mod_log_channel(guild)
    if log_channel is not None:
        try:
            await log_channel.send(embed=embed, file=file)
        except discord.HTTPException:
            pass
    opener = guild.get_member(int(ticket["opener_id"])) \
        if str(ticket["opener_id"]).isdigit() else None
    if opener is not None:
        try:
            dm_file = discord.File(
                io.BytesIO(transcript.encode("utf-8")),
                filename=f"ticket-{ticket['number']}-transcript.txt")
            await opener.send(embed=embed, file=dm_file)
        except (discord.HTTPException, discord.Forbidden):
            pass
    return closed


async def _close_ticket_flow(interaction, ticket, reason=None):
    guild = interaction.guild
    perms = interaction.user.guild_permissions
    support_id = _ticket_cfg(guild.id).get("support_role_id")
    has_support = bool(support_id) and any(
        str(r.id) == str(support_id)
        for r in getattr(interaction.user, "roles", []))
    if not can_close_ticket(interaction.user.id, ticket,
                            perms.manage_messages, has_support):
        await _v6_error(
            interaction, "🎫 Cannot close",
            "Only the ticket opener or staff (Manage Messages / support "
            "role / claimer) can close this ticket.")
        return
    await interaction.response.defer(ephemeral=True)
    try:
        closed = await _perform_close_ticket(
            guild, ticket, interaction.user, reason)
    except ValueError as e:
        await interaction.followup.send(
            embed=_empty("🎫 Cannot close", str(e)), ephemeral=True)
        return
    await interaction.followup.send(embed=_embed(
        f"🎫 Ticket #{closed['number']} closed",
        "Transcript saved"
        + (" and posted to the log channel." if _ticket_cfg(guild.id).get(
            "log_channel_id") or _mod_log_channel(guild) else ".")
        + " This channel will now be deleted.",
        colour=GREEN, footer_extra="Tickets"), ephemeral=True)
    channel = None
    if ticket.get("channel_id"):
        try:
            channel = guild.get_channel(int(ticket["channel_id"]))
        except (TypeError, ValueError):
            channel = None
    if channel is not None:
        try:
            await channel.delete(
                reason=f"Ticket #{ticket['number']} closed by {interaction.user}")
        except discord.HTTPException:
            pass


ticket_group = app_commands.Group(
    name="ticket", description="Support tickets: open, claim, close, transcripts")


@ticket_group.command(name="setup",
                      description="Set ticket category/support role/log/max (Manage Server)")
@app_commands.describe(category="Category new ticket channels go under",
                       support_role="Role that can see and claim tickets",
                       log_channel="Channel for closed-ticket transcripts",
                       max_open="Max open tickets per member (1-10)")
async def ticket_setup_cmd(interaction: discord.Interaction,
                           category: discord.CategoryChannel = None,
                           support_role: discord.Role = None,
                           log_channel: discord.TextChannel = None,
                           max_open: int = None):
    if not await _require_manage_server(interaction):
        return
    if category is None and support_role is None and log_channel is None \
            and max_open is None:
        cfg = _ticket_cfg(interaction.guild_id)
        embed = _embed("🎫 Ticket setup", footer_extra="Tickets")
        embed.add_field(name="📁 Category",
                        value=f"<#{cfg['category_id']}>" if cfg.get("category_id") else "Not set (channels at top level)", inline=False)
        embed.add_field(name="🛡️ Support role",
                        value=f"<@&{cfg['support_role_id']}>" if cfg.get("support_role_id") else "Not set (Manage Messages = staff)", inline=False)
        embed.add_field(name="📜 Log channel",
                        value=f"<#{cfg['log_channel_id']}>" if cfg.get("log_channel_id") else "Not set (falls back to mod-log)", inline=False)
        embed.add_field(name="🔢 Max open per member",
                        value=str(cfg["max_open_per_user"]), inline=True)
        embed.add_field(name="⚙️ Change it",
                        value="`/ticket setup category:… support_role:… log_channel:… max_open:3`\nThen post an open button with `/ticket panel`. I need **Manage Channels**.",
                        inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return
    try:
        cfg = phase1_store.set_ticket_config(
            str(interaction.guild_id),
            category_id=str(category.id) if category else None,
            support_role_id=str(support_role.id) if support_role else None,
            log_channel_id=str(log_channel.id) if log_channel else None,
            max_open_per_user=max_open)
    except ValueError as e:
        await _v6_error(interaction, "🎫 Invalid setup", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "🎫 Ticket setup saved",
        f"Category: {category.mention if category else 'unchanged'} · "
        f"Support: {support_role.mention if support_role else 'unchanged'} · "
        f"Log: {log_channel.mention if log_channel else 'unchanged'} · "
        f"Max open: **{cfg['max_open_per_user']}**\n"
        "Post an open button with `/ticket panel`.",
        colour=GREEN, footer_extra="Tickets"), ephemeral=True)


@ticket_group.command(name="panel",
                      description="Post an Open Ticket button panel (Manage Server)")
@app_commands.describe(channel="Channel to post the panel in (default: here)",
                       title="Panel title", message="Panel message")
async def ticket_panel_cmd(interaction: discord.Interaction,
                           channel: discord.TextChannel = None,
                           title: str = None, message: str = None):
    if not await _require_manage_server(interaction):
        return
    target = channel or interaction.channel
    embed = _embed(
        title or "🎫 Need help?",
        message or "Tap **Open ticket** and a private channel will be "
                   "created for you and the support team.",
        footer_extra="Tickets")
    view = _v6_view([("Open ticket", "v6ticket:open",
                      discord.ButtonStyle.primary, "🎫")])
    try:
        await target.send(embed=embed, view=view)
    except discord.HTTPException:
        await _v6_error(interaction, "🎫 Could not post",
                        f"I cannot post in {target.mention}.")
        return
    await interaction.response.send_message(embed=_embed(
        "🎫 Ticket panel posted", f"Posted in {target.mention}.",
        colour=GREEN, footer_extra="Tickets"), ephemeral=True)


@ticket_group.command(name="open", description="Open a private support ticket")
@app_commands.describe(subject="What do you need help with?")
async def ticket_open_cmd(interaction: discord.Interaction,
                          subject: str = None):
    await _open_ticket_for(interaction, subject)


@ticket_group.command(name="claim",
                      description="Claim this ticket as staff (in the ticket channel)")
@app_commands.describe(ticket_id="Ticket ID (default: this channel's ticket)")
async def ticket_claim_cmd(interaction: discord.Interaction,
                           ticket_id: int = None):
    ticket = _resolve_ticket(interaction, ticket_id)
    if ticket is None:
        await _v6_error(interaction, "🎫 No ticket",
                        "Run this inside a ticket channel, or pass a ticket_id.")
        return
    if not _is_ticket_staff_member(interaction.user, interaction.guild_id):
        await _v6_error(interaction, "🎫 Staff only",
                        "You need Manage Messages or the support role to claim.")
        return
    try:
        claimed = phase1_store.claim_ticket(
            ticket["id"], str(interaction.user.id), str(interaction.user))
    except ValueError as e:
        await _v6_error(interaction, "🎫 Cannot claim", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        f"🙋 Ticket #{claimed['number']} claimed",
        f"{interaction.user.mention} is handling this ticket.",
        colour=GREEN, footer_extra="Tickets"))


@ticket_group.command(name="close",
                      description="Close this ticket and save its transcript")
@app_commands.describe(reason="Why is it being closed?",
                       ticket_id="Ticket ID (default: this channel's ticket)")
async def ticket_close_cmd(interaction: discord.Interaction,
                           reason: str = None, ticket_id: int = None):
    ticket = _resolve_ticket(interaction, ticket_id)
    if ticket is None:
        await _v6_error(interaction, "🎫 No ticket",
                        "Run this inside a ticket channel, or pass a ticket_id.")
        return
    await _close_ticket_flow(interaction, ticket, reason)


@ticket_group.command(name="add",
                      description="Add a member to this ticket channel")
@app_commands.describe(user="Member to add",
                       ticket_id="Ticket ID (default: this channel's ticket)")
async def ticket_add_cmd(interaction: discord.Interaction,
                         user: discord.Member, ticket_id: int = None):
    ticket = _resolve_ticket(interaction, ticket_id)
    if ticket is None:
        await _v6_error(interaction, "🎫 No ticket", "No ticket found here.")
        return
    if str(interaction.user.id) != str(ticket["opener_id"]) and \
            not _is_ticket_staff_member(interaction.user, interaction.guild_id, ticket):
        await _v6_error(interaction, "🎫 Not allowed",
                        "Only the opener or staff can add members.")
        return
    try:
        added = phase1_store.add_ticket_participant(
            ticket["id"], str(user.id), str(user))
    except ValueError as e:
        await _v6_error(interaction, "🎫 Cannot add", str(e))
        return
    channel = interaction.guild.get_channel(int(ticket["channel_id"])) \
        if ticket.get("channel_id") else None
    if channel is not None:
        try:
            await channel.set_permissions(
                user, view_channel=True, send_messages=True,
                read_message_history=True, attach_files=True)
        except discord.HTTPException:
            pass
    await interaction.response.send_message(embed=_embed(
        "🎫 Member added" if added else "🎫 Already in ticket",
        f"{user.mention} can now see ticket #{ticket['number']}.",
        colour=GREEN, footer_extra="Tickets"), ephemeral=True)


@ticket_group.command(name="remove",
                      description="Remove an added member from this ticket (staff)")
@app_commands.describe(user="Member to remove",
                       ticket_id="Ticket ID (default: this channel's ticket)")
async def ticket_remove_cmd(interaction: discord.Interaction,
                            user: discord.Member, ticket_id: int = None):
    ticket = _resolve_ticket(interaction, ticket_id)
    if ticket is None:
        await _v6_error(interaction, "🎫 No ticket", "No ticket found here.")
        return
    if not _is_ticket_staff_member(interaction.user, interaction.guild_id, ticket):
        await _v6_error(interaction, "🎫 Staff only",
                        "Only staff can remove members from a ticket.")
        return
    try:
        removed = phase1_store.remove_ticket_participant(ticket["id"], str(user.id))
    except ValueError as e:
        await _v6_error(interaction, "🎫 Cannot remove", str(e))
        return
    channel = interaction.guild.get_channel(int(ticket["channel_id"])) \
        if ticket.get("channel_id") else None
    if channel is not None and removed:
        try:
            await channel.set_permissions(user, overwrite=None)
        except discord.HTTPException:
            pass
    await interaction.response.send_message(embed=_embed(
        "🎫 Member removed" if removed else "🎫 Not a participant",
        f"{user.mention} {'was removed from' if removed else 'is not an added participant in'} "
        f"ticket #{ticket['number']}.",
        colour=GREEN if removed else ORANGE, footer_extra="Tickets"),
        ephemeral=True)


@ticket_group.command(name="list", description="List tickets (staff: all, members: yours)")
@app_commands.describe(status="Filter by status")
@app_commands.choices(status=[
    app_commands.Choice(name="open", value="open"),
    app_commands.Choice(name="claimed", value="claimed"),
    app_commands.Choice(name="closed", value="closed"),
    app_commands.Choice(name="all", value="all"),
])
async def ticket_list_cmd(interaction: discord.Interaction,
                          status: app_commands.Choice[str] = None):
    value = status.value if status else "all"
    rows = phase1_store.list_tickets(str(interaction.guild_id), value, 25)
    if not _is_ticket_staff_member(interaction.user, interaction.guild_id):
        rows = [r for r in rows
                if str(r["opener_id"]) == str(interaction.user.id)]
    if not rows:
        await interaction.response.send_message(embed=_empty(
            "🎫 Tickets", f"No {value} tickets found."), ephemeral=True)
        return
    lines = []
    for r in rows[:20]:
        channel = f"<#{r['channel_id']}>" if r["channel_id"] and r["status"] != "closed" else "—"
        lines.append(
            f"**#{r['number']}** `{r['status']}` {channel} · "
            f"<@{r['opener_id']}> · {r['subject'] or 'Support ticket'} "
            f"(id {r['id']})")
    await interaction.response.send_message(embed=_embed(
        f"🎫 Tickets ({value})", "\n".join(lines)[:4000],
        footer_extra="Tickets"), ephemeral=True)


@ticket_group.command(name="transcript",
                      description="Download a ticket transcript (opener or staff)")
@app_commands.describe(ticket_id="Ticket ID (default: this channel's ticket)")
async def ticket_transcript_cmd(interaction: discord.Interaction,
                                ticket_id: int = None):
    ticket = _resolve_ticket(interaction, ticket_id)
    if ticket is None:
        await _v6_error(interaction, "🎫 No ticket", "No ticket found.")
        return
    if str(interaction.user.id) != str(ticket["opener_id"]) and \
            not _is_ticket_staff_member(interaction.user, interaction.guild_id, ticket):
        await _v6_error(interaction, "🎫 Not allowed",
                        "Only the opener or staff can read this transcript.")
        return
    await interaction.response.defer(ephemeral=True)
    text = await _ticket_transcript_text(interaction.guild, ticket)
    await interaction.followup.send(
        embed=_embed(f"📜 Ticket #{ticket['number']} transcript",
                     "Attached as a text file.", colour=GREEN,
                     footer_extra="Tickets"),
        file=discord.File(io.BytesIO(text.encode("utf-8")),
                          filename=f"ticket-{ticket['number']}-transcript.txt"),
        ephemeral=True)


bot.tree.add_command(ticket_group)


# ----- Giveaways -----

def _giveaway_embed(giveaway, entries=None, winners=None):
    if entries is None:
        entries = phase1_store.giveaway_entry_count(giveaway["id"])
    status = giveaway["status"]
    colour = GREEN if status == "active" else ORANGE if status == "ended" else RED
    embed = _embed(
        f"🎉 Giveaway #{giveaway['id']}: {giveaway['prize']}",
        ("Tap **Enter** below, or use "
         f"`/giveaway enter giveaway_id:{giveaway['id']}`."
         if status == "active" else f"This giveaway is **{status}**."),
        colour=colour, footer_extra="Giveaways")
    embed.add_field(name="🏆 Winners", value=str(giveaway["winner_count"]),
                    inline=True)
    embed.add_field(name="🎟️ Entries", value=str(entries), inline=True)
    embed.add_field(name="👤 Host", value=f"<@{giveaway['host_id']}>",
                    inline=True)
    if status == "active":
        embed.add_field(
            name="⏰ Ends",
            value=f"<t:{int(giveaway['ends_ts'])}:R> "
                  f"(<t:{int(giveaway['ends_ts'])}:f>)", inline=False)
    if winners:
        embed.add_field(
            name="🎊 Winner(s)",
            value=", ".join(f"<@{w['user_id']}>" for w in winners),
            inline=False)
    return embed


async def _announce_giveaway_result(guild, giveaway, winners, reroll=False):
    channel = None
    if giveaway.get("channel_id"):
        try:
            channel = guild.get_channel(int(giveaway["channel_id"]))
        except (TypeError, ValueError):
            channel = None
    if channel is None:
        return
    embed = _giveaway_embed(giveaway, winners=winners)
    if winners:
        text = (f"🎊 {'Reroll! ' if reroll else ''}Congratulations "
                + ", ".join(f"<@{w['user_id']}>" for w in winners)
                + f" — you won **{giveaway['prize']}**! "
                  f"Host <@{giveaway['host_id']}> will contact you.")
    else:
        text = (f"🎉 Giveaway **{giveaway['prize']}** ended with no "
                "entries, so there is no winner.")
    try:
        await channel.send(content=text, embed=embed)
    except discord.HTTPException:
        pass
    # Refresh the original panel message (buttons off once ended).
    if giveaway.get("message_id") and not reroll:
        try:
            message = await channel.fetch_message(int(giveaway["message_id"]))
            await message.edit(embed=embed, view=None)
        except (discord.HTTPException, TypeError, ValueError):
            pass


async def _end_giveaway_flow(guild, giveaway_id):
    giveaway, winners = phase1_store.end_giveaway(giveaway_id)
    await _announce_giveaway_result(guild, giveaway, winners)
    return giveaway, winners


async def _giveaway_loop():
    """Auto-end due giveaways every 30s while the bot is online."""
    while True:
        try:
            for giveaway in phase1_store.list_due_giveaways():
                guild = bot.get_guild(int(giveaway["guild_id"])) \
                    if str(giveaway["guild_id"]).isdigit() else None
                if guild is None:
                    # Mark ended in DB even if the guild is unreachable,
                    # so it cannot loop forever.
                    try:
                        phase1_store.end_giveaway(giveaway["id"])
                    except ValueError:
                        pass
                    continue
                try:
                    await _end_giveaway_flow(guild, giveaway["id"])
                except ValueError:
                    pass
        except Exception as e:
            print(f"Giveaway loop error: {e}")
        await asyncio.sleep(30)


giveaway_group = app_commands.Group(
    name="giveaway", description="Giveaways: create, enter, end, reroll")


@giveaway_group.command(name="create",
                        description="Start a giveaway (Manage Messages)")
@app_commands.describe(prize="What is being given away?",
                       minutes="Length in minutes (1 to 43200 = 30 days)",
                       winners="How many winners (1-20)",
                       channel="Channel to post in (default: here)")
async def giveaway_create_cmd(interaction: discord.Interaction, prize: str,
                              minutes: int, winners: int = 1,
                              channel: discord.TextChannel = None):
    if not await _require_perm(interaction, "manage_messages",
                               "Manage Messages"):
        return
    target = channel or interaction.channel
    try:
        giveaway = phase1_store.create_giveaway(
            str(interaction.guild_id), str(interaction.user.id), prize,
            minutes, winners, host_name=str(interaction.user),
            channel_id=str(target.id))
    except ValueError as e:
        await _v6_error(interaction, "🎉 Giveaway not created", str(e))
        return
    view = _v6_view([("Enter giveaway",
                      f"v6giveaway:enter:{giveaway['id']}",
                      discord.ButtonStyle.success, "🎟️")])
    try:
        message = await target.send(
            embed=_giveaway_embed(giveaway, entries=0), view=view)
    except discord.HTTPException:
        phase1_store.delete_giveaway(giveaway["id"])
        await _v6_error(interaction, "🎉 Could not post",
                        f"I cannot post in {target.mention}.")
        return
    phase1_store.set_giveaway_message(giveaway["id"], str(target.id),
                                      str(message.id))
    await interaction.response.send_message(embed=_embed(
        "🎉 Giveaway started",
        f"**{giveaway['prize']}** in {target.mention}, ends "
        f"<t:{int(giveaway['ends_ts'])}:R>. ID **{giveaway['id']}**.",
        colour=GREEN, footer_extra="Giveaways"), ephemeral=True)


async def _enter_giveaway_flow(interaction, giveaway_id):
    try:
        entered, total = phase1_store.enter_giveaway(
            giveaway_id, str(interaction.user.id), str(interaction.user))
    except ValueError as e:
        await _v6_error(interaction, "🎟️ Cannot enter", str(e))
        return
    giveaway = phase1_store.get_giveaway(giveaway_id)
    await interaction.response.send_message(embed=_embed(
        "🎟️ You're in!" if entered else "🎟️ Already entered",
        f"**{giveaway['prize']}** — {total} entr"
        f"{'y' if total == 1 else 'ies'} so far. Ends "
        f"<t:{int(giveaway['ends_ts'])}:R>.",
        colour=GREEN, footer_extra="Giveaways"), ephemeral=True)


@giveaway_group.command(name="enter", description="Enter a giveaway by ID")
@app_commands.describe(giveaway_id="Giveaway ID from its embed")
async def giveaway_enter_cmd(interaction: discord.Interaction,
                             giveaway_id: int):
    giveaway = phase1_store.get_giveaway(giveaway_id)
    if giveaway is None or str(giveaway["guild_id"]) != str(interaction.guild_id):
        await _v6_error(interaction, "🎟️ Not found",
                        "No giveaway with that ID in this server.")
        return
    await _enter_giveaway_flow(interaction, giveaway_id)


def _giveaway_manager_check(interaction, giveaway):
    perms = interaction.user.guild_permissions
    return is_giveaway_manager(interaction.user.id, giveaway,
                               perms.manage_messages, perms.manage_guild)


async def _giveaway_for_manager(interaction, giveaway_id):
    giveaway = phase1_store.get_giveaway(giveaway_id)
    if giveaway is None or str(giveaway["guild_id"]) != str(interaction.guild_id):
        await _v6_error(interaction, "🎉 Not found",
                        "No giveaway with that ID in this server.")
        return None
    if not _giveaway_manager_check(interaction, giveaway):
        await _v6_error(interaction, "🎉 Host/mods only",
                        "Only the host or a mod can do that.")
        return None
    return giveaway


@giveaway_group.command(name="end",
                        description="End a giveaway now and pick winners (host/mod)")
@app_commands.describe(giveaway_id="Giveaway ID")
async def giveaway_end_cmd(interaction: discord.Interaction,
                           giveaway_id: int):
    if await _giveaway_for_manager(interaction, giveaway_id) is None:
        return
    await interaction.response.defer(ephemeral=True)
    try:
        giveaway, winners = await _end_giveaway_flow(
            interaction.guild, giveaway_id)
    except ValueError as e:
        await interaction.followup.send(
            embed=_empty("🎉 Cannot end", str(e)), ephemeral=True)
        return
    await interaction.followup.send(embed=_embed(
        "🎉 Giveaway ended",
        ("Winner(s): " + ", ".join(f"<@{w['user_id']}>" for w in winners))
        if winners else "No entries, so no winner.",
        colour=GREEN, footer_extra="Giveaways"), ephemeral=True)


@giveaway_group.command(name="reroll",
                        description="Pick new winner(s), excluding past winners (host/mod)")
@app_commands.describe(giveaway_id="Giveaway ID (must be ended)")
async def giveaway_reroll_cmd(interaction: discord.Interaction,
                              giveaway_id: int):
    if await _giveaway_for_manager(interaction, giveaway_id) is None:
        return
    await interaction.response.defer(ephemeral=True)
    try:
        giveaway, winners, _round = phase1_store.reroll_giveaway(giveaway_id)
    except ValueError as e:
        await interaction.followup.send(
            embed=_empty("🎉 Cannot reroll", str(e)), ephemeral=True)
        return
    await _announce_giveaway_result(interaction.guild, giveaway, winners,
                                    reroll=True)
    await interaction.followup.send(embed=_embed(
        "🎉 Rerolled",
        "New winner(s): " + ", ".join(f"<@{w['user_id']}>" for w in winners),
        colour=GREEN, footer_extra="Giveaways"), ephemeral=True)


@giveaway_group.command(name="cancel",
                        description="Cancel an active giveaway (host/mod)")
@app_commands.describe(giveaway_id="Giveaway ID")
async def giveaway_cancel_cmd(interaction: discord.Interaction,
                              giveaway_id: int):
    giveaway = await _giveaway_for_manager(interaction, giveaway_id)
    if giveaway is None:
        return
    try:
        cancelled = phase1_store.cancel_giveaway(giveaway_id)
    except ValueError as e:
        await _v6_error(interaction, "🎉 Cannot cancel", str(e))
        return
    channel = interaction.guild.get_channel(int(cancelled["channel_id"])) \
        if cancelled.get("channel_id") else None
    if channel is not None:
        try:
            await channel.send(embed=_giveaway_embed(cancelled))
            if cancelled.get("message_id"):
                message = await channel.fetch_message(
                    int(cancelled["message_id"]))
                await message.edit(embed=_giveaway_embed(cancelled), view=None)
        except (discord.HTTPException, TypeError, ValueError):
            pass
    await interaction.response.send_message(embed=_embed(
        "🎉 Giveaway cancelled", f"**{cancelled['prize']}** was cancelled.",
        colour=ORANGE, footer_extra="Giveaways"), ephemeral=True)


@giveaway_group.command(name="list", description="List giveaways in this server")
@app_commands.describe(status="Filter by status (default: active)")
@app_commands.choices(status=[
    app_commands.Choice(name="active", value="active"),
    app_commands.Choice(name="ended", value="ended"),
    app_commands.Choice(name="cancelled", value="cancelled"),
    app_commands.Choice(name="all", value="all"),
])
async def giveaway_list_cmd(interaction: discord.Interaction,
                            status: app_commands.Choice[str] = None):
    value = status.value if status else "active"
    rows = phase1_store.list_giveaways(str(interaction.guild_id), value, 20)
    if not rows:
        await interaction.response.send_message(embed=_empty(
            "🎉 Giveaways", f"No {value} giveaways. "
            "A mod can start one with `/giveaway create`."), ephemeral=True)
        return
    lines = []
    for g in rows:
        entries = phase1_store.giveaway_entry_count(g["id"])
        when = (f"ends <t:{int(g['ends_ts'])}:R>"
                if g["status"] == "active" else g["status"])
        lines.append(f"**#{g['id']} {g['prize']}** — {entries} entries · "
                     f"{g['winner_count']} winner(s) · {when} · "
                     f"host <@{g['host_id']}>")
    await interaction.response.send_message(embed=_embed(
        f"🎉 Giveaways ({value})", "\n".join(lines)[:4000],
        footer_extra="Giveaways"), ephemeral=True)


bot.tree.add_command(giveaway_group)


# ----- Button / reaction roles -----

def _role_panel_embed(panel):
    lines = []
    for item in panel["items"]:
        prefix = f"{item['emoji']} " if item["emoji"] else ""
        lines.append(f"{prefix}**{item['label']}** — <@&{item['role_id']}>")
    description = panel["description"] or \
        "Tap a button to get the role; tap again to remove it."
    if lines:
        description += "\n\n" + "\n".join(lines)
    else:
        description += "\n\n_No roles yet — a mod adds them with `/roles add`._"
    return _embed(f"🎭 {panel['title']}", description[:4000],
                  footer_extra=f"Role panel #{panel['id']}")


def _role_panel_view(panel):
    buttons = []
    for item in panel["items"]:
        buttons.append((
            item["label"], f"v6role:{panel['id']}:{item['role_id']}",
            discord.ButtonStyle.primary, item["emoji"] or None))
    return _v6_view(buttons) if buttons else None


async def _refresh_role_panel(guild, panel):
    """Edit the panel message to match DB; add missing reactions."""
    if not panel.get("channel_id") or not panel.get("message_id"):
        return False
    try:
        channel = guild.get_channel(int(panel["channel_id"]))
        if channel is None:
            return False
        message = await channel.fetch_message(int(panel["message_id"]))
        await message.edit(embed=_role_panel_embed(panel),
                           view=_role_panel_view(panel))
        for item in panel["items"]:
            if item["emoji"]:
                try:
                    await message.add_reaction(item["emoji"])
                except discord.HTTPException:
                    pass
        return True
    except (discord.HTTPException, TypeError, ValueError):
        return False


async def _toggle_panel_role(interaction, panel_id, role_id):
    guild = interaction.guild
    panel = phase1_store.get_role_panel(panel_id)
    if panel is None or str(panel["guild_id"]) != str(guild.id) or \
            not any(str(i["role_id"]) == str(role_id) for i in panel["items"]):
        await _v6_error(interaction, "🎭 Panel expired",
                        "That role is no longer on this panel.")
        return
    role = guild.get_role(int(role_id)) if str(role_id).isdigit() else None
    if role is None:
        await _v6_error(interaction, "🎭 Role missing",
                        "That role no longer exists in this server.")
        return
    me = guild.me
    ok, reason = can_assign_role(
        role.position, me.top_role.position if me else None,
        is_everyone=(role.id == guild.id), is_managed=role.managed)
    if not ok or me is None or not me.guild_permissions.manage_roles:
        await _v6_error(
            interaction, "🎭 Cannot assign",
            reason or "I need **Manage Roles** (above that role) to do this.")
        return
    member = interaction.user
    try:
        if role in member.roles:
            await member.remove_roles(role, reason="Universal Bot role panel")
            text = f"Removed **{role.name}** from you."
        else:
            await member.add_roles(role, reason="Universal Bot role panel")
            text = f"You now have **{role.name}**. Tap again to remove it."
    except discord.HTTPException as e:
        await _v6_error(interaction, "🎭 Cannot assign", f"Discord said: {e}")
        return
    await interaction.response.send_message(embed=_embed(
        "🎭 Role updated", text, colour=GREEN, footer_extra="Role panels"),
        ephemeral=True)


roles_group = app_commands.Group(
    name="roles", description="Self-assignable button/reaction role panels")


@roles_group.command(name="create",
                     description="Create a role panel (Manage Server)")
@app_commands.describe(title="Panel title", description="Panel description",
                       channel="Channel to post in (default: here)")
async def roles_create_cmd(interaction: discord.Interaction, title: str,
                           description: str = None,
                           channel: discord.TextChannel = None):
    if not await _require_manage_server(interaction):
        return
    target = channel or interaction.channel
    try:
        panel = phase1_store.create_role_panel(
            str(interaction.guild_id), title, description or "",
            created_by=str(interaction.user.id), channel_id=str(target.id))
    except ValueError as e:
        await _v6_error(interaction, "🎭 Panel not created", str(e))
        return
    try:
        message = await target.send(embed=_role_panel_embed(panel))
    except discord.HTTPException:
        phase1_store.delete_role_panel(panel["id"])
        await _v6_error(interaction, "🎭 Could not post",
                        f"I cannot post in {target.mention}.")
        return
    phase1_store.set_role_panel_message(panel["id"], str(target.id),
                                        str(message.id))
    await interaction.response.send_message(embed=_embed(
        "🎭 Role panel created",
        f"Panel **#{panel['id']}** posted in {target.mention}. Add roles "
        f"with `/roles add panel_id:{panel['id']} role:@Role emoji:🔴`. "
        "I need **Manage Roles** above every panel role.",
        colour=GREEN, footer_extra="Role panels"), ephemeral=True)


@roles_group.command(name="add",
                     description="Add a role button/reaction to a panel (Manage Server)")
@app_commands.describe(panel_id="Panel ID", role="Role members can self-assign",
                       label="Button label (default: role name)",
                       emoji="Optional emoji for reaction-role use")
async def roles_add_cmd(interaction: discord.Interaction, panel_id: int,
                        role: discord.Role, label: str = None,
                        emoji: str = None):
    if not await _require_manage_server(interaction):
        return
    panel = phase1_store.get_role_panel(panel_id)
    if panel is None or str(panel["guild_id"]) != str(interaction.guild_id):
        await _v6_error(interaction, "🎭 Not found",
                        "No role panel with that ID in this server.")
        return
    me = interaction.guild.me
    ok, reason = can_assign_role(
        role.position, me.top_role.position if me else None,
        is_everyone=(role.id == interaction.guild.id),
        is_managed=role.managed)
    if not ok:
        await _v6_error(interaction, "🎭 Cannot add role", reason)
        return
    if me is None or not me.guild_permissions.manage_roles:
        await _v6_error(interaction, "🎭 Missing permission",
                        "I need **Manage Roles** above that role.")
        return
    try:
        panel = phase1_store.add_role_panel_item(
            panel_id, str(role.id), label=label, role_name=role.name,
            emoji=emoji or "")
    except ValueError as e:
        await _v6_error(interaction, "🎭 Cannot add role", str(e))
        return
    refreshed = await _refresh_role_panel(interaction.guild, panel)
    await interaction.response.send_message(embed=_embed(
        "🎭 Role added",
        f"**{role.name}** is now on panel #{panel_id}"
        + (" (button + reaction)." if emoji else " (button).")
        + ("" if refreshed else
           "\n⚠️ I could not edit the panel message — repost it with "
           f"`/roles post panel_id:{panel_id}`."),
        colour=GREEN, footer_extra="Role panels"), ephemeral=True)


@roles_group.command(name="remove",
                     description="Remove a role from a panel (Manage Server)")
@app_commands.describe(panel_id="Panel ID", role="Role to remove")
async def roles_remove_cmd(interaction: discord.Interaction, panel_id: int,
                           role: discord.Role):
    if not await _require_manage_server(interaction):
        return
    panel = phase1_store.get_role_panel(panel_id)
    if panel is None or str(panel["guild_id"]) != str(interaction.guild_id):
        await _v6_error(interaction, "🎭 Not found",
                        "No role panel with that ID in this server.")
        return
    try:
        panel = phase1_store.remove_role_panel_item(panel_id, str(role.id))
    except ValueError as e:
        await _v6_error(interaction, "🎭 Cannot remove", str(e))
        return
    await _refresh_role_panel(interaction.guild, panel)
    await interaction.response.send_message(embed=_embed(
        "🎭 Role removed",
        f"**{role.name}** was removed from panel #{panel_id}. Members who "
        "already have it keep it.", colour=GREEN,
        footer_extra="Role panels"), ephemeral=True)


@roles_group.command(name="list", description="List role panels in this server")
async def roles_list_cmd(interaction: discord.Interaction):
    panels = phase1_store.list_role_panels(str(interaction.guild_id))
    if not panels:
        await interaction.response.send_message(embed=_empty(
            "🎭 Role panels",
            "No panels yet. A mod creates one with `/roles create`."),
            ephemeral=True)
        return
    lines = []
    for panel in panels:
        roles = ", ".join(f"<@&{i['role_id']}>" for i in panel["items"]) \
            or "no roles yet"
        where = f"<#{panel['channel_id']}>" if panel["channel_id"] else "—"
        lines.append(f"**#{panel['id']} {panel['title']}** in {where}\n{roles}")
    await interaction.response.send_message(embed=_embed(
        "🎭 Role panels", "\n\n".join(lines)[:4000],
        footer_extra="Role panels"), ephemeral=True)


@roles_group.command(name="post",
                     description="Repost a role panel message (Manage Server)")
@app_commands.describe(panel_id="Panel ID",
                       channel="Channel to post in (default: here)")
async def roles_post_cmd(interaction: discord.Interaction, panel_id: int,
                         channel: discord.TextChannel = None):
    if not await _require_manage_server(interaction):
        return
    panel = phase1_store.get_role_panel(panel_id)
    if panel is None or str(panel["guild_id"]) != str(interaction.guild_id):
        await _v6_error(interaction, "🎭 Not found",
                        "No role panel with that ID in this server.")
        return
    target = channel or interaction.channel
    try:
        message = await target.send(embed=_role_panel_embed(panel),
                                    view=_role_panel_view(panel))
        for item in panel["items"]:
            if item["emoji"]:
                try:
                    await message.add_reaction(item["emoji"])
                except discord.HTTPException:
                    pass
    except discord.HTTPException:
        await _v6_error(interaction, "🎭 Could not post",
                        f"I cannot post in {target.mention}.")
        return
    phase1_store.set_role_panel_message(panel_id, str(target.id),
                                        str(message.id))
    await interaction.response.send_message(embed=_embed(
        "🎭 Panel reposted",
        f"Panel #{panel_id} is now in {target.mention}. Reaction roles "
        "work on this new message; old buttons still toggle too.",
        colour=GREEN, footer_extra="Role panels"), ephemeral=True)


@roles_group.command(name="delete",
                     description="Delete a role panel (Manage Server)")
@app_commands.describe(panel_id="Panel ID")
async def roles_delete_cmd(interaction: discord.Interaction, panel_id: int):
    if not await _require_manage_server(interaction):
        return
    panel = phase1_store.get_role_panel(panel_id)
    if panel is None or str(panel["guild_id"]) != str(interaction.guild_id):
        await _v6_error(interaction, "🎭 Not found",
                        "No role panel with that ID in this server.")
        return
    if panel.get("channel_id") and panel.get("message_id"):
        try:
            channel = interaction.guild.get_channel(int(panel["channel_id"]))
            if channel is not None:
                message = await channel.fetch_message(int(panel["message_id"]))
                await message.delete()
        except (discord.HTTPException, TypeError, ValueError):
            pass
    phase1_store.delete_role_panel(panel_id)
    await interaction.response.send_message(embed=_embed(
        "🎭 Panel deleted",
        f"Panel #{panel_id} deleted. Members keep roles they already have.",
        colour=GREEN, footer_extra="Role panels"), ephemeral=True)


bot.tree.add_command(roles_group)


# ----- Persistent v6 buttons + reaction roles -----

@bot.event
async def on_interaction(interaction: discord.Interaction):
    """Stable custom_id buttons survive restarts (no in-memory view)."""
    if interaction.type != discord.InteractionType.component:
        return
    custom_id = (interaction.data or {}).get("custom_id", "")
    if not custom_id.startswith("v6"):
        return
    try:
        parts = custom_id.split(":")
        if parts[:2] == ["v6ticket", "open"]:
            await _open_ticket_for(interaction)
        elif parts[:2] == ["v6ticket", "claim"] and len(parts) == 3:
            ticket = phase1_store.get_ticket(int(parts[2]))
            if ticket is None:
                await _v6_error(interaction, "🎫 No ticket",
                                "That ticket no longer exists.")
            elif not _is_ticket_staff_member(
                    interaction.user, interaction.guild_id):
                await _v6_error(interaction, "🎫 Staff only",
                                "You need Manage Messages or the support "
                                "role to claim.")
            else:
                claimed = phase1_store.claim_ticket(
                    ticket["id"], str(interaction.user.id),
                    str(interaction.user))
                await interaction.response.send_message(embed=_embed(
                    f"🙋 Ticket #{claimed['number']} claimed",
                    f"{interaction.user.mention} is handling this ticket.",
                    colour=GREEN, footer_extra="Tickets"))
        elif parts[:2] == ["v6ticket", "close"] and len(parts) == 3:
            ticket = phase1_store.get_ticket(int(parts[2]))
            if ticket is None:
                await _v6_error(interaction, "🎫 No ticket",
                                "That ticket no longer exists.")
            else:
                await _close_ticket_flow(interaction, ticket)
        elif parts[:2] == ["v6giveaway", "enter"] and len(parts) == 3:
            await _enter_giveaway_flow(interaction, int(parts[2]))
        elif parts[0] == "v6role" and len(parts) == 3:
            await _toggle_panel_role(interaction, int(parts[1]), parts[2])
        elif parts[:2] == ["v6game", "trivia"] and len(parts) == 4:
            await _trivia_button(interaction, int(parts[2]), int(parts[3]))
    except ValueError as e:
        try:
            await _v6_error(interaction, "⚠️ Not done", str(e))
        except discord.HTTPException:
            pass
    except Exception as e:
        print(f"v6 button error: {e}")


async def _reaction_role(payload, add):
    if payload.guild_id is None or (bot.user and payload.user_id == bot.user.id):
        return
    item = phase1_store.find_role_by_message_emoji(
        str(payload.message_id), str(payload.emoji))
    if item is None or str(item["guild_id"]) != str(payload.guild_id):
        return
    guild = bot.get_guild(payload.guild_id)
    if guild is None:
        return
    member = payload.member or guild.get_member(payload.user_id)
    if member is None:
        try:
            member = await guild.fetch_member(payload.user_id)
        except discord.HTTPException:
            return
    if member.bot:
        return
    role = guild.get_role(int(item["role_id"])) \
        if str(item["role_id"]).isdigit() else None
    me = guild.me
    if role is None or me is None or not me.guild_permissions.manage_roles:
        return
    ok, _reason = can_assign_role(
        role.position, me.top_role.position,
        is_everyone=(role.id == guild.id), is_managed=role.managed)
    if not ok:
        return
    try:
        if add and role not in member.roles:
            await member.add_roles(role, reason="Universal Bot reaction role")
        elif not add and role in member.roles:
            await member.remove_roles(
                role, reason="Universal Bot reaction role removed")
    except discord.HTTPException:
        pass


@bot.event
async def on_raw_reaction_add(payload):
    await _reaction_role(payload, add=True)
    try:
        await _starboard_check(payload)
    except Exception as e:
        print(f"Starboard error: {e}")


@bot.event
async def on_raw_reaction_remove(payload):
    await _reaction_role(payload, add=False)
    try:
        await _starboard_check(payload)
    except Exception as e:
        print(f"Starboard error: {e}")


# ---------- Universal Bot v6 Phase 2: economy/shop/profile ----------
# 3 top-level groups (/economy /shop /profile), 16 subcommands.

def _coins(amount):
    return f"🪙 **{int(amount):,}** {config.ECONOMY_CURRENCY_NAME}"


def _achievements_text(guild_id, user_id, username=""):
    _progress, newly = phase2_store.evaluate_achievements(
        str(guild_id), str(user_id), username)
    if not newly:
        return ""
    return "\n🏆 Achievement unlocked: " + ", ".join(
        f"**{a['name']}**" for a in newly)


def _balance_embed(member, account):
    embed = _embed(
        f"🪙 {member}'s balance", footer_extra="Economy")
    embed.add_field(name="👛 Wallet", value=_coins(account["wallet"]),
                    inline=True)
    embed.add_field(name="🏦 Bank", value=_coins(account["bank"]),
                    inline=True)
    embed.add_field(name="💎 Net worth", value=_coins(account["net_worth"]),
                    inline=True)
    embed.add_field(name="📅 Daily streak",
                    value=f"{account['daily_streak']} day(s)", inline=True)
    embed.add_field(name="💼 Shifts worked",
                    value=str(account["work_count"]), inline=True)
    embed.set_thumbnail(url=member.display_avatar.url)
    return embed


economy_group = app_commands.Group(
    name="economy", description="Server coins: daily, work, bank, transfer")


@economy_group.command(name="balance", description="Your wallet, bank and net worth")
@app_commands.describe(user="Member to check (default: you)")
async def economy_balance_cmd(interaction: discord.Interaction,
                              user: discord.Member = None):
    member = user or interaction.user
    account = phase2_store.get_account(
        str(interaction.guild_id), str(member.id), str(member))
    await interaction.response.send_message(
        embed=_balance_embed(member, account))


@economy_group.command(name="daily", description="Claim your daily coins (UTC)")
async def economy_daily_cmd(interaction: discord.Interaction):
    try:
        result = phase2_store.claim_daily(
            str(interaction.guild_id), str(interaction.user.id),
            str(interaction.user), base=config.ECONOMY_DAILY_AMOUNT)
    except ValueError as e:
        await _v6_error(interaction, "🪙 Daily", str(e))
        return
    text = (f"You claimed {_coins(result['amount'])} "
            f"(streak: **{result['streak']}** day(s)).\n"
            f"Wallet: {_coins(result['account']['wallet'])}")
    text += _achievements_text(interaction.guild_id, interaction.user.id,
                               str(interaction.user))
    await interaction.response.send_message(embed=_embed(
        "🪙 Daily claimed", text, colour=GREEN, footer_extra="Economy"))


@economy_group.command(name="work", description="Work a shift for coins (1h cooldown)")
async def economy_work_cmd(interaction: discord.Interaction):
    try:
        result = phase2_store.work(
            str(interaction.guild_id), str(interaction.user.id),
            str(interaction.user),
            cooldown_seconds=config.ECONOMY_WORK_COOLDOWN_SECONDS)
    except ValueError as e:
        await _v6_error(interaction, "💼 Work", str(e))
        return
    text = (f"You worked as **{result['job']}** and earned "
            f"{_coins(result['amount'])}.\n"
            f"Wallet: {_coins(result['account']['wallet'])}")
    text += _achievements_text(interaction.guild_id, interaction.user.id,
                               str(interaction.user))
    await interaction.response.send_message(embed=_embed(
        "💼 Shift complete", text, colour=GREEN, footer_extra="Economy"))


@economy_group.command(name="deposit", description="Move wallet coins to your bank")
@app_commands.describe(amount="Amount, or 'all'")
async def economy_deposit_cmd(interaction: discord.Interaction, amount: str):
    try:
        account = phase2_store.deposit(
            str(interaction.guild_id), str(interaction.user.id), amount,
            str(interaction.user))
    except ValueError as e:
        await _v6_error(interaction, "🏦 Deposit", str(e))
        return
    text = (f"Wallet {_coins(account['wallet'])} · "
            f"Bank {_coins(account['bank'])}")
    text += _achievements_text(interaction.guild_id, interaction.user.id,
                               str(interaction.user))
    await interaction.response.send_message(embed=_embed(
        "🏦 Deposited", text, colour=GREEN, footer_extra="Economy"),
        ephemeral=True)


@economy_group.command(name="withdraw", description="Move bank coins to your wallet")
@app_commands.describe(amount="Amount, or 'all'")
async def economy_withdraw_cmd(interaction: discord.Interaction, amount: str):
    try:
        account = phase2_store.withdraw(
            str(interaction.guild_id), str(interaction.user.id), amount,
            str(interaction.user))
    except ValueError as e:
        await _v6_error(interaction, "🏦 Withdraw", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "🏦 Withdrawn",
        f"Wallet {_coins(account['wallet'])} · Bank {_coins(account['bank'])}",
        colour=GREEN, footer_extra="Economy"), ephemeral=True)


@economy_group.command(name="transfer", description="Send wallet coins to a member")
@app_commands.describe(user="Member to pay", amount="Coins to send")
async def economy_transfer_cmd(interaction: discord.Interaction,
                               user: discord.Member, amount: int):
    if user.bot:
        await _v6_error(interaction, "🪙 Transfer", "Bots cannot hold coins.")
        return
    try:
        result = phase2_store.transfer(
            str(interaction.guild_id), str(interaction.user.id), str(user.id),
            amount, str(interaction.user), str(user))
    except ValueError as e:
        await _v6_error(interaction, "🪙 Transfer", str(e))
        return
    text = (f"{interaction.user.mention} sent {_coins(amount)} to "
            f"{user.mention}.")
    text += _achievements_text(interaction.guild_id, interaction.user.id,
                               str(interaction.user))
    await interaction.response.send_message(embed=_embed(
        "🎁 Coins sent", text, colour=GREEN, footer_extra="Economy"))


@economy_group.command(name="leaderboard", description="Richest members in this server")
async def economy_leaderboard_cmd(interaction: discord.Interaction):
    rows = phase2_store.leaderboard(str(interaction.guild_id), 10)
    if not rows or rows[0]["net_worth"] == 0:
        await interaction.response.send_message(embed=_empty(
            "🪙 Rich list", "Nobody has coins yet — try `/economy daily`."),
            ephemeral=True)
        return
    lines = [
        f"{_rank(i + 1)} <@{r['user_id']}> — {_coins(r['net_worth'])} "
        f"(wallet {r['wallet']:,} · bank {r['bank']:,})"
        for i, r in enumerate(rows)]
    await interaction.response.send_message(embed=_embed(
        "🪙 Rich list", "\n".join(lines), footer_extra="Economy"))


bot.tree.add_command(economy_group)

shop_group = app_commands.Group(
    name="shop", description="Server shop: buy items and roles with coins")


@shop_group.command(name="list", description="Items for sale in this server")
async def shop_list_cmd(interaction: discord.Interaction):
    items = phase2_store.list_shop_items(str(interaction.guild_id))
    if not items:
        await interaction.response.send_message(embed=_empty(
            "🛒 Shop", "The shop is empty. A mod adds items with "
            "`/shop add`."), ephemeral=True)
        return
    lines = []
    for item in items:
        stock = "unlimited" if item["stock"] == -1 else f"{item['stock']} left"
        role = f" · grants <@&{item['role_id']}>" if item["role_id"] else ""
        lines.append(
            f"**#{item['id']} {item['name']}** — {_coins(item['price'])} "
            f"· {stock}{role}"
            + (f"\n{item['description']}" if item["description"] else ""))
    await interaction.response.send_message(embed=_embed(
        "🛒 Server shop", "\n".join(lines)[:4000]
        + "\n\nBuy with `/shop buy item_id:<id>`.",
        footer_extra="Shop"))


@shop_group.command(name="add", description="Add a shop item (Manage Server)")
@app_commands.describe(name="Item name", price="Price in coins",
                       description="Item description",
                       role="Optional role granted on purchase",
                       stock="Stock count, -1 = unlimited (default)")
async def shop_add_cmd(interaction: discord.Interaction, name: str,
                       price: int, description: str = None,
                       role: discord.Role = None, stock: int = -1):
    if not await _require_manage_server(interaction):
        return
    if role is not None:
        me = interaction.guild.me
        ok, reason = can_assign_role(
            role.position, me.top_role.position if me else None,
            is_everyone=(role.id == interaction.guild.id),
            is_managed=role.managed)
        if not ok:
            await _v6_error(interaction, "🛒 Cannot add item", reason)
            return
    try:
        item = phase2_store.add_shop_item(
            str(interaction.guild_id), name, price, description or "",
            role_id=str(role.id) if role else None, stock=stock,
            created_by=str(interaction.user.id))
    except ValueError as e:
        await _v6_error(interaction, "🛒 Cannot add item", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "🛒 Item added",
        f"**#{item['id']} {item['name']}** — {_coins(item['price'])}"
        + (f", grants {role.mention}" if role else "") + ".",
        colour=GREEN, footer_extra="Shop"), ephemeral=True)


@shop_group.command(name="remove", description="Remove a shop item (Manage Server)")
@app_commands.describe(item_id="Item ID from /shop list")
async def shop_remove_cmd(interaction: discord.Interaction, item_id: int):
    if not await _require_manage_server(interaction):
        return
    try:
        phase2_store.remove_shop_item(str(interaction.guild_id), item_id)
    except ValueError as e:
        await _v6_error(interaction, "🛒 Cannot remove", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "🛒 Item removed", f"Item #{item_id} is no longer for sale. "
        "Owners keep it in their inventory.",
        colour=GREEN, footer_extra="Shop"), ephemeral=True)


@shop_group.command(name="buy", description="Buy a shop item with wallet coins")
@app_commands.describe(item_id="Item ID from /shop list", qty="Quantity")
async def shop_buy_cmd(interaction: discord.Interaction, item_id: int,
                       qty: int = 1):
    item = phase2_store.get_shop_item(item_id)
    role = None
    if item is not None and item.get("role_id"):
        role = interaction.guild.get_role(int(item["role_id"])) \
            if str(item["role_id"]).isdigit() else None
        me = interaction.guild.me
        if role is None or me is None or \
                not me.guild_permissions.manage_roles:
            await _v6_error(
                interaction, "🛒 Cannot buy",
                "That item grants a role I cannot assign right now "
                "(missing role or Manage Roles). No coins were taken.")
            return
        ok, reason = can_assign_role(
            role.position, me.top_role.position,
            is_everyone=(role.id == interaction.guild.id),
            is_managed=role.managed)
        if not ok:
            await _v6_error(interaction, "🛒 Cannot buy",
                            reason + " No coins were taken.")
            return
    try:
        result = phase2_store.buy_item(
            str(interaction.guild_id), str(interaction.user.id), item_id,
            qty=qty, username=str(interaction.user))
    except ValueError as e:
        await _v6_error(interaction, "🛒 Cannot buy", str(e))
        return
    role_text = ""
    if role is not None:
        try:
            await interaction.user.add_roles(
                role, reason="Universal Bot shop purchase")
            role_text = f"\nYou received the {role.mention} role."
        except discord.HTTPException:
            role_text = ("\n⚠️ Coins were taken but the role grant failed — "
                         "ask a mod to grant it manually.")
    text = (f"You bought **{result['qty']}× {result['item']['name']}** "
            f"for {_coins(result['total'])}.{role_text}\n"
            f"Wallet: {_coins(result['account']['wallet'])}")
    text += _achievements_text(interaction.guild_id, interaction.user.id,
                               str(interaction.user))
    await interaction.response.send_message(embed=_embed(
        "🛒 Purchase complete", text, colour=GREEN, footer_extra="Shop"))


@shop_group.command(name="inventory", description="Items you own")
@app_commands.describe(user="Member to check (default: you)")
async def shop_inventory_cmd(interaction: discord.Interaction,
                             user: discord.Member = None):
    member = user or interaction.user
    rows = phase2_store.list_inventory(str(interaction.guild_id),
                                       str(member.id))
    if not rows:
        await interaction.response.send_message(embed=_empty(
            "🎒 Inventory", f"{member.mention} owns nothing yet. "
            "See `/shop list`."), ephemeral=True)
        return
    lines = [f"**{r['qty']}× {r['name']}** (#{r['id']})" for r in rows]
    await interaction.response.send_message(embed=_embed(
        f"🎒 {member}'s inventory", "\n".join(lines),
        footer_extra="Shop"))


bot.tree.add_command(shop_group)

profile_group = app_commands.Group(
    name="profile", description="Member profiles, bios and achievements")


@profile_group.command(name="view", description="View a member profile card")
@app_commands.describe(user="Member to view (default: you)")
async def profile_view_cmd(interaction: discord.Interaction,
                           user: discord.Member = None):
    member = user or interaction.user
    profile = phase2_store.get_profile(str(interaction.guild_id),
                                       str(member.id))
    account = phase2_store.get_account(str(interaction.guild_id),
                                       str(member.id), str(member))
    progress, _newly = phase2_store.evaluate_achievements(
        str(interaction.guild_id), str(member.id), str(member))
    unlocked = [a for a in progress if a["unlocked"]]
    rank = universal_store.get_rank(str(interaction.guild_id), str(member.id))
    colour = parse_color(profile["color"]) if profile["color"] else BLURPLE
    embed = _embed(
        f"👤 {member}",
        profile["bio"] or "_No bio yet — set one with `/profile bio`._",
        colour=colour, footer_extra="Profile")
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.add_field(name="⭐ Level",
                    value=f"**{rank['level']}** ({rank['xp']:,} XP)",
                    inline=True)
    embed.add_field(name="🪙 Net worth", value=_coins(account["net_worth"]),
                    inline=True)
    embed.add_field(name="🏆 Achievements",
                    value=f"**{len(unlocked)}/{len(progress)}**",
                    inline=True)
    if unlocked:
        embed.add_field(name="🏅 Unlocked",
                        value=", ".join(a["name"] for a in unlocked),
                        inline=False)
    if member.joined_at:
        embed.add_field(name="📅 Joined",
                        value=_date_text(member.joined_at), inline=True)
    await interaction.response.send_message(embed=embed)


@profile_group.command(name="bio", description="Set your profile bio")
@app_commands.describe(text="Your bio (max 300 chars, empty clears)")
async def profile_bio_cmd(interaction: discord.Interaction, text: str = ""):
    try:
        profile = phase2_store.set_profile(
            str(interaction.guild_id), str(interaction.user.id), bio=text)
    except ValueError as e:
        await _v6_error(interaction, "👤 Bio", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "👤 Bio updated",
        profile["bio"] or "Your bio was cleared.",
        colour=GREEN, footer_extra="Profile"), ephemeral=True)


@profile_group.command(name="color",
                       description="Set your profile card colour")
@app_commands.describe(color="Hex colour like #FF0000, empty clears")
async def profile_color_cmd(interaction: discord.Interaction,
                            color: str = ""):
    try:
        profile = phase2_store.set_profile(
            str(interaction.guild_id), str(interaction.user.id), color=color)
    except ValueError as e:
        await _v6_error(interaction, "🎨 Colour", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "🎨 Colour updated",
        f"Profile colour: **{profile['color'] or 'default'}**",
        colour=parse_color(profile["color"]) if profile["color"] else GREEN,
        footer_extra="Profile"), ephemeral=True)


@profile_group.command(name="achievements",
                       description="Achievement progress and unlocks")
@app_commands.describe(user="Member to check (default: you)")
async def profile_achievements_cmd(interaction: discord.Interaction,
                                   user: discord.Member = None):
    member = user or interaction.user
    progress, _newly = phase2_store.evaluate_achievements(
        str(interaction.guild_id), str(member.id), str(member))
    lines = []
    for a in progress:
        pct = round(a["current"] / a["threshold"] * 100) if a["threshold"] else 100
        mark = "✅" if a["unlocked"] else "⬜"
        lines.append(
            f"{mark} **{a['name']}** — {a['description']}\n"
            f"`{_pct_bar(pct)}` {a['current']:,}/{a['threshold']:,}")
    await interaction.response.send_message(embed=_embed(
        f"🏆 {member}'s achievements", "\n".join(lines),
        footer_extra="Profile"))


bot.tree.add_command(profile_group)


# ---------- Universal Bot v6 Phase 3: starboard/birthdays/tempvoice/invites ----------
# 4 top-level groups, 17 subcommands.

async def _starboard_check(payload):
    if payload.guild_id is None:
        return
    cfg = phase3_store.get_starboard_config(str(payload.guild_id))
    if not cfg["enabled"] or not cfg.get("channel_id"):
        return
    if str(payload.emoji) != cfg["emoji"]:
        return
    if str(payload.channel_id) == str(cfg["channel_id"]):
        return  # never starboard the starboard
    guild = bot.get_guild(payload.guild_id)
    if guild is None:
        return
    channel = guild.get_channel(payload.channel_id)
    star_channel = guild.get_channel(int(cfg["channel_id"])) \
        if str(cfg["channel_id"]).isdigit() else None
    if channel is None or star_channel is None:
        return
    try:
        message = await channel.fetch_message(payload.message_id)
    except discord.HTTPException:
        return
    if message.author.bot:
        return
    count = 0
    for reaction in message.reactions:
        if str(reaction.emoji) == cfg["emoji"]:
            count = reaction.count
            break
    existing = phase3_store.get_starboard_post(
        str(guild.id), str(message.id))
    action = starboard_action(count, cfg["threshold"], existing is not None)
    if action == "none":
        return
    if action == "delete":
        try:
            posted = await star_channel.fetch_message(
                int(existing["starboard_message_id"]))
            await posted.delete()
        except (discord.HTTPException, TypeError, ValueError):
            pass
        phase3_store.delete_starboard_post(str(guild.id), str(message.id))
        return
    embed = _embed(
        f"{cfg['emoji']} {count} · Starboard",
        (message.content or "")[:2000] or "_No text (attachment/embed)_",
        colour=ORANGE, footer_extra="Starboard")
    embed.set_author(name=str(message.author),
                     icon_url=message.author.display_avatar.url)
    embed.add_field(name="🔗 Original",
                    value=f"[Jump to message]({message.jump_url}) "
                          f"in {channel.mention}", inline=False)
    for attachment in message.attachments:
        if (attachment.content_type or "").startswith("image/"):
            embed.set_image(url=attachment.url)
            break
    if action == "post":
        try:
            posted = await star_channel.send(embed=embed)
        except discord.HTTPException:
            return
        phase3_store.record_starboard_post(
            str(guild.id), str(channel.id), str(message.id),
            str(posted.id), str(message.author.id), count)
    else:  # update count on the existing post
        phase3_store.update_star_count(str(guild.id), str(message.id), count)
        try:
            posted = await star_channel.fetch_message(
                int(existing["starboard_message_id"]))
            await posted.edit(embed=embed)
        except (discord.HTTPException, TypeError, ValueError):
            pass


async def _birthday_loop():
    """Announce today's birthdays (UTC), checked every 30 minutes."""
    while True:
        try:
            for row in phase3_store.birthdays_today():
                guild = bot.get_guild(int(row["guild_id"])) \
                    if str(row["guild_id"]).isdigit() else None
                if guild is None:
                    continue
                cfg = phase3_store.get_birthday_config(row["guild_id"])
                if not cfg["enabled"] or not cfg.get("channel_id"):
                    continue
                channel = guild.get_channel(int(cfg["channel_id"])) \
                    if str(cfg["channel_id"]).isdigit() else None
                if channel is None:
                    continue
                age = ""
                if row.get("year"):
                    age = f" Turning **{datetime.now(timezone.utc).year - row['year']}**!"
                try:
                    await channel.send(
                        content=f"🎂 <@{row['user_id']}>",
                        embed=_embed(
                            "🎂 Happy birthday!",
                            f"Happy birthday <@{row['user_id']}>!{age} "
                            "Have an amazing day 🎉",
                            colour=GREEN, footer_extra="Birthdays"))
                    phase3_store.mark_birthday_announced(
                        row["guild_id"], row["user_id"])
                except discord.HTTPException:
                    pass
        except Exception as e:
            print(f"Birthday loop error: {e}")
        await asyncio.sleep(1800)


async def _snapshot_invites(guild):
    """Cache invite uses. Needs Manage Server; silently skips without."""
    try:
        invites = await guild.invites()
    except (discord.HTTPException, discord.Forbidden):
        return None
    rows = [{"code": inv.code, "uses": inv.uses or 0,
             "inviter_id": str(inv.inviter.id) if inv.inviter else ""}
            for inv in invites]
    phase3_store.replace_invite_snapshot(str(guild.id), rows)
    return rows


async def _detect_invite(member):
    guild = member.guild
    before = {code: row["uses"] for code, row in
              phase3_store.get_invite_snapshot(str(guild.id)).items()}
    rows = await _snapshot_invites(guild)
    if rows is None:
        phase3_store.credit_invite(str(guild.id), "", member_id=str(member.id))
        return
    after = {r["code"]: r["uses"] for r in rows}
    code = find_used_invite(before, after)
    inviter_id, inviter_name = "", ""
    if code:
        match = next((r for r in rows if r["code"] == code), None)
        if match and match["inviter_id"]:
            inviter_id = match["inviter_id"]
            inviter = guild.get_member(int(inviter_id)) \
                if inviter_id.isdigit() else None
            inviter_name = str(inviter) if inviter else ""
    phase3_store.credit_invite(
        str(guild.id), inviter_id, inviter_name,
        member_id=str(member.id), code=code or "")


async def _tempvoice_update(member, before, after):
    guild = member.guild
    if guild is None or member.bot:
        return
    cfg = phase3_store.get_tempvoice_config(str(guild.id))
    # Join-to-create: entering the hub spawns a personal channel.
    if after.channel is not None and cfg.get("hub_channel_id") and \
            str(after.channel.id) == str(cfg["hub_channel_id"]):
        me = guild.me
        if me is not None and me.guild_permissions.manage_channels:
            category = None
            if cfg.get("category_id"):
                found = guild.get_channel(int(cfg["category_id"])) \
                    if str(cfg["category_id"]).isdigit() else None
                if isinstance(found, discord.CategoryChannel):
                    category = found
            if category is None:
                category = after.channel.category
            try:
                channel = await guild.create_voice_channel(
                    render_tempvoice_name(cfg["name_template"],
                                          member.display_name),
                    category=category,
                    user_limit=cfg["default_limit"] or 0,
                    reason=f"Temp voice for {member}")
                phase3_store.register_tempvoice(
                    str(channel.id), str(guild.id), str(member.id))
                await member.move_to(channel)
            except discord.HTTPException:
                pass
    # Empty temp channels delete themselves.
    if before.channel is not None and \
            (after.channel is None or before.channel.id != after.channel.id):
        row = phase3_store.get_tempvoice(str(before.channel.id))
        if row is not None and len(before.channel.members) == 0:
            phase3_store.remove_tempvoice(str(before.channel.id))
            try:
                await before.channel.delete(reason="Temp voice empty")
            except discord.HTTPException:
                pass


starboard_group = app_commands.Group(
    name="starboard", description="Starboard: best messages, pinned by reactions")


@starboard_group.command(name="setup",
                         description="Set starboard channel/threshold/emoji (Manage Server)")
@app_commands.describe(channel="Channel starred messages post to",
                       threshold="Reactions needed (1-50, default 3)",
                       emoji="Reaction emoji (default ⭐)")
async def starboard_setup_cmd(interaction: discord.Interaction,
                              channel: discord.TextChannel = None,
                              threshold: int = None, emoji: str = None):
    if not await _require_manage_server(interaction):
        return
    try:
        cfg = phase3_store.set_starboard_config(
            str(interaction.guild_id),
            channel_id=str(channel.id) if channel else None,
            threshold=threshold, emoji=emoji)
    except ValueError as e:
        await _v6_error(interaction, "⭐ Starboard", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "⭐ Starboard set up",
        f"Messages with **{cfg['threshold']}× {cfg['emoji']}** post to "
        + (f"<#{cfg['channel_id']}>" if cfg["channel_id"]
           else "— set a channel to enable posting")
        + ".", colour=GREEN, footer_extra="Starboard"), ephemeral=True)


@starboard_group.command(name="config", description="Show starboard setup")
async def starboard_config_cmd(interaction: discord.Interaction):
    cfg = phase3_store.get_starboard_config(str(interaction.guild_id))
    await interaction.response.send_message(embed=_embed(
        "⭐ Starboard config",
        f"Channel: {f'<#{cfg['channel_id']}>' if cfg['channel_id'] else 'not set'}\n"
        f"Threshold: **{cfg['threshold']}** · Emoji: {cfg['emoji']} · "
        f"Enabled: **{'yes' if cfg['enabled'] else 'no'}**",
        footer_extra="Starboard"), ephemeral=True)


@starboard_group.command(name="top", description="Most-starred messages")
async def starboard_top_cmd(interaction: discord.Interaction):
    rows = phase3_store.top_starred(str(interaction.guild_id), 10)
    if not rows:
        await interaction.response.send_message(embed=_empty(
            "⭐ Starboard", "Nothing starred yet. React to a great "
            "message to start."), ephemeral=True)
        return
    cfg = phase3_store.get_starboard_config(str(interaction.guild_id))
    lines = []
    for i, r in enumerate(rows):
        link = (f"https://discord.com/channels/{interaction.guild_id}/"
                f"{r['source_channel_id']}/{r['source_message_id']}")
        lines.append(f"{_rank(i + 1)} {cfg['emoji']} **{r['star_count']}** · "
                     f"<@{r['author_id']}> · [message]({link})")
    await interaction.response.send_message(embed=_embed(
        "⭐ Top starred", "\n".join(lines), footer_extra="Starboard"))


bot.tree.add_command(starboard_group)

birthday_group = app_commands.Group(
    name="birthday", description="Birthdays: set yours, celebrate everyone's")


@birthday_group.command(name="setup",
                        description="Set birthday announcement channel (Manage Server)")
@app_commands.describe(channel="Channel birthday wishes post to")
async def birthday_setup_cmd(interaction: discord.Interaction,
                             channel: discord.TextChannel):
    if not await _require_manage_server(interaction):
        return
    phase3_store.set_birthday_config(str(interaction.guild_id),
                                     channel_id=str(channel.id))
    await interaction.response.send_message(embed=_embed(
        "🎂 Birthdays set up",
        f"Birthday wishes will post in {channel.mention} (UTC date). "
        "Members set theirs with `/birthday set`.",
        colour=GREEN, footer_extra="Birthdays"), ephemeral=True)


@birthday_group.command(name="set", description="Set your birthday")
@app_commands.describe(month="Month (1-12)", day="Day of month",
                       year="Optional birth year (shows age)")
async def birthday_set_cmd(interaction: discord.Interaction, month: int,
                           day: int, year: int = None):
    try:
        row = phase3_store.set_birthday(
            str(interaction.guild_id), str(interaction.user.id), month, day,
            year, str(interaction.user))
    except ValueError as e:
        await _v6_error(interaction, "🎂 Birthday", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "🎂 Birthday saved",
        f"Your birthday: **{birthday_text(row['month'], row['day'], row['year'])}** "
        f"(in {days_until_birthday(row['month'], row['day'])} day(s)).",
        colour=GREEN, footer_extra="Birthdays"), ephemeral=True)


@birthday_group.command(name="remove", description="Remove your birthday")
async def birthday_remove_cmd(interaction: discord.Interaction):
    removed = phase3_store.remove_birthday(
        str(interaction.guild_id), str(interaction.user.id))
    await interaction.response.send_message(embed=_embed(
        "🎂 Birthday removed" if removed else "🎂 No birthday set",
        "Your birthday was removed." if removed else
        "You have no birthday saved in this server.",
        colour=GREEN if removed else ORANGE, footer_extra="Birthdays"),
        ephemeral=True)


@birthday_group.command(name="list", description="All saved birthdays")
async def birthday_list_cmd(interaction: discord.Interaction):
    rows = phase3_store.list_birthdays(str(interaction.guild_id))
    if not rows:
        await interaction.response.send_message(embed=_empty(
            "🎂 Birthdays", "No birthdays saved yet — `/birthday set`."),
            ephemeral=True)
        return
    lines = [
        f"🎂 <@{r['user_id']}> — {birthday_text(r['month'], r['day'])} "
        f"({'today! 🎉' if r['days_until'] == 0 else f'in {r['days_until']}d'})"
        for r in rows[:25]]
    await interaction.response.send_message(embed=_embed(
        "🎂 Birthdays", "\n".join(lines), footer_extra="Birthdays"))


@birthday_group.command(name="upcoming", description="Next birthdays coming up")
async def birthday_upcoming_cmd(interaction: discord.Interaction):
    rows = phase3_store.list_birthdays(str(interaction.guild_id), limit=10)
    if not rows:
        await interaction.response.send_message(embed=_empty(
            "🎂 Upcoming birthdays", "No birthdays saved yet."),
            ephemeral=True)
        return
    lines = [
        f"{'🎉 **Today**' if r['days_until'] == 0 else f'In **{r['days_until']}d**'}"
        f" — <@{r['user_id']}> ({birthday_text(r['month'], r['day'])})"
        for r in rows]
    await interaction.response.send_message(embed=_embed(
        "🎂 Upcoming birthdays", "\n".join(lines),
        footer_extra="Birthdays"))


bot.tree.add_command(birthday_group)

tempvoice_group = app_commands.Group(
    name="tempvoice", description="Join-to-create temporary voice channels")


@tempvoice_group.command(name="setup",
                         description="Set join-to-create hub (Manage Server)")
@app_commands.describe(hub="Voice channel members join to spawn their own",
                       category="Category for temp channels (default: hub's)",
                       name_template="Name template, {user} = member name",
                       default_limit="Default user limit, 0 = unlimited")
async def tempvoice_setup_cmd(interaction: discord.Interaction,
                              hub: discord.VoiceChannel = None,
                              category: discord.CategoryChannel = None,
                              name_template: str = None,
                              default_limit: int = None):
    if not await _require_manage_server(interaction):
        return
    if hub is None and category is None and name_template is None \
            and default_limit is None:
        cfg = phase3_store.get_tempvoice_config(str(interaction.guild_id))
        await interaction.response.send_message(embed=_embed(
            "🎙️ Temp voice setup",
            f"Hub: {f'<#{cfg['hub_channel_id']}>' if cfg['hub_channel_id'] else 'not set'}\n"
            f"Name: `{cfg['name_template']}` · Default limit: "
            f"**{cfg['default_limit'] or 'unlimited'}**\n"
            "Set with `/tempvoice setup hub:#join-to-create`. "
            "I need **Manage Channels** + **Move Members**.",
            footer_extra="Temp voice"), ephemeral=True)
        return
    try:
        cfg = phase3_store.set_tempvoice_config(
            str(interaction.guild_id),
            hub_channel_id=str(hub.id) if hub else None,
            category_id=str(category.id) if category else None,
            name_template=name_template, default_limit=default_limit)
    except ValueError as e:
        await _v6_error(interaction, "🎙️ Temp voice", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "🎙️ Temp voice set up",
        f"Join <#{cfg['hub_channel_id']}> to spawn your own channel "
        f"(`{cfg['name_template']}`). Empty channels delete themselves. "
        "Owners: `/tempvoice name/limit/lock/unlock`.",
        colour=GREEN, footer_extra="Temp voice"), ephemeral=True)


def _tempvoice_for_owner(interaction):
    """(row, channel, error) for owner commands in a temp channel."""
    row = phase3_store.get_tempvoice(str(interaction.channel_id))
    # Slash commands can run from text chat; also accept the voice
    # channel the member is currently in.
    if row is None and interaction.user.voice and \
            interaction.user.voice.channel is not None:
        row = phase3_store.get_tempvoice(
            str(interaction.user.voice.channel.id))
    if row is None or str(row["guild_id"]) != str(interaction.guild_id):
        return None, None, ("Join your temp voice channel first, then "
                            "run this command.")
    perms = interaction.user.guild_permissions
    if not can_manage_tempvoice(interaction.user.id, row,
                                perms.manage_channels):
        return None, None, "Only the channel owner (or Manage Channels) can do that."
    channel = interaction.guild.get_channel(int(row["channel_id"])) \
        if str(row["channel_id"]).isdigit() else None
    if channel is None:
        return None, None, "That temp channel no longer exists."
    return row, channel, None


@tempvoice_group.command(name="name", description="Rename your temp voice channel")
@app_commands.describe(name="New channel name")
async def tempvoice_name_cmd(interaction: discord.Interaction, name: str):
    row, channel, error = _tempvoice_for_owner(interaction)
    if error:
        await _v6_error(interaction, "🎙️ Temp voice", error)
        return
    clean = render_tempvoice_name(name, interaction.user.display_name)
    try:
        await channel.edit(name=clean)
    except discord.HTTPException as e:
        await _v6_error(interaction, "🎙️ Temp voice", f"Discord said: {e}")
        return
    await interaction.response.send_message(embed=_embed(
        "🎙️ Renamed", f"Your channel is now **{clean}**.",
        colour=GREEN, footer_extra="Temp voice"), ephemeral=True)


@tempvoice_group.command(name="limit", description="Set your temp channel user limit")
@app_commands.describe(limit="0 = unlimited, max 99")
async def tempvoice_limit_cmd(interaction: discord.Interaction, limit: int):
    row, channel, error = _tempvoice_for_owner(interaction)
    if error:
        await _v6_error(interaction, "🎙️ Temp voice", error)
        return
    try:
        limit = validate_voice_limit(limit)
        await channel.edit(user_limit=limit)
    except (ValueError, discord.HTTPException) as e:
        await _v6_error(interaction, "🎙️ Temp voice", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "🎙️ Limit set",
        f"User limit: **{limit or 'unlimited'}**.",
        colour=GREEN, footer_extra="Temp voice"), ephemeral=True)


@tempvoice_group.command(name="lock", description="Lock your temp channel (no new joins)")
async def tempvoice_lock_cmd(interaction: discord.Interaction):
    row, channel, error = _tempvoice_for_owner(interaction)
    if error:
        await _v6_error(interaction, "🎙️ Temp voice", error)
        return
    try:
        await channel.set_permissions(
            interaction.guild.default_role, connect=False)
        phase3_store.set_tempvoice_locked(row["channel_id"], True)
    except discord.HTTPException as e:
        await _v6_error(interaction, "🎙️ Temp voice", f"Discord said: {e}")
        return
    await interaction.response.send_message(embed=_embed(
        "🔒 Locked", "Nobody new can join your channel. "
        "`/tempvoice unlock` to reopen.",
        colour=GREEN, footer_extra="Temp voice"), ephemeral=True)


@tempvoice_group.command(name="unlock", description="Unlock your temp channel")
async def tempvoice_unlock_cmd(interaction: discord.Interaction):
    row, channel, error = _tempvoice_for_owner(interaction)
    if error:
        await _v6_error(interaction, "🎙️ Temp voice", error)
        return
    try:
        await channel.set_permissions(
            interaction.guild.default_role, overwrite=None)
        phase3_store.set_tempvoice_locked(row["channel_id"], False)
    except discord.HTTPException as e:
        await _v6_error(interaction, "🎙️ Temp voice", f"Discord said: {e}")
        return
    await interaction.response.send_message(embed=_embed(
        "🔓 Unlocked", "Anyone can join your channel again.",
        colour=GREEN, footer_extra="Temp voice"), ephemeral=True)


@tempvoice_group.command(name="claim",
                         description="Claim ownership if the owner left")
async def tempvoice_claim_cmd(interaction: discord.Interaction):
    voice = interaction.user.voice
    if voice is None or voice.channel is None:
        await _v6_error(interaction, "🎙️ Temp voice",
                        "Join the temp voice channel first.")
        return
    row = phase3_store.get_tempvoice(str(voice.channel.id))
    if row is None:
        await _v6_error(interaction, "🎙️ Temp voice",
                        "That is not a temp channel.")
        return
    if str(row["owner_id"]) == str(interaction.user.id):
        await _v6_error(interaction, "🎙️ Temp voice",
                        "You already own this channel.")
        return
    if any(str(m.id) == str(row["owner_id"])
           for m in voice.channel.members):
        await _v6_error(interaction, "🎙️ Temp voice",
                        "The owner is still in the channel.")
        return
    phase3_store.set_tempvoice_owner(row["channel_id"],
                                     str(interaction.user.id))
    await interaction.response.send_message(embed=_embed(
        "🎙️ Claimed", f"{interaction.user.mention} now owns this channel.",
        colour=GREEN, footer_extra="Temp voice"))


bot.tree.add_command(tempvoice_group)

invites_group = app_commands.Group(
    name="invites", description="Invite tracker: who invited whom")


@invites_group.command(name="view", description="A member's invite stats")
@app_commands.describe(user="Member to check (default: you)")
async def invites_view_cmd(interaction: discord.Interaction,
                           user: discord.Member = None):
    member = user or interaction.user
    stats = phase3_store.get_invite_stats(str(interaction.guild_id),
                                          str(member.id))
    embed = _embed(f"✉️ {member}'s invites", footer_extra="Invites")
    embed.add_field(name="✅ Invites", value=str(stats["invites"]),
                    inline=True)
    embed.add_field(name="🚪 Left", value=str(stats["left_count"]),
                    inline=True)
    embed.add_field(name="📊 Net", value=str(stats["net"]), inline=True)
    if stats["invited_by"]:
        embed.add_field(name="👤 Invited by",
                        value=f"<@{stats['invited_by']}>", inline=True)
    embed.set_footer(text="Tracking needs my Manage Server permission "
                          "to read invite uses • Universal Bot")
    await interaction.response.send_message(embed=embed)


@invites_group.command(name="leaderboard", description="Top inviters")
async def invites_leaderboard_cmd(interaction: discord.Interaction):
    rows = phase3_store.invite_leaderboard(str(interaction.guild_id), 10)
    if not rows or rows[0]["invites"] == 0:
        await interaction.response.send_message(embed=_empty(
            "✉️ Invite leaderboard",
            "No invites tracked yet. Tracking starts when I can read "
            "invite uses (Manage Server) and members join."),
            ephemeral=True)
        return
    lines = [
        f"{_rank(i + 1)} <@{r['user_id']}> — **{r['net']}** net "
        f"({r['invites']} invited · {r['left_count']} left)"
        for i, r in enumerate(rows)]
    await interaction.response.send_message(embed=_embed(
        "✉️ Invite leaderboard", "\n".join(lines), footer_extra="Invites"))


@invites_group.command(name="reset",
                       description="Reset invite counts (Manage Server)")
@app_commands.describe(user="Member to reset (default: everyone)")
async def invites_reset_cmd(interaction: discord.Interaction,
                            user: discord.Member = None):
    if not await _require_manage_server(interaction):
        return
    count = phase3_store.reset_invites(
        str(interaction.guild_id), str(user.id) if user else None)
    await interaction.response.send_message(embed=_embed(
        "✉️ Invites reset",
        f"Reset {user.mention if user else 'everyone'} "
        f"({count} record(s) cleared).",
        colour=GREEN, footer_extra="Invites"), ephemeral=True)


bot.tree.add_command(invites_group)


# ---------- Universal Bot v6 Phase 4: games/fun ----------
# 1 top-level group (/game), 11 subcommands. Points, not coins.

game_group = app_commands.Group(
    name="game", description="Games: rps, slots, trivia, guess, hangman")


@game_group.command(name="rps", description="Rock paper scissors vs the bot")
@app_commands.describe(choice="Your throw")
@app_commands.choices(choice=[
    app_commands.Choice(name="🪨 Rock", value="rock"),
    app_commands.Choice(name="📄 Paper", value="paper"),
    app_commands.Choice(name="✂️ Scissors", value="scissors"),
])
async def game_rps_cmd(interaction: discord.Interaction,
                       choice: app_commands.Choice[str]):
    bot_choice = pick_rps()
    result = rps_result(choice.value, bot_choice)
    points = {"win": 30, "draw": 10, "lose": 0}[result]
    phase4_store.record_result(
        str(interaction.guild_id), str(interaction.user.id), "rps",
        result, points, str(interaction.user))
    headline = {"win": "🎉 You win!", "draw": "🤝 Draw!",
                "lose": "😅 Bot wins!"}[result]
    await interaction.response.send_message(embed=_embed(
        f"✂️ Rock paper scissors — {headline}",
        f"You: {RPS_EMOJI[choice.value]} **{choice.value}** · "
        f"Bot: {RPS_EMOJI[bot_choice]} **{bot_choice}**\n"
        f"+**{points}** game points.",
        colour=GREEN if result == "win" else ORANGE, footer_extra="Games"))


@game_group.command(name="slots", description="Spin the slots for game points")
async def game_slots_cmd(interaction: discord.Interaction):
    spin = slots_spin()
    phase4_store.record_result(
        str(interaction.guild_id), str(interaction.user.id), "slots",
        "win" if spin["payout"] else "lose", spin["payout"],
        str(interaction.user))
    headline = {"triple": "🎰 JACKPOT — three of a kind!",
                "pair": "🎰 A pair!",
                "none": "🎰 No match"}[spin["kind"]]
    await interaction.response.send_message(embed=_embed(
        headline,
        f"**{' | '.join(spin['reels'])}**\n"
        + (f"You won **{spin['payout']}** game points!"
           if spin["payout"] else "Better luck next spin."),
        colour=GREEN if spin["payout"] else ORANGE, footer_extra="Games"))


@game_group.command(name="trivia",
                    description="Trivia question — first correct answer wins")
async def game_trivia_cmd(interaction: discord.Interaction):
    question = pick_trivia()
    session = phase4_store.create_session(
        str(interaction.guild_id), str(interaction.user.id), "trivia",
        {"index": question["index"], "wrong_users": []},
        channel_id=str(interaction.channel_id), ttl_seconds=600)
    embed = _embed(
        "🧠 Trivia",
        f"**{question['question']}**\n\n"
        + "\n".join(f"**{'ABCD'[i]}.** {opt}"
                    for i, opt in enumerate(question["options"]))
        + "\n\nFirst correct tap wins **50** points. One try each!",
        footer_extra="Games")
    view = _v6_view([
        (f"{'ABCD'[i]}. {opt}"[:80], f"v6game:trivia:{session['id']}:{i}",
         discord.ButtonStyle.primary, None)
        for i, opt in enumerate(question["options"])])
    await interaction.response.send_message(embed=embed, view=view)
    message = await interaction.original_response()
    phase4_store.update_session(session["id"], session["data"],
                                message_id=str(message.id))


async def _trivia_button(interaction, session_id, option_index):
    session = phase4_store.get_session(session_id)
    if session is None or session["done"] or \
            str(session["guild_id"]) != str(interaction.guild_id):
        await _v6_error(interaction, "🧠 Trivia",
                        "That trivia round is over. Start `/game trivia`.")
        return
    data = session["data"]
    wrong_users = data.get("wrong_users", [])
    if str(interaction.user.id) in wrong_users:
        await _v6_error(interaction, "🧠 Trivia",
                        "You already used your one try this round.")
        return
    question = pick_trivia(data["index"])
    if trivia_answer(data["index"], option_index):
        phase4_store.update_session(session_id, data, done=True)
        phase4_store.record_result(
            str(interaction.guild_id), str(interaction.user.id), "trivia",
            "win", 50, str(interaction.user))
        embed = _embed(
            "🧠 Trivia — correct! 🎉",
            f"**{question['question']}**\n"
            f"Answer: **{'ABCD'[question['correct']]}. "
            f"{question['options'][question['correct']]}**\n"
            f"{interaction.user.mention} wins **50** game points!",
            colour=GREEN, footer_extra="Games")
        try:
            await interaction.response.edit_message(embed=embed, view=None)
        except discord.HTTPException:
            await interaction.response.send_message(
                embed=embed, ephemeral=True)
    else:
        wrong_users.append(str(interaction.user.id))
        data["wrong_users"] = wrong_users
        phase4_store.update_session(session_id, data)
        phase4_store.record_result(
            str(interaction.guild_id), str(interaction.user.id), "trivia",
            "lose", 0, str(interaction.user))
        await _v6_error(interaction, "🧠 Wrong answer",
                        "Not that one — others can still try!")


@game_group.command(name="guess_start",
                    description="Start a guess-the-number game (1-100)")
async def game_guess_start_cmd(interaction: discord.Interaction):
    phase4_store.create_session(
        str(interaction.guild_id), str(interaction.user.id), "guess",
        new_guess_game(), channel_id=str(interaction.channel_id))
    await interaction.response.send_message(embed=_embed(
        "🔢 Guess the number",
        "I picked a number **1-100**. Guess with `/game guess number:<n>`. "
        "10 attempts — fewer guesses, more points!",
        footer_extra="Games"), ephemeral=True)


@game_group.command(name="guess", description="Guess the secret number")
@app_commands.describe(number="Your guess (1-100)")
async def game_guess_cmd(interaction: discord.Interaction, number: int):
    session = phase4_store.active_session(
        str(interaction.guild_id), str(interaction.user.id), "guess")
    if session is None:
        await _v6_error(interaction, "🔢 No game",
                        "Start with `/game guess_start` first.")
        return
    try:
        result = guess_number(session["data"], number)
    except ValueError as e:
        await _v6_error(interaction, "🔢 Guess", str(e))
        return
    game = result["game"]
    phase4_store.update_session(session["id"], game, done=game["done"])
    if result["result"] == "correct":
        phase4_store.record_result(
            str(interaction.guild_id), str(interaction.user.id), "guess",
            "win", result["points"], str(interaction.user))
        text = (f"🎉 Correct! The number was **{game['secret']}** — "
                f"{game['attempts']} attempt(s), "
                f"+**{result['points']}** points.")
        colour = GREEN
    elif result["result"] == "out":
        phase4_store.record_result(
            str(interaction.guild_id), str(interaction.user.id), "guess",
            "lose", 0, str(interaction.user))
        text = (f"😅 Out of attempts! The number was **{game['secret']}**. "
                "Start again with `/game guess_start`.")
        colour = RED
    else:
        hint = "higher ⬆️" if result["result"] == "low" else "lower ⬇️"
        text = (f"**{number}** is too {result['result']} — go {hint}. "
                f"Attempt {game['attempts']}/10.")
        colour = ORANGE
    await interaction.response.send_message(embed=_embed(
        "🔢 Guess the number", text, colour=colour, footer_extra="Games"),
        ephemeral=True)


@game_group.command(name="hangman", description="Start a hangman game")
async def game_hangman_cmd(interaction: discord.Interaction):
    game = new_hangman()
    phase4_store.create_session(
        str(interaction.guild_id), str(interaction.user.id), "hangman",
        game, channel_id=str(interaction.channel_id))
    await interaction.response.send_message(embed=_embed(
        "🪢 Hangman",
        f"Word: **`{hangman_display(game)}`** ({len(game['word'])} letters)\n"
        "Guess with `/game hangman_guess letter:<a-z>`. "
        "6 wrong guesses allowed.",
        footer_extra="Games"), ephemeral=True)


@game_group.command(name="hangman_guess", description="Guess a hangman letter")
@app_commands.describe(letter="A single letter")
async def game_hangman_guess_cmd(interaction: discord.Interaction,
                                 letter: str):
    session = phase4_store.active_session(
        str(interaction.guild_id), str(interaction.user.id), "hangman")
    if session is None:
        await _v6_error(interaction, "🪢 No game",
                        "Start with `/game hangman` first.")
        return
    try:
        result = hangman_guess(session["data"], letter)
    except ValueError as e:
        await _v6_error(interaction, "🪢 Hangman", str(e))
        return
    game = result["game"]
    phase4_store.update_session(session["id"], game, done=game["done"])
    lives = "❤️" * (6 - game["wrong"]) + "🖤" * game["wrong"]
    guessed = ", ".join(game["guessed"]) or "—"
    if result["result"] == "won":
        phase4_store.record_result(
            str(interaction.guild_id), str(interaction.user.id), "hangman",
            "win", result["points"], str(interaction.user))
        text = (f"🎉 You got it: **{game['word']}**! "
                f"+**{result['points']}** points.")
        colour = GREEN
    elif result["result"] == "lost":
        phase4_store.record_result(
            str(interaction.guild_id), str(interaction.user.id), "hangman",
            "lose", 0, str(interaction.user))
        text = f"😅 Out of lives! The word was **{game['word']}**."
        colour = RED
    else:
        label = {"hit": "✅ Hit!", "miss": "❌ Miss.",
                 "repeat": "↩️ Already guessed."}[result["result"]]
        text = (f"{label}\nWord: **`{result['display']}`**\n"
                f"Lives: {lives}\nGuessed: {guessed}")
        colour = ORANGE
    await interaction.response.send_message(embed=_embed(
        "🪢 Hangman", text, colour=colour, footer_extra="Games"),
        ephemeral=True)


@game_group.command(name="stats", description="Your game stats and points")
@app_commands.describe(user="Member to check (default: you)")
async def game_stats_cmd(interaction: discord.Interaction,
                         user: discord.Member = None):
    member = user or interaction.user
    rows = phase4_store.get_stats(str(interaction.guild_id), str(member.id))
    total = phase4_store.total_points(str(interaction.guild_id),
                                      str(member.id))
    if not rows:
        await interaction.response.send_message(embed=_empty(
            "🎮 Game stats", f"{member.mention} has not played yet — "
            "try `/game rps`."), ephemeral=True)
        return
    lines = [
        f"**{r['game']}** — {r['played']} played · {r['wins']}W/"
        f"{r['losses']}L/{r['draws']}D · **{r['points']}** pts"
        for r in rows]
    await interaction.response.send_message(embed=_embed(
        f"🎮 {member}'s game stats",
        "\n".join(lines) + f"\n\n🏆 Total: **{total}** game points",
        footer_extra="Games"))


@game_group.command(name="leaderboard", description="Top game points")
async def game_leaderboard_cmd(interaction: discord.Interaction):
    rows = phase4_store.leaderboard(str(interaction.guild_id), 10)
    if not rows or rows[0]["points"] == 0:
        await interaction.response.send_message(embed=_empty(
            "🎮 Game leaderboard", "No points yet — play `/game trivia`."),
            ephemeral=True)
        return
    lines = [
        f"{_rank(i + 1)} <@{r['user_id']}> — **{r['points']}** pts "
        f"({r['wins']} wins · {r['played']} played)"
        for i, r in enumerate(rows)]
    await interaction.response.send_message(embed=_embed(
        "🎮 Game leaderboard", "\n".join(lines), footer_extra="Games"))


@game_group.command(name="joke", description="A random joke")
async def game_joke_cmd(interaction: discord.Interaction):
    await interaction.response.send_message(embed=_embed(
        "😂 Joke", pick_joke(), colour=ORANGE, footer_extra="Fun"))


@game_group.command(name="fact", description="A random fun fact")
async def game_fact_cmd(interaction: discord.Interaction):
    await interaction.response.send_message(embed=_embed(
        "💡 Fun fact", pick_fact(), footer_extra="Fun"))


bot.tree.add_command(game_group)


# ---------- Universal Bot v6 Phase 5: tools/automod/rewards ----------
# 3 top-level groups (/tools /automod /rewards), 18 subcommands.

tools_group = app_commands.Group(
    name="tools", description="Utility: calculator, timestamp, colour, todos")


@tools_group.command(name="calc", description="Safe calculator (+ - * / % parentheses)")
@app_commands.describe(expression="e.g. (12 + 8) * 3 / 2")
async def tools_calc_cmd(interaction: discord.Interaction, expression: str):
    try:
        result = calculate(expression)
    except ValueError as e:
        await _v6_error(interaction, "🧮 Calculator", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "🧮 Calculator", f"`{expression[:200]}` = **{result}**",
        footer_extra="Tools"))


@tools_group.command(name="timestamp",
                     description="Discord timestamp formats for a date/time")
@app_commands.describe(value="Unix timestamp or ISO date (UTC), e.g. 2026-12-25T18:00:00Z")
async def tools_timestamp_cmd(interaction: discord.Interaction, value: str):
    try:
        formats = discord_timestamp_formats(parse_timestamp(value))
    except ValueError as e:
        await _v6_error(interaction, "🕐 Timestamp", str(e))
        return
    lines = [
        f"Relative {formats['relative']} — `{formats['relative']}`",
        f"Short {formats['short']} — `{formats['short']}`",
        f"Long {formats['long']} — `{formats['long']}`",
        f"Date {formats['date']} — `{formats['date']}`",
        f"Time {formats['time']} — `{formats['time']}`",
        f"Epoch: `{formats['epoch']}`",
    ]
    await interaction.response.send_message(embed=_embed(
        "🕐 Discord timestamp", "\n".join(lines), footer_extra="Tools"))


@tools_group.command(name="color", description="Colour info for a hex code")
@app_commands.describe(color="Hex colour like #5865F2")
async def tools_color_cmd(interaction: discord.Interaction, color: str):
    try:
        info = color_info(color)
    except ValueError as e:
        await _v6_error(interaction, "🎨 Colour", str(e))
        return
    embed = _embed(
        f"🎨 {info['hex']}",
        f"RGB: **{info['rgb']}**\nInteger: **{info['int']}**\n"
        f"Luminance: **{info['luminance']}** · readable text on it: "
        f"**{info['text_on_it']}**",
        colour=info["int"], footer_extra="Tools")
    await interaction.response.send_message(embed=embed)


@tools_group.command(name="choose", description="Pick one option at random")
@app_commands.describe(options="Comma-separated options, e.g. pizza, burger, sushi")
async def tools_choose_cmd(interaction: discord.Interaction, options: str):
    try:
        picked = choose_option(options.split(","))
    except ValueError as e:
        await _v6_error(interaction, "🎯 Choose", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "🎯 I choose…", f"**{picked}**", colour=GREEN, footer_extra="Tools"))


@tools_group.command(name="todo_add", description="Add a personal todo")
@app_commands.describe(text="What needs doing?")
async def tools_todo_add_cmd(interaction: discord.Interaction, text: str):
    try:
        todo = phase5_store.add_todo(
            str(interaction.guild_id), str(interaction.user.id), text)
    except ValueError as e:
        await _v6_error(interaction, "📝 Todo", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "📝 Todo added", f"**#{todo['id']}** {todo['text']}",
        colour=GREEN, footer_extra="Tools"), ephemeral=True)


@tools_group.command(name="todo_list", description="Your open todos")
async def tools_todo_list_cmd(interaction: discord.Interaction):
    rows = phase5_store.list_todos(str(interaction.guild_id),
                                   str(interaction.user.id))
    if not rows:
        await interaction.response.send_message(embed=_empty(
            "📝 Todos", "Nothing open. Add one with `/tools todo_add`."),
            ephemeral=True)
        return
    lines = [f"⬜ **#{r['id']}** {r['text']}" for r in rows]
    await interaction.response.send_message(embed=_embed(
        "📝 Your todos", "\n".join(lines)[:4000]
        + "\n\nFinish with `/tools todo_done todo_id:<id>`.",
        footer_extra="Tools"), ephemeral=True)


@tools_group.command(name="todo_done", description="Mark a todo done")
@app_commands.describe(todo_id="Todo ID from /tools todo_list")
async def tools_todo_done_cmd(interaction: discord.Interaction,
                              todo_id: int):
    try:
        phase5_store.complete_todo(
            str(interaction.guild_id), str(interaction.user.id), todo_id)
    except ValueError as e:
        await _v6_error(interaction, "📝 Todo", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "✅ Todo done", f"Todo #{todo_id} complete. Nice work!",
        colour=GREEN, footer_extra="Tools"), ephemeral=True)


@tools_group.command(name="todo_remove", description="Delete a todo")
@app_commands.describe(todo_id="Todo ID from /tools todo_list")
async def tools_todo_remove_cmd(interaction: discord.Interaction,
                                todo_id: int):
    try:
        phase5_store.remove_todo(
            str(interaction.guild_id), str(interaction.user.id), todo_id)
    except ValueError as e:
        await _v6_error(interaction, "📝 Todo", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "🗑️ Todo removed", f"Todo #{todo_id} deleted.",
        colour=GREEN, footer_extra="Tools"), ephemeral=True)


bot.tree.add_command(tools_group)

automod_group = app_commands.Group(
    name="automod", description="AutoMod configuration for this server")


def _automod_config_embed(guild_id):
    cfg = phase5_store.get_automod_config(str(guild_id))
    words = cfg["blocked_words"]
    embed = _embed("🤖 AutoMod config", footer_extra="AutoMod")
    embed.add_field(name="⚙️ Enabled",
                    value="**yes**" if cfg["enabled"] else "**no**",
                    inline=True)
    embed.add_field(name="🔁 Spam",
                    value=f">{cfg['spam_limit']} msgs / "
                          f"{cfg['spam_window_seconds']}s", inline=True)
    embed.add_field(name="📣 Mentions",
                    value=f"max {cfg['mention_limit']}", inline=True)
    embed.add_field(name="🔠 Caps",
                    value=f">{cfg['caps_percent']}% caps, "
                          f"{cfg['caps_min_length']}+ chars", inline=True)
    embed.add_field(name="🔗 Invite links",
                    value="blocked" if cfg["block_invites"] else "allowed",
                    inline=True)
    embed.add_field(name="🛡️ Exempt role",
                    value=f"<@&{cfg['exempt_role_id']}>"
                    if cfg["exempt_role_id"] else "none (mods exempt)",
                    inline=True)
    embed.add_field(
        name=f"🚫 Blocked words ({len(words)})",
        value=(", ".join(f"`{w}`" for w in words[:30])[:1000]
               if words else "none — `/automod word_add`"),
        inline=False)
    if not cfg["configured"]:
        embed.add_field(
            name="ℹ️ Defaults",
            value="Using .env/default settings until a mod runs "
                  "`/automod set`.", inline=False)
    return embed


@automod_group.command(name="config", description="Show AutoMod settings")
async def automod_config_cmd(interaction: discord.Interaction):
    await interaction.response.send_message(
        embed=_automod_config_embed(interaction.guild_id), ephemeral=True)


@automod_group.command(name="set",
                       description="Change AutoMod settings (Manage Server)")
@app_commands.describe(enabled="Turn AutoMod on/off",
                       spam_limit="Messages allowed in the spam window (2-50)",
                       spam_window="Spam window seconds (1-60)",
                       mention_limit="Max mentions per message (1-50)",
                       caps_percent="Caps % that triggers (10-100)",
                       block_invites="Block Discord invite links")
async def automod_set_cmd(interaction: discord.Interaction,
                          enabled: bool = None, spam_limit: int = None,
                          spam_window: int = None,
                          mention_limit: int = None,
                          caps_percent: int = None,
                          block_invites: bool = None):
    if not await _require_manage_server(interaction):
        return
    try:
        phase5_store.set_automod_config(
            str(interaction.guild_id), enabled=enabled,
            spam_limit=spam_limit, spam_window_seconds=spam_window,
            mention_limit=mention_limit, caps_percent=caps_percent,
            block_invites=block_invites)
    except ValueError as e:
        await _v6_error(interaction, "🤖 AutoMod", str(e))
        return
    await interaction.response.send_message(
        embed=_automod_config_embed(interaction.guild_id), ephemeral=True)


@automod_group.command(name="word_add",
                       description="Block a word (Manage Server)")
@app_commands.describe(word="Word/phrase to block (case-insensitive)")
async def automod_word_add_cmd(interaction: discord.Interaction, word: str):
    if not await _require_manage_server(interaction):
        return
    try:
        cfg = phase5_store.add_blocked_word(str(interaction.guild_id), word)
    except ValueError as e:
        await _v6_error(interaction, "🤖 AutoMod", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "🚫 Word blocked",
        f"`{word.strip().lower()}` blocked "
        f"({len(cfg['blocked_words'])} word(s) total). Messages containing "
        "it are deleted and warned.",
        colour=GREEN, footer_extra="AutoMod"), ephemeral=True)


@automod_group.command(name="word_remove",
                       description="Unblock a word (Manage Server)")
@app_commands.describe(word="Word to unblock")
async def automod_word_remove_cmd(interaction: discord.Interaction,
                                  word: str):
    if not await _require_manage_server(interaction):
        return
    try:
        cfg = phase5_store.remove_blocked_word(
            str(interaction.guild_id), word)
    except ValueError as e:
        await _v6_error(interaction, "🤖 AutoMod", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "✅ Word unblocked",
        f"`{word.strip().lower()}` removed "
        f"({len(cfg['blocked_words'])} word(s) left).",
        colour=GREEN, footer_extra="AutoMod"), ephemeral=True)


@automod_group.command(name="word_list", description="List blocked words")
async def automod_word_list_cmd(interaction: discord.Interaction):
    cfg = phase5_store.get_automod_config(str(interaction.guild_id))
    words = cfg["blocked_words"]
    await interaction.response.send_message(embed=_embed(
        f"🚫 Blocked words ({len(words)})",
        ", ".join(f"`{w}`" for w in words)[:4000] if words else
        "No blocked words. A mod adds them with `/automod word_add`.",
        footer_extra="AutoMod"), ephemeral=True)


@automod_group.command(name="exempt_role",
                       description="Role exempt from AutoMod (Manage Server)")
@app_commands.describe(role="Exempt role (omit to clear)")
async def automod_exempt_cmd(interaction: discord.Interaction,
                             role: discord.Role = None):
    if not await _require_manage_server(interaction):
        return
    phase5_store.set_automod_config(
        str(interaction.guild_id),
        exempt_role_id=str(role.id) if role else "")
    await interaction.response.send_message(embed=_embed(
        "🛡️ AutoMod exemption",
        f"{role.mention} is now exempt from AutoMod." if role else
        "Exempt role cleared (mods/admins are still exempt).",
        colour=GREEN, footer_extra="AutoMod"), ephemeral=True)


bot.tree.add_command(automod_group)

rewards_group = app_commands.Group(
    name="rewards", description="Level-up role rewards")


@rewards_group.command(name="add",
                       description="Set role reward for a level (Manage Server)")
@app_commands.describe(level="Level that earns the role",
                       role="Role granted on reaching the level")
async def rewards_add_cmd(interaction: discord.Interaction, level: int,
                          role: discord.Role):
    if not await _require_manage_server(interaction):
        return
    me = interaction.guild.me
    ok, reason = can_assign_role(
        role.position, me.top_role.position if me else None,
        is_everyone=(role.id == interaction.guild.id),
        is_managed=role.managed)
    if not ok:
        await _v6_error(interaction, "⭐ Level rewards", reason)
        return
    try:
        phase5_store.set_level_reward(
            str(interaction.guild_id), level, str(role.id))
    except ValueError as e:
        await _v6_error(interaction, "⭐ Level rewards", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "⭐ Level reward set",
        f"Reaching **level {level}** grants {role.mention}. "
        "Members already past it can claim with `/rewards check`.",
        colour=GREEN, footer_extra="Level rewards"), ephemeral=True)


@rewards_group.command(name="remove",
                       description="Remove a level reward (Manage Server)")
@app_commands.describe(level="Level to remove the reward from")
async def rewards_remove_cmd(interaction: discord.Interaction, level: int):
    if not await _require_manage_server(interaction):
        return
    try:
        phase5_store.remove_level_reward(str(interaction.guild_id), level)
    except ValueError as e:
        await _v6_error(interaction, "⭐ Level rewards", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "⭐ Level reward removed",
        f"Level {level} no longer grants a role. Members keep roles "
        "they already earned.", colour=GREEN,
        footer_extra="Level rewards"), ephemeral=True)


@rewards_group.command(name="list", description="List level role rewards")
async def rewards_list_cmd(interaction: discord.Interaction):
    rows = phase5_store.list_level_rewards(str(interaction.guild_id))
    if not rows:
        await interaction.response.send_message(embed=_empty(
            "⭐ Level rewards",
            "No rewards yet. A mod sets them with `/rewards add`."),
            ephemeral=True)
        return
    lines = [f"**Level {r['level']}** → <@&{r['role_id']}>" for r in rows]
    await interaction.response.send_message(embed=_embed(
        "⭐ Level rewards", "\n".join(lines), footer_extra="Level rewards"))


@rewards_group.command(name="check",
                       description="Claim any level rewards you have earned")
async def rewards_check_cmd(interaction: discord.Interaction):
    rank = universal_store.get_rank(str(interaction.guild_id),
                                    str(interaction.user.id))
    granted = await _grant_level_rewards(
        interaction.guild, interaction.user, rank["level"])
    if granted:
        text = ("Granted: " + ", ".join(r.mention for r in granted)
                + f" (you are level **{rank['level']}**).")
    else:
        text = (f"You are level **{rank['level']}** and already hold every "
                "reward up to your level (or none are set).")
    await interaction.response.send_message(embed=_embed(
        "⭐ Level rewards", text, colour=GREEN,
        footer_extra="Level rewards"), ephemeral=True)


bot.tree.add_command(rewards_group)


async def _grant_level_rewards(guild, member, level):
    """Grant every reward role at/below level the member lacks.
    Returns granted roles. Hierarchy/permission failures are skipped."""
    granted = []
    me = guild.me
    if me is None or not me.guild_permissions.manage_roles:
        return granted
    for row in phase5_store.rewards_up_to(str(guild.id), level):
        role = guild.get_role(int(row["role_id"])) \
            if str(row["role_id"]).isdigit() else None
        if role is None or role in member.roles:
            continue
        ok, _reason = can_assign_role(
            role.position, me.top_role.position,
            is_everyone=(role.id == guild.id), is_managed=role.managed)
        if not ok:
            continue
        try:
            await member.add_roles(
                role, reason=f"Level {row['level']} reward")
            granted.append(role)
        except discord.HTTPException:
            pass
    return granted


# ---------- Universal Bot v6 Phase 6: dashboard/setup/help ----------
# 2 top-level groups (/dashboard /setup), 5 subcommands + searchable /help.

def _setup_state(guild):
    settings = _guild_settings(guild)
    ticket_cfg = _ticket_cfg(guild.id)
    return {
        "welcome": _welcome_channel(guild, settings) is not None,
        "suggestions": _suggestions_channel(guild, settings) is not None,
        "mod_log": _mod_log_channel(guild) is not None,
        "tickets": bool(ticket_cfg.get("category_id")
                        or ticket_cfg.get("support_role_id")),
        "starboard": bool(phase3_store.get_starboard_config(
            str(guild.id)).get("channel_id")),
        "birthdays": bool(phase3_store.get_birthday_config(
            str(guild.id)).get("channel_id")),
        "tempvoice": bool(phase3_store.get_tempvoice_config(
            str(guild.id)).get("hub_channel_id")),
        "automod": phase5_store.get_automod_config(
            str(guild.id))["configured"],
        "rewards": bool(phase5_store.list_level_rewards(str(guild.id))),
        "shop": bool(phase2_store.list_shop_items(str(guild.id), 1)),
        "role_panels": bool(phase1_store.list_role_panels(
            str(guild.id), 1)),
        "autorole": bool(settings.get("autorole_id")),
    }


dashboard_group = app_commands.Group(
    name="dashboard", description="Server dashboard summary and export")


@dashboard_group.command(name="summary",
                         description="v6 feature counts + setup progress")
async def dashboard_summary_cmd(interaction: discord.Interaction):
    counts = guild_counts(config.DB_PATH, str(interaction.guild_id))
    setup = evaluate_setup(_setup_state(interaction.guild))
    embed = _embed(
        "📊 Dashboard summary",
        f"Setup: `{_pct_bar(setup['pct'], width=20)}` "
        f"**{setup['pct']}%** ({setup['done']}/{setup['total']}) — "
        "`/setup check` for details.",
        footer_extra="Dashboard")
    fields = [
        ("🎫 Open tickets", counts["tickets_open"]),
        ("🎉 Active giveaways", counts["giveaways_active"]),
        ("🎭 Role panels", counts["role_panels"]),
        ("🪙 Coins in circulation", f"{counts['coins_in_circulation']:,}"),
        ("🛒 Shop items", counts["shop_items"]),
        ("⭐ Starboard posts", counts["starboard_posts"]),
        ("🎂 Birthdays saved", counts["birthdays_saved"]),
        ("🎙️ Temp voice active", counts["tempvoice_active"]),
        ("✉️ Invites tracked", counts["invites_tracked"]),
        ("🎮 Game points", f"{counts['game_points_total']:,}"),
        ("⭐ Level rewards", counts["level_rewards"]),
        ("📝 Open todos", counts["todos_open"]),
    ]
    for name, value in fields:
        embed.add_field(name=name, value=f"**{value}**", inline=True)
    await interaction.response.send_message(embed=embed)


@dashboard_group.command(name="export",
                         description="Download upgraded dashboard JSON (mod only)")
@app_commands.describe(days="Activity period in days (7, 14, 30 or 90)")
async def dashboard_export_v6_cmd(interaction: discord.Interaction,
                                  days: int = 30):
    if not await _require_mod(interaction):
        return
    days = _days(days)
    base = store.get_dashboard_bundle(
        str(interaction.guild_id), days,
        interaction.guild.member_count if interaction.guild else None)
    bundle = build_dashboard_bundle(
        base, str(interaction.guild_id),
        guild_counts(config.DB_PATH, str(interaction.guild_id)),
        evaluate_setup(_setup_state(interaction.guild)),
        version=BOT_VERSION)
    file = discord.File(
        io.BytesIO(json.dumps(bundle, indent=2).encode("utf-8")),
        filename=f"dashboard-bundle-v6-{days}d.json")
    await interaction.response.send_message(
        embed=_embed(
            "⬇️ Dashboard export (v6)",
            "JSON bundle attached: activity analytics plus a "
            "`universal_bot` section with v6 counts, setup progress "
            "and command totals.", days=days, colour=GREEN,
            footer_extra="Dashboard"),
        file=file, ephemeral=True)


bot.tree.add_command(dashboard_group)

setup_group = app_commands.Group(
    name="setup", description="Setup wizard: check, apply, guides")


@setup_group.command(name="check", description="Setup checklist for this server")
async def setup_check_cmd(interaction: discord.Interaction):
    setup = evaluate_setup(_setup_state(interaction.guild))
    lines = [
        f"{'✅' if item['done'] else '⬜'} **{item['label']}**"
        + ("" if item["done"] else f" — {item['fix']}")
        for item in setup["items"]]
    embed = _embed(
        "🧭 Setup checklist",
        f"`{_pct_bar(setup['pct'], width=20)}` **{setup['pct']}%** "
        f"({setup['done']}/{setup['total']})\n\n" + "\n".join(lines),
        colour=GREEN if setup["pct"] == 100 else ORANGE,
        footer_extra="Setup wizard")
    if setup["next"]:
        embed.add_field(
            name="👉 Next steps",
            value="\n".join(f"• {i['label']}: {i['fix']}"
                            for i in setup["next"]),
            inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@setup_group.command(
    name="apply",
    description="Create standard channels safely (Manage Server)")
@app_commands.describe(
    confirm="Must be True — creates missing welcome/suggestions/"
            "mod-log/starboard/birthdays channels + ticket category "
            "+ temp-voice hub; existing channels are kept")
async def setup_apply_cmd(interaction: discord.Interaction,
                          confirm: bool = False):
    if not await _require_manage_server(interaction):
        return
    if not confirm:
        await _v6_error(
            interaction, "🧭 Setup apply",
            "Nothing created. Re-run with `confirm:True` to create any "
            "missing standard channels (existing ones are kept and "
            "nothing is deleted).")
        return
    guild = interaction.guild
    me = guild.me
    if me is None or not me.guild_permissions.manage_channels:
        await _v6_error(interaction, "🧭 Setup apply",
                        "I need **Manage Channels** to create channels.")
        return
    await interaction.response.defer(ephemeral=True)
    created, kept = [], []

    async def ensure_text(name):
        existing = discord.utils.get(guild.text_channels, name=name)
        if existing is not None:
            kept.append(f"#{name}")
            return existing
        channel = await guild.create_text_channel(
            name, reason="Universal Bot setup wizard")
        created.append(f"#{name}")
        return channel

    try:
        welcome = await ensure_text(config.WELCOME_CHANNEL_NAME)
        suggestions = await ensure_text(config.SUGGESTIONS_CHANNEL_NAME)
        await ensure_text(config.MOD_LOG_CHANNEL_NAME)
        starboard = await ensure_text("starboard")
        birthdays = await ensure_text("birthdays")
        category = discord.utils.get(guild.categories, name="Tickets")
        if category is None:
            category = await guild.create_category(
                "Tickets", reason="Universal Bot setup wizard")
            created.append("📁 Tickets category")
        else:
            kept.append("📁 Tickets category")
        hub = discord.utils.get(guild.voice_channels,
                                name="join-to-create")
        if hub is None:
            hub = await guild.create_voice_channel(
                "join-to-create", reason="Universal Bot setup wizard")
            created.append("🎙️ #join-to-create")
        else:
            kept.append("🎙️ #join-to-create")
    except discord.HTTPException as e:
        await interaction.followup.send(embed=_empty(
            "🧭 Setup apply stopped",
            f"Discord refused a channel ({e}). Created so far: "
            + (", ".join(created) or "nothing")), ephemeral=True)
        return
    # Wire the configs to the channels (only fills unset values).
    settings = _guild_settings(guild)
    if not settings.get("welcome_channel_id"):
        settings_store.set_setting(str(guild.id), "welcome_channel_id",
                                   str(welcome.id))
    if not settings.get("suggestions_channel_id"):
        settings_store.set_setting(str(guild.id), "suggestions_channel_id",
                                   str(suggestions.id))
    if not phase3_store.get_starboard_config(str(guild.id))["channel_id"]:
        phase3_store.set_starboard_config(str(guild.id),
                                          channel_id=str(starboard.id))
    if not phase3_store.get_birthday_config(str(guild.id))["channel_id"]:
        phase3_store.set_birthday_config(str(guild.id),
                                         channel_id=str(birthdays.id))
    ticket_cfg = phase1_store.get_ticket_config(str(guild.id))
    if not ticket_cfg.get("category_id"):
        phase1_store.set_ticket_config(str(guild.id),
                                       category_id=str(category.id))
    temp_cfg = phase3_store.get_tempvoice_config(str(guild.id))
    if not temp_cfg.get("hub_channel_id"):
        phase3_store.set_tempvoice_config(str(guild.id),
                                          hub_channel_id=str(hub.id))
    setup = evaluate_setup(_setup_state(guild))
    await interaction.followup.send(embed=_embed(
        "🧭 Setup applied",
        f"Created: {', '.join(created) if created else 'nothing new'}\n"
        f"Kept existing: {', '.join(kept) if kept else '—'}\n"
        f"Setup is now **{setup['pct']}%** — run `/setup check` for "
        "what is left (support role, rewards, shop, panels…).",
        colour=GREEN, footer_extra="Setup wizard"), ephemeral=True)


@setup_group.command(name="guide", description="Step-by-step setup guides")
@app_commands.describe(topic="Guide topic")
@app_commands.choices(topic=[
    app_commands.Choice(name="🚀 Getting started", value="start"),
    app_commands.Choice(name="🎫 Tickets", value="tickets"),
    app_commands.Choice(name="🎉 Giveaways", value="giveaways"),
    app_commands.Choice(name="🪙 Economy + shop", value="economy"),
    app_commands.Choice(name="🎭 Role panels", value="roles"),
    app_commands.Choice(name="🛡️ Safety", value="safety"),
])
async def setup_guide_cmd(interaction: discord.Interaction,
                          topic: app_commands.Choice[str] = None):
    try:
        text = setup_guide(topic.value if topic else "start")
    except ValueError as e:
        await _v6_error(interaction, "🧭 Setup guide", str(e))
        return
    await interaction.response.send_message(embed=_embed(
        "🧭 Setup guide", text, footer_extra="Setup wizard"),
        ephemeral=True)


bot.tree.add_command(setup_group)



@bot.event
async def on_guild_role_update(before, after):
    if before.permissions != after.permissions:
        actor = await _audit_actor(after.guild, discord.AuditLogAction.role_update, after.id)
        await _handle_antinuke(after.guild, "permission_change", after.id, after.name, actor)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Missing DISCORD_TOKEN in .env - see README.md")
    bot.run(TOKEN)
