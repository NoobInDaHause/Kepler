import contextlib
import logging

import discord
from discord import app_commands
from discord.ext import commands

from keplerbot import Kepler, KeplerInteraction
from utilities.checks import bot_has_permissions, has_permissions

from .guildtools_data_manager import GuildToolsDB
from .views import JoinDMView, VerificationMessageView, VerificationView


@app_commands.guild_only()
class GuildTools(commands.GroupCog, group_name="guildtools"):
    """
    Various tools for guilds.
    """

    def __init__(self, bot: Kepler):
        super().__init__()
        self.bot = bot
        self.db = GuildToolsDB(self.__class__.__name__)
        self.log = logging.getLogger(f"Kepler.{self.__class__.__name__}")
        self.view = VerificationMessageView(self)

    async def cog_load(self) -> None:
        await self.db.initialize()
        self.bot.add_view(self.view)
        self.bot.add_eval_env_values("guildtools", self)

    async def cog_unload(self) -> None:
        self.view.stop()
        self.bot.remove_eval_env_values("guildtools")

    @commands.Cog.listener("on_member_join")
    async def dm_on_join(self, member: discord.Member) -> None:
        if member.bot or not member.guild:
            return

        joindm_settings = await self.db.get_joindm_settings(member.guild.id)

        msg = joindm_settings.get("joindm_message")
        embeds = joindm_settings.get("joindm_embeds")

        if not joindm_settings.get("joindm_enabled") or not any([msg, embeds]):
            return

        view = discord.ui.View().add_item(
            discord.ui.Button(
                label=f"Sent from: {member.guild} ({member.guild.id})", disabled=True
            )
        )

        with contextlib.suppress(discord.errors.Forbidden):
            await member.send(
                content=msg,
                embeds=[discord.Embed.from_dict(data) for data in embeds],
                view=view,
            )

        view.stop()

    @app_commands.command(name="verification", description="Verification for guild.")
    @bot_has_permissions(embed_links=True, manage_roles=True)
    @has_permissions(manage_guild=True)
    async def guildtools_verification(self, interaction: KeplerInteraction) -> None:
        await VerificationView(self, interaction).start()

    @app_commands.command(
        name="joindm",
        description="Settings for DM upon member joining the guild.",
    )
    @bot_has_permissions(embed_links=True)
    @has_permissions(manage_guild=True)
    async def guildtools_joindm(self, interaction: KeplerInteraction) -> None:
        await JoinDMView(self, interaction).start()
