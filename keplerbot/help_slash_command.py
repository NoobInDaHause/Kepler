from __future__ import annotations

from typing import TYPE_CHECKING, Dict, List, Optional, Union

import discord
from discord import app_commands
from discord.ext import commands

from .interaction import KeplerInteraction
from utilities.views import PaginatorView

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

    @app_commands.describe(command="The slash command or cog to view.")
    async def callback(
        self,
        interaction: KeplerInteraction,
        command: Optional[str] = None,
    ) -> None:
        if command:
            cog = next(
                (
                    loaded_cog
                    for cog_name, loaded_cog in self.bot.cogs.items()
                    if cog_name.casefold() == command.strip().casefold()
                ),
                None,
            )
            if cog is not None:
                await self.send_cog_help(interaction, cog)
                return

            await self.send_command_help(interaction, command)
            return

        await self.send_bot_help(interaction)

    async def send_bot_help(self, interaction: KeplerInteraction) -> None:
        pages = self.get_command_pages()
        await PaginatorView(interaction, pages).start()

    async def send_cog_help(
        self, interaction: KeplerInteraction, cog: commands.Cog
    ) -> None:
        pages = self.get_command_pages(cog)
        await PaginatorView(interaction, pages).start()

    def get_command_pages(
        self, cog: Optional[commands.Cog] = None
    ) -> List[discord.Embed]:
        cog_names = {id(cog): name for name, cog in self.bot.cogs.items()}
        commands_by_cog: Dict[str, List[app_commands.Command]] = {}

        def collect_commands(
            command: Union[app_commands.Command, app_commands.Group],
            cog_name: Optional[str] = None,
        ) -> None:
            binding = getattr(command, "binding", None)
            cog_name = cog_names.get(id(binding), cog_name)

            if isinstance(command, app_commands.Group):
                for subcommand in command.commands:
                    collect_commands(subcommand, cog_name)
                return

            commands_by_cog.setdefault(cog_name or "Other", []).append(command)

        for command in self.bot.tree.get_commands():
            collect_commands(command)

        pages: List[discord.Embed] = []
        bot_name = self.bot.user.display_name if self.bot.user else "Kepler"
        requested_cog_name = next(
            (
                name
                for name, loaded_cog in self.bot.cogs.items()
                if loaded_cog is cog
            ),
            None,
        )
        for cog_name, commands in sorted(
            commands_by_cog.items(), key=lambda item: item[0].casefold()
        ):
            if cog is not None and cog_name != requested_cog_name:
                continue

            commands.sort(key=lambda command: command.qualified_name.casefold())
            for start in range(0, len(commands), 20):
                embed = discord.Embed(
                    title=f"{bot_name} Help - {cog_name}",
                    description="Use `/help command:<command name>` for details.",
                    colour=self.bot.colour,
                )
                for command in commands[start : start + 20]:
                    embed.add_field(
                        name=f"/{command.qualified_name}",
                        value=command.description or "No description provided.",
                        inline=False,
                    )
                pages.append(embed)

        for page_number, embed in enumerate(pages, start=1):
            embed.set_footer(text=f"Page {page_number}/{len(pages)}")

        if not pages:
            pages.append(
                discord.Embed(
                    title=f"{bot_name} Help",
                    description="No slash commands are available.",
                    colour=self.bot.colour,
                )
            )

        return pages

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
                content=(
                    "Could not find a slash command or cog named "
                    f"`{' '.join(command_parts)}`."
                ),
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
