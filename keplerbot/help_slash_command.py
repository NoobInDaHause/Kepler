from __future__ import annotations

import inspect

from typing import TYPE_CHECKING, List, Optional, Union

import discord
from discord import app_commands

from utilities.formatting import format_time

from .interaction import KeplerInteraction

if TYPE_CHECKING:
    from .bot import Kepler


class NextEmbed(Exception):
    pass

class HelpSlashCommand:
    """
    Help me! Ajuda-me! Hilf mir! Aide-moi! hjälp mig! Hjelp meg!
    """

    def __init__(self, bot: Kepler) -> None:
        bot.tree.add_command(
            app_commands.Command(
                name="help",
                description="Help me! Ajuda-me! Hilf mir! Aide-moi! hjälp mig! Hjelp meg!",
                callback=self.callback,
            )
        )

    @staticmethod
    def get_decorator_permissions(
        command: Union[app_commands.Command, app_commands.Group],
        decorator: str,
    ) -> List[str]:
        for line in inspect.getsource(command.callback).splitlines():
            line = line.strip()
            if line.startswith(f"@{decorator}("):
                arguments = line.split("(", 1)[1].split(")", 1)[0]
                return [
                    argument.split("=", 1)[0].strip().replace("_", " ").title()
                    for argument in arguments.split(",")
                    if "=" in argument
                    and argument.split("=", 1)[1].strip() == "True"
                ]
        return []

    def get_bot_permissions(
        self,
        command: Union[app_commands.Command, app_commands.Group]
    ) -> Optional[str]:
        permissions = self.get_decorator_permissions(
            command, "bot_has_permissions"
        )
        return (
            discord.utils._human_join(sorted(permissions), final="and")
            if permissions
            else None
        )

    def get_user_permissions(
        self,
        command: Union[app_commands.Command, app_commands.Group]
    ) -> Optional[str]:
        source_lines = inspect.getsource(command.callback).splitlines()
        permissions = [
            f"**{permission}**"
            for permission in self.get_decorator_permissions(
                command, "has_permissions"
            )
        ]

        if any(line.strip().startswith("@is_owner") for line in source_lines):
            permissions.append("**Bot Owner**")

        return discord.utils._human_join(sorted(permissions)) if permissions else None

    @staticmethod
    def get_command_cooldown(
        command: Union[app_commands.Command, app_commands.Group]
    ) -> Optional[str]:
        for line in inspect.getsource(command.callback).splitlines():
            line = line.strip()
            if line.startswith("@cooldown("):
                args = line[len("@cooldown("):].split(")", 1)[0].split(",")
                if len(args) >= 2:
                    rate, per = float(args[0]), float(args[1])
                    uses = "use" if rate == 1 else "uses"
                    duration = (
                        format_time(int(per))
                        if per.is_integer()
                        else f"{per:g} seconds"
                    )
                    return f"{rate:g} {uses} per {duration}"

    @staticmethod
    def embed_fields_check(embed: discord.Embed):
        list_str = []
        list_str.extend(f"{field.name}:\n{field.value}" for field in embed.fields)
        final = "\n".join(list_str)
        if len(final) > 2000:
            raise NextEmbed("Next embed.")

    @app_commands.describe(command="The slash command or cog to get help from.")
    async def callback(
        self,
        interaction: KeplerInteraction,
        command: Optional[str] = None,
    ) -> None:
        await interaction.response_or_followup(content="test")