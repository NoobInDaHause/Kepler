from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional, Union

import discord
from discord import app_commands

from .interaction import KeplerInteraction

if TYPE_CHECKING:
    from .bot import Kepler


class HelpSlashCommand:
    def __init__(self, bot: Kepler) -> None:
        self.bot = bot
        self.command = app_commands.Command(
            name="help",
            description="Help! Hilfe! Hjalp! Tulong!",
            callback=self.callback,
        )

    @app_commands.describe(command="The slash command to view.")
    async def callback(
        self,
        interaction: KeplerInteraction,
        command: Optional[str] = None,
    ) -> None:
        if command:
            await self.send_command_help(interaction, command)
            return

        await self.send_bot_help(interaction)

    async def send_bot_help(self, interaction: KeplerInteraction) -> None:
        commands = self.bot.tree.get_commands()
        embed = discord.Embed(
            title=f"{self.bot.user.display_name if self.bot.user else 'Kepler'} Help",
            description="Use `/help command:<command name>` for details.",
            colour=self.bot.colour,
        )

        for top_command in sorted(commands, key=lambda item: item.name):
            if isinstance(top_command, app_commands.Group):
                subcommands = ", ".join(
                    f"`/{top_command.qualified_name} {subcommand.name}`"
                    for subcommand in top_command.commands
                )
                value = subcommands or "No subcommands."
            else:
                value = top_command.description or "No description provided."

            embed.add_field(
                name=f"/{top_command.qualified_name}",
                value=value[:1024],
                inline=False,
            )

        await interaction.response_or_followup(embed=embed)

    async def send_command_help(
        self, interaction: KeplerInteraction, command_name: str
    ) -> None:
        command_parts = command_name.strip().lower().split()
        selected: Optional[Union[app_commands.Command, app_commands.Group]] = None
        current_commands = self.bot.tree.get_commands()

        for index, name in enumerate(command_parts):
            selected = next(
                (
                    candidate
                    for candidate in current_commands
                    if candidate.name.lower() == name
                ),
                None,
            )
            if selected is None:
                break
            if index < len(command_parts) - 1:
                if not isinstance(selected, app_commands.Group):
                    selected = None
                    break
                current_commands = selected.commands

        if selected is None:
            await interaction.response_or_followup(
                content=f"Could not find the slash command `/{' '.join(command_parts)}`.",
            )
            return

        if isinstance(selected, app_commands.Group):
            subcommands = [
                f"`/{selected.qualified_name} {subcommand.name}` - {subcommand.description}"
                for subcommand in selected.commands
            ]
            description = (
                "\n".join(subcommands)
                if subcommands
                else "This command group has no subcommands."
            )
            embed = discord.Embed(
                title=f"/{selected.qualified_name}",
                description=description,
                colour=self.bot.colour,
            )
        else:
            parameters: List[str] = []
            for parameter in getattr(selected, "parameters", []):
                parameter: app_commands.Parameter
                parameters.append(
                    f"<{parameter.name}: {parameter.type.name}>"
                    if parameter.required
                    else f"[{parameter.name}: {parameter.type.name}]"
                )
            usage = f"/{selected.qualified_name}"
            if parameters:
                usage += f" {' '.join(parameters)}"

            embed = discord.Embed(
                title=usage,
                description=selected.description or "No description provided.",
                colour=self.bot.colour,
            )

        await interaction.response_or_followup(embed=embed)
