"""
v6_phase6.py - dashboard bundle, setup checklist, searchable help
(v6 Phase 6). Mirrors js/v6_phase6.js exactly. No Discord import.
"""
import sqlite3
from datetime import datetime, timezone

# v5 top-level commands: (name, category)
V5_COMMANDS = [
    ("help", "Overview"), ("activity", "Overview"), ("top", "People"),
    ("channels", "Channels"), ("heatmap", "Overview"),
    ("member", "People"), ("activity_scan", "Mod"),
    ("activity_report", "Mod"), ("activity_export", "Mod"),
    ("health", "Overview"), ("trend", "Overview"),
    ("streaks", "People"), ("engagement", "Overview"),
    ("voice_top", "People"), ("reactions_top", "People"),
    ("dead_channels", "Channels"), ("inactive", "Mod"),
    ("retention", "People"), ("segments", "Overview"),
    ("dashboard_export", "Mod"),
    ("warn", "Moderation"), ("warnings", "Moderation"),
    ("clear_warnings", "Moderation"), ("kick", "Moderation"),
    ("ban", "Moderation"), ("unban", "Moderation"),
    ("timeout", "Moderation"), ("untimeout", "Moderation"),
    ("purge", "Moderation"), ("slowmode", "Moderation"),
    ("lock", "Moderation"), ("unlock", "Moderation"),
    ("modlog", "Moderation"),
    ("antinuke_status", "Anti-nuke"),
    ("antinuke_whitelist_add", "Anti-nuke"),
    ("antinuke_whitelist_remove", "Anti-nuke"),
    ("antinuke_whitelist", "Anti-nuke"), ("lockdown", "Anti-nuke"),
    ("unlockdown", "Anti-nuke"), ("antinuke_test", "Anti-nuke"),
    ("set_welcome", "Welcome"), ("set_goodbye", "Welcome"),
    ("welcome_test", "Welcome"), ("goodbye_test", "Welcome"),
    ("autorole", "Welcome"), ("welcome_config", "Welcome"),
    ("set_levelup", "Leveling"), ("rank", "Leveling"),
    ("levels_top", "Leveling"),
    ("ping", "Utility"), ("serverinfo", "Utility"),
    ("userinfo", "Utility"), ("avatar", "Utility"),
    ("botinfo", "Utility"),
    ("poll", "Community"), ("suggest", "Community"),
    ("set_suggestions", "Community"), ("afk", "Community"),
    ("remind", "Community"),
    ("eightball", "Fun"), ("coinflip", "Fun"), ("roll", "Fun"),
]

# v6 subcommand groups: group -> (category, [subcommands], keywords)
V6_GROUPS = {
    "ticket": ("Tickets", ["setup", "panel", "open", "claim", "close",
                           "add", "remove", "list", "transcript"],
               "support help private channel transcript"),
    "giveaway": ("Giveaways", ["create", "enter", "end", "reroll",
                               "cancel", "list"],
                 "prize winner raffle contest"),
    "roles": ("Roles", ["create", "add", "remove", "list", "post",
                        "delete"],
              "button reaction self assign panel colour"),
    "economy": ("Economy", ["balance", "daily", "work", "deposit",
                            "withdraw", "transfer", "leaderboard"],
                "coins money wallet bank rich"),
    "shop": ("Shop", ["list", "add", "remove", "buy", "inventory"],
             "buy item role store"),
    "profile": ("Profile", ["view", "bio", "color", "achievements"],
                "card badge unlock"),
    "starboard": ("Starboard", ["setup", "config", "top"],
                  "star best messages highlight"),
    "birthday": ("Birthdays", ["setup", "set", "remove", "list",
                               "upcoming"],
                 "cake celebrate age"),
    "tempvoice": ("Temp voice", ["setup", "name", "limit", "lock",
                                 "unlock", "claim"],
                  "join create voice channel owner"),
    "invites": ("Invites", ["view", "leaderboard", "reset"],
                "invite tracker who invited"),
    "game": ("Games", ["rps", "slots", "trivia", "guess_start", "guess",
                       "hangman", "hangman_guess", "stats",
                       "leaderboard", "joke", "fact"],
             "fun play points quiz"),
    "tools": ("Tools", ["calc", "timestamp", "color", "choose",
                        "todo_add", "todo_list", "todo_done",
                        "todo_remove"],
              "calculator utility todo list picker"),
    "automod": ("AutoMod", ["config", "set", "word_add", "word_remove",
                            "word_list", "exempt_role"],
                "spam filter blocked words caps mentions"),
    "rewards": ("Level rewards", ["add", "remove", "list", "check"],
                "level role xp grant"),
    "dashboard": ("Dashboard", ["summary", "export"],
                  "json bundle stats web"),
    "setup": ("Setup", ["check", "apply", "guide"],
              "wizard configure install checklist"),
}

# Extra search keywords for v5 commands people search by intent.
_KEYWORDS = {
    "activity": "stats overview messages", "health": "score grade",
    "rank": "level xp profile", "levels_top": "xp leaderboard",
    "warn": "warning strike", "timeout": "mute", "purge": "clear delete messages",
    "lockdown": "raid emergency", "autorole": "join role",
    "set_welcome": "join greeting", "poll": "vote", "remind": "reminder timer",
    "dashboard_export": "json bundle web",
}


def command_catalog():
    """Every selectable slash action: 62 v5 + v6 subcommands."""
    catalog = []
    for name, category in V5_COMMANDS:
        catalog.append({
            "invocation": f"/{name}", "name": name, "group": None,
            "category": category,
            "keywords": _KEYWORDS.get(name, ""),
        })
    for group, (category, subs, keywords) in V6_GROUPS.items():
        for sub in subs:
            catalog.append({
                "invocation": f"/{group} {sub}", "name": sub,
                "group": group, "category": category,
                "keywords": keywords,
            })
    return catalog


def catalog_counts():
    catalog = command_catalog()
    top_level = len(V5_COMMANDS) + len(V6_GROUPS)
    return {"actions": len(catalog), "top_level": top_level,
            "v5_top_level": len(V5_COMMANDS),
            "v6_groups": len(V6_GROUPS),
            "v6_subcommands": len(catalog) - len(V5_COMMANDS)}


def search_commands(query, limit=15):
    """Ranked search over invocation/category/keywords. Empty query
    returns the first `limit` catalog entries."""
    catalog = command_catalog()
    text = str(query or "").strip().lower().lstrip("/")
    if not text:
        return catalog[:int(limit)]
    tokens = text.split()
    scored = []
    for entry in catalog:
        haystack = (f"{entry['invocation']} {entry['category']} "
                    f"{entry['keywords']}").lower()
        score = 0
        invocation = entry["invocation"].lower().lstrip("/")
        if invocation == text:
            score += 100
        if invocation.startswith(text):
            score += 50
        for token in tokens:
            if token in invocation:
                score += 20
            if token in entry["category"].lower():
                score += 10
            if token in entry["keywords"]:
                score += 5
        if score and all(
                token in haystack or token in invocation
                for token in tokens):
            scored.append((score, entry))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["invocation"]))
    return [entry for _score, entry in scored[:int(limit)]]


# ---------- Setup checklist ----------

SETUP_ITEMS = [
    ("welcome", "Welcome channel", "/set_welcome or /setup apply"),
    ("suggestions", "Suggestions channel", "/set_suggestions or /setup apply"),
    ("mod_log", "Mod-log channel", "create #mod-log or /setup apply"),
    ("tickets", "Tickets configured", "/ticket setup + /ticket panel"),
    ("starboard", "Starboard channel", "/starboard setup"),
    ("birthdays", "Birthday channel", "/birthday setup"),
    ("tempvoice", "Temp-voice hub", "/tempvoice setup"),
    ("automod", "AutoMod tuned", "/automod set"),
    ("rewards", "Level rewards", "/rewards add"),
    ("shop", "Shop items", "/shop add"),
    ("role_panels", "Role panels", "/roles create + /roles add"),
    ("autorole", "Autorole for new members", "/autorole"),
]


def evaluate_setup(state):
    """state: {key: bool}. Returns {items, done, total, pct, next}."""
    items = []
    for key, label, fix in SETUP_ITEMS:
        items.append({"key": key, "label": label, "fix": fix,
                      "done": bool((state or {}).get(key))})
    done = sum(1 for i in items if i["done"])
    return {
        "items": items, "done": done, "total": len(items),
        "pct": round(done / len(items) * 100) if items else 100,
        "next": [i for i in items if not i["done"]][:3],
    }


SETUP_GUIDES = {
    "start": (
        "🚀 **Getting started**\n"
        "1. Run `/setup check` to see what is missing.\n"
        "2. Run `/setup apply confirm:True` (Manage Server) to create "
        "the standard channels safely — existing ones are kept.\n"
        "3. Run `/activity_scan` once to backfill activity.\n"
        "4. Configure tickets, starboard and rewards (see other guides)."),
    "tickets": (
        "🎫 **Tickets**\n"
        "1. `/ticket setup category:#Tickets support_role:@Support "
        "log_channel:#ticket-logs max_open:3`\n"
        "2. `/ticket panel` in your support channel.\n"
        "3. I need **Manage Channels**. Transcripts post to the log "
        "channel and DM the opener on close."),
    "giveaways": (
        "🎉 **Giveaways**\n"
        "`/giveaway create prize:Nitro minutes:1440 winners:1` "
        "(Manage Messages). Members tap Enter; it auto-ends, or use "
        "`/giveaway end` / `/giveaway reroll`."),
    "economy": (
        "🪙 **Economy + shop**\n"
        "Members earn with `/economy daily` and `/economy work`. "
        "Add prizes with `/shop add name:VIP price:1000 role:@VIP` — "
        "buying grants the role automatically."),
    "roles": (
        "🎭 **Role panels**\n"
        "1. `/roles create title:Colours`\n"
        "2. `/roles add panel_id:<id> role:@Red emoji:🔴`\n"
        "Buttons toggle roles; reactions add/remove too. My role must "
        "be **above** panel roles with Manage Roles."),
    "safety": (
        "🛡️ **Safety**\n"
        "AutoMod: `/automod config`, tune with `/automod set`, block "
        "words with `/automod word_add`. Anti-nuke defaults to "
        "**alert only** — check `/antinuke_status`, whitelist trusted "
        "admins, test on a test server first."),
}


def setup_guide(topic=None):
    key = str(topic or "start").strip().lower()
    if key not in SETUP_GUIDES:
        raise ValueError(
            "Guide topics: " + ", ".join(sorted(SETUP_GUIDES)))
    return SETUP_GUIDES[key]


# ---------- Dashboard bundle ----------

_COUNT_QUERIES = {
    "tickets_open": "SELECT COUNT(*) FROM tickets WHERE guild_id=? AND status != 'closed'",
    "tickets_total": "SELECT COUNT(*) FROM tickets WHERE guild_id=?",
    "giveaways_active": "SELECT COUNT(*) FROM giveaways WHERE guild_id=? AND status='active'",
    "role_panels": "SELECT COUNT(*) FROM role_panels WHERE guild_id=?",
    "economy_accounts": "SELECT COUNT(*) FROM economy_accounts WHERE guild_id=?",
    "coins_in_circulation": "SELECT COALESCE(SUM(wallet+bank),0) FROM economy_accounts WHERE guild_id=?",
    "shop_items": "SELECT COUNT(*) FROM shop_items WHERE guild_id=? AND active=1",
    "starboard_posts": "SELECT COUNT(*) FROM starboard_posts WHERE guild_id=?",
    "birthdays_saved": "SELECT COUNT(*) FROM birthdays WHERE guild_id=?",
    "tempvoice_active": "SELECT COUNT(*) FROM tempvoice_channels WHERE guild_id=?",
    "invites_tracked": "SELECT COALESCE(SUM(invites),0) FROM invite_credits WHERE guild_id=?",
    "game_points_total": "SELECT COALESCE(SUM(points),0) FROM game_stats WHERE guild_id=?",
    "level_rewards": "SELECT COUNT(*) FROM level_rewards WHERE guild_id=?",
    "todos_open": "SELECT COUNT(*) FROM todos WHERE guild_id=? AND done=0",
}


def guild_counts(db_path, guild_id):
    """Live v6 counts for one guild. Missing tables count as 0 so a
    fresh DB (features unused) still exports cleanly."""
    counts = {}
    conn = sqlite3.connect(db_path)
    try:
        for key, query in _COUNT_QUERIES.items():
            try:
                counts[key] = conn.execute(
                    query, (str(guild_id),)).fetchone()[0]
            except sqlite3.Error:
                counts[key] = 0
    finally:
        conn.close()
    return counts


def build_dashboard_bundle(base_bundle, guild_id, counts, setup,
                           version="6.0.0", generated_at=None):
    """Merge the activity dashboard bundle with v6 sections."""
    bundle = dict(base_bundle or {})
    bundle["universal_bot"] = {
        "version": version,
        "guild_id": str(guild_id),
        "generated_at": generated_at or datetime.now(
            timezone.utc).isoformat(),
        "commands": catalog_counts(),
        "counts": dict(counts or {}),
        "setup": {
            "done": (setup or {}).get("done", 0),
            "total": (setup or {}).get("total", 0),
            "pct": (setup or {}).get("pct", 0),
        },
    }
    return bundle
