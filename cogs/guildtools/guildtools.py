import logging

from discord import app_commands
from discord.ext import commands

from keplerbot import Kepler, KeplerInteraction
from utilities.checks import bot_has_permissions, has_permissions

from .guildtools_data_manager import GuildToolsDB
from .views import VerificationMessageView, VerificationView


class GuildTools(commands.GroupCog):
    """
    Various tools for guilds.
    """

    def __init__(self, bot: Kepler):
        super().__init__()
        self.bot = bot
        self.db = GuildToolsDB(self.__class__.__name__)
        self.log = logging.getLogger(f"Kepler.{self.__class__.__name__}")
        bot.add_view(VerificationMessageView(self))

    async def cog_load(self) -> None:
        await self.db.initialize()

    async def cog_unload(self) -> None:
        for view in self.bot.persistent_views:
            if isinstance(view, VerificationMessageView):
                view.stop()

    @app_commands.command(name="verification", description="Verification for guild.")
    @app_commands.guild_only()
    @bot_has_permissions(embed_links=True, manage_roles=True)
    @has_permissions(manage_guild=True)
    async def guildtools_verification(self, interaction: KeplerInteraction) -> None:
        await VerificationView(self, interaction).start()
