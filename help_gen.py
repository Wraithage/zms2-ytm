import disnake

def get_channel_embed(prefix: str) -> disnake.Embed:
    """Generates the in-channel quick reference guide."""
    embed = disnake.Embed(title="Quick Help", color=0xFF0000)
    embed.description = (
        f"**Usage:** `{prefix}ytm <input>`\n\n"
        f"**Examples:**\n"
        f"• `{prefix}ytm <query>` - Plays or enqueues a single track or YouTube Music playlist.\n"
        f"• `{prefix}ytm help` - Sends full YouTube Music help to your DMs."
    )
    embed.set_footer(text="ZazzBot Music Suite • 🔴 YouTube Music")
    return embed

def get_dm_text(prefix: str) -> str:
    """Generates the detailed technical manual for DM dispatch."""
    doc = (
        f"```\n"
        f"=== ZAZZBOT MUSIC SUITE REFERENCE MANUAL: 🔴 YOUTUBE MUSIC ===\n\n"
        f"COMMANDS & SYNTAX:\n\n"
        f"  {prefix}ytm <free-form text> -> Performs a search and plays or enqueues the top result.\n" 
        f"  EXAMPLE               -> {prefix}ytm Ozzy Osbourne Time After Time\n\n"
        f"  {prefix}ytm <ytm id>         -> Plays or enqueues the exact song or playlist specified by the ID.\n" 
        f"  EXAMPLE               -> {prefix}ytm <playlist_id>\n\n"
        f"  {prefix}ytm <ytm url>        -> Plays or enqueues the exact song or playlist specified by the URL.\n" 
        f"  EXAMPLE               -> {prefix}ytm https://music.youtube.com/watch?v=ym4iU_jeE3Q\n"
        f"```"
    )
    return doc

# === END OF FILE ===