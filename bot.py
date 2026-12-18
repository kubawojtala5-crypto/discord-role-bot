
import discord
from discord.ext import commands
import asyncio
import random
import json
import os
import re
import time
from collections import defaultdict, deque
from urllib.parse import urlparse

# =========================
# USTAWIENIA
# =========================

TOKEN = os.getenv("DISCORD_TOKEN")

AUTO_ROLE_ID = 1581455624854839436
PPV_ROLE_ID = 1581466951396360394
LOG_CHANNEL_ID = 1582905471277211900

INVITES_FILE = "invites.json"
WARNS_FILE = "warns.json"

SPAM_WINDOW_SECONDS = 8
SPAM_MESSAGE_LIMIT = 7
DUPLICATE_WINDOW_SECONDS = 20
DUPLICATE_MESSAGE_LIMIT = 3

SUSPICIOUS_DOMAINS = {
    "bit.ly", "tinyurl.com", "t.co", "cutt.ly",
    "is.gd", "rb.gy", "rebrand.ly", "shorturl.at",
    "discord.gg"
}

intents = discord.Intents.default()
intents.message_content = True
intents.members = True

invite_counts = {}
invite_cache = {}
message_times = defaultdict(deque)
recent_messages = defaultdict(deque)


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


def save_invites():
    with open(INVITES_FILE, "w", encoding="utf-8") as file:
        json.dump(invite_counts, file, indent=4)


invite_counts = load_invites()


async def update_invites(guild):
    try:
        invites = await guild.invites()
        invite_cache[guild.id] = {
            invite.code: invite.uses or 0
            for invite in invites
        }
    except discord.Forbidden:
        print(f"Brak uprawnień do pobrania zaproszeń: {guild.name}")
    except discord.HTTPException as error:
        print(f"Błąd zaproszeń: {error}")


# =========================
# SYSTEM OSTRZEŻEŃ / MODERACJA
# =========================

def load_warns():
    if os.path.exists(WARNS_FILE):
        try:
            with open(WARNS_FILE, "r", encoding="utf-8") as file:
                data = json.load(file)
                return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def save_warns():
    with open(WARNS_FILE, "w", encoding="utf-8") as file:
        json.dump(warn_counts, file, indent=4, ensure_ascii=False)


warn_counts = load_warns()


async def get_warn_role(guild, role_name):
    role = discord.utils.get(guild.roles, name=role_name)

    if role is None:
        try:
            role = await guild.create_role(
                name=role_name,
                reason="Automatyczne utworzenie rangi systemu WARN FAME"
            )
        except discord.Forbidden:
            return None

    return role


async def send_mod_log(guild, member, warn_number, reason, action, dm_status):
    channel = guild.get_channel(LOG_CHANNEL_ID)

    if channel is None:
        return

    color = discord.Color.orange() if warn_number < 3 else discord.Color.red()

    embed = discord.Embed(
        title=f"🛡️ FAME — OSTRZEŻENIE {warn_number}/3",
        color=color,
        timestamp=discord.utils.utcnow()
    )

    embed.add_field(
        name="Użytkownik",
        value=f"{member.mention} (`{member.id}`)",
        inline=False
    )

    embed.add_field(
        name="Powód",
        value=reason[:1024],
        inline=False
    )

    embed.add_field(
        name="Akcja",
        value=action,
        inline=False
    )

    embed.add_field(
        name="Wiadomość prywatna",
        value=dm_status,
        inline=False
    )

    await channel.send(embed=embed)


async def give_warn(member, reason, moderator=None):
    guild = member.guild
    key = f"{guild.id}:{member.id}"

    current = int(warn_counts.get(key, 0))
    new_count = current + 1

    warn_counts[key] = new_count
    save_warns()

    dm_status = "Nie dotyczy"
    action = ""

    # TRZECI WARN = BAN
    if new_count >= 3:
        try:
            await member.send(
                f"⛔ Otrzymujesz bana na serwerze **{guild.name}**.\n"
                f"Powód: {reason}\n"
                f"Liczba ostrzeżeń: 3/3."
            )
            dm_status = "Wysłano"
        except (discord.Forbidden, discord.HTTPException):
            dm_status = "Nie udało się wysłać (DM zamknięte lub błąd)"

        try:
            await member.ban(
                reason=f"3/3 ostrzeżenia. Ostatni powód: {reason}",
                delete_message_days=0
            )
            action = "Użytkownik zbanowany (3/3)"
        except discord.Forbidden:
            action = "Nie udało się zbanować — sprawdź uprawnienia i pozycję roli bota"

        await send_mod_log(
            guild, member, 3, reason, action, dm_status
        )
        return

    # Usuwamy poprzednią rangę WARN
    for role_name in ("WARN 1", "WARN 2"):
        old_role = discord.utils.get(guild.roles, name=role_name)

        if old_role and old_role in member.roles:
            try:
                await member.remove_roles(
                    old_role,
                    reason="Aktualizacja poziomu ostrzeżenia"
                )
            except discord.Forbidden:
                pass

    # Nadajemy nową rangę
    role = await get_warn_role(guild, f"WARN {new_count}")

    if role:
        try:
            await member.add_roles(
                role,
                reason=f"WARN {new_count}: {reason}"
            )
            action = f"Nadano rangę WARN {new_count}"
        except discord.Forbidden:
            action = (
                f"Nie udało się nadać WARN {new_count} — "
                "sprawdź uprawnienia i pozycję roli bota"
            )
    else:
        action = f"Nie udało się utworzyć rangi WARN {new_count}"

    # Prywatna wiadomość
    try:
        await member.send(
            f"⚠️ Otrzymujesz ostrzeżenie **WARN {new_count}/3** "
            f"na serwerze **{guild.name}**.\n"
            f"Powód: {reason}\n"
            "Kolejne przewinienie może skutkować banem."
        )
        dm_status = "Wysłano"
    except (discord.Forbidden, discord.HTTPException):
        dm_status = "Nie udało się wysłać (DM zamknięte lub błąd)"

    await send_mod_log(
        guild, member, new_count, reason, action, dm_status
    )


def get_suspicious_link_reason(content):
    urls = re.findall(
        r"https?://[^\s<>]+|www\.[^\s<>]+",
        content.lower()
    )

    for raw_url in urls:
        parsed = urlparse(
            raw_url if raw_url.startswith("http") else "https://" + raw_url
        )

        host = (parsed.hostname or "").lower().strip(".")

        if host in SUSPICIOUS_DOMAINS:
            return f"Podejrzany link lub skracacz adresów: {host}"

        if host.startswith("xn--") or ".xn--" in host:
            return f"Adres z podejrzaną domeną IDN: {host}"

    return None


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
    async def open_ticket(self, interaction, button):

        guild = interaction.guild
        user = interaction.user

        existing = discord.utils.get(
            guild.text_channels,
            name=f"ticket-{user.id}"
        )

        if existing:
            await interaction.response.send_message(
                f"❌ Masz już otwarty ticket: {existing.mention}",
                ephemeral=True
            )
            return

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(
                view_channel=False
            ),
            user: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True
            ),
            guild.me: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                manage_channels=True
            )
        }

        try:
            channel = await guild.create_text_channel(
                name=f"ticket-{user.id}",
                overwrites=overwrites,
                topic=f"ticket_owner:{user.id}"
            )

            await channel.send(
                f"🎫 Witaj {user.mention}!\n"
                "Tutaj możesz skontaktować się z administracją "
                "w sprawie zakupu dostępu.\n\n"
                "Po zakończeniu rozmowy użyj przycisku poniżej.",
                view=CloseTicketView()
            )

            await interaction.response.send_message(
                f"✅ Utworzono ticket: {channel.mention}",
                ephemeral=True
            )

        except discord.Forbidden:
            await interaction.response.send_message(
                "❌ Bot nie ma uprawnień do tworzenia kanałów.",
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
    async def close_ticket(self, interaction, button):

        channel = interaction.channel
        topic = channel.topic or ""

        if not topic.startswith("ticket_owner:"):
            await interaction.response.send_message(
                "❌ To nie jest ticket utworzony przez bota.",
                ephemeral=True
            )
            return

        owner_id = int(topic.split(":")[1])

        if (
            interaction.user.id != owner_id
            and not interaction.user.guild_permissions.administrator
        ):
            await interaction.response.send_message(
                "❌ Nie możesz zamknąć tego ticketu.",
                ephemeral=True
            )
            return

        await interaction.response.send_message(
            "🔒 Ticket zostanie zamknięty za 3 sekundy."
        )

        await asyncio.sleep(3)
        await channel.delete()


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


# =========================
# START BOTA
# =========================

@bot.event
async def on_ready():
    print(f"Zalogowano jako {bot.user}")

    for guild in bot.guilds:
        await update_invites(guild)


# =========================
# AUTOMATYCZNA RANGA
# I ŚLEDZENIE ZAPROSZEŃ
# =========================

@bot.event
async def on_member_join(member):

    role = member.guild.get_role(AUTO_ROLE_ID)

    if role:
        try:
            await member.add_roles(
                role,
                reason="Automatyczna ranga po wejściu"
            )
        except discord.Forbidden:
            print("Bot nie może nadać automatycznej rangi.")

    try:
        old_invites = invite_cache.get(member.guild.id, {})
        new_invites = await member.guild.invites()

        used_invite = None

        for invite in new_invites:
            old_uses = old_invites.get(invite.code, 0)
            new_uses = invite.uses or 0

            if new_uses > old_uses:
                used_invite = invite
                break

        invite_cache[member.guild.id] = {
            invite.code: invite.uses or 0
            for invite in new_invites
        }

        if used_invite and used_invite.inviter:
            guild_id = str(member.guild.id)
            inviter_id = str(used_invite.inviter.id)

            if guild_id not in invite_counts:
                invite_counts[guild_id] = {}

            invite_counts[guild_id][inviter_id] = (
                invite_counts[guild_id].get(inviter_id, 0) + 1
            )

            save_invites()

    except discord.Forbidden:
        print("Brak uprawnień do śledzenia zaproszeń.")
    except discord.HTTPException as error:
        print(f"Błąd śledzenia zaproszeń: {error}")


@bot.event
async def on_invite_create(invite):
    await update_invites(invite.guild)


@bot.event
async def on_invite_delete(invite):
    await update_invites(invite.guild)


# =========================
# AUTOMATYCZNA MODERACJA WIADOMOŚCI
# =========================

@bot.listen("on_message")
async def fame_auto_moderation(message):

    if message.guild is None or message.author.bot:
        return

    if (
        message.author.guild_permissions.administrator
        or message.author.guild_permissions.manage_messages
    ):
        return

    member = message.author
    now = time.monotonic()
    user_key = (message.guild.id, member.id)

    link_reason = get_suspicious_link_reason(message.content or "")

    if link_reason:
        try:
            await message.delete()
        except discord.Forbidden:
            pass

        await give_warn(member, link_reason)
        return

    times = message_times[user_key]
    times.append(now)

    while times and now - times[0] > SPAM_WINDOW_SECONDS:
        times.popleft()

    normalized = (message.content or "").strip().lower()
    duplicates = recent_messages[user_key]
    duplicates.append((now, normalized))

    while duplicates and now - duplicates[0][0] > DUPLICATE_WINDOW_SECONDS:
        duplicates.popleft()

    duplicate_count = sum(
        1 for _, content in duplicates
        if normalized and content == normalized
    )

    if (
        len(times) >= SPAM_MESSAGE_LIMIT
        or duplicate_count >= DUPLICATE_MESSAGE_LIMIT
    ):
        try:
            await message.delete()
        except discord.Forbidden:
            pass

        times.clear()
        duplicates.clear()

        await give_warn(member, "Spam / flood wiadomościami")


# =========================
# KOMENDA INVITE
# DLA WSZYSTKICH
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
# NUKE
# TYLKO ADMINISTRATOR
# =========================

@bot.command()
@commands.has_permissions(administrator=True)
async def nuke(ctx):
    await ctx.channel.purge(limit=31)


# =========================
# WIADOMOŚĆ OD BOTA
# TYLKO ADMINISTRATOR
# =========================

@bot.command()
@commands.has_permissions(administrator=True)
async def w(ctx, *, wiadomosc):

    await ctx.message.delete()
    await ctx.send(wiadomosc)


# =========================
# GIVEAWAY
# TYLKO ADMINISTRATOR
# =========================

@bot.command()
@commands.has_permissions(administrator=True)
async def giveway(ctx, czas: str, *, nagroda: str):

    match = re.fullmatch(r"(\d+)([smhd])", czas.lower())

    if not match:
        await ctx.send(
            "❌ Podaj czas np. 10m, 1h, 2d."
        )
        return

    liczba = int(match.group(1))
    jednostka = match.group(2)

    mnozniki = {
        "s": 1,
        "m": 60,
        "h": 3600,
        "d": 86400
    }

    sekundy = liczba * mnozniki[jednostka]

    if sekundy <= 0:
        await ctx.send("❌ Czas musi być większy od zera.")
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

    giveaway_message = await ctx.send(embed=embed)
    await giveaway_message.add_reaction("🎉")

    await asyncio.sleep(sekundy)

    try:
        giveaway_message = await ctx.channel.fetch_message(
            giveaway_message.id
        )

        reaction = discord.utils.get(
            giveaway_message.reactions,
            emoji="🎉"
        )

        uczestnicy = []

        if reaction:
            async for user in reaction.users():
                if not user.bot:
                    uczestnicy.append(user)

        if not uczestnicy:
            await ctx.send(
                f"❌ Giveaway **{nagroda}** zakończony. "
                "Brak uczestników."
            )
            return

        zwyciezca = random.choice(uczestnicy)

        await ctx.send(
            f"🎉 Gratulacje {zwyciezca.mention}! "
            f"Wygrałeś **{nagroda}**!"
        )

    except discord.HTTPException as error:
        print(f"Błąd giveaway: {error}")

# =========================
# PANEL TICKETÓW
# TYLKO ADMINISTRATOR
# =========================

@bot.command()
@commands.has_permissions(administrator=True)
async def ticket(ctx):

    embed = discord.Embed(
        title="🔥 FAME — DOSTĘP",
        description=(
            "PO ZAKUPIE DOSTĘPU OTWÓRZ TICKET!\n\n"
            "Kliknij przycisk poniżej, aby skontaktować się "
            "z administracją. 🎫"
        ),
        color=discord.Color.gold()
    )

    await ctx.send(
        embed=embed,
        view=TicketView()
    )


# =========================
# POTWIERDZANIE PŁATNOŚCI
# TYLKO ADMINISTRATOR
# TYLKO KANAŁ #legit
# =========================

@bot.command()
@commands.has_permissions(administrator=True)
async def potwierdz(ctx, member: discord.Member):

    if ctx.channel.name != "✅▏legit":
        await ctx.send(
            "❌ Tej komendy możesz użyć tylko na #legit!"
        )
        return

    role = ctx.guild.get_role(PPV_ROLE_ID)

    if role is None:
        await ctx.send(
            "❌ Nie znaleziono rangi FAME!"
        )
        return

    try:
        await member.add_roles(
            role,
            reason="Potwierdzono płatność"
        )

        log_channel = bot.get_channel(LOG_CHANNEL_ID)

        if log_channel:
            embed = discord.Embed(
                title="💰 FAME — POTWIERDZONO PŁATNOŚĆ",
                color=discord.Color.green()
            )

            embed.add_field(
                name="👤 Klient",
                value=member.mention,
                inline=False
            )

            embed.add_field(
                name="🛡️ Administrator",
                value=ctx.author.mention,
                inline=False
            )

            embed.add_field(
                name="🎫 Nadana ranga",
                value="FAME",
                inline=False
            )

            embed.add_field(
                name="📌 Status",
                value="Płatność potwierdzona",
                inline=False
            )

            embed.set_footer(
                text="FAME — System płatności"
            )

            await log_channel.send(embed=embed)

        await ctx.send(
            f"✅ Potwierdzono płatność! "
            f"{member.mention} otrzymuje rangę FAME."
        )

    except discord.Forbidden:
        await ctx.send(
            "❌ Bot nie może nadać rangi. "
            "Przenieś jego rolę wyżej niż FAME."
        )


# =========================
# RĘCZNE OSTRZEŻENIA ADMINISTRACJI
# =========================

@bot.command()
@commands.has_permissions(administrator=True)
async def warn(ctx, member: discord.Member, *, powod: str):

    await give_warn(member, powod)

    await ctx.send(
        f"⚠️ Zarejestrowano ostrzeżenie dla {member.mention}."
    )


@bot.command()
@commands.has_permissions(administrator=True)
async def unwarn(ctx, member: discord.Member):

    key = f"{ctx.guild.id}:{member.id}"

    if key not in warn_counts or int(warn_counts[key]) == 0:
        await ctx.send("Ten użytkownik nie ma aktywnych ostrzeżeń.")
        return

    warn_counts[key] = 0
    save_warns()

    for role_name in ("WARN 1", "WARN 2"):
        role = discord.utils.get(ctx.guild.roles, name=role_name)

        if role and role in member.roles:
            try:
                await member.remove_roles(
                    role,
                    reason=f"Ostrzeżenia zdjęte przez {ctx.author}"
                )
            except discord.Forbidden:
                pass

    await ctx.send(
        f"✅ Wyzerowano ostrzeżenia użytkownika {member.mention}."
    )


# =========================
# OBSŁUGA BŁĘDÓW
# =========================

@bot.event
async def on_command_error(ctx, error):

    if isinstance(error, commands.CheckFailure):
        await ctx.send(
            "⛔ Nie masz uprawnień do tej komendy!"
        )
        return

    if isinstance(error, commands.CommandNotFound):
        return

    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(
            "❌ Brakuje argumentu. Sprawdź sposób użycia komendy."
        )
        return

    if isinstance(error, commands.MemberNotFound):
        await ctx.send(
            "❌ Nie znaleziono użytkownika. Oznacz go poprawnie."
        )
        return

    if isinstance(error, commands.CommandInvokeError):
        print(f"Błąd komendy: {error.original}")

        await ctx.send(
            "❌ Wystąpił błąd podczas wykonywania komendy."
        )
        return

    print(f"Inny błąd: {error}")


# =========================
# URUCHOMIENIE
# =========================

if not TOKEN:
    raise RuntimeError(
        "Brak zmiennej środowiskowej DISCORD_TOKEN! "
        "Ustaw nowy token bota w hostingu."
    )

bot.run(TOKEN)
