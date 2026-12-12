"""
Discord Server Activity Analyzer Bot - v1
A standalone bot that lives in your server and answers activity
questions in Discord, instead of needing an uploaded export.

It tracks (in local SQLite, server_activity.db):
- every message: who, which channel, when
- reactions, voice time, joins / leaves

Slash commands:
- /activity [days]      - overview: messages, active members, voice,
                          reactions, joins, net growth, top channel/member
- /top [days] [limit]   - most active members
- /channels [days]      - most active channels
- /heatmap [days]       - peak hour + busiest weekday, as a text chart
- /member [user] [days] - one member's activity
- /activity_scan [limit] - mod only: backfill from recent channel history
- /activity_report [days] - mod only: post a summary embed to a channel
- /activity_export [days] - mod only: daily CSV export as a file

Advanced v2:
- /health [days] - server health score 0-100 with grade + tips
- /trend [days] - daily sparkline, moving average, spikes, 7-day forecast
- /streaks [days] - longest / current active-day streaks
- /engagement [days] - reactions per message, per-member ratios, channel engagement
- /voice_top [days] - voice leaderboard
- /reactions_top [days] - reactions leaderboard + top emojis
- /dead_channels [days] - zero / low-activity channels
- /inactive [days] - mod only: members with no messages in period
- /retention [days] - new joiners who posted, time to first post
- /segments [days] - power / regular / casual / silent members
- /dashboard_export [days] - mod only: JSON bundle for the web dashboard

Setup: see README.md. Needs Message Content + Server Members +
Voice States intents in the Developer Portal, and a token in .env.
Never share the token or paste it in chat.
"""
import csv
import io
import json

import discord
from discord import app_commands
from discord.ext import commands

import config
from activity import ActivityStore

TOKEN = config.DISCORD_TOKEN
GUILD_ID = config.GUILD_ID

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.voice_states = True
intents.reactions = True

bot = commands.Bot(command_prefix="!", intents=intents)
store = ActivityStore(config.DB_PATH)

VALID_DAYS = (7, 14, 30, 90)


def _days(value: int) -> int:
    """Snap a requested period to the nearest supported value."""
    return min(VALID_DAYS, key=lambda d: abs(d - max(1, value)))


def _bar(count: int, peak: int, width: int = 12) -> str:
    if peak <= 0:
        return "░" * width
    filled = max(1, round(count / peak * width)) if count else 0
    return "█" * filled + "░" * (width - filled)


def _delta_text(delta):
    if delta is None:
        return "no previous period to compare"
    arrow = "▲" if delta >= 0 else "▼"
    return f"{arrow} {abs(delta)}% vs previous period"


def _sparkline(values) -> str:
    blocks = "▁▂▃▄▅▆▇█"
    if not values or max(values) == 0:
        return blocks[0] * len(values)
    peak = max(values)
    return "".join(blocks[min(7, int(v / peak * 7.999))] for v in values)


# ---------- Events: tracking ----------

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} - Activity Analyzer Bot v1 ready")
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
    # Joined voice, or moved channel: close old session, open new one.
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


# ---------- Slash commands ----------

@bot.tree.command(name="activity", description="Server activity overview for the last 7, 14, 30 or 90 days")
@app_commands.describe(days="Period in days (7, 14, 30 or 90)")
async def activity(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    data = store.get_overview(str(interaction.guild_id), days)
    embed = discord.Embed(
        title=f"📊 Server activity — last {days} days",
        colour=discord.Colour.blurple(),
    )
    embed.add_field(name="💬 Messages", value=f"**{data['messages']:,}**\n{_delta_text(data['messages_delta_pct'])}", inline=True)
    embed.add_field(name="👥 Active members", value=f"**{data['active_members']:,}**", inline=True)
    embed.add_field(name="🎙️ Voice minutes", value=f"**{data['voice_minutes']:,}**", inline=True)
    embed.add_field(name="❤️ Reactions", value=f"**{data['reactions']:,}**", inline=True)
    embed.add_field(name="📈 Joins / Leaves", value=f"**+{data['joins']} / −{data['leaves']}**\nNet: **{data['net_growth']:+d}**", inline=True)
    top_ch, top_ch_n = data["top_channel"]
    top_m, top_m_n = data["top_member"]
    embed.add_field(name="🏆 Top channel", value=f"#{top_ch} ({top_ch_n:,} msgs)" if top_ch else "No data yet", inline=True)
    embed.add_field(name="🥇 Top member", value=f"{top_m} ({top_m_n:,} msgs)" if top_m else "No data yet", inline=True)
    embed.set_footer(text="Tracked live by the Activity Analyzer Bot. Use /top, /channels or /heatmap for detail.")
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="top", description="Most active members in the last 7, 14, 30 or 90 days")
@app_commands.describe(days="Period in days", limit="How many members to show (max 20)")
async def top(interaction: discord.Interaction, days: int = 30, limit: int = 10):
    days = _days(days)
    limit = max(1, min(limit, 20))
    rows = store.get_top_members(str(interaction.guild_id), days, limit)
    if not rows:
        await interaction.response.send_message(
            f"No messages tracked in the last {days} days yet. The bot only counts messages sent after it joins — run /activity_scan to backfill recent history.",
            ephemeral=True)
        return
    medals = ["🥇", "🥈", "🥉"]
    lines = [f"**🏆 Top {len(rows)} members — last {days} days**\n"]
    for i, r in enumerate(rows):
        medal = medals[i] if i < 3 else f"{i + 1}."
        lines.append(f"{medal} **{r['username']}** — {r['messages']:,} msgs ({r['share_pct']}%)")
    await interaction.response.send_message("\n".join(lines)[:2000])


@bot.tree.command(name="channels", description="Most active channels in the last 7, 14, 30 or 90 days")
@app_commands.describe(days="Period in days")
async def channels_cmd(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    rows = store.get_top_channels(str(interaction.guild_id), days, 10)
    if not rows:
        await interaction.response.send_message("No channel activity tracked yet. Run /activity_scan to backfill.", ephemeral=True)
        return
    lines = [f"**📺 Top channels — last {days} days**\n"]
    for i, r in enumerate(rows, start=1):
        lines.append(f"{i}. **#{r['channel_name']}** — {r['messages']:,} msgs ({r['share_pct']}%)")
    await interaction.response.send_message("\n".join(lines)[:2000])


@bot.tree.command(name="heatmap", description="When is the server most active? Peak hour and busiest weekday")
@app_commands.describe(days="Period in days")
async def heatmap(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    data = store.get_heatmap(str(interaction.guild_id), days)
    if not data["total"]:
        await interaction.response.send_message("No activity tracked yet. Run /activity_scan to backfill.", ephemeral=True)
        return
    peak = max(data["hours"].values())
    lines = [f"**🕐 Activity by hour (UTC) — last {days} days, {data['total']:,} msgs**\n"]
    lines.append("```")
    for h in range(24):
        lines.append(f"{h:02d}:00 {_bar(data['hours'][h], peak)} {data['hours'][h]:,}")
    lines.append("```")
    best_day = max(data["weekdays"], key=data["weekdays"].get)
    lines.append(f"Peak hour: **{data['peak_hour']:02d}:00 UTC** ({data['peak_hour_count']:,} msgs)")
    lines.append(f"Busiest day: **{best_day}** ({data['weekdays'][best_day]:,} msgs)")
    await interaction.response.send_message("\n".join(lines)[:2000])


@bot.tree.command(name="member", description="One member's activity: messages, voice, reactions, rank")
@app_commands.describe(user="Member to check", days="Period in days")
async def member_cmd(interaction: discord.Interaction, user: discord.Member, days: int = 30):
    days = _days(days)
    data = store.get_member_stats(str(interaction.guild_id), str(user.id), days)
    embed = discord.Embed(title=f"👤 {user.display_name} — last {days} days", colour=discord.Colour.green())
    embed.add_field(name="💬 Messages", value=f"**{data['messages']:,}**", inline=True)
    embed.add_field(name="Rank", value=f"**#{data['rank']}** of {data['total_ranked']}" if data["rank"] else "Not ranked yet", inline=True)
    embed.add_field(name="🎙️ Voice", value=f"**{data['voice_minutes']:,} min**", inline=True)
    embed.add_field(name="❤️ Reactions given", value=f"**{data['reactions_given']:,}**", inline=True)
    fav, fav_n = data["favourite_channel"]
    embed.add_field(name="Favourite channel", value=f"#{fav} ({fav_n:,} msgs)" if fav else "—", inline=True)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="activity_scan", description="Backfill activity from recent channel history (mod only)")
@app_commands.describe(limit="Messages per channel to scan (max 200)")
async def activity_scan(interaction: discord.Interaction, limit: int = 100):
    if not interaction.user.guild_permissions.manage_messages:
        await interaction.response.send_message("You need Manage Messages to use this.", ephemeral=True)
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
    await interaction.followup.send(f"Scanned recent history and logged {count:,} messages. Try /activity now.", ephemeral=True)


@bot.tree.command(name="activity_report", description="Post a server activity summary to a channel (mod only)")
@app_commands.describe(days="Period in days", channel="Channel to post in (optional)")
async def activity_report(interaction: discord.Interaction, days: int = 30,
                          channel: discord.TextChannel | None = None):
    if not interaction.user.guild_permissions.manage_messages:
        await interaction.response.send_message("You need Manage Messages to use this.", ephemeral=True)
        return
    days = _days(days)
    data = store.get_overview(str(interaction.guild_id), days)
    if channel is not None:
        target = channel
    elif config.REPORT_CHANNEL_ID:
        target = interaction.guild.get_channel(int(config.REPORT_CHANNEL_ID))
    else:
        target = None
    target = target or discord.utils.get(interaction.guild.text_channels,
                                         name=config.REPORT_CHANNEL_NAME) or interaction.channel
    embed = discord.Embed(title=f"📊 Server activity report — last {days} days",
                          colour=discord.Colour.blurple())
    embed.add_field(name="Messages", value=f"{data['messages']:,}", inline=True)
    embed.add_field(name="Active members", value=f"{data['active_members']:,}", inline=True)
    embed.add_field(name="Voice minutes", value=f"{data['voice_minutes']:,}", inline=True)
    embed.add_field(name="Net growth", value=f"{data['net_growth']:+d} ({data['joins']} joins, {data['leaves']} leaves)", inline=True)
    await target.send(embed=embed)
    await interaction.response.send_message(f"Report posted to #{target.name}.", ephemeral=True)


@bot.tree.command(name="activity_export", description="Download a daily activity CSV for the last 7, 14, 30 or 90 days (mod only)")
@app_commands.describe(days="Period in days")
async def activity_export(interaction: discord.Interaction, days: int = 30):
    if not interaction.user.guild_permissions.manage_messages:
        await interaction.response.send_message("You need Manage Messages to use this.", ephemeral=True)
        return
    days = _days(days)
    rows = store.export_rows(str(interaction.guild_id), days)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=["day", "messages", "active_members"])
    writer.writeheader()
    writer.writerows(rows)
    buf.seek(0)
    file = discord.File(io.BytesIO(buf.getvalue().encode("utf-8")),
                        filename=f"activity-{days}d.csv")
    await interaction.response.send_message(
        f"Daily activity for the last {days} days ({len(rows)} days):", file=file, ephemeral=True)


# ---------- Advanced v2 commands ----------

@bot.tree.command(name="health", description="Server health score 0-100 with grade and tips")
@app_commands.describe(days="Period in days")
async def health(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    total = interaction.guild.member_count if interaction.guild else None
    data = store.get_health(str(interaction.guild_id), days, total)
    embed = discord.Embed(
        title=f"🩺 Server health — {data['score']}/100 (Grade {data['grade']})",
        description=f"Last {days} days · {data['messages_per_day']} msgs/day"
                    + (f" · {data['active_ratio_pct']}% of members active" if data["active_ratio_pct"] is not None else ""),
        colour=discord.Colour.green() if data["score"] >= 55 else discord.Colour.orange(),
    )
    labels = {"activity": "Activity volume", "active_ratio": "Active ratio",
              "growth": "Growth", "diversity": "Channel diversity", "engagement": "Engagement"}
    for key, label in labels.items():
        pts = data["components"][key]
        embed.add_field(name=label, value=f"{_bar(pts, 20)} {pts}/20", inline=False)
    if data["tips"]:
        embed.add_field(name="💡 Improve it", value="\n".join(f"• {t}" for t in data["tips"])[:1000], inline=False)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="trend", description="Daily activity trend, spikes and 7-day forecast")
@app_commands.describe(days="Period in days")
async def trend(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    data = store.get_trend(str(interaction.guild_id), days)
    values = [d["messages"] for d in data["daily"]]
    lines = [f"**📈 Trend — last {days} days**\n",
             f"`{_sparkline(values)}`",
             f"Average: **{data['mean_per_day']} msgs/day** · {_delta_text(data['messages_delta_pct'])}",
             f"Peak: **{data['peak_day']['day']}** ({data['peak_day']['messages']:,} msgs) · "
             f"Quietest: **{data['quietest_day']['day']}** ({data['quietest_day']['messages']:,})",
             f"Direction: **{data['slope_per_day']:+.2f} msgs/day** · Forecast next 7 days: **~{data['forecast_next_7_days']:,} msgs**"]
    if data["spikes"]:
        lines.append("🔥 Spike days: " + ", ".join(f"{s['day']} ({s['messages']:,})" for s in data["spikes"][:5]))
    await interaction.response.send_message("\n".join(lines)[:2000])


@bot.tree.command(name="streaks", description="Longest and current active-day streaks")
@app_commands.describe(days="Period in days", limit="How many members to show (max 20)")
async def streaks(interaction: discord.Interaction, days: int = 30, limit: int = 10):
    days = _days(days)
    rows = store.get_streaks(str(interaction.guild_id), days, max(1, min(limit, 20)))
    if not rows:
        await interaction.response.send_message("No streaks yet. Run /activity_scan to backfill.", ephemeral=True)
        return
    lines = [f"**🔥 Activity streaks — last {days} days**\n"]
    for i, r in enumerate(rows, start=1):
        lines.append(f"{i}. **{r['username']}** — longest **{r['longest_streak']} days**, "
                     f"current **{r['current_streak']}**, active {r['active_days']} days")
    await interaction.response.send_message("\n".join(lines)[:2000])


@bot.tree.command(name="engagement", description="Engagement ratios and most engaging channels")
@app_commands.describe(days="Period in days")
async def engagement(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    total = interaction.guild.member_count if interaction.guild else None
    data = store.get_engagement(str(interaction.guild_id), days, total)
    lines = [f"**💡 Engagement — last {days} days**\n",
             f"Reactions per message: **{data['reactions_per_message']}**",
             f"Messages per active member: **{data['messages_per_active_member']}**",
             f"Voice minutes per active member: **{data['voice_minutes_per_active_member']}**"]
    if data["active_ratio_pct"] is not None:
        lines.append(f"Active ratio: **{data['active_ratio_pct']}%** of members")
    if data["channels"]:
        lines.append("\n**Most engaging channels (reactions per message):**")
        for c in data["channels"][:5]:
            lines.append(f"• **#{c['channel_name']}** — {c['reactions_per_message']} ({c['reactions']} reactions / {c['messages']} msgs)")
    await interaction.response.send_message("\n".join(lines)[:2000])


@bot.tree.command(name="voice_top", description="Voice activity leaderboard")
@app_commands.describe(days="Period in days")
async def voice_top(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    rows = store.get_voice_top(str(interaction.guild_id), days, 10)
    if not rows:
        await interaction.response.send_message("No voice activity tracked yet.", ephemeral=True)
        return
    lines = [f"**🎙️ Voice leaderboard — last {days} days**\n"]
    for i, r in enumerate(rows, start=1):
        lines.append(f"{i}. **{r['username']}** — {r['voice_minutes']:,} min ({r['sessions']} sessions)")
    await interaction.response.send_message("\n".join(lines)[:2000])


@bot.tree.command(name="reactions_top", description="Reactions leaderboard and top emojis")
@app_commands.describe(days="Period in days")
async def reactions_top(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    data = store.get_reactions_top(str(interaction.guild_id), days, 10)
    if not data["members"]:
        await interaction.response.send_message("No reactions tracked yet.", ephemeral=True)
        return
    lines = [f"**❤️ Reactions leaderboard — last {days} days**\n"]
    for i, r in enumerate(data["members"], start=1):
        lines.append(f"{i}. **{r['username']}** — {r['reactions']:,} reactions given")
    if data["emojis"]:
        lines.append("\n**Top emojis:** " + "  ".join(f"{e['emoji']} ×{e['count']}" for e in data["emojis"][:10]))
    await interaction.response.send_message("\n".join(lines)[:2000])


@bot.tree.command(name="dead_channels", description="Zero or low-activity channels to revive or remove")
@app_commands.describe(days="Period in days")
async def dead_channels(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    all_channels = [{"id": c.id, "name": c.name} for c in interaction.guild.text_channels] if interaction.guild else None
    rows = store.get_dead_channels(str(interaction.guild_id), days, all_channels)
    if not rows:
        await interaction.response.send_message(f"✅ No dead channels in the last {days} days — every channel is active.")
        return
    lines = [f"**💀 Dead / quiet channels — last {days} days ({len(rows)})**\n"]
    for r in rows[:20]:
        lines.append(f"• **#{r['channel_name']}** — {r['messages']:,} msgs ({r['share_pct']}%)")
    lines.append("\nRevive them with a topic, merge them, or archive them.")
    await interaction.response.send_message("\n".join(lines)[:2000])


@bot.tree.command(name="inactive", description="Members with no messages in the period (mod only)")
@app_commands.describe(days="Period in days")
async def inactive(interaction: discord.Interaction, days: int = 30):
    if not interaction.user.guild_permissions.manage_messages:
        await interaction.response.send_message("You need Manage Messages to use this.", ephemeral=True)
        return
    days = _days(days)
    await interaction.response.defer(ephemeral=True)
    members = [{"id": m.id, "username": str(m)} async for m in interaction.guild.fetch_members(limit=None) if not m.bot] \
        if interaction.guild else []
    data = store.get_inactive_members(str(interaction.guild_id), days, members, 20)
    lines = [f"**😴 Inactive members — last {days} days**\n",
             f"**{data['inactive_members']:,} of {data['total_members']:,}** members "
             f"({data['inactive_pct']}%) posted nothing. Active: {data['active_members']:,}."]
    if data["sample"]:
        lines.append("\nSample: " + ", ".join(m["username"] for m in data["sample"][:20]))
    await interaction.followup.send("\n".join(lines)[:2000], ephemeral=True)


@bot.tree.command(name="retention", description="New joiners who posted, and time to first post")
@app_commands.describe(days="Period in days")
async def retention(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    data = store.get_retention(str(interaction.guild_id), days)
    if not data["joins"]:
        await interaction.response.send_message(f"No joins tracked in the last {days} days yet.", ephemeral=True)
        return
    lines = [f"**🌱 New member retention — last {days} days**\n",
             f"Joined: **{data['joins']}** · Posted at least once: **{data['retained']}** "
             f"(**{data['retention_pct']}%**)"]
    if data["median_hours_to_first_post"] is not None:
        lines.append(f"Median time to first post: **{data['median_hours_to_first_post']} hours**")
    await interaction.response.send_message("\n".join(lines)[:2000])


@bot.tree.command(name="segments", description="Power, regular, casual and silent member segments")
@app_commands.describe(days="Period in days")
async def segments(interaction: discord.Interaction, days: int = 30):
    days = _days(days)
    total = interaction.guild.member_count if interaction.guild else None
    data = store.get_segments(str(interaction.guild_id), days, total)
    lines = [f"**👥 Member segments — last {days} days**\n",
             f"⚡ Power (100+ msgs): **{data['power']}** ({data['power_pct']}%)",
             f"💬 Regular (20–99): **{data['regular']}** ({data['regular_pct']}%)",
             f"👋 Casual (1–19): **{data['casual']}** ({data['casual_pct']}%)"]
    if data["silent"] is not None:
        lines.append(f"😴 Silent (0): **{data['silent']}** ({data['silent_pct']}%)")
    lines.append(f"\nActive: **{data['active']}** of **{data['total']}** members")
    await interaction.response.send_message("\n".join(lines)[:2000])


@bot.tree.command(name="dashboard_export", description="Download a JSON bundle for the web dashboard (mod only)")
@app_commands.describe(days="Period in days")
async def dashboard_export(interaction: discord.Interaction, days: int = 30):
    if not interaction.user.guild_permissions.manage_messages:
        await interaction.response.send_message("You need Manage Messages to use this.", ephemeral=True)
        return
    days = _days(days)
    total = interaction.guild.member_count if interaction.guild else None
    bundle = store.get_dashboard_bundle(str(interaction.guild_id), days, total)
    payload = json.dumps(bundle, indent=2, default=str).encode("utf-8")
    file = discord.File(io.BytesIO(payload), filename=f"dashboard-bundle-{days}d.json")
    await interaction.response.send_message(
        f"Dashboard bundle for the last {days} days — upload it to the web dashboard analyzer:",
        file=file, ephemeral=True)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Missing DISCORD_TOKEN in .env - see README.md")
    bot.run(TOKEN)
