
import discord
from discord.ext import commands
import asyncio
import random
import json
import os
import re

# =========================
# USTAWIENIA
# =========================

TOKEN = os.getenv("DISCORD_TOKEN")

AUTO_ROLE_ID = 1581455624854839436
PPV_ROLE_ID = 1581466951396360394
LOG_CHANNEL_ID = 1582905471277211900

INVITES_FILE = "invites.json"

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.reactions = True

bot = commands.Bot(command_prefix="$", intents=intents)

# =========================
# ZAPIS ZAPROSZEŃ
# =========================

def load_invites():
    if os.path.exists(INVITES_FILE):
        try:
            with open(INVITES_FILE, "r", encoding="utf-8") as file:
                return json.load(file)
        except (json.JSONDecodeError, OSError):
            pass
    return {}

invite_counts = load_invites()
invite_cache = {}

def save_invites():
    with open(INVITES_FILE, "w", encoding="utf-8") as file:
        json.dump(invite_counts, file, indent=4)

async def update_invites(guild):
    try:
        invites = await guild.invites()
        invite_cache[guild.id] = {
            invite.code: invite.uses or 0
            for invite in invites
        }
    except discord.Forbidden:
        print(f"Brak uprawnienia Manage Server na serwerze {guild.id}")
    except discord.HTTPException as error:
        print(f"Błąd pobierania zaproszeń: {error}")

# =========================
# START BOTA
# =========================

class FameBot(commands.Bot):
    async def setup_hook(self):
        self.add_view(TicketView())
        self.add_view(CloseTicketView())

bot = FameBot(command_prefix="$", intents=intents)

@bot.event
async def on_ready():
    print(f"FAME online jako {bot.user}")
    for guild in bot.guilds:
        await update_invites(guild)

# =========================
# AUTOMATYCZNA ROLA
# =========================

@bot.event
async def on_member_join(member):
    # Automatyczna rola
    role = member.guild.get_role(AUTO_ROLE_ID)

    if role:
        try:
            await member.add_roles(role, reason="Automatyczna rola")
        except discord.Forbidden:
            print("Bot nie może nadać automatycznej roli.")

    # Śledzenie zaproszeń
    try:
        invites = await member.guild.invites()
        old_invites = invite_cache.get(member.guild.id, {})

        for invite in invites:
            old_uses = old_invites.get(invite.code, 0)
            new_uses = invite.uses or 0

            if new_uses > old_uses:
                guild_id = str(member.guild.id)
                inviter_id = str(invite.inviter.id)

                if guild_id not in invite_counts:
                    invite_counts[guild_id] = {}

                invite_counts[guild_id][inviter_id] = (
                    invite_counts[guild_id].get(inviter_id, 0) + 1
                )

                save_invites()
                break

        invite_cache[member.guild.id] = {
            invite.code: invite.uses or 0
            for invite in invites
        }

    except discord.Forbidden:
        print("Brak uprawnienia Manage Server do śledzenia zaproszeń.")
    except discord.HTTPException as error:
        print(f"Błąd zaproszeń: {error}")

@bot.event
async def on_invite_create(invite):
    await update_invites(invite.guild)

@bot.event
async def on_invite_delete(invite):
    await update_invites(invite.guild)

# =========================
# $INVITE - DLA WSZYSTKICH
# =========================

@bot.command()
async def invite(ctx):
    guild_id = str(ctx.guild.id)
    user_id = str(ctx.author.id)

    liczba = invite_counts.get(guild_id, {}).get(user_id, 0)

    await ctx.send(
        f"📨 {ctx.author.mention}, "
        f"zaprosiłeś **{liczba} osób** na serwer!"
    )

# =========================
# $NUKE - ADMIN
# =========================

@bot.command()
@commands.has_permissions(administrator=True)
async def nuke(ctx):
    await ctx.channel.purge(limit=31)

# =========================
# $W - ADMIN
# =========================

@bot.command()
@commands.has_permissions(administrator=True)
async def w(ctx, *, wiadomosc):
    await ctx.message.delete()
    await ctx.send(wiadomosc)

# =========================
# $GIVEWAY - ADMIN
# =========================

@bot.command()
@commands.has_permissions(administrator=True)
async def giveway(ctx, czas: str, *, nagroda: str):

    match = re.fullmatch(r"(\d+)(s|m|h|d)", czas.lower())

    if not match:
        await ctx.send("❌ Podaj czas np. `$giveway 10m Nitro`.")
        return

    liczba = int(match.group(1))
    jednostka = match.group(2)

    mnoznik = {
        "s": 1,
        "m": 60,
        "h": 3600,
        "d": 86400
    }

    sekundy = liczba * mnoznik[jednostka]

    if sekundy <= 0:
        await ctx.send("❌ Nieprawidłowy czas.")
        return

    embed = discord.Embed(
        title="🎉 GIVEAWAY 🎉",
        description=(
            f"Nagroda: **{nagroda}**\n\n"
            f"Organizator: {ctx.author.mention}\n"
            f"Czas: **{czas}**\n\n"
            "Zareaguj 🎉, aby wziąć udział!"
        ),
        color=discord.Color.gold()
    )

    giveaway = await ctx.send(embed=embed)
    await giveaway.add_reaction("🎉")

    await asyncio.sleep(sekundy)

    try:
        giveaway = await ctx.channel.fetch_message(giveaway.id)
        reakcja = discord.utils.get(giveaway.reactions, emoji="🎉")

        if reakcja is None:
            await ctx.send("❌ Nikt nie wziął udziału w losowaniu.")
            return

        uczestnicy = [
            user async for user in reakcja.users()
            if not user.bot
        ]

        if not uczestnicy:
            await ctx.send("❌ Nikt nie wziął udziału w losowaniu.")
            return

        zwyciezca = random.choice(uczestnicy)

        await ctx.send(
            f"🎉 Gratulacje {zwyciezca.mention}!\n"
            f"Wygrywasz: **{nagroda}**!"
        )

    except discord.HTTPException as error:
        print(f"Błąd giveaway: {error}")

# =========================
# TICKET - PRZYCISK OTWIERANIA
# =========================

class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Kup PPV",
        emoji="🎫",
        style=discord.ButtonStyle.green,
        custom_id="fame_ticket_open"
    )
    async def open_ticket(self, interaction, button):

        guild = interaction.guild
        user = interaction.user

        channel_name = f"ticket-{user.id}"

        existing = discord.utils.get(
            guild.text_channels,
            name=channel_name
        )

        if existing:
            await interaction.response.send_message(
                f"Masz już ticket: {existing.mention}",
                ephemeral=True
            )
            return

        bot_member = guild.me

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(
                view_channel=False
            ),
            user: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True
            ),
            bot_member: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                manage_channels=True
            )
        }

        try:
            channel = await guild.create_text_channel(
                channel_name,
                overwrites=overwrites,
                topic=f"ticket_owner:{user.id}"
            )

            await channel.send(
                f"{user.mention}\n"
                "**Witaj w tickecie FAME!** 🎫\n"
                "Tutaj możesz potwierdzić zakup dostępu PPV.",
                view=CloseTicketView()
            )

            await interaction.response.send_message(
                f"✅ Ticket utworzony: {channel.mention}",
                ephemeral=True
            )

        except discord.Forbidden:
            await interaction.response.send_message(
                "❌ Bot nie ma uprawnień do tworzenia kanałów.",
                ephemeral=True
            )

# =========================
# ZAMYKANIE TICKETU
# =========================

class CloseTicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Zamknij ticket",
        emoji="🔒",
        style=discord.ButtonStyle.red,
        custom_id="fame_ticket_close"
    )
    async def close_ticket(self, interaction, button):

        if not interaction.user.guild_permissions.administrator:
            if interaction.channel.topic != f"ticket_owner:{interaction.user.id}":
                await interaction.response.send_message(
                    "❌ Nie możesz zamknąć tego ticketu.",
                    ephemeral=True
                )
                return

        await interaction.response.send_message(
            "🔒 Ticket zostanie usunięty za 3 sekundy."
        )

        await asyncio.sleep(3)
        await interaction.channel.delete()

# =========================
# $TICKET - ADMIN PUBLIKUJE PANEL
# =========================

@bot.command()
@commands.has_permissions(administrator=True)
async def ticket(ctx):

    embed = discord.Embed(
        title="🎫 FAME — PPV",
        description=(
            "**PO ZAKUPIE DOSTĘPU DO FAME MMA "
            "OTWÓRZ TICKET!** 🎫🔥"
        ),
        color=discord.Color.gold()
    )

    await ctx.send(embed=embed, view=TicketView())

# =========================
# $POTWIERDZ - ADMIN NADAJE PPV
# =========================


@bot.command()
@commands.has_permissions(administrator=True)
async def potwierdz(ctx, member: discord.Member):

    if ctx.channel.name != "✅▏legit":
        await ctx.send("❌ Tej komendy możesz użyć tylko na #potwierdzenie-platnosci!")
        return

    role = ctx.guild.get_role(PPV_ROLE_ID)

    if role is None:
        await ctx.send("❌ Nie znaleziono rangi FAME!")
        return

    try:
        await member.add_roles(role, reason="Potwierdzono płatność")
                log_channel = bot.get_channel(LOG_CHANNEL_ID)

       
    try:
        await member.add_roles(role, reason="Potwierdzono płatność")

        log_channel = bot.get_channel(LOG_CHANNEL_ID)

        if log_channel:
            embed = discord.Embed(
                title="💰 FAME — POTWIERDZONO PŁATNOŚĆ",
                color=discord.Color.green()
            )
            embed.add_field(name="👤 Klient", value=member.mention, inline=False)
            embed.add_field(name="🛡️ Administrator", value=ctx.author.mention, inline=False)
            embed.add_field(name="🎫 Nadana ranga", value="FAME", inline=False)
            embed.add_field(name="📌 Status", value="Płatność potwierdzona", inline=False)
            embed.set_footer(text="FAME — System płatności")

            await log_channel.send(embed=embed)

        await ctx.send(
            f"✅ Potwierdzono płatność! {member.mention} otrzymuje rangę FAME."
        )

    except discord.Forbidden:
        await ctx.send(
            "❌ Bot nie może nadać rangi. Przenieś jego rolę wyżej niż FAME."
        )


# =========================
# OBSŁUGA BŁĘDÓW
# =========================

@bot.event
async def on_command_error(ctx, error):

    if isinstance(error, commands.CheckFailure):
        await ctx.send("⛔ Nie masz uprawnień do tej komendy!")
        return

    if isinstance(error, commands.CommandNotFound):
        return

    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send("❌ Brakuje argumentu. Sprawdź `$help`.")
        return

    if isinstance(error, commands.CommandInvokeError):
        print(f"Błąd komendy: {error.original}")
        await ctx.send("❌ Wystąpił błąd podczas wykonywania komendy.")
        return

    print(f"Błąd: {error}")

# =========================
# URUCHOMIENIE
# =========================

if not TOKEN:
    raise RuntimeError("Brak zmiennej środowiskowej DISCORD_TOKEN!")

bot.run(TOKEN)
