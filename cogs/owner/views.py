import contextlib
from dataclasses import dataclass
from math import ceil
from typing import TYPE_CHECKING, List, Optional, Tuple, Union

import discord

from keplerbot import KeplerInteraction

if TYPE_CHECKING:
    from .owner import Owner


@dataclass(frozen=True)
class CommandArgument:
    label: str
    placeholder: str = ""
    required: bool = False


@dataclass(frozen=True)
class OwnerCommand:
    name: str
    description: str
    arguments: Tuple[CommandArgument, ...] = ()


OWNER_COMMANDS = (
    OwnerCommand("restart", "Restarts the bot."),
    OwnerCommand("shutdown", "Shuts down the bot."),
    OwnerCommand("guilds", "Shows the list of guilds the bot is in."),
    OwnerCommand(
        "loadcog",
        "Loads one or more cogs.",
        (CommandArgument("Cog names", "Separate cog names with spaces", True),),
    ),
    OwnerCommand(
        "unloadcog",
        "Unloads one or more cogs.",
        (CommandArgument("Cog names", "Separate cog names with spaces", True),),
    ),
    OwnerCommand(
        "reloadcog",
        "Reloads one or more cogs.",
        (CommandArgument("Cog names", "Separate cog names with spaces", True),),
    ),
    OwnerCommand("coglist", "Shows the list of loaded and unloaded cogs."),
    OwnerCommand(
        "consolelogs",
        "Shows the console logs, with pagination when needed.",
    ),
    OwnerCommand(
        "eval",
        "Evaluates Python code in the bot process.",
    ),
    OwnerCommand(
        "pip",
        "Installs a Python package into the bot's environment.",
        (
            CommandArgument(
                "Package",
                "Package name or version, e.g. discord.py==2.5.2",
                True,
            ),
        ),
    ),
    OwnerCommand(
        "botcolour",
        "Changes the bot's embed colour. Leave blank to reset to the default.",
        (CommandArgument("Hex colour (optional)", "For example: #276a8a"),),
    ),
    OwnerCommand(
        "blacklist",
        "Blacklists users, or shows the list when left blank.",
        (
            CommandArgument(
                "Users (optional)",
                "User IDs, mentions, or names separated by spaces",
            ),
        ),
    ),
    OwnerCommand(
        "unblacklist",
        "Unblacklists users, or shows the list when left blank.",
        (
            CommandArgument(
                "Users (optional)",
                "User IDs, mentions, or names separated by spaces",
            ),
        ),
    ),
    OwnerCommand(
        "custominfo",
        "Sets custom info for /botinfo. Leave blank to remove it.",
        (
            CommandArgument(
                "Custom info (optional)", "Leave blank to remove custom info"
            ),
        ),
    ),
    OwnerCommand(
        "botstatus",
        "Changes the bot's status and optionally its activity.",
        (
            CommandArgument("Status", "online, idle, dnd, or offline", True),
            CommandArgument(
                "Activity type (optional)",
                "playing/listening/watching/competing; blank keeps, none clears",
            ),
            CommandArgument("Status name (optional)", "Required when activity is set"),
        ),
    ),
    OwnerCommand(
        "synccommands",
        "Syncs the bot's slash commands with Discord.",
    ),
    OwnerCommand(
        "addapi",
        "Add an api.",
        (
            CommandArgument(
                "API name.", "e.g. AMARI (must be all caps for the name)", True
            ),
            CommandArgument("Value.", "The api key goes here.", True),
        ),
    ),
    OwnerCommand(
        "removeapi",
        "Remove an api.",
        (
            CommandArgument(
                "API name.", "e.g. AMARI (must be all caps for the name)", True
            ),
        ),
    ),
    OwnerCommand("listapi", "Check the list of apis."),
    OwnerCommand(
        "amarilevel", "View your level from AmariBot."
    ),  # time to test api manager
)

NUMBER_EMOJIS = (
    "1️⃣",
    "2️⃣",
    "3️⃣",
    "4️⃣",
    "5️⃣",
    "6️⃣",
    "7️⃣",
    "8️⃣",
    "9️⃣",
    "🔟",
)


class CommandModal(discord.ui.Modal):
    def __init__(self, owner_view: "OwnerView", command: OwnerCommand):
        super().__init__(title=f"{command.name.title()} arguments", timeout=60.0)
        self.owner_view = owner_view
        self.command = command
        self.argument_inputs: List[discord.ui.TextInput] = []
        for argument in command.arguments:
            text_input = discord.ui.TextInput(
                label=argument.label,
                style=discord.TextStyle.long,
                required=argument.required,
                placeholder=argument.placeholder or None,
                max_length=4000,
            )
            self.argument_inputs.append(text_input)
            self.add_item(text_input)

    async def on_submit(self, interaction: KeplerInteraction) -> None:
        await interaction.response.defer()
        await self.owner_view.execute_command(
            interaction,
            self.command,
            tuple(text_input.value for text_input in self.argument_inputs),
        )


class OwnerView(discord.ui.View):
    children: List[discord.ui.Button]
    commands_per_page = 10

    def __init__(self, cog: "Owner", interaction: KeplerInteraction):
        super().__init__()
        self.message: Optional[
            Union[discord.Message, discord.InteractionMessage, discord.WebhookMessage]
        ] = None
        self.interaction = interaction
        self.cog = cog
        self.current_page = 0
        self.page_count = ceil(len(OWNER_COMMANDS) / self.commands_per_page)
        self._build_items()

    async def start(self) -> None:
        self.message = await self.interaction.response_or_followup(
            embed=self.build_embed(),
            view=self,
        )

    def build_embed(self) -> discord.Embed:
        start = self.current_page * self.commands_per_page
        commands = OWNER_COMMANDS[start : start + self.commands_per_page]
        lines = [
            f"**{NUMBER_EMOJIS[number - 1]} `{command.name}`:** {command.description}"
            for number, command in enumerate(commands, start=1)
        ]

        return discord.Embed(
            title="Owner commands",
            description=("\n" + ("-" * 65) + "\n").join(lines),
            colour=self.cog.bot.colour,
        ).set_footer(
            text=f"Page {self.current_page + 1}/{self.page_count} • Select a command below."
        )

    def _build_items(self) -> None:
        self.clear_items()
        start = self.current_page * self.commands_per_page
        commands = OWNER_COMMANDS[start : start + self.commands_per_page]

        for index, command in enumerate(commands):
            button = discord.ui.Button(
                emoji=NUMBER_EMOJIS[index],
                style=discord.ButtonStyle.grey,
                row=index // 5,
            )

            async def callback(
                interaction: KeplerInteraction,
                selected_command: OwnerCommand = command,
            ) -> None:
                await self.select_command(interaction, selected_command)

            button.callback = callback
            self.add_item(button)

        if self.page_count >= 3:
            first = discord.ui.Button(
                label="⏮",
                style=discord.ButtonStyle.secondary,
                row=2,
                disabled=self.current_page == 0,
            )
            first.callback = self.first_page
            self.add_item(first)

        if self.page_count > 1:
            previous = discord.ui.Button(
                label="◀",
                style=discord.ButtonStyle.primary,
                row=2,
                disabled=self.current_page == 0,
            )
            previous.callback = self.previous_page
            self.add_item(previous)

        close = discord.ui.Button(label="✖", style=discord.ButtonStyle.danger, row=2)
        close.callback = self.close
        self.add_item(close)

        if self.page_count > 1:
            next_page = discord.ui.Button(
                label="▶",
                style=discord.ButtonStyle.primary,
                row=2,
                disabled=self.current_page == self.page_count - 1,
            )
            next_page.callback = self.next_page
            self.add_item(next_page)

        if self.page_count >= 3:
            last = discord.ui.Button(
                label="⏭",
                style=discord.ButtonStyle.secondary,
                row=2,
                disabled=self.current_page == self.page_count - 1,
            )
            last.callback = self.last_page
            self.add_item(last)

    async def select_command(
        self, interaction: KeplerInteraction, command: OwnerCommand
    ) -> None:
        if command.arguments:
            await interaction.response.send_modal(CommandModal(self, command))
            return
        await self.execute_command(interaction, command, ())

    async def previous_page(self, interaction: KeplerInteraction) -> None:
        await self.update_page(interaction, self.current_page - 1)

    async def first_page(self, interaction: KeplerInteraction) -> None:
        await self.update_page(interaction, 0)

    async def next_page(self, interaction: KeplerInteraction) -> None:
        await self.update_page(interaction, self.current_page + 1)

    async def last_page(self, interaction: KeplerInteraction) -> None:
        await self.update_page(interaction, self.page_count - 1)

    async def update_page(self, interaction: KeplerInteraction, page: int) -> None:
        self.current_page = max(0, min(page, self.page_count - 1))
        self._build_items()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    async def close(self, interaction: KeplerInteraction) -> None:
        await interaction.response.defer()
        self.stop()
        await self.on_timeout()

    async def execute_command(
        self,
        interaction: KeplerInteraction,
        command: OwnerCommand,
        arguments: Tuple[str, ...],
    ) -> None:
        name = command.name
        try:
            if name in {"restart", "shutdown"}:
                self.stop()
                await self.on_timeout()
                await self.cog.restart_or_shutdown(
                    interaction, restart=name == "restart"
                )
                return

            if name == "guilds":
                await self.cog._guilds(interaction)
                return

            if name in {"loadcog", "unloadcog", "reloadcog"}:
                await self.cog.manage_cogs(
                    interaction,
                    name.removesuffix("cog"),
                    arguments[0].split() if arguments else [],
                )
                return

            if name == "coglist":
                await self.cog._cog_list(interaction)
                return

            if name == "consolelogs":
                await self.cog.console_logs(interaction)
                return

            if name == "eval":
                await self.cog.evaluate(interaction)
                return

            if name == "pip":
                await self.cog.install_package(interaction, arguments[0])
                return

            if name == "botcolour":
                await self.cog._colour(
                    interaction,
                    arguments[0] if arguments and arguments[0] else "#276a8a",
                )
                return

            if name in {"blacklist", "unblacklist"}:
                argument = arguments[0] if arguments else ""
                if not argument:
                    await self.cog.naughty_list(interaction)
                    return
                await self.cog.blacklist_or_unblacklist(
                    name, interaction, argument.split()
                )
                return

            if name == "custominfo":
                interaction.client.custom_info = arguments[0] or None
                interaction.client.save_settings()
                await interaction.response_or_followup(content="Done.")
                return

            if name == "botstatus":
                await self.cog.update_bot_status(interaction, arguments)
                interaction.client.save_settings()
                return

            if name == "synccommands":
                await interaction.client.tree.sync()
                await interaction.response_or_followup(
                    content="Commands synced with Discord."
                )
                return

            if name in {"addapi", "removeapi", "listapi"}:
                await self.cog.handle_apis(interaction, name, arguments)
                return

            if name == "amarilevel":
                await self.cog.amarilevel(interaction)
                return

        except ValueError as error:
            await interaction.response_or_followup(content=str(error))

    async def interaction_check(self, interaction: KeplerInteraction) -> bool:
        if not self.interaction.user or not interaction.user:
            await interaction.response_or_followup(
                content="Hmmm no interaction user found... This interaction is now timed out.",
                ephemeral=True,
            )
            self.stop()
            await self.on_timeout()
            return False

        is_owner = await interaction.client.is_owner(interaction.user)

        if not is_owner:
            await interaction.response_or_followup(
                content="You are not an owner of this bot. 🖕🖕🖕", ephemeral=True
            )

        return is_owner

    async def on_timeout(self) -> None:
        for button in self.children:
            button.disabled = True
        if self.message:
            with contextlib.suppress(discord.errors.NotFound):
                await self.message.edit(view=self)
