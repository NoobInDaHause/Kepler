from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional, Union

import discord
from discord import app_commands

from .interaction import KeplerInteraction

if TYPE_CHECKING:
    from .bot import Kepler


def create_help_slash_command(bot: Kepler) -> app_commands.Command:
    @app_commands.command(name="help", description="Help! Hilfe! Hjalp! Tulong!")
    @app_commands.describe(command="The slash command to view.")
    async def help_command(
        interaction: KeplerInteraction,
        command: Optional[str] = None,
    ) -> None:
        commands = bot.tree.get_commands()

        if command:
            command_parts = command.strip().lower().split()
            selected: Optional[Union[app_commands.Command, app_commands.Group]] = None
            current_commands = commands

            for index, command_name in enumerate(command_parts):
                selected = next(
                    (
                        candidate
                        for candidate in current_commands
                        if candidate.name.lower() == command_name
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
                    ephemeral=True,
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
                    colour=bot.colour,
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
                    colour=bot.colour,
                )

            await interaction.response_or_followup(embed=embed, ephemeral=True)
            return

        embed = discord.Embed(
            title=f"{bot.user.display_name if bot.user else 'Kepler'} Help",
            description="Use `/help command:<command name>` for details.",
            colour=bot.colour,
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

        await interaction.response_or_followup(embed=embed, ephemeral=True)

    return help_command
