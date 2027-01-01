from __future__ import annotations

import contextlib
import math
import re
from typing import TYPE_CHECKING

import discord

from keplerbot import KeplerInteraction

if TYPE_CHECKING:
    from .leveling import Leveling


class LevelingSettingsModal(discord.ui.Modal):
    def __init__(
        self,
        settings_view: LevelingSettingsView,
        action: str,
        title: str,
        fields: list[tuple[str, str]],
    ):
        super().__init__(title=title, timeout=300)
        self.settings_view = settings_view
        self.action = action
        self.inputs: list[discord.ui.TextInput] = []
        for label, default in fields:
            text_input = discord.ui.TextInput(
                label=label,
                default=default,
                required=True,
                max_length=100,
            )
            self.inputs.append(text_input)
            self.add_item(text_input)

    async def on_submit(self, interaction: KeplerInteraction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            await self.settings_view.submit_action(
                interaction,
                self.action,
                [text_input.value for text_input in self.inputs],
            )
        except ValueError as error:
            await interaction.followup.send(str(error), ephemeral=True)
            return

        await self.settings_view.refresh_message()


class LevelingSettingsView(discord.ui.View):
    PAGE_BUTTONS = {
        "home": [
            ("General", "general"),
            ("Multipliers", "multipliers"),
            ("Level Roles", "roles"),
            ("Ignored Targets", "ignored"),
            ("Member EXP", "member_exp"),
            ("Refresh", "refresh"),
            ("Close", "close"),
        ],
        "general": [
            ("Toggle Leveling", "toggle_leveling"),
            ("Level-up Channel", "levelup_channel"),
            ("EXP Range", "exp_range"),
            ("Cooldown", "cooldown"),
            ("Level Threshold", "threshold"),
            ("Back", "back"),
        ],
        "multipliers": [
            ("Server Multiplier", "server_multiplier"),
            ("Channel Multiplier", "channel_multiplier"),
            ("Role Multiplier", "role_multiplier"),
            ("Back", "back"),
        ],
        "roles": [
            ("Add / Update Role", "level_role_add"),
            ("Remove Level Role", "level_role_remove"),
            ("Toggle Accumulation", "role_accumulation"),
            ("Back", "back"),
        ],
        "ignored": [
            ("Ignore Channel", "ignore_channel"),
            ("Unignore Channel", "unignore_channel"),
            ("Ignore Role", "ignore_role"),
            ("Unignore Role", "unignore_role"),
            ("Back", "back"),
        ],
        "member_exp": [
            ("Add EXP", "exp_add"),
            ("Remove EXP", "exp_remove"),
            ("Back", "back"),
        ],
    }

    PAGE_DESCRIPTIONS = {
        "general": "Use the buttons to enable leveling or update its core settings.",
        "multipliers": (
            "Set a server, channel, or role EXP multiplier. Values of 1 or less "
            "remove a channel or role override."
        ),
        "roles": (
            "Configure level rewards and choose whether members accumulate or "
            "replace previously earned level roles."
        ),
        "ignored": "Choose channels or roles that should not earn EXP.",
        "member_exp": "Adjust a member's EXP directly.",
    }

    def __init__(self, cog: Leveling, interaction: KeplerInteraction):
        super().__init__(timeout=300)
        self.cog = cog
        self.interaction = interaction
        self.guild = interaction.guild
        self.page = "home"
        self.message: discord.InteractionMessage | None = None
        self._build_buttons()

    async def start(self) -> None:
        self.message = await self.interaction.response_or_followup(
            embed=await self.build_embed(),
            view=self,
            ephemeral=True,
        )

    async def build_embed(self) -> discord.Embed:
        # sourcery skip: low-code-quality
        if self.page == "home":
            return await self.cog._build_settings_embed(self.guild)

        guild_data = await self.cog.db.get_guild_data(self.guild.id)
        embed = discord.Embed(
            title=f"Leveling Settings · {self.page.replace('_', ' ').title()}",
            description=self.PAGE_DESCRIPTIONS[self.page],
            colour=self.cog.bot.colour,
            timestamp=discord.utils.utcnow(),
        )

        if self.page == "general":
            channel = self.guild.get_channel(guild_data["levelup_channel"])
            embed.add_field(
                name="Current settings",
                value=(
                    f"Enabled: **{bool(guild_data['enabled'])}**\n"
                    f"Announcement channel: {channel.mention if channel else 'None'}\n"
                    f"EXP range: **{guild_data['min_exp']}–{guild_data['max_exp']}**\n"
                    f"Cooldown: **{guild_data['rate']}** messages per "
                    f"**{guild_data['cooldown']}** seconds\n"
                    f"Threshold: base **{guild_data['level_threshold']}**, "
                    f"multiplier **{guild_data['threshold_multiplier']}**"
                ),
                inline=False,
            )
        elif self.page == "multipliers":
            embed.add_field(
                name="Current multipliers",
                value=(
                    f"Server: **{guild_data['exp_multiplier']}x**\n"
                    f"Channel overrides: **{len(guild_data['channel_multipliers'])}**\n"
                    f"Role overrides: **{len(guild_data['role_multipliers'])}**"
                ),
                inline=False,
            )
        elif self.page == "roles":
            role_lines = []
            for level, role_id in sorted(
                guild_data["level_roles"].items(), key=lambda item: int(item[0])
            ):
                role = self.guild.get_role(role_id)
                role_lines.append(
                    f"Level {level}: {role.mention if role else f'Unknown role ({role_id})'}"
                )
            embed.add_field(
                name="Current level roles",
                value="\n".join(role_lines) if role_lines else "None",
                inline=False,
            )
            embed.add_field(
                name="Role behavior",
                value=(
                    "Accumulate" if guild_data["accumulate_level_roles"] else "Replace"
                ),
                inline=False,
            )
        elif self.page == "ignored":
            channels = [
                f"<#{channel_id}>" for channel_id in guild_data["ignored_channels"]
            ]
            roles = [f"<@&{role_id}>" for role_id in guild_data["ignored_roles"]]
            embed.add_field(
                name="Ignored channels",
                value=", ".join(channels) if channels else "None",
                inline=False,
            )
            embed.add_field(
                name="Ignored roles",
                value=", ".join(roles) if roles else "None",
                inline=False,
            )
        else:
            embed.add_field(
                name="How to use",
                value="Choose Add EXP or Remove EXP, then enter a member mention or ID and an amount.",
                inline=False,
            )

        embed.set_footer(text="Select a button below. Use Back to return to the menu.")
        return embed

    def _build_buttons(self) -> None:
        self.clear_items()
        for index, (label, action) in enumerate(self.PAGE_BUTTONS[self.page]):
            row = 0 if index < 5 else 1
            style = (
                discord.ButtonStyle.danger
                if action == "close"
                else (
                    discord.ButtonStyle.secondary
                    if action in {"back", "refresh"}
                    else discord.ButtonStyle.primary
                )
            )
            button = discord.ui.Button(label=label, style=style, row=row)

            async def callback(
                interaction: KeplerInteraction, selected_action: str = action
            ) -> None:
                await self.handle_action(interaction, selected_action)

            button.callback = callback
            self.add_item(button)

    async def handle_action(self, interaction: KeplerInteraction, action: str) -> None:
        if action in self.PAGE_BUTTONS:
            self.page = action
            self._build_buttons()
            await interaction.response.edit_message(
                embed=await self.build_embed(),
                view=self,
            )
            return
        if action == "back":
            self.page = "home"
            self._build_buttons()
            await interaction.response.edit_message(
                embed=await self.build_embed(),
                view=self,
            )
            return
        if action == "refresh":
            await interaction.response.edit_message(
                embed=await self.build_embed(),
                view=self,
            )
            return
        if action == "close":
            await interaction.response.defer()
            self.stop()
            await self.on_timeout()
            return
        if action in {"toggle_leveling", "role_accumulation"}:
            await interaction.response.defer(ephemeral=True, thinking=True)
            if action == "toggle_leveling":
                await self.cog._toggle_leveling(interaction)
            else:
                await self.cog._set_role_accumulation(interaction)
            await self.refresh_message()
            return

        await interaction.response.send_modal(await self.make_modal(action))

    async def make_modal(self, action: str) -> LevelingSettingsModal:
        guild_data = await self.cog.db.get_guild_data(self.guild.id)
        channel = self.guild.get_channel(guild_data["levelup_channel"])

        definitions = {
            "levelup_channel": (
                "Level-up announcement channel",
                [
                    (
                        "Channel mention/ID, or `none` to clear",
                        channel.mention if channel else "none",
                    )
                ],
            ),
            "exp_range": (
                "Experience range",
                [
                    ("Minimum EXP", str(guild_data["min_exp"])),
                    ("Maximum EXP", str(guild_data["max_exp"])),
                ],
            ),
            "cooldown": (
                "Experience cooldown",
                [
                    ("Messages per cooldown", str(guild_data["rate"])),
                    ("Cooldown seconds", str(guild_data["cooldown"])),
                ],
            ),
            "threshold": (
                "Level threshold",
                [
                    ("Base EXP", str(guild_data["level_threshold"])),
                    ("Per-level multiplier", str(guild_data["threshold_multiplier"])),
                ],
            ),
            "server_multiplier": (
                "Server EXP multiplier",
                [("Multiplier (0–10)", str(guild_data["exp_multiplier"]))],
            ),
            "channel_multiplier": (
                "Channel EXP multiplier",
                [
                    ("Channel mention or ID", ""),
                    ("Multiplier (0–10; 1 removes)", "1"),
                ],
            ),
            "role_multiplier": (
                "Role EXP multiplier",
                [
                    ("Role mention or ID", ""),
                    ("Multiplier (0–10; 1 removes)", "1"),
                ],
            ),
            "level_role_add": (
                "Add or update a level role",
                [("Level", ""), ("Role mention or ID", "")],
            ),
            "level_role_remove": (
                "Remove a level role",
                [("Level", "")],
            ),
            "ignore_channel": (
                "Ignore a channel",
                [("Channel mention or ID", "")],
            ),
            "unignore_channel": (
                "Unignore a channel",
                [("Channel mention or ID", "")],
            ),
            "ignore_role": (
                "Ignore a role",
                [("Role mention or ID", "")],
            ),
            "unignore_role": (
                "Unignore a role",
                [("Role mention or ID", "")],
            ),
            "exp_add": (
                "Add member EXP",
                [("Member mention or ID", ""), ("EXP amount", "")],
            ),
            "exp_remove": (
                "Remove member EXP",
                [("Member mention or ID", ""), ("EXP amount", "")],
            ),
        }
        title, fields = definitions[action]
        return LevelingSettingsModal(self, action, title, fields)

    async def submit_action(
        self,
        interaction: KeplerInteraction,
        action: str,
        values: list[str],
    ) -> None:  # sourcery skip: low-code-quality
        if action == "levelup_channel":
            value = values[0].strip()
            channel = None if value.lower() == "none" else self.get_text_channel(value)
            await self.cog._set_levelup_channel(interaction, channel)
        elif action == "exp_range":
            await self.cog._set_exp_range(
                interaction,
                self.parse_int(values[0], "Minimum EXP"),
                self.parse_int(values[1], "Maximum EXP"),
            )
        elif action == "cooldown":
            await self.cog._set_cooldown(
                interaction,
                self.parse_int(values[0], "Messages per cooldown"),
                self.parse_int(values[1], "Cooldown seconds"),
            )
        elif action == "threshold":
            await self.cog._set_threshold(
                interaction,
                self.parse_int(values[0], "Base EXP"),
                self.parse_float(values[1], "Per-level multiplier"),
            )
        elif action == "server_multiplier":
            await self.cog._set_multiplier(
                interaction,
                "server",
                self.parse_float(values[0], "Multiplier"),
            )
        elif action == "channel_multiplier":
            await self.cog._set_multiplier(
                interaction,
                "channel",
                self.parse_float(values[1], "Multiplier"),
                channel=self.get_text_channel(values[0]),
            )
        elif action == "role_multiplier":
            await self.cog._set_multiplier(
                interaction,
                "role",
                self.parse_float(values[1], "Multiplier"),
                role=self.get_role(values[0]),
            )
        elif action == "level_role_add":
            await self.cog._set_level_role(
                interaction,
                "add/update",
                self.parse_int(values[0], "Level"),
                self.get_role(values[1]),
            )
        elif action == "level_role_remove":
            await self.cog._set_level_role(
                interaction,
                "remove",
                self.parse_int(values[0], "Level"),
            )
        elif action in {"ignore_channel", "unignore_channel"}:
            await self.cog._set_ignored(
                interaction,
                "add" if action == "ignore_channel" else "remove",
                channel=self.get_text_channel(values[0]),
            )
        elif action in {"ignore_role", "unignore_role"}:
            await self.cog._set_ignored(
                interaction,
                "add" if action == "ignore_role" else "remove",
                role=self.get_role(values[0]),
            )
        elif action in {"exp_add", "exp_remove"}:
            await self.cog._alter_exp(
                interaction,
                "add" if action == "exp_add" else "remove",
                await self.get_member(values[0]),
                self.parse_int(values[1], "EXP amount"),
            )

    @staticmethod
    def parse_int(value: str, label: str) -> int:
        try:
            return int(value.strip())
        except ValueError as error:
            raise ValueError(f"{label} must be a whole number.") from error

    @staticmethod
    def parse_float(value: str, label: str) -> float:
        try:
            parsed = float(value.strip())
        except ValueError as error:
            raise ValueError(f"{label} must be a number.") from error
        if not math.isfinite(parsed):
            raise ValueError(f"{label} must be a finite number.")
        return parsed

    @staticmethod
    def parse_id(value: str) -> int:
        if match := re.fullmatch(
            r"(?:<@!?(\d+)>|<@&(\d+)>|<#(\d+)>|(\d+))",
            value.strip(),
        ):
            return int(next(group for group in match.groups() if group is not None))
        else:
            raise ValueError("Enter a valid mention or numeric ID.")

    def get_text_channel(self, value: str) -> discord.TextChannel:
        channel = self.guild.get_channel(self.parse_id(value))
        if not isinstance(channel, discord.TextChannel):
            raise ValueError(
                "That ID does not belong to a text channel in this server."
            )
        return channel

    def get_role(self, value: str) -> discord.Role:
        role = self.guild.get_role(self.parse_id(value))
        if role is None:
            raise ValueError("That ID does not belong to a role in this server.")
        return role

    async def get_member(self, value: str) -> discord.Member:
        member_id = self.parse_id(value)
        member = self.guild.get_member(member_id)
        if member is not None:
            return member
        try:
            return await self.guild.fetch_member(member_id)
        except discord.NotFound as error:
            raise ValueError(
                "That ID does not belong to a member in this server."
            ) from error

    async def refresh_message(self) -> None:
        if self.message is not None:
            await self.message.edit(embed=await self.build_embed(), view=self)

    async def interaction_check(self, interaction: KeplerInteraction) -> bool:
        if interaction.user.id == self.interaction.user.id:
            return True
        await interaction.response_or_followup(
            "You are not authorized to interact with this settings menu.",
            ephemeral=True,
        )
        return False

    async def on_timeout(self) -> None:
        for item in self.children:
            item.disabled = True
        if self.message is not None:
            with contextlib.suppress(discord.NotFound):
                await self.message.edit(view=self)
