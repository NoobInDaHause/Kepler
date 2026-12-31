from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Self, Optional, Union

import discord

from keplerbot import KeplerInteraction

if TYPE_CHECKING:
    from .economy import Economy


class EconomySettingsView(discord.ui.View):
    children: list[discord.ui.Button]

    def __init__(self, cog: Economy, interaction: KeplerInteraction):
        super().__init__(timeout=300)
        self.cog = cog
        self.interaction = interaction
        self.message: Optional[discord.InteractionMessage] = None

    async def start(self) -> None:
        self.message = await self.interaction.response_or_followup(
            embed=self.build_embed(),
            view=self,
            ephemeral=True,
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
        await interaction.response.send_modal(CurrencySymbolModal(self.cog, self))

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


class CurrencySymbolModal(discord.ui.Modal):
    def __init__(self, cog: Economy, settings_view: EconomySettingsView):
        super().__init__(title="Set economy currency symbol")
        self.cog = cog
        self.settings_view = settings_view
        self.symbol = discord.ui.TextInput(
            label="Currency symbol, emoji, or custom emoji",
            max_length=100,
            placeholder="For example: $, 💰, or a custom emoji",
        )
        self.add_item(self.symbol)

    async def on_submit(self, interaction: KeplerInteraction) -> None:
        if await self.cog._set_currency_symbol(interaction, self.symbol.value):
            await self.settings_view.refresh_message()
