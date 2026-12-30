import math
from typing import Optional

import aiosqlite

from utilities.data_manager import DataManager

STARTING_BALANCE = 1_000.0
DEFAULT_CURRENCY_SYMBOL = "$"


class EconomyDataBase(DataManager):
    async def initialize(self) -> None:
        await self.executescript(f"""
            CREATE TABLE IF NOT EXISTS accounts (
                user_id INTEGER NOT NULL PRIMARY KEY,
                balance REAL NOT NULL DEFAULT {STARTING_BALANCE}
            );
            CREATE TABLE IF NOT EXISTS settings (
                currency_symbol TEXT NOT NULL DEFAULT '{DEFAULT_CURRENCY_SYMBOL}'
            );
            """)

    async def get_currency_symbol(self) -> str:
        result = await self.execute(
            "SELECT currency_symbol FROM settings LIMIT 1",
            select=True,
        )
        return DEFAULT_CURRENCY_SYMBOL if result is None else result[0]

    async def set_currency_symbol(self, currency_symbol: str) -> str:
        currency_symbol = currency_symbol.strip()
        if not currency_symbol or len(currency_symbol) > 100:
            raise ValueError("Currency symbols must be between 1 and 100 characters.")

        async with aiosqlite.connect(self.path) as db:
            await self.execute("BEGIN IMMEDIATE", connection=db)
            try:
                existing = await self.execute(
                    "SELECT 1 FROM settings LIMIT 1",
                    select=True,
                    connection=db,
                )
                if existing is None:
                    await self.execute(
                        "INSERT INTO settings (currency_symbol) VALUES (?)",
                        (currency_symbol,),
                        connection=db,
                    )
                else:
                    await self.execute(
                        "UPDATE settings SET currency_symbol = ?",
                        (currency_symbol,),
                        connection=db,
                    )
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
        return currency_symbol

    async def get_balance(self, user_id: int) -> float:
        await self.execute(
            "INSERT OR IGNORE INTO accounts (user_id) VALUES (?)",
            (user_id,),
        )
        result = await self.execute(
            "SELECT balance FROM accounts WHERE user_id = ?",
            (user_id,),
            select=True,
        )
        if result is None:
            raise RuntimeError(f"Account {user_id} was not created.")
        return float(result[0])

    async def withdraw(
        self, user_id: int, amount: float
    ) -> Optional[float]:  # noqa: UP045
        if not math.isfinite(amount) or amount <= 0:
            raise ValueError("Withdrawal amount must be greater than zero.")

        await self.get_balance(user_id)
        async with aiosqlite.connect(self.path) as db:
            await db.execute("BEGIN IMMEDIATE")
            try:
                cursor = await db.execute(
                    """
                    UPDATE accounts
                    SET balance = ROUND(balance - ?, 2)
                    WHERE user_id = ? AND balance >= ?
                    """,
                    (amount, user_id, amount),
                )
                if cursor.rowcount != 1:
                    await db.rollback()
                    return None
                cursor = await db.execute(
                    "SELECT balance FROM accounts WHERE user_id = ?",
                    (user_id,),
                )
                account = await cursor.fetchone()
                if account is None:
                    raise RuntimeError(f"Account {user_id} was not created.")
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
        return float(account[0])

    async def deposit(self, user_id: int, amount: float) -> float:
        if not math.isfinite(amount) or amount <= 0:
            raise ValueError("Deposit amount must be greater than zero.")

        await self.get_balance(user_id)
        async with aiosqlite.connect(self.path) as db:
            await db.execute("BEGIN IMMEDIATE")
            try:
                await db.execute(
                    """
                    UPDATE accounts
                    SET balance = ROUND(balance + ?, 2)
                    WHERE user_id = ?
                    """,
                    (amount, user_id),
                )
                cursor = await db.execute(
                    "SELECT balance FROM accounts WHERE user_id = ?",
                    (user_id,),
                )
                account = await cursor.fetchone()
                if account is None:
                    raise RuntimeError(f"Account {user_id} was not created.")
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
        return float(account[0])
