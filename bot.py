
import discord
from discord.ext import commands
import asyncio
import random
import re
import json
import os

# =========================
# USTAWIENIA
# =========================

TOKEN = "MTU4MTYwOTAyNzA1MjM3NjExNw.GMKot4.oSS55O41oU6n_uzhJLF7qGnG6sx_Ykngb90oWw"

# Automatyczna ranga po wejściu
ROLE_ID = 1581455624854839436

# Licznik zaproszeń
INVITES_FILE = "invites.json"


# =========================
# INTENTS
# =========================

intents = discord.Intents.default()
intents.message_content = True
intents.members = True


# =========================
# LICZNIK ZAPROSZEŃ
# =========================

invite_cache = {}


def load_invites():
    if os.path.exists(INVITES_FILE):
        try:
            with open(INVITES_FILE, "r", encoding="utf-8") as file:
                return json.load(file)
        except (json.JSONDecodeError, OSError):
            return {}

    return {}


def save_invites():
    with open(INVITES_FILE, "w", encoding="utf-8") as file:
        json.dump(invite_counts, file, indent=4)


invite_counts = load_invites()


async def update_invite_cache(guild):
    try:
        invites = await guild.invites()

        invite_cache[guild.id] = {
            invite.code: invite.uses or 0
            for invite in invites
        }

    except discord.Forbidden:
        print("Brak uprawnienia Zarządzanie serwerem!")

    except discord.HTTPException:
        print("Nie udało się pobrać zaproszeń.")


# =========================
# BOT
# =========================

class FameBot(commands.Bot):

    async def setup_hook(self):
        self.add_view(TicketView())
        self.add_view(CloseTicketView())


bot = FameBot(
    command_prefix="$",
    intents=intents
)

# Usuwamy domyślne help
bot.remove_command("help")


# =========================
# BLOKADA KOMEND
# =========================

@bot.check
async def tylko_admin(ctx):

    # Każdy może użyć help
    if ctx.command and ctx.command.name == "help":
        return True

    # Pozostałe komendy tylko dla administratorów
    return ctx.author.guild_permissions.administrator


@bot.event
async def on_command_error(ctx, error):

    if isinstance(error, commands.CheckFailure):
        await ctx.send(
            "⛔ Nie masz uprawnień do używania komend FAME!"
        )
        return

    if isinstance(error, commands.CommandNotFound):
        return

    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(
            "❌ Brakuje argumentu. Sprawdź `$help`."
        )
        return

    if isinstance(error, commands.CommandInvokeError):
        print(f"Błąd komendy: {error.original}")
        await ctx.send("❌ Wystąpił błąd podczas wykonywania komendy.")
        return

    print(f"Błąd: {error}")


# =========================
# KOMENDA HELP
# =========================

@bot.command(name="help")
async def help_command(ctx):

    embed = discord.Embed(
        title="🔥 FAME — CENTRUM POMOCY",
        description=(
            "Witaj w systemie pomocy FAME!\n\n"
            "Poniżej znajdziesz listę dostępnych komend."
        ),
        color=discord.Color.red()
    )

    embed.add_field(
        name="🛡️ ADMINISTRACJA",
        value=(
            "`$nuke` — usuwa ostatnie 30 wiadomości.\n"
            "`$w [tekst]` — wysyła wiadomość jako bot.\n"
            "`$giveway [czas] [nagroda]` — rozpoczyna konkurs.\n"
            "`$ticket` — wysyła panel zakupu PPV.\n"
            "`$invite` — pokazuje liczbę zaproszonych osób."
        ),
        inline=False
    )

    embed.add_field(
        name="🎫 TICKETY",
        value=(
            "Kliknij przycisk **Kup PPV**, aby utworzyć "
            "prywatny ticket.\n"
            "W tickecie możesz skontaktować się z administracją."
        ),
        inline=False
    )

    embed.add_field(
        name="🔐 UPRAWNIENIA",
        value=(
            "Komendy administracyjne są dostępne "
            "wyłącznie dla osób z uprawnieniem Administrator."
        ),
        inline=False
    )

    embed.set_footer(
        text="FAME BOT • Oficjalny system pomocy"
    )

    await ctx.send(embed=embed)


# =========================
# URUCHOMIENIE BOTA
# =========================

@bot.event
async def on_ready():

    print(f"Zalogowano jako {bot.user}")

    for guild in bot.guilds:
        await update_invite_cache(guild)


@bot.event
async def on_invite_create(invite):
    await update_invite_cache(invite.guild)


@bot.event
async def on_invite_delete(invite):
    await update_invite_cache(invite.guild)


# =========================
# WEJŚCIE NOWEJ OSOBY
# =========================

@bot.event
async def on_member_join(member):

    guild = member.guild

    # Automatyczna ranga
    role = guild.get_role(ROLE_ID)

    if role:
        try:
            await member.add_roles(role)
            print(f"Nadano rangę: {member.name}")

        except discord.Forbidden:
            print("Bot nie może nadać rangi.")

    # Sprawdzanie zaproszenia
    try:
        invites = await guild.invites()

        old_invites = invite_cache.get(guild.id, {})
        used_invite = None

        for invite in invites:
            old_uses = old_invites.get(invite.code, 0)
            new_uses = invite.uses or 0

            if new_uses > old_uses:
                used_invite = invite
                break

        invite_cache[guild.id] = {
            invite.code: invite.uses or 0
            for invite in invites
        }

        if used_invite and used_invite.inviter:

            guild_id = str(guild.id)
            inviter_id = str(used_invite.inviter.id)

            if guild_id not in invite_counts:
                invite_counts[guild_id] = {}

            if inviter_id not in invite_counts[guild_id]:
                invite_counts[guild_id][inviter_id] = 0

            invite_counts[guild_id][inviter_id] += 1

            save_invites()

            print(
                f"{member} dołączył z zaproszenia "
                f"{used_invite.inviter}"
            )

        else:
            print(
                f"Nie udało się ustalić zaproszenia dla {member}."
            )

    except discord.Forbidden:
        print("Brak uprawnienia Zarządzanie serwerem!")

    except discord.HTTPException:
        print("Błąd podczas sprawdzania zaproszeń.")


# =========================
# KOMENDA NUKE
# =========================

@bot.command()
@commands.has_permissions(manage_messages=True)
async def nuke(ctx):

    await ctx.channel.purge(limit=31)


# =========================
# KOMENDA W
# =========================

@bot.command()
async def w(ctx, *, wiadomosc):

    await ctx.message.delete()
    await ctx.send(wiadomosc)


# =========================
# KOMENDA GIVEWAY
# =========================

@bot.command()
@commands.has_permissions(manage_guild=True)
async def giveway(ctx, czas, *, nagroda):

    match = re.fullmatch(
        r"(\d+)(s|m|h|d)",
        czas.lower()
    )

    if not match:
        await ctx.send(
            "Podaj czas np. 30s, 10m, 2h."
        )
        return

    liczba = int(match.group(1))
    jednostka = match.group(2)

    sekundy = liczba * {
        "s": 1,
        "m": 60,
        "h": 3600,
        "d": 86400
    }[jednostka]

    if sekundy <= 0 or sekundy > 604800:
        await ctx.send(
            "Czas musi wynosić od 1 sekundy do 7 dni."
        )
        return

    embed = discord.Embed(
        title="🎉 GIVEAWAY 🎉",
        description=(
            f"Nagroda: **{nagroda}**\n\n"
            "Kliknij 🎉, aby wziąć udział!\n"
            f"Koniec za: **{czas}**"
        ),
        color=discord.Color.gold()
    )

    wiadomosc = await ctx.send(embed=embed)
    await wiadomosc.add_reaction("🎉")

    await asyncio.sleep(sekundy)

    try:
        wiadomosc = await ctx.channel.fetch_message(
            wiadomosc.id
        )

        reakcja = discord.utils.get(
            wiadomosc.reactions,
            emoji="🎉"
        )

        uczestnicy = []

        if reakcja:
            async for user in reakcja.users():
                if not user.bot:
                    uczestnicy.append(user)

        if uczestnicy:

            zwyciezca = random.choice(uczestnicy)

            await ctx.send(
                f"🎉 Gratulacje {zwyciezca.mention}! "
                f"Wygrywasz **{nagroda}**!"
            )

        else:
            await ctx.send(
                "Nikt nie wziął udziału w giveaway."
            )

    except discord.NotFound:
        await ctx.send(
            "Nie znaleziono wiadomości konkursowej."
        )


# =========================
# TICKETY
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
    async def open_ticket(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):

        guild = interaction.guild

        existing = discord.utils.get(
            guild.text_channels,
            name=f"ticket-{interaction.user.id}"
        )

        if existing:
            await interaction.response.send_message(
                f"Masz już otwarty ticket: {existing.mention}",
                ephemeral=True
            )
            return

        bot_member = guild.me

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(
                view_channel=False
            ),

            interaction.user: discord.PermissionOverwrite(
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

        channel = await guild.create_text_channel(
            name=f"ticket-{interaction.user.id}",
            overwrites=overwrites
        )

        await channel.send(
            f"{interaction.user.mention}\n"
            "**Witaj! Chcesz kupić PPV? "
            "Napisz tutaj, a administracja Ci pomoże.**",
            view=CloseTicketView()
        )

        await interaction.response.send_message(
            f"Utworzono ticket: {channel.mention}",
            ephemeral=True
        )


class CloseTicketView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Zamknij ticket",
        emoji="🔒",
        style=discord.ButtonStyle.red,
        custom_id="fame_ticket_close"
    )
    async def close_ticket(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button
    ):

        await interaction.response.send_message(
            "Zamykanie ticketu..."
        )

        await interaction.channel.delete()


# =========================
# KOMENDA TICKET
# =========================

@bot.command()
@commands.has_permissions(manage_guild=True)
async def ticket(ctx):

    embed = discord.Embed(
        title="🎫 FAME — PPV",
        description=(
            "**PO ZAKUPIE DOSTĘPU DO FAME MMA "
            "OTWÓRZ TICKET!** 🎫🔥"
        ),
        color=discord.Color.gold()
    )

    await ctx.send(
        embed=embed,
        view=TicketView()
    )


# =========================
# KOMENDA INVITE
# =========================

@bot.command()
async def invite(ctx):

    guild_id = str(ctx.guild.id)
    user_id = str(ctx.author.id)

    liczba = invite_counts.get(
        guild_id, {}
    ).get(user_id, 0)

    await ctx.send(
        f"📨 {ctx.author.mention}, "
        f"zaprosiłeś **{liczba} osób** na serwer!"
    )


# =========================
# START
# =========================

bot.run(TOKEN)

