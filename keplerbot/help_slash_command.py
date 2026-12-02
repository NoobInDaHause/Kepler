from __future__ import annotations

import inspect
from typing import TYPE_CHECKING, List, Optional, Union

import discord
from discord import app_commands
from discord.ext import commands

from utilities.formatting import format_time, pagify
from utilities.views import PaginatorView

from .interaction import KeplerInteraction

if TYPE_CHECKING:
    from .bot import Kepler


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
        self.invis_character = "‎"

    @app_commands.describe(command_or_cog="The slash command or cog to get help from.")
    async def callback(
        self,
        interaction: KeplerInteraction,
        command_or_cog: Optional[str] = None,
    ) -> None:
        if cog := interaction.client.get_cog(command_or_cog):
            await self.send_cog_help(interaction, cog)

        await self.send_bot_help(interaction)

    async def filter_commands(
        self,
        interaction: KeplerInteraction,
        cmds: List[Union[app_commands.Command, app_commands.Group]],
        sort: bool = False,
    ) -> List[Union[app_commands.Command, app_commands.Group]]:
        async def can_run(
            command: Union[app_commands.Command, app_commands.Group],
        ) -> bool:
            if isinstance(command, app_commands.Group):
                if not command.commands:
                    return True
                for child in command.commands:
                    if await can_run(child):
                        return True
                return False

            try:
                return await command._check_can_run(interaction)
            except app_commands.CheckFailure:
                return False

        filtered = [command for command in cmds if await can_run(command)]

        if sort:
            filtered.sort(key=lambda command: command.name)

        return filtered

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
                    if "=" in argument and argument.split("=", 1)[1].strip() == "True"
                ]
        return []

    def get_bot_permissions(
        self, command: Union[app_commands.Command, app_commands.Group]
    ) -> Optional[str]:
        permissions = self.get_decorator_permissions(command, "bot_has_permissions")
        return (
            discord.utils._human_join(sorted(permissions), final="and")
            if permissions
            else None
        )

    def get_user_permissions(
        self, command: Union[app_commands.Command, app_commands.Group]
    ) -> Optional[str]:
        source_lines = inspect.getsource(command.callback).splitlines()
        permissions = [
            f"**{permission}**"
            for permission in self.get_decorator_permissions(command, "has_permissions")
        ]

        if any(line.strip().startswith("@is_owner") for line in source_lines):
            permissions.append("**Bot Owner**")

        return discord.utils._human_join(sorted(permissions)) if permissions else None

    @staticmethod
    def get_command_cooldown(
        command: Union[app_commands.Command, app_commands.Group],
    ) -> Optional[str]:
        for line in inspect.getsource(command.callback).splitlines():
            line = line.strip()
            if line.startswith("@cooldown("):
                args = line[len("@cooldown(") :].split(")", 1)[0].split(",")
                if len(args) >= 2:
                    rate, per = float(args[0]), float(args[1])
                    uses = "time" if rate == 1 else "times"
                    duration = (
                        format_time(int(per))
                        if per.is_integer()
                        else f"{per:g} seconds"
                    )
                    return f"`{rate:g} {uses}`: per {duration}"

    def _create_help_embed(self, interaction: KeplerInteraction) -> discord.Embed:
        return discord.Embed(
            description=interaction.client.description or self.invis_character,
            colour=interaction.client.colour,
        )

    @staticmethod
    def _format_help_command(
        command: Union[app_commands.Command, app_commands.Group],
        bot_name: str,
    ) -> str:
        description = command.description or ""
        summary = description.split("\n\n")[0].replace("[botname]", bot_name)
        text = f"`{command.qualified_name:<15}:` {summary}"
        return f"{text[:66]}..." if len(text) > 69 else text

    def _add_help_field(
        self,
        interaction: KeplerInteraction,
        embeds: List[discord.Embed],
        name: str,
        value: str,
    ) -> None:
        embed = embeds[-1]
        current_text = "\n".join(
            f"{field.name}:\n{field.value}" for field in embed.fields
        )
        new_text = f"{name}:\n{value}"
        if current_text and len(f"{current_text}\n{new_text}") > 2000:
            embeds.append(self._create_help_embed(interaction))

        embeds[-1].add_field(name=name, value=value, inline=False)

    def _add_cog_help_fields(
        self,
        interaction: KeplerInteraction,
        embeds: List[discord.Embed],
        cog_name: str,
        pages: List[str],
    ) -> None:
        for index, page in enumerate(pages):
            name = f"{cog_name}:" if index == 0 else f"{cog_name} (continued):"
            self._add_help_field(interaction, embeds, name, page)

    def _finalize_help_embeds(
        self,
        interaction: KeplerInteraction,
        embeds: List[discord.Embed],
    ) -> None:
        for index, embed in enumerate(embeds, 1):
            embed.set_footer(
                text="Type /help <cog_or_command> for more info on a Cog or Command."
            )
            embed.set_author(
                name=f"{interaction.client.user.name} Help Menu",
                icon_url=interaction.client.user.display_avatar.url,
            )
            embed.title = f"Page ({index}/{len(embeds)})"

    async def send_bot_help(self, interaction: KeplerInteraction) -> None:
        embeds = [self._create_help_embed(interaction)]
        bot_name = interaction.client.user.name

        for cog in sorted(
            interaction.client.cogs.values(), key=lambda c: c.qualified_name
        ):
            if cmds := await self.filter_commands(
                interaction,
                cog.get_app_commands(),
                sort=True,
            ):
                command_text = "\n".join(
                    self._format_help_command(command, bot_name) for command in cmds
                )
                pages = pagify(command_text, page_length=1024)
                self._add_cog_help_fields(
                    interaction, embeds, cog.qualified_name, pages
                )

        self._finalize_help_embeds(interaction, embeds)
        await PaginatorView(interaction, embeds, timeout=60.0).start()

    async def send_cog_help(
        self, interaction: KeplerInteraction, cog: commands.Cog
    ) -> None:
        real_filtered = await self.filter_commands(
            interaction, cog.get_app_commands(), sort=True
        )

        list_str = [
            self._format_help_command(command, interaction.client.user.name)
            for command in real_filtered
        ]

        descs = cog.description.split("\n")
        title, desc = (
            (descs[0], self.invis_character)
            if len(descs) == 1
            else (descs.pop(0), "\n".join(descs))
        )
        bot_name = interaction.client.user.name
        title = title.replace("[botname]", bot_name)
        desc = desc.replace("[botname]", bot_name)
        embeds = [
            discord.Embed(
                title=title[:256], description=desc, colour=interaction.client.colour
            )
        ]

        if list_str:
            pagified = pagify("\n".join(list_str), page_length=1024)
            first_item = pagified.pop(0)
            embeds[0].add_field(name="__Command(s):__", value=first_item, inline=False)
            embeds.extend(
                discord.Embed(
                    title="__Command(s) (continued):__",
                    description=p,
                    colour=interaction.client.colour,
                )
                for p in pagified
            )
        for index, embed in enumerate(embeds, 1):
            embed.set_footer(
                text=f"Page ({index}/{len(embeds)}) | Type /help <cog> "
                "or <command> for more info on a Cog or Command."
            )
            embed.set_author(
                name=f"{interaction.client.user.name} Help Menu",
                icon_url=interaction.client.user.display_avatar.url,
            )

        await PaginatorView(interaction, embeds, timeout=60.0).start()
