from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING, Optional, Self, List

import discord

from keplerbot import KeplerInteraction

if TYPE_CHECKING:
    from .economy import Economy


class EconomySettingsView(discord.ui.View):
    children: List[discord.ui.Button]

    def __init__(self, cog: Economy, interaction: KeplerInteraction):
        super().__init__(timeout=300)
        self.cog = cog
        self.interaction = interaction
        self.message: Optional[discord.InteractionMessage] = None

    async def start(self) -> None:
        self.message = await self.interaction.response_or_followup(
            embed=self.build_embed(),
            view=self,
        )

    def build_embed(self) -> discord.Embed:
        return discord.Embed(
            title="Global Economy Settings",
            description=f"Currency symbol: {self.cog.currency_symbol}",
            colour=self.cog.bot.colour,
        )

    async def refresh_message(self) -> None:
        if self.message is not None:
            await self.message.edit(embed=self.build_embed(), view=self)

    @discord.ui.button(label="Set currency symbol", style=discord.ButtonStyle.primary)
    async def set_currency_button(
        self,
        interaction: KeplerInteraction,
        _button: discord.ui.Button[Self],
    ) -> None:
        m = await interaction.response_or_followup(
            content="Please input a symbol, emoji, or custom emoji for the currency.",
        )

        try:
            ans = await interaction.client.wait_for(
                "message",
                check=lambda m: m.author.id == interaction.user.id and m.channel.id == interaction.channel.id,
                timeout=60,
            )
        except asyncio.TimeoutError:
            await m.edit(
                content="You took too long to respond."
            )
            await m.delete(delay=5)
            return

        if not ans.content():
            await ans.delete()
            await m.delete()
            return

        if await self.cog._set_currency_symbol(interaction, ans.content):
            await self.refresh_message()

        await m.delete()
        await ans.delete()

    async def interaction_check(self, interaction: KeplerInteraction) -> bool:
        if not interaction.user or interaction.user.id != self.interaction.user.id:
            await interaction.response_or_followup(
                content="Access denied.",
                ephemeral=True,
            )
            return False
        return True

    async def on_timeout(self) -> None:
        for button in self.children:
            button.disabled = True
        if self.message is not None:
            with contextlib.suppress(discord.errors.NotFound):
                await self.message.edit(view=self)


