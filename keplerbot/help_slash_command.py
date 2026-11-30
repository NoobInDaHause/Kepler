from __future__ import annotations

from typing import TYPE_CHECKING, Dict, List, Optional, Tuple, Union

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
        commands_by_cog: Dict[str, List[app_commands.Command]] = {
            name: [] for name in self.bot.cogs
        }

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

        requested_cog_name = next(
            (
                name
                for name, loaded_cog in self.bot.cogs.items()
                if loaded_cog is cog
            ),
            None,
        )
        cog_fields: List[Tuple[str, str]] = []
        for cog_name, commands in sorted(
            commands_by_cog.items(), key=lambda item: item[0].casefold()
        ):
            if cog is not None and cog_name != requested_cog_name:
                continue

            commands.sort(key=lambda command: command.qualified_name.casefold())
            field_name = cog_name
            field_lines: List[str] = []
            field_length = 0
            for command in commands:
                description = command.description or "No description provided."
                line = f"`/{command.qualified_name}` - {description}"
                line_length = len(line) + bool(field_lines)
                if field_length + line_length > 1024:
                    cog_fields.append((field_name, "\n".join(field_lines)))
                    field_name = f"{cog_name} (continued)"
                    field_lines = []
                    field_length = 0
                    line_length = len(line)
                field_lines.append(line)
                field_length += line_length

            if field_lines:
                cog_fields.append((field_name, "\n".join(field_lines)))
            elif not commands:
                cog_fields.append((cog_name, "No slash commands."))

        pages: List[discord.Embed] = []
        bot_name = self.bot.user.display_name if self.bot.user else "Kepler"
        title = f"{bot_name} Help"
        page_description = "Commands are grouped by cog. Use `/help command:<name>` for details."
        embed = discord.Embed(
            title=title,
            description=page_description,
            colour=self.bot.colour,
        )
        embed_length = len(title) + len(page_description)

        for field_name, field_value in cog_fields:
            field_length = len(field_name) + len(field_value)
            if len(embed.fields) >= 25 or embed_length + field_length > 5900:
                pages.append(embed)
                embed = discord.Embed(
                    title=title,
                    description=page_description,
                    colour=self.bot.colour,
                )
                embed_length = len(title) + len(page_description)

            embed.add_field(name=field_name, value=field_value, inline=False)
            embed_length += field_length

        if embed.fields or not pages:
            pages.append(embed)

        for page_number, page in enumerate(pages, start=1):
            page.set_footer(text=f"Page {page_number}/{len(pages)}")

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
