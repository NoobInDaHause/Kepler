from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime, timezone
from io import BytesIO
from typing import TYPE_CHECKING, Optional, Self, TypedDict

import discord
import requests
from quickchart import QuickChart

from keplerbot import KeplerInteraction

from .stockmarket_data_manager import MarketStock

if TYPE_CHECKING:
    from .stockmarket import StockMarket


class PricePoint(TypedDict):
    recorded_at_ms: int
    price_cents: int


class StockPriceHistory(TypedDict):
    symbol: str
    company_name: str
    currency_symbol: str
    points: list[PricePoint]


class StockMarketView(discord.ui.View):
    children: list[discord.ui.Button]

    def __init__(self, cog: StockMarket, interaction: KeplerInteraction):
        super().__init__(timeout=300)
        self.cog = cog
        self.interaction = interaction
        self.stocks: list[MarketStock] = []
        self.index = 0
        self.message: Optional[discord.InteractionMessage] = None

    async def start(self) -> None:
        await self.interaction.response.defer(thinking=True)
        embed, file = await self.build_page()
        if file is not None:
            self.message = await self.interaction.response_or_followup(
                embed=embed,
                file=file,
                view=self,
            )
        else:
            self.message = await self.interaction.response_or_followup(
                embed=embed,
                view=self,
            )

    def _update_controls(self) -> None:
        has_stocks = bool(self.stocks)
        self.previous_button.disabled = not has_stocks or self.index == 0
        self.next_button.disabled = not has_stocks or self.index >= len(self.stocks) - 1
        self.buy_button.disabled = (
            not has_stocks or self.stocks[self.index]["available_shares"] == 0
        )
        self.sell_button.disabled = not has_stocks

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

    async def refresh_stocks(
        self,
        preserve_symbol: Optional[str] = None,
    ) -> None:
        self.stocks = await self.cog.db.get_market()
        if preserve_symbol is not None:
            self.index = next(
                (
                    index
                    for index, stock in enumerate(self.stocks)
                    if stock["symbol"] == preserve_symbol
                ),
                self.index,
            )
        if self.stocks:
            self.index = min(max(self.index, 0), len(self.stocks) - 1)
        else:
            self.index = 0
        self._update_controls()

    async def build_page(
        self,
    ) -> tuple[discord.Embed, Optional[discord.File]]:
        await self.refresh_stocks(
            self.stocks[self.index]["symbol"] if self.stocks else None
        )
        if not self.stocks:
            return (
                discord.Embed(
                    title="Global Knockoff Stock Market",
                    description="No stocks have been configured yet.",
                    colour=self.cog.bot.colour,
                ),
                None,
            )

        stock = self.stocks[self.index]
        history = await self.cog._get_price_history(stock["symbol"])
        embed = discord.Embed(
            title=f"{stock['company_name']} ({stock['symbol']})",
            description=(
                f"**Price:** {self.cog._format_currency(stock['price_cents'])} per share\n"
                f"**Available shares:** {stock['available_shares']:,}\n"
                f"**Stock:** {self.index + 1} of {len(self.stocks)}"
            ),
            colour=self.cog.bot.colour,
        )
        chart = self._create_price_chart(history)
        try:
            image = await asyncio.to_thread(chart.get_bytes)
        except (requests.RequestException, RuntimeError) as error:
            self.cog.log.warning(
                "QuickChart failed to render market page for %s: %s",
                stock["symbol"],
                error,
            )
            embed.add_field(
                name="Price chart",
                value="Could not render the chart. Please try again later.",
                inline=False,
            )
            return embed, None

        if not image.startswith(b"\x89PNG\r\n\x1a\n"):
            self.cog.log.warning(
                "QuickChart returned invalid image data for %s.",
                stock["symbol"],
            )
            embed.add_field(
                name="Price chart",
                value="Could not render the chart. Please try again later.",
                inline=False,
            )
            return embed, None

        filename = f"{stock['symbol'].lower()}-price-history.png"
        embed.set_image(url=f"attachment://{filename}")
        return embed, discord.File(BytesIO(image), filename=filename)

    async def refresh_message(self) -> None:
        if self.message is None:
            return
        embed, file = await self.build_page()
        await self.message.edit(
            embed=embed,
            attachments=[file] if file is not None else [],
            view=self,
        )

    async def _navigate(
        self,
        interaction: KeplerInteraction,
        offset: int,
    ) -> None:
        await interaction.response.defer()
        await self.refresh_stocks(
            self.stocks[self.index]["symbol"] if self.stocks else None
        )
        if self.stocks:
            self.index = min(
                max(self.index + offset, 0),
                len(self.stocks) - 1,
            )
        else:
            self.index = 0
        self._update_controls()
        embed, file = await self.build_page()
        await interaction.edit_original_response(
            embed=embed,
            attachments=[file] if file is not None else [],
            view=self,
        )

    @discord.ui.button(emoji="⬅️", style=discord.ButtonStyle.secondary)
    async def previous_button(
        self,
        interaction: KeplerInteraction,
        _button: discord.ui.Button[Self],
    ) -> None:
        await self._navigate(interaction, -1)

    @discord.ui.button(emoji="✖", label=discord.ButtonStyle.danger)
    async def close_button(
        self,
        interaction: KeplerInteraction,
        _button: discord.ui.Button[Self]
    ) -> None:
        await interaction.response.defer()
        self.stop()
        await self.on_timeout()

    @discord.ui.button(emoji="➡️", style=discord.ButtonStyle.secondary)
    async def next_button(
        self,
        interaction: KeplerInteraction,
        _button: discord.ui.Button[Self],
    ) -> None:
        await self._navigate(interaction, 1)

    @discord.ui.button(label="Buy", emoji="🪎", style=discord.ButtonStyle.success)
    async def buy_button(
        self,
        interaction: KeplerInteraction,
        _button: discord.ui.Button[Self],
    ) -> None:
        symbol = self.stocks[self.index]["symbol"]
        await interaction.response.send_modal(
            StockTradeModal(self.cog, self, symbol, "buy")
        )

    @discord.ui.button(label="Sell", emoji="💰", style=discord.ButtonStyle.danger)
    async def sell_button(
        self,
        interaction: KeplerInteraction,
        _button: discord.ui.Button[Self],
    ) -> None:
        symbol = self.stocks[self.index]["symbol"]
        await interaction.response.send_modal(
            StockTradeModal(self.cog, self, symbol, "sell")
        )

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


class StockTradeModal(discord.ui.Modal):
    def __init__(
        self,
        cog: StockMarket,
        market_view: StockMarketView,
        symbol: str,
        action: str,
    ):
        super().__init__(title=f"{action.title()} {symbol} shares")
        self.cog = cog
        self.market_view = market_view
        self.symbol = symbol
        self.action = action
        self.quantity = discord.ui.TextInput(
            label="Number of shares",
            placeholder="Enter a whole number",
            min_length=1,
            max_length=10,
        )
        self.add_item(self.quantity)

    async def on_submit(self, interaction: KeplerInteraction) -> None:
        try:
            shares = int(self.quantity.value)
            if shares < 1:
                raise ValueError
        except ValueError:
            return await self.cog._respond_error(
                interaction,
                "Enter a whole number of shares greater than zero.",
                ephemeral=True,
            )

        success = (
            await self.cog._buy_shares(interaction, self.symbol, shares)
            if self.action == "buy"
            else await self.cog._sell_shares(interaction, self.symbol, shares)
        )
        if success:
            await self.market_view.refresh_message()


class StockMarketAdminView(discord.ui.View):
    children: list[discord.ui.Button]

    def __init__(self, cog: StockMarket, interaction: KeplerInteraction):
        super().__init__(timeout=300)
        self.cog = cog
        self.interaction = interaction
        self.message: Optional[discord.InteractionMessage] = None

    async def start(self) -> None:
        self.message = await self.interaction.response_or_followup(
            embed=await self.build_embed(),
            view=self,
            ephemeral=True,
        )

    async def build_embed(self) -> discord.Embed:
        stocks = await self.cog.db.get_market()
        embed = discord.Embed(
            title="Stock Market Management",
            description=(
                f"**Configured stocks:** {len(stocks)}\n"
                "Choose an action below to add, edit, or remove a stock."
            ),
            colour=self.cog.bot.colour,
        )
        if stocks:
            lines = [
                f"**{stock['symbol']}** — {stock['company_name']}"
                for stock in stocks[:20]
            ]
            if len(stocks) > len(lines):
                lines.append(f"...and {len(stocks) - len(lines)} more.")
            embed.add_field(name="Stocks", value="\n".join(lines), inline=False)
        return embed

    async def refresh_message(self) -> None:
        if self.message is not None:
            await self.message.edit(embed=await self.build_embed(), view=self)

    @discord.ui.button(label="Add stock", style=discord.ButtonStyle.success)
    async def add_button(
        self,
        interaction: KeplerInteraction,
        _button: discord.ui.Button[Self],
    ) -> None:
        await interaction.response.send_modal(StockAddModal(self.cog, self))

    @discord.ui.button(label="Edit stock", style=discord.ButtonStyle.primary)
    async def edit_button(
        self,
        interaction: KeplerInteraction,
        _button: discord.ui.Button[Self],
    ) -> None:
        await interaction.response.send_modal(StockEditModal(self.cog, self))

    @discord.ui.button(label="Remove stock", style=discord.ButtonStyle.danger)
    async def remove_button(
        self,
        interaction: KeplerInteraction,
        _button: discord.ui.Button[Self],
    ) -> None:
        await interaction.response.send_modal(StockRemoveModal(self.cog, self))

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


class StockAddModal(discord.ui.Modal):
    def __init__(self, cog: StockMarket, admin_view: StockMarketAdminView):
        super().__init__(title="Add a stock")
        self.cog = cog
        self.admin_view = admin_view
        self.symbol = discord.ui.TextInput(
            label="Stock symbol",
            max_length=5,
            placeholder="1-5 ASCII letters or numbers",
        )
        self.company_name = discord.ui.TextInput(
            label="Company name",
            max_length=100,
        )
        self.starting_price = discord.ui.TextInput(
            label="Starting price",
            max_length=20,
            placeholder="0.01 to 1000000000",
        )
        self.shares = discord.ui.TextInput(
            label="Share supply",
            max_length=10,
            placeholder="1 to 2147483647",
        )
        for field in (self.symbol, self.company_name, self.starting_price, self.shares):
            self.add_item(field)

    async def on_submit(self, interaction: KeplerInteraction) -> None:
        try:
            starting_price = float(self.starting_price.value)
            shares = int(self.shares.value)
        except ValueError:
            return await self.cog._respond_error(
                interaction,
                "Enter a valid starting price and whole-number share supply.",
                ephemeral=True,
            )

        if await self.cog._add_stock(
            interaction,
            self.symbol.value,
            self.company_name.value,
            starting_price,
            shares,
        ):
            await self.admin_view.refresh_message()


class StockEditModal(discord.ui.Modal):
    def __init__(self, cog: StockMarket, admin_view: StockMarketAdminView):
        super().__init__(title="Edit a stock")
        self.cog = cog
        self.admin_view = admin_view
        self.symbol = discord.ui.TextInput(
            label="Stock symbol",
            max_length=5,
        )
        self.company_name = discord.ui.TextInput(
            label="New company name (optional)",
            max_length=100,
            required=False,
        )
        self.starting_price = discord.ui.TextInput(
            label="New starting price (optional)",
            max_length=20,
            required=False,
        )
        self.shares = discord.ui.TextInput(
            label="New share supply (optional)",
            max_length=16,
            required=False,
        )
        for field in (self.symbol, self.company_name, self.starting_price, self.shares):
            self.add_item(field)

    async def on_submit(self, interaction: KeplerInteraction) -> None:
        try:
            starting_price = (
                float(self.starting_price.value) if self.starting_price.value else None
            )
            shares = int(self.shares.value) if self.shares.value else None
        except ValueError:
            return await self.cog._respond_error(
                interaction,
                "Enter a valid starting price and whole-number share supply.",
                ephemeral=True,
            )

        if await self.cog._edit_stock(
            interaction,
            self.symbol.value,
            self.company_name.value or None,
            starting_price,
            shares,
        ):
            await self.admin_view.refresh_message()


class StockRemoveModal(discord.ui.Modal):
    def __init__(self, cog: StockMarket, admin_view: StockMarketAdminView):
        super().__init__(title="Remove a stock")
        self.cog = cog
        self.admin_view = admin_view
        self.symbol = discord.ui.TextInput(
            label="Stock symbol to remove",
            max_length=5,
        )
        self.add_item(self.symbol)

    async def on_submit(self, interaction: KeplerInteraction) -> None:
        if await self.cog._remove_stock(interaction, self.symbol.value):
            await self.admin_view.refresh_message()
