from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO
from time import time_ns
from typing import TYPE_CHECKING, Optional, TypedDict

import discord
import requests
from discord import app_commands
from discord.ext import commands
from quickchart import QuickChart

from keplerbot import Kepler, KeplerInteraction
from utilities.checks import bot_has_permissions, is_owner

from .stockmarket_data_manager import StockMarketDataBase, StockMarketError

if TYPE_CHECKING:
    from cogs.economy.economy import Economy


class PricePoint(TypedDict):
    recorded_at_ms: int
    price_cents: int


class StockPriceHistory(TypedDict):
    symbol: str
    company_name: str
    currency_symbol: str
    points: list[PricePoint]


class StockMarket(commands.GroupCog, group_name="stockmarket"):
    """Trade fictional stocks in a global, supply-and-demand-driven market."""

    def __init__(self, bot: Kepler):
        super().__init__()
        self.bot = bot
        self.db = StockMarketDataBase(self.__class__.__name__)
        self.log = logging.getLogger(f"Kepler.{self.__class__.__name__}")
        self.trade_lock = asyncio.Lock()
        self._price_history: dict[str, list[PricePoint]] = {}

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

    def _get_economy(self) -> Optional[Economy]:  # noqa: UP045
        return self.bot.get_cog("Economy")

    async def _respond_error(
        self, interaction: KeplerInteraction, message: str
    ) -> None:
        await interaction.response_or_followup(
            embed=discord.Embed(
                title="Stock Market Error",
                description=message,
                colour=discord.Colour.red(),
            )
        )

    @app_commands.command(name="add", description="Add a stock to the global market.")
    @app_commands.describe(
        symbol="A unique 1-5 character stock symbol.",
        company_name="The fictional company name.",
        starting_price="Starting price in the current economy currency.",
        shares="Total shares available for trading.",
    )
    @is_owner()
    @bot_has_permissions(embed_links=True)
    async def add_stock(
        self,
        interaction: KeplerInteraction,
        symbol: app_commands.Range[str, 1, 5],
        company_name: app_commands.Range[str, 1, 100],
        starting_price: app_commands.Range[float, 0.01, 1_000_000_000.0],
        shares: app_commands.Range[int, 1, 2_147_483_647],
    ) -> None:
        try:
            stock = await self.db.add_stock(
                symbol,
                company_name,
                self._price_to_cents(starting_price),
                shares,
            )
        except StockMarketError as error:
            return await self._respond_error(interaction, str(error))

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
        await interaction.response_or_followup(embed=embed)

    @app_commands.command(name="edit", description="Edit a stock in the global market.")
    @app_commands.describe(
        symbol="The stock symbol to edit.",
        company_name="New fictional company name.",
        starting_price="New starting price in the current economy currency.",
        shares="New total share supply; cannot be below shares already owned.",
    )
    @is_owner()
    @bot_has_permissions(embed_links=True)
    async def edit_stock(
        self,
        interaction: KeplerInteraction,
        symbol: str,
        company_name: Optional[str] = None,  # noqa: UP045
        starting_price: Optional[float] = None,  # noqa: UP045
        shares: Optional[int] = None,  # noqa: UP045
    ) -> None:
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
            return await self._respond_error(interaction, str(error))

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
        await interaction.response_or_followup(embed=embed)

    @app_commands.command(
        name="remove", description="Remove a stock with no outstanding holdings."
    )
    @app_commands.describe(symbol="The stock symbol to remove.")
    @is_owner()
    @bot_has_permissions(embed_links=True)
    async def remove_stock(self, interaction: KeplerInteraction, symbol: str) -> None:
        try:
            company_name = await self.db.remove_stock(symbol)
        except StockMarketError as error:
            return await self._respond_error(interaction, str(error))

        self._price_history.pop(symbol.strip().upper(), None)
        await interaction.response_or_followup(
            embed=discord.Embed(
                title="Stock Removed",
                description=f"Removed **{symbol.strip().upper()}** ({company_name}).",
                colour=discord.Colour.orange(),
            )
        )

    @app_commands.command(
        name="market", description="View global stock prices and available shares."
    )
    @bot_has_permissions(embed_links=True)
    async def market(self, interaction: KeplerInteraction) -> None:
        market = await self.db.get_market()
        economy = self._get_economy()
        description = "\n".join(
            f"**{stock['symbol']}** — {stock['company_name']}: "
            f"{self._format_currency(stock['price_cents'])} per share "
            f"({stock['available_shares']:,} available)"
            for stock in market
        )
        balance = (
            f"\nYour balance: {economy.format_currency(await economy.get_balance(interaction.user.id))}"
            if economy is not None
            else ""
        )
        embed = discord.Embed(
            title="Global Knockoff Stock Market",
            description=description or "No stocks have been configured yet.",
            colour=self.bot.colour,
        )
        if balance:
            embed.add_field(name="Your balance", value=balance.strip(), inline=False)
        await interaction.response_or_followup(embed=embed)

    @app_commands.command(name="buy", description="Buy shares in a fictional company.")
    @app_commands.describe(
        symbol="The stock symbol shown by /stockmarket.",
        shares="The number of shares to buy.",
    )
    @bot_has_permissions(embed_links=True)
    async def buy(
        self,
        interaction: KeplerInteraction,
        symbol: str,
        shares: app_commands.Range[int, 1],
    ) -> None:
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
            return await self._respond_error(interaction, str(error))

        embed = discord.Embed(
            title="Shares Purchased",
            description=(
                f"Bought {trade['quantity']:,} shares of **{trade['symbol']}** "
                f"({trade['company_name']}) for "
                f"{self._format_currency(trade['total_cents'])}."
            ),
            colour=discord.Colour.green(),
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
        await interaction.response_or_followup(embed=embed)

    @app_commands.command(name="sell", description="Sell shares you own.")
    @app_commands.describe(
        symbol="The stock symbol shown by /stockmarket.",
        shares="The number of shares to sell.",
    )
    @bot_has_permissions(embed_links=True)
    async def sell(
        self,
        interaction: KeplerInteraction,
        symbol: str,
        shares: app_commands.Range[int, 1],
    ) -> None:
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
            return await self._respond_error(interaction, str(error))

        embed = discord.Embed(
            title="Shares Sold",
            description=(
                f"Sold {trade['quantity']:,} shares of **{trade['symbol']}** "
                f"({trade['company_name']}) for "
                f"{self._format_currency(trade['total_cents'])}."
            ),
            colour=discord.Colour.orange(),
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
        await interaction.response_or_followup(embed=embed)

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

    @staticmethod
    def _create_price_chart(history: StockPriceHistory) -> QuickChart:
        chart = QuickChart()
        chart.width = 1100
        chart.height = 650
        chart.device_pixel_ratio = 2
        chart.background_color = "#171b24"
        chart.version = "4"
        chart.timeout = 20
        points = history["points"]
        chart.config = {
            "type": "line",
            "data": {
                "labels": [
                    datetime.fromtimestamp(
                        point["recorded_at_ms"] / 1000,
                        tz=timezone.utc,
                    ).strftime("%m-%d %H:%M")
                    for point in points
                ],
                "datasets": [
                    {
                        "label": "Share price",
                        "data": [point["price_cents"] / 100 for point in points],
                        "borderColor": "#52aeff",
                        "backgroundColor": "rgba(82, 174, 255, 0.15)",
                        "borderWidth": 3,
                        "pointRadius": 3,
                        "pointHoverRadius": 5,
                        "fill": False,
                        "tension": 0.2,
                    }
                ],
            },
            "options": {
                "responsive": False,
                "plugins": {
                    "legend": {"display": False},
                    "title": {
                        "display": True,
                        "text": [
                            f"{history['company_name']} ({history['symbol']})",
                            "Latest 50 recorded prices (UTC)",
                        ],
                        "color": "#dce2ec",
                    },
                },
                "scales": {
                    "x": {
                        "grid": {"color": "rgba(85, 95, 115, 0.25)"},
                        "ticks": {
                            "color": "#dce2ec",
                            "maxTicksLimit": 6,
                            "maxRotation": 0,
                        },
                    },
                    "y": {
                        "beginAtZero": False,
                        "grid": {"color": "rgba(85, 95, 115, 0.25)"},
                        "ticks": {"color": "#dce2ec"},
                        "title": {
                            "display": True,
                            "text": "Share price",
                            "color": "#dce2ec",
                        },
                    },
                },
            },
        }
        return chart

    @app_commands.command(
        name="history",
        description="View the latest 50 recorded prices for a stock.",
    )
    @app_commands.describe(symbol="The stock symbol shown by /stockmarket market.")
    @bot_has_permissions(embed_links=True, attach_files=True)
    async def history(self, interaction: KeplerInteraction, symbol: str) -> None:
        try:
            history = await self._get_price_history(symbol)
        except StockMarketError as error:
            return await self._respond_error(interaction, str(error))

        await interaction.response.defer(thinking=True)
        chart = self._create_price_chart(history)
        try:
            image = await asyncio.to_thread(chart.get_bytes)
        except (requests.RequestException, RuntimeError) as error:
            self.log.warning(
                "QuickChart failed to render history for %s: %s",
                history["symbol"],
                error,
            )
            return await self._respond_error(
                interaction,
                "Could not render the price chart. Please try again later.",
            )

        if not image.startswith(b"\x89PNG\r\n\x1a\n"):
            self.log.warning(
                "QuickChart returned invalid image data for %s.",
                history["symbol"],
            )
            return await self._respond_error(
                interaction,
                "Could not render the price chart. Please try again later.",
            )

        filename = f"{history['symbol'].lower()}-price-history.png"
        embed = discord.Embed(
            title=f"{history['company_name']} ({history['symbol']}) Price History",
            description=(
                f"Latest {len(history['points'])} recorded prices in "
                f"{history['currency_symbol']} (UTC)."
            ),
            colour=self.bot.colour,
        ).set_image(url=f"attachment://{filename}")
        await interaction.response_or_followup(
            embed=embed,
            file=discord.File(BytesIO(image), filename=filename),
        )

    @edit_stock.autocomplete("symbol")
    @remove_stock.autocomplete("symbol")
    @buy.autocomplete("symbol")
    @sell.autocomplete("symbol")
    @history.autocomplete("symbol")
    async def autocomplete_stock_symbol(
        self,
        interaction: KeplerInteraction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        query = current.strip().casefold()
        stocks = await self.db.get_market()
        command = interaction.command
        if command is not None and command.name == "sell":
            holdings = await self.db.get_holdings(interaction.user.id)
            held_symbols = {holding["symbol"] for holding in holdings}
            stocks = [stock for stock in stocks if stock["symbol"] in held_symbols]

        matches = [
            stock
            for stock in stocks
            if not query
            or query in stock["symbol"].casefold()
            or query in stock["company_name"].casefold()
        ]
        matches.sort(
            key=lambda stock: (
                not (
                    stock["symbol"].casefold().startswith(query)
                    or stock["company_name"].casefold().startswith(query)
                ),
                stock["symbol"],
            )
        )
        return [
            app_commands.Choice(
                name=f"{stock['symbol']} - {stock['company_name']}"[:100],
                value=stock["symbol"],
            )
            for stock in matches[:25]
        ]
