import logging
import unicodedata
from typing import Optional

from discord import app_commands
from discord.ext import commands
from emoji import EMOJI_DATA

from keplerbot import Kepler, KeplerInteraction
from utilities.checks import bot_has_permissions, is_owner
from utilities.exceptions import BadArgument
from utilities.transformers import _EmojiTransformer

from .economy_data_manager import DEFAULT_CURRENCY_SYMBOL, EconomyDataBase
from .views import EconomySettingsView


class Economy(commands.GroupCog, group_name="economy"):
    """Manage users' global currency balances."""

    def __init__(self, bot: Kepler):
        self.bot = bot
        self.db = EconomyDataBase(self.__class__.__name__)
        self.log = logging.getLogger(f"Kepler.{self.__class__.__name__}")
        self.currency_symbol = DEFAULT_CURRENCY_SYMBOL

    def format_currency(self, amount: float) -> str:
        if self.currency_symbol == "$":
            return f"${amount:,.2f}"
        return f"{self.currency_symbol} {amount:,.2f}"

    @staticmethod
    def _is_unicode_symbol(value: str) -> bool:
        categories = [unicodedata.category(character) for character in value]
        return (
            bool(categories)
            and any(category.startswith("S") for category in categories)
            and all(
                category.startswith("S") or category in {"Cf", "Mn", "Me"}
                for category in categories
            )
        )

    async def cog_load(self) -> None:
        await self.db.initialize()
        self.currency_symbol = await self.db.get_currency_symbol()
        self.bot.add_eval_env_values("economy", self)

    async def cog_unload(self) -> None:
        self.bot.remove_eval_env_values("economy")

    async def get_balance(self, user_id: int) -> float:
        return await self.db.get_balance(user_id)

    async def withdraw(self, user_id: int, amount: float) -> Optional[float]:
        return await self.db.withdraw(user_id, amount)

    async def deposit(self, user_id: int, amount: float) -> float:
        return await self.db.deposit(user_id, amount)

    async def _set_currency_symbol(
        self,
        interaction: KeplerInteraction,
        symbol: str,
    ) -> bool:
        symbol = symbol.strip()
        try:
            if self._is_unicode_symbol(symbol) and symbol not in EMOJI_DATA:
                transformed_symbol = symbol
            else:
                transformed_symbol = await _EmojiTransformer().transform(
                    interaction,
                    symbol,
                )
            self.currency_symbol = await self.db.set_currency_symbol(
                str(transformed_symbol)
            )
        except (BadArgument, ValueError) as error:
            await interaction.response_or_followup(
                content=str(error),
                ephemeral=True,
            )
            return False

        await interaction.response_or_followup(
            content=f"The global economy currency symbol is now {self.currency_symbol}.",
            ephemeral=True,
        )
        return True

    @app_commands.command(name="balance", description="Check your global cash balance.")
    async def balance(self, interaction: KeplerInteraction) -> None:
        balance = await self.db.get_balance(interaction.user.id)
        await interaction.response_or_followup(
            content=f"Your balance is **{self.format_currency(balance)}**."
        )

    @app_commands.command(
        name="settings",
        description="Manage global economy settings.",
    )
    @is_owner()
    @bot_has_permissions(embed_links=True)
    async def settings(self, interaction: KeplerInteraction) -> None:
        await EconomySettingsView(self, interaction).start()
