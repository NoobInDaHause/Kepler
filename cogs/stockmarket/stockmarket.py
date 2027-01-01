from __future__ import annotations

import asyncio
import logging
from decimal import ROUND_HALF_UP, Decimal
from time import time_ns
from typing import TYPE_CHECKING, Dict, List, Optional

import discord
from discord import app_commands
from discord.ext import commands

from keplerbot import Kepler, KeplerInteraction
from utilities.checks import bot_has_permissions, is_owner

from .stockmarket_data_manager import StockMarketDataBase, StockMarketError, TradeQuote
from .views import PricePoint, StockMarketAdminView, StockMarketView, StockPriceHistory

if TYPE_CHECKING:
    from cogs.economy.economy import Economy


class StockMarket(commands.GroupCog, group_name="stockmarket"):
    """Trade fictional stocks in a global, supply-and-demand-driven market."""

    def __init__(self, bot: Kepler):
        super().__init__()
        self.bot = bot
        self.db = StockMarketDataBase(self.__class__.__name__)
        self.log = logging.getLogger(f"Kepler.{self.__class__.__name__}")
        self.trade_lock = asyncio.Lock()
        self._price_history: Dict[str, List[PricePoint]] = {}

    def _format_currency(self, amount_cents: int) -> str:
        economy = self._get_economy()
        amount = amount_cents / 100
        if economy is not None:
            return economy.format_currency(amount)
        return f"${amount:,.2f}"

    @staticmethod
    def _price_to_cents(amount: float) -> int:
        price = Decimal(str(amount))
        if not price.is_finite() or price <= 0:
            raise StockMarketError("Starting price must be greater than zero.")
        return int(price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) * 100)

    async def cog_load(self) -> None:
        await self.db.initialize()
        for stock in await self.db.get_market():
            if stock["symbol"] not in self._price_history:
                self._record_price(stock["symbol"], stock["price_cents"])
        self.bot.add_eval_env_values("stockmarket", self)

    async def cog_unload(self) -> None:
        self.bot.remove_eval_env_values("stockmarket")

    def _record_price(self, symbol: str, price_cents: int) -> None:
        points = self._price_history.setdefault(symbol, [])
        points.append(
            {
                "recorded_at_ms": time_ns() // 1_000_000,
                "price_cents": price_cents,
            }
        )
        del points[:-50]

    async def _get_price_history(self, symbol: str) -> StockPriceHistory:
        symbol = symbol.upper()
        market = await self.db.get_market()
        stock = next((stock for stock in market if stock["symbol"] == symbol), None)
        if stock is None:
            raise StockMarketError(f"Unknown stock symbol **{symbol}**.")

        if symbol not in self._price_history:
            self._record_price(symbol, stock["price_cents"])
        economy = self._get_economy()
        return {
            "symbol": symbol,
            "company_name": stock["company_name"],
            "currency_symbol": economy.currency_symbol if economy else "$",
            "points": self._price_history[symbol].copy(),
        }

    def _get_economy(self) -> Optional[Economy]:
        return self.bot.get_cog("Economy")

    async def _respond_error(
        self,
        interaction: KeplerInteraction,
        message: str,
        *,
        ephemeral: bool = False,
    ) -> None:
        await interaction.response_or_followup(
            embed=discord.Embed(
                title="Stock Market Error",
                description=message,
                colour=discord.Colour.red(),
            ),
            ephemeral=ephemeral,
        )

    def _trade_result_embed(
        self,
        trade: TradeQuote,
        balance: float,
        economy: Economy,
        *,
        sale: bool,
    ) -> discord.Embed:
        action = "Sold" if sale else "Bought"
        embed = discord.Embed(
            title="Shares Sold" if sale else "Shares Purchased",
            description=(
                f"{action} {trade['quantity']:,} shares of **{trade['symbol']}** "
                f"({trade['company_name']}) for "
                f"{self._format_currency(trade['total_cents'])}."
            ),
            colour=discord.Colour.orange() if sale else discord.Colour.green(),
        )
        embed.add_field(
            name="New quote",
            value=f"{self._format_currency(trade['price_cents'])} per share",
            inline=True,
        )
        embed.add_field(
            name="Balance",
            value=economy.format_currency(balance),
            inline=True,
        )
        return embed

    async def _add_stock(
        self,
        interaction: KeplerInteraction,
        symbol: str,
        company_name: str,
        starting_price: float,
        shares: int,
    ) -> bool:
        try:
            if not 0.01 <= starting_price <= 1_000_000_000:
                raise StockMarketError(
                    "Starting price must be between 0.01 and 1,000,000,000."
                )
            if not 1 <= shares <= 2_147_483_647:
                raise StockMarketError(
                    "Share supply must be between 1 and 2,147,483,647."
                )
            stock = await self.db.add_stock(
                symbol,
                company_name,
                self._price_to_cents(starting_price),
                shares,
            )
        except StockMarketError as error:
            await self._respond_error(interaction, str(error), ephemeral=True)
            return False

        self._record_price(stock["symbol"], stock["price_cents"])
        embed = discord.Embed(
            title="Stock Added",
            description=(
                f"Added **{stock['symbol']}** ({stock['company_name']}) to the "
                "global market."
            ),
            colour=discord.Colour.green(),
        )
        embed.add_field(
            name="Starting price",
            value=self._format_currency(stock["price_cents"]),
            inline=True,
        )
        embed.add_field(name="Share supply", value=f"{shares:,}", inline=True)
        await interaction.response_or_followup(embed=embed, ephemeral=True)
        return True

    async def _edit_stock(
        self,
        interaction: KeplerInteraction,
        symbol: str,
        company_name: Optional[str] = None,
        starting_price: Optional[float] = None,
        shares: Optional[int] = None,
    ) -> bool:
        try:
            stock = await self.db.edit_stock(
                symbol,
                company_name,
                (
                    self._price_to_cents(starting_price)
                    if starting_price is not None
                    else None
                ),
                shares,
            )
        except StockMarketError as error:
            await self._respond_error(interaction, str(error), ephemeral=True)
            return False

        if starting_price is not None or shares is not None:
            self._record_price(stock["symbol"], stock["price_cents"])
        embed = discord.Embed(
            title="Stock Updated",
            description=(f"Updated **{stock['symbol']}** ({stock['company_name']})."),
            colour=self.bot.colour,
        )
        embed.add_field(
            name="Current price",
            value=self._format_currency(stock["price_cents"]),
            inline=True,
        )
        embed.add_field(
            name="Available shares",
            value=f"{stock['available_shares']:,}",
            inline=True,
        )
        await interaction.response_or_followup(embed=embed, ephemeral=True)
        return True

    async def _remove_stock(
        self,
        interaction: KeplerInteraction,
        symbol: str,
    ) -> bool:
        try:
            company_name = await self.db.remove_stock(symbol)
        except StockMarketError as error:
            await self._respond_error(interaction, str(error), ephemeral=True)
            return False

        self._price_history.pop(symbol.strip().upper(), None)
        await interaction.response_or_followup(
            embed=discord.Embed(
                title="Stock Removed",
                description=f"Removed **{symbol.strip().upper()}** ({company_name}).",
                colour=discord.Colour.orange(),
            ),
            ephemeral=True,
        )
        return True

    async def _buy_shares(
        self,
        interaction: KeplerInteraction,
        symbol: str,
        shares: int,
    ) -> bool:
        try:
            async with self.trade_lock:
                economy = self._get_economy()
                if economy is None:
                    raise StockMarketError("The Economy cog is not loaded.")
                quote = await self.db.get_buy_quote(symbol, shares)
                balance = await economy.withdraw(
                    interaction.user.id, quote["total_cents"] / 100
                )
                if balance is None:
                    current_balance = await economy.get_balance(interaction.user.id)
                    raise StockMarketError(
                        f"You need {self._format_currency(quote['total_cents'])}, "
                        f"but your balance is {economy.format_currency(current_balance)}."
                    )

                try:
                    trade = await self.db.buy(
                        interaction.user.id,
                        symbol,
                        shares,
                        quote["total_cents"],
                    )
                except BaseException:
                    try:
                        await economy.deposit(
                            interaction.user.id, quote["total_cents"] / 100
                        )
                    except BaseException as refund_error:
                        self.log.exception(
                            "Failed to refund user %s after a failed stock purchase.",
                            interaction.user.id,
                        )
                        raise RuntimeError(
                            "The stock purchase failed and the refund could not be completed."
                        ) from refund_error
                    raise
                self._record_price(trade["symbol"], trade["price_cents"])
        except StockMarketError as error:
            await self._respond_error(interaction, str(error), ephemeral=True)
            return False

        await interaction.response_or_followup(
            embed=self._trade_result_embed(trade, balance, economy, sale=False),
            ephemeral=True,
        )
        return True

    async def _sell_shares(
        self,
        interaction: KeplerInteraction,
        symbol: str,
        shares: int,
    ) -> bool:
        try:
            async with self.trade_lock:
                economy = self._get_economy()
                if economy is None:
                    raise StockMarketError("The Economy cog is not loaded.")
                quote = await self.db.get_sell_quote(
                    interaction.user.id, symbol, shares
                )
                trade = await self.db.sell(
                    interaction.user.id,
                    symbol,
                    shares,
                    quote["total_cents"],
                )
                try:
                    balance = await economy.deposit(
                        interaction.user.id, trade["total_cents"] / 100
                    )
                except BaseException:
                    try:
                        await self.db.restore_sale(interaction.user.id, symbol, shares)
                    except BaseException as restore_error:
                        self.log.exception(
                            "Failed to restore shares for user %s after a failed sale deposit.",
                            interaction.user.id,
                        )
                        raise RuntimeError(
                            "The stock sale failed to deposit and shares could not be restored."
                        ) from restore_error
                    raise
                self._record_price(trade["symbol"], trade["price_cents"])
        except StockMarketError as error:
            await self._respond_error(interaction, str(error), ephemeral=True)
            return False

        await interaction.response_or_followup(
            embed=self._trade_result_embed(trade, balance, economy, sale=True),
            ephemeral=True,
        )
        return True

    @app_commands.command(
        name="manage",
        description="Add, edit, or remove stocks from the global market.",
    )
    @is_owner()
    @bot_has_permissions(embed_links=True)
    async def manage_stocks(self, interaction: KeplerInteraction) -> None:
        await StockMarketAdminView(self, interaction).start()

    @app_commands.command(
        name="market", description="View global stock prices and available shares."
    )
    @bot_has_permissions(embed_links=True, attach_files=True)
    async def market(self, interaction: KeplerInteraction) -> None:
        await StockMarketView(self, interaction).start()

    @app_commands.command(
        name="portfolio", description="View your global stocks and cash."
    )
    @bot_has_permissions(embed_links=True)
    async def portfolio(self, interaction: KeplerInteraction) -> None:
        economy = self._get_economy()
        holdings = await self.db.get_holdings(interaction.user.id)
        description = (
            "\n".join(
                f"**{holding['symbol']}** ({holding['company_name']}): "
                f"{holding['shares']:,} shares — "
                f"estimated sale value {self._format_currency(holding['sell_value_cents'])}"
                for holding in holdings
            )
            or "You do not own any shares yet."
        )
        embed = discord.Embed(
            title="Your Global Portfolio",
            description=description,
            colour=self.bot.colour,
        )
        if economy is not None:
            balance = await economy.get_balance(interaction.user.id)
            embed.add_field(
                name="Cash balance",
                value=economy.format_currency(balance),
                inline=False,
            )
        await interaction.response_or_followup(embed=embed)
