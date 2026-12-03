from __future__ import annotations

import inspect
from typing import TYPE_CHECKING, List, Optional, Union

import discord
from discord import app_commands
from discord.ext import commands

from utilities.checks import bot_has_permissions, cooldown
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
    @cooldown(1, 3.0, key=lambda i: i.user.id)
    @bot_has_permissions(embed_links=True)
    async def callback(
        self,
        interaction: KeplerInteraction,
        command_or_cog: Optional[str] = None,
    ) -> None:
        if not command_or_cog:
            return await self.send_bot_help(interaction)

        if cog := interaction.client.get_cog(command_or_cog):
            return await self.send_cog_help(interaction, cog)

        commands = [
            command
            for command in interaction.client.tree.get_commands()
            if isinstance(command, (app_commands.Command, app_commands.Group))
        ]
        matches = self._find_app_commands(commands, command_or_cog)
        if len(matches) > 1:
            await interaction.response_or_followup(
                f'Multiple commands named "{command_or_cog}" found. '
                "Use the group and subcommand path."
            )
            return

        if matches:
            command = matches[0]
            if isinstance(command, app_commands.Group):
                return await self.send_group_help(interaction, command)
            if isinstance(command, app_commands.Command):
                return await self.send_command_help(interaction, command)

        await interaction.response_or_followup(
            f'Command or cog "{command_or_cog}" not found.'
        )

    @staticmethod
    def _find_app_commands(
        commands: List[Union[app_commands.Command, app_commands.Group]],
        query: str,
    ) -> List[Union[app_commands.Command, app_commands.Group]]:
        query = " ".join(query.strip().lstrip("/").split()).casefold()
        all_commands: List[Union[app_commands.Command, app_commands.Group]] = []

        def collect(
            commands: List[Union[app_commands.Command, app_commands.Group]],
        ) -> None:
            for command in commands:
                all_commands.append(command)
                if isinstance(command, app_commands.Group):
                    collect(command.commands)

        collect(commands)
        qualified_matches = [
            command
            for command in all_commands
            if command.qualified_name.casefold() == query
        ]
        if qualified_matches:
            return qualified_matches
        return [command for command in all_commands if command.name.casefold() == query]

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
                if (
                    command.parent is not None
                    and command.parent is not command.binding
                    and not await discord.utils.maybe_coroutine(
                        command.parent.interaction_check, interaction
                    )
                ):
                    return False

                if command.binding is not None:
                    check = getattr(command.binding, "interaction_check", None)
                    if check and not await discord.utils.maybe_coroutine(
                        check, interaction
                    ):
                        return False

                for check in command.checks:
                    if getattr(check, "__kepler_is_cooldown_check__", False):
                        continue
                    try:
                        check_result = await discord.utils.maybe_coroutine(
                            check, interaction
                        )
                    except app_commands.CommandOnCooldown:
                        continue
                    if not check_result:
                        return False
                return True
            except app_commands.CheckFailure:
                return False

        filtered = [
            command
            for command in cmds
            if await can_run(command) and command.qualified_name != "help"
        ]

        if sort:
            filtered.sort(key=lambda command: command.name)

        return filtered

    @staticmethod
    def _get_cog_app_commands(
        cog: commands.Cog,
    ) -> List[Union[app_commands.Command, app_commands.Group]]:
        if isinstance(cog, commands.GroupCog):
            group = cog.__cog_app_commands_group__
            return [group] if group is not None else []
        return cog.get_app_commands()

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
        permissions = [
            f"**{permission}**"
            for permission in self.get_decorator_permissions(
                command, "bot_has_permissions"
            )
        ]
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
        qualified: bool = True,
    ) -> str:
        description = command.description or ""
        summary = description.split("\n\n")[0].replace("[botname]", bot_name)
        name = command.qualified_name if qualified else command.name
        text = f"`{name:<15}:` {summary}"
        return f"{text[:66]}..." if len(text) > 69 else text

    @staticmethod
    def _format_command_syntax(
        command: Union[app_commands.Command, app_commands.Group],
        qualified: bool = True,
    ) -> str:
        name = command.qualified_name if qualified else command.name
        parameters = []
        if isinstance(command, app_commands.Command):
            for parameter in command.parameters:
                if parameter.required:
                    parameters.append(f"<{parameter.name}>")
                elif parameter.default is not None:
                    parameters.append(f"[{parameter.name}={parameter.default}]")
                else:
                    parameters.append(f"[{parameter.name}]")
        return " ".join((name, *parameters))

    def _create_command_help_embed(
        self,
        interaction: KeplerInteraction,
        command: Union[app_commands.Command, app_commands.Group],
    ) -> discord.Embed:
        bot_name = interaction.client.user.name
        description = command.description or ""
        title, _, details = description.partition("\n\n")
        embed = discord.Embed(
            description=f"```properties\nSyntax: /{self._format_command_syntax(command)}\n```",
            colour=interaction.client.colour,
        )

        if description:
            embed.add_field(
                name=title.replace("[botname]", bot_name),
                value=(details or self.invis_character).replace("[botname]", bot_name),
                inline=False,
            )

        if isinstance(command, app_commands.Command):
            if cooldown := self.get_command_cooldown(command):
                embed.add_field(name="Cooldown(s):", value=cooldown, inline=False)

            permissions = []
            if bot_permissions := self.get_bot_permissions(command):
                permissions.append(f"`Bot`: {bot_permissions}")
            if user_permissions := self.get_user_permissions(command):
                permissions.append(f"`User`: {user_permissions}")
            if permissions:
                embed.add_field(
                    name="Permission(s):",
                    value="\n".join(permissions),
                    inline=False,
                )

        return embed

    @staticmethod
    def _set_help_author(interaction: KeplerInteraction, embed: discord.Embed) -> None:
        embed.set_author(
            name=f"{interaction.client.user.name} Help Menu",
            icon_url=interaction.client.user.display_avatar.url,
        )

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
            self._set_help_author(interaction, embed)
            embed.title = f"Page ({index}/{len(embeds)})"

    async def send_bot_help(self, interaction: KeplerInteraction) -> None:
        embeds = [self._create_help_embed(interaction)]
        bot_name = interaction.client.user.name
        cogs = [
            (cog, self._get_cog_app_commands(cog))
            for cog in sorted(
                interaction.client.cogs.values(), key=lambda cog: cog.qualified_name
            )
        ]
        cog_command_ids = {id(command) for _, commands in cogs for command in commands}

        for cog, commands in cogs:
            if cmds := await self.filter_commands(
                interaction,
                commands,
                sort=True,
            ):
                command_text = "\n".join(
                    self._format_help_command(command, bot_name) for command in cmds
                )
                pages = pagify(command_text, page_length=1024)
                self._add_cog_help_fields(
                    interaction, embeds, cog.qualified_name, pages
                )

        standalone_commands = [
            command
            for command in interaction.client.tree.get_commands()
            if isinstance(command, (app_commands.Command, app_commands.Group))
            and id(command) not in cog_command_ids
        ]
        if cmds := await self.filter_commands(
            interaction, standalone_commands, sort=True
        ):
            command_text = "\n".join(
                self._format_help_command(command, bot_name) for command in cmds
            )
            self._add_cog_help_fields(
                interaction,
                embeds,
                "Uncategorized",
                pagify(command_text, page_length=1024),
            )

        self._finalize_help_embeds(interaction, embeds)
        await PaginatorView(interaction, embeds, timeout=60.0).start()

    async def send_cog_help(
        self, interaction: KeplerInteraction, cog: commands.Cog
    ) -> None:
        if isinstance(cog, commands.GroupCog):
            group = cog.__cog_app_commands_group__
            if group is not None:
                return await self.send_group_help(interaction, group)

        real_filtered = await self.filter_commands(
            interaction, cog.get_app_commands(), sort=True
        )

        command_lines = [
            self._format_help_command(command, interaction.client.user.name)
            for command in real_filtered
        ]

        bot_name = interaction.client.user.name
        title, separator, desc = cog.description.partition("\n")
        if not separator:
            desc = self.invis_character
        title = title.replace("[botname]", bot_name)
        desc = desc.replace("[botname]", bot_name)
        embeds = [
            discord.Embed(
                title=title[:256], description=desc, colour=interaction.client.colour
            )
        ]

        if command_lines:
            pagified = pagify("\n".join(command_lines), page_length=1024)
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
            self._set_help_author(interaction, embed)

        await PaginatorView(interaction, embeds, timeout=60.0).start()

    async def send_command_help(
        self,
        interaction: KeplerInteraction,
        command: app_commands.Command,
    ) -> None:
        embed = self._create_command_help_embed(interaction, command)
        embed.set_footer(
            text="Type /help <cog_or_command> for more info on a Cog or Command."
        )
        self._set_help_author(interaction, embed)
        await PaginatorView(interaction, [embed], timeout=60.0).start()

    async def send_group_help(
        self, interaction: KeplerInteraction, group: app_commands.Group
    ) -> None:
        commands = await self.filter_commands(interaction, group.commands, sort=True)
        lines = [
            self._format_help_command(
                command,
                interaction.client.user.name,
                qualified=False,
            )
            for command in commands
        ]
        embeds = [self._create_command_help_embed(interaction, group)]

        if lines:
            pages = pagify("\n".join(lines), page_length=1024)
            embeds[0].add_field(name="__Subcommand(s):__", value=pages[0], inline=False)
            embeds.extend(
                discord.Embed(
                    title="__Subcommand(s) (continued):__",
                    description=page,
                    colour=interaction.client.colour,
                )
                for page in pages[1:]
            )

        for index, embed in enumerate(embeds, 1):
            embed.set_footer(
                text=f"Page ({index}/{len(embeds)}) | Type /help "
                "<cog_or_command> for more info on a Cog or Command."
            )
            self._set_help_author(interaction, embed)

        await PaginatorView(interaction, embeds, timeout=60.0).start()
