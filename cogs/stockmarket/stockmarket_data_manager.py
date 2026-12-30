from typing import Optional, TypedDict

import aiosqlite

from utilities.data_manager import DataManager


class MarketStock(TypedDict):
    symbol: str
    company_name: str
    price_cents: int
    available_shares: int


class PortfolioHolding(TypedDict):
    symbol: str
    company_name: str
    shares: int
    sell_value_cents: int


class TradeQuote(TypedDict):
    company_name: str
    symbol: str
    quantity: int
    total_cents: int
    price_cents: int


class StockMarketError(ValueError):
    """An expected stock trade error that can be shown to the user."""


class StockMarketDataBase(DataManager):
    async def initialize(self) -> None:
        await self.executescript("""
            CREATE TABLE IF NOT EXISTS stocks (
                symbol TEXT NOT NULL PRIMARY KEY,
                company_name TEXT NOT NULL,
                base_price_cents INTEGER NOT NULL,
                issued_shares INTEGER NOT NULL,
                owned_shares INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS holdings (
                user_id INTEGER NOT NULL,
                symbol TEXT NOT NULL,
                shares INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, symbol),
                FOREIGN KEY (symbol) REFERENCES stocks (symbol)
            );

            """)

    async def add_stock(
        self,
        symbol: str,
        company_name: str,
        base_price_cents: int,
        issued_shares: int,
    ) -> MarketStock:
        symbol = symbol.strip().upper()
        company_name = company_name.strip()
        if not symbol.isascii() or not symbol.isalnum() or len(symbol) > 5:
            raise StockMarketError(
                "Stock symbols must be 1-5 ASCII letters or numbers."
            )
        if not company_name or len(company_name) > 100:
            raise StockMarketError("Company names must be between 1 and 100 characters.")
        if base_price_cents <= 0:
            raise StockMarketError("Starting price must be greater than zero.")
        if issued_shares <= 0:
            raise StockMarketError("Share supply must be greater than zero.")

        async with aiosqlite.connect(self.path) as db:
            await self.execute("BEGIN IMMEDIATE", connection=db)
            try:
                existing = await self.execute(
                    "SELECT 1 FROM stocks WHERE symbol = ?",
                    (symbol,),
                    select=True,
                    connection=db,
                )
                if existing is not None:
                    raise StockMarketError(f"Stock **{symbol}** already exists.")

                await self.execute(
                    """
                    INSERT INTO stocks
                        (symbol, company_name, base_price_cents, issued_shares)
                    VALUES (?, ?, ?, ?)
                    """,
                    (symbol, company_name, base_price_cents, issued_shares),
                    connection=db,
                )
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

        return {
            "symbol": symbol,
            "company_name": company_name,
            "price_cents": base_price_cents,
            "available_shares": issued_shares,
        }

    async def edit_stock(
        self,
        symbol: str,
        company_name: Optional[str],  # noqa: UP045
        base_price_cents: Optional[int],  # noqa: UP045
        issued_shares: Optional[int],  # noqa: UP045
    ) -> MarketStock:
        symbol = symbol.strip().upper()
        if (
            company_name is None
            and base_price_cents is None
            and issued_shares is None
        ):
            raise StockMarketError("Provide at least one stock field to update.")
        if company_name is not None:
            company_name = company_name.strip()
            if not company_name or len(company_name) > 100:
                raise StockMarketError(
                    "Company names must be between 1 and 100 characters."
                )
        if base_price_cents is not None and base_price_cents <= 0:
            raise StockMarketError("Starting price must be greater than zero.")
        if issued_shares is not None and issued_shares <= 0:
            raise StockMarketError("Share supply must be greater than zero.")

        async with aiosqlite.connect(self.path) as db:
            await self.execute("BEGIN IMMEDIATE", connection=db)
            try:
                stock = await self.execute(
                    """
                    SELECT company_name, base_price_cents, issued_shares, owned_shares
                    FROM stocks WHERE symbol = ?
                    """,
                    (symbol,),
                    select=True,
                    connection=db,
                )
                if stock is None:
                    raise StockMarketError(f"Unknown stock symbol **{symbol}**.")

                current_company, current_price, current_supply, owned_shares = stock
                company_name = company_name or current_company
                base_price_cents = base_price_cents or current_price
                issued_shares = issued_shares or current_supply
                if issued_shares < owned_shares:
                    raise StockMarketError(
                        f"Share supply cannot be lower than the {owned_shares:,} "
                        "shares users currently own."
                    )

                await self.execute(
                    """
                    UPDATE stocks
                    SET company_name = ?, base_price_cents = ?, issued_shares = ?
                    WHERE symbol = ?
                    """,
                    (company_name, base_price_cents, issued_shares, symbol),
                    connection=db,
                )
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

        return {
            "symbol": symbol,
            "company_name": company_name,
            "price_cents": self._current_price(
                base_price_cents, issued_shares, owned_shares
            ),
            "available_shares": issued_shares - owned_shares,
        }

    async def remove_stock(self, symbol: str) -> str:
        symbol = symbol.strip().upper()
        async with aiosqlite.connect(self.path) as db:
            await self.execute("BEGIN IMMEDIATE", connection=db)
            try:
                stock = await self.execute(
                    "SELECT company_name FROM stocks WHERE symbol = ?",
                    (symbol,),
                    select=True,
                    connection=db,
                )
                if stock is None:
                    raise StockMarketError(f"Unknown stock symbol **{symbol}**.")

                holdings = await self.execute(
                    "SELECT COALESCE(SUM(shares), 0) FROM holdings WHERE symbol = ?",
                    (symbol,),
                    select=True,
                    connection=db,
                )
                owned_shares = holdings[0] if holdings is not None else 0
                if owned_shares:
                    raise StockMarketError(
                        f"Cannot remove **{symbol}** while users still own "
                        f"{owned_shares:,} shares. They must sell them first."
                    )

                await self.execute(
                    "DELETE FROM holdings WHERE symbol = ?",
                    (symbol,),
                    connection=db,
                )
                await self.execute(
                    "DELETE FROM stocks WHERE symbol = ?",
                    (symbol,),
                    connection=db,
                )
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

        return stock[0]

    @staticmethod
    def _trade_value(
        base_price_cents: int,
        issued_shares: int,
        first_share_index: int,
        quantity: int,
    ) -> int:
        index_sum = quantity * (2 * first_share_index + quantity - 1) // 2
        numerator = base_price_cents * (quantity * issued_shares + 4 * index_sum)
        return (numerator + issued_shares // 2) // issued_shares

    @staticmethod
    def _current_price(
        base_price_cents: int, issued_shares: int, owned_shares: int
    ) -> int:
        numerator = base_price_cents * (issued_shares + 4 * owned_shares)
        return (numerator + issued_shares // 2) // issued_shares

    async def get_market(self) -> list[MarketStock]:
        rows = await self.execute(
            """
            SELECT symbol, company_name, base_price_cents, issued_shares, owned_shares
            FROM stocks
            ORDER BY symbol
            """,
            select=True,
            one_all="all",
        )
        return [
            {
                "symbol": symbol,
                "company_name": company,
                "price_cents": self._current_price(base_price, issued, owned),
                "available_shares": issued - owned,
            }
            for symbol, company, base_price, issued, owned in rows
        ]

    async def get_holdings(self, user_id: int) -> list[PortfolioHolding]:
        rows = await self.execute(
            """
            SELECT h.symbol, s.company_name, h.shares, s.base_price_cents,
                   s.issued_shares, s.owned_shares
            FROM holdings AS h
            JOIN stocks AS s ON s.symbol = h.symbol
            WHERE h.user_id = ? AND h.shares > 0
            ORDER BY h.symbol
            """,
            (user_id,),
            select=True,
            one_all="all",
        )
        return [
            {
                "symbol": symbol,
                "company_name": company,
                "shares": shares,
                "sell_value_cents": self._trade_value(
                    base_price,
                    issued,
                    owned - shares,
                    shares,
                ),
            }
            for symbol, company, shares, base_price, issued, owned in rows
        ]

    async def get_buy_quote(self, symbol: str, quantity: int) -> TradeQuote:
        if quantity <= 0:
            raise StockMarketError("Share amount must be greater than zero.")

        stock = await self.execute(
            """
            SELECT company_name, base_price_cents, issued_shares, owned_shares
            FROM stocks WHERE symbol = ?
            """,
            (symbol.upper(),),
            select=True,
        )
        if stock is None:
            raise StockMarketError(f"Unknown stock symbol **{symbol.upper()}**.")

        company, base_price, issued, owned = stock
        available = issued - owned
        if quantity > available:
            raise StockMarketError(
                f"Only {available:,} shares of **{symbol.upper()}** remain."
            )

        return {
            "company_name": company,
            "symbol": symbol.upper(),
            "quantity": quantity,
            "total_cents": self._trade_value(base_price, issued, owned, quantity),
            "price_cents": self._current_price(base_price, issued, owned + quantity),
        }

    async def buy(
        self, user_id: int, symbol: str, quantity: int, expected_total_cents: int
    ) -> TradeQuote:
        async with aiosqlite.connect(self.path) as db:
            await self.execute("BEGIN IMMEDIATE", connection=db)
            try:
                stock = await self.execute(
                    """
                    SELECT company_name, base_price_cents, issued_shares, owned_shares
                    FROM stocks WHERE symbol = ?
                    """,
                    (symbol.upper(),),
                    select=True,
                    connection=db,
                )
                if stock is None:
                    raise StockMarketError(
                        f"Unknown stock symbol **{symbol.upper()}**."
                    )

                company, base_price, issued, owned = stock
                if quantity <= 0:
                    raise StockMarketError("Share amount must be greater than zero.")
                available = issued - owned
                if quantity > available:
                    raise StockMarketError(
                        f"Only {available:,} shares of **{symbol.upper()}** remain."
                    )

                total_cost = self._trade_value(base_price, issued, owned, quantity)
                if total_cost != expected_total_cents:
                    raise StockMarketError(
                        "The market price changed before your purchase. Please try again."
                    )

                await self.execute(
                    """
                    INSERT INTO holdings (user_id, symbol, shares)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id, symbol)
                    DO UPDATE SET shares = shares + excluded.shares
                    """,
                    (user_id, symbol.upper(), quantity),
                    connection=db,
                )
                await self.execute(
                    "UPDATE stocks SET owned_shares = owned_shares + ? WHERE symbol = ?",
                    (quantity, symbol.upper()),
                    connection=db,
                )
                new_price = self._current_price(base_price, issued, owned + quantity)
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

        return {
            "company_name": company,
            "symbol": symbol.upper(),
            "quantity": quantity,
            "total_cents": total_cost,
            "price_cents": new_price,
        }

    async def get_sell_quote(
        self, user_id: int, symbol: str, quantity: int
    ) -> TradeQuote:
        if quantity <= 0:
            raise StockMarketError("Share amount must be greater than zero.")

        stock = await self.execute(
            """
            SELECT company_name, base_price_cents, issued_shares, owned_shares
            FROM stocks WHERE symbol = ?
            """,
            (symbol.upper(),),
            select=True,
        )
        if stock is None:
            raise StockMarketError(f"Unknown stock symbol **{symbol.upper()}**.")

        company, base_price, issued, owned = stock
        holding = await self.execute(
            "SELECT shares FROM holdings WHERE user_id = ? AND symbol = ?",
            (user_id, symbol.upper()),
            select=True,
        )
        held_shares = holding[0] if holding else 0
        if quantity > held_shares:
            raise StockMarketError(
                f"You only own {held_shares:,} shares of **{symbol.upper()}**."
            )

        return {
            "company_name": company,
            "symbol": symbol.upper(),
            "quantity": quantity,
            "total_cents": self._trade_value(
                base_price, issued, owned - quantity, quantity
            ),
            "price_cents": self._current_price(base_price, issued, owned - quantity),
        }

    async def sell(
        self,
        user_id: int,
        symbol: str,
        quantity: int,
        expected_total_cents: int,
    ) -> TradeQuote:
        async with aiosqlite.connect(self.path) as db:
            await self.execute("BEGIN IMMEDIATE", connection=db)
            try:
                stock = await self.execute(
                    """
                    SELECT company_name, base_price_cents, issued_shares, owned_shares
                    FROM stocks WHERE symbol = ?
                    """,
                    (symbol.upper(),),
                    select=True,
                    connection=db,
                )
                if stock is None:
                    raise StockMarketError(
                        f"Unknown stock symbol **{symbol.upper()}**."
                    )

                company, base_price, issued, owned = stock
                holding = await self.execute(
                    "SELECT shares FROM holdings WHERE user_id = ? AND symbol = ?",
                    (user_id, symbol.upper()),
                    select=True,
                    connection=db,
                )
                held_shares = holding[0] if holding else 0
                if quantity > held_shares:
                    raise StockMarketError(
                        f"You only own {held_shares:,} shares of **{symbol.upper()}**."
                    )

                total_value = self._trade_value(
                    base_price, issued, owned - quantity, quantity
                )
                if total_value != expected_total_cents:
                    raise StockMarketError(
                        "The market price changed before your sale. Please try again."
                    )
                await self.execute(
                    "UPDATE holdings SET shares = shares - ? "
                    "WHERE user_id = ? AND symbol = ? AND shares >= ?",
                    (quantity, user_id, symbol.upper(), quantity),
                    connection=db,
                )
                updated_rows = await self.execute(
                    "SELECT changes()",
                    select=True,
                    connection=db,
                )
                if updated_rows is None or updated_rows[0] != 1:
                    raise StockMarketError(
                        f"You only own {held_shares:,} shares of **{symbol.upper()}**."
                    )
                await self.execute(
                    "UPDATE stocks SET owned_shares = owned_shares - ? WHERE symbol = ?",
                    (quantity, symbol.upper()),
                    connection=db,
                )
                new_price = self._current_price(base_price, issued, owned - quantity)
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

        return {
            "company_name": company,
            "symbol": symbol.upper(),
            "quantity": quantity,
            "total_cents": total_value,
            "price_cents": new_price,
        }

    async def restore_sale(self, user_id: int, symbol: str, quantity: int) -> None:
        async with aiosqlite.connect(self.path) as db:
            await self.execute("BEGIN IMMEDIATE", connection=db)
            try:
                await self.execute(
                    """
                    INSERT INTO holdings (user_id, symbol, shares)
                    VALUES (?, ?, ?)
                    ON CONFLICT(user_id, symbol)
                    DO UPDATE SET shares = shares + excluded.shares
                    """,
                    (user_id, symbol.upper(), quantity),
                    connection=db,
                )
                await self.execute(
                    "UPDATE stocks SET owned_shares = owned_shares + ? WHERE symbol = ?",
                    (quantity, symbol.upper()),
                    connection=db,
                )
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
