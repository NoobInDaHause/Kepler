import contextlib
import logging
from typing import Optional

import discord
import orjson
from discord import app_commands
from discord.ext import commands

from keplerbot import Kepler, KeplerInteraction
from utilities.checks import bot_has_permissions, has_permissions
from utilities.formatting import dict_no_keyerror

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

    @staticmethod
    def parse_embeds(raw_payload: Optional[str], guild: discord.Guild) -> list[dict]:
        if not raw_payload:
            return []

        try:
            payload = orjson.loads(raw_payload)
        except orjson.JSONDecodeError:
            return []

        if not isinstance(payload, dict):
            return []

        embeds = payload.get("embeds")
        if not isinstance(embeds, list):
            return []

        try:
            formatter = dict_no_keyerror(
                {
                    "guild_name": guild.name,
                    "guild_icon_url": guild.icon.url if guild.icon else "",
                    "guild_banner_url": guild.banner.url if guild.banner else "",
                }
            )

            def replace_variables(value: object) -> object:
                if isinstance(value, str):
                    return value.format_map(formatter)
                if isinstance(value, list):
                    return [replace_variables(item) for item in value]
                if isinstance(value, dict):
                    return {
                        key: replace_variables(item) for key, item in value.items()
                    }
                return value

            embeds = replace_variables(embeds)
        except (AttributeError, KeyError, ValueError):
            return []

        valid_embeds: list[dict] = []
        for embed in embeds:
            if not isinstance(embed, dict):
                continue
            try:
                discord.Embed.from_dict(embed)
            except (KeyError, TypeError, ValueError):
                continue
            valid_embeds.append(embed)
        return valid_embeds

    @commands.Cog.listener("on_member_join")
    async def dm_on_join(self, member: discord.Member) -> None:
        if member.bot or not member.guild:
            return

        joindm_settings = await self.db.get_joindm_settings(member.guild.id)

        msg = joindm_settings.get("joindm_message")
        embeds = joindm_settings.get("joindm_embeds")
        embed_list = self.parse_embeds(embeds, member.guild)

        if not joindm_settings.get("joindm_enabled") or not any([msg, embed_list]):
            return

        view = discord.ui.View().add_item(
            discord.ui.Button(
                label=f"Sent from: {member.guild} ({member.guild.id})", disabled=True
            )
        )

        with contextlib.suppress(discord.errors.Forbidden):
            await member.send(
                content=msg,
                embeds=[discord.Embed.from_dict(data) for data in embed_list],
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
