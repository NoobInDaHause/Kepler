import logging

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

    async def cog_unload(self) -> None:
        self.view.stop()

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
