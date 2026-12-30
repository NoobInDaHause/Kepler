from pathlib import Path
from typing import Dict, List, Literal, Optional, Tuple, Union

import aiosqlite
import discord

from utilities.exceptions import DataManagerException


class DataManager:
    """Manages database operations for cogs.

    This class handles SQLite database connections and executes SQL commands for storing and retrieving cog-specific data.
    """

    def __init__(self, cog_name: str) -> None:
        """Initialize the DataManager instance.

        Parameters
        ----------
        cog_name : str
            The name of the cog for which the database is created.
        """
        self.path = Path(__file__).parents[1] / "cogs_data" / f"{cog_name}.db"

    # for now its only for creating multiple tables
    async def executescript(
        self,
        sql_command: str,
    ) -> None:
        async with aiosqlite.connect(self.path) as db:
            await db.executescript(sql_command)
            await db.commit()

    async def execute(
        self,
        sql_command: str,
        args: Optional[tuple] = None,
        select: bool = False,
        one_all: Literal["one", "all"] = "one",
        connection: Optional[aiosqlite.Connection] = None,
    ) -> Optional[List[Union[Tuple[Union[str, int]], str, int]]]:
        """Execute a SQL command.

        Parameters
        ----------
        sql_command : str
            The SQL command to execute.
        args : tuple, optional
            Arguments to pass to the SQL command. Defaults to None.
        select : bool, optional
            Whether this is a SELECT query. Defaults to False.
        one_all : Literal["one", "all"], optional
            Whether to return one result or all results. Defaults to "one".
        connection : aiosqlite.Connection, optional
            Existing connection to reuse. The caller controls its transaction.

        Returns
        -------
        Optional[Any]
            The query result for SELECT queries, None otherwise.

        Raises
        ------
        DataManagerException
            If one_all is not "one" or "all" when select is True.
        """
        accepted = {"one", "all"}
        if select and one_all not in accepted:
            raise DataManagerException(
                f"Parameter 'one_all' should only be {discord.utils._human_join(list(accepted), final='and')}."
            )

        if connection is not None:
            return await self._execute_on_connection(
                connection, sql_command, args, select, one_all, commit=False
            )

        async with aiosqlite.connect(self.path) as db:
            return await self._execute_on_connection(
                db, sql_command, args, select, one_all, commit=True
            )

    async def _execute_on_connection(
        self,
        connection: aiosqlite.Connection,
        sql_command: str,
        args: Optional[tuple],
        select: bool,
        one_all: Literal["one", "all"],
        commit: bool,
    ) -> Optional[List[Union[Tuple[Union[str, int]], str, int]]]:
        if args is not None:
            cursor = await connection.execute(sql_command, args)
        else:
            cursor = await connection.execute(sql_command)

        if select:
            return (
                await cursor.fetchone() if one_all == "one" else await cursor.fetchall()
            )

        if commit:
            await connection.commit()

    # new in version v1.4.0
    async def check_if_column_exists(
        self, table_name: str, *column_names: str
    ) -> Dict[str, bool]:

        result = await self.execute(
            f'PRAGMA table_info("{table_name.replace(chr(34), chr(34) * 2)}")',
            select=True,
            one_all="all",
        )

        existing_columns = [row[1] for row in result]

        return {
            column_name: column_name in existing_columns for column_name in column_names
        }

    async def alter_table(
        self, table_name: str, column_definitions: Dict[str, str]
    ) -> None:
        """Add missing columns to an existing table.

        Parameters
        ----------
        table_name : str
            The name of the table to alter.
        column_definitions : Dict[str, str]
            Mapping of column names to SQLite column definitions.

        Examples
        --------
        Add a text column and an integer column:

        >>> await data_manager.alter_table(
        ...     "guilds",
        ...     {
        ...         "message": "TEXT",
        ...         "member_id": "INTEGER NOT NULL",
        ...     },
        ... )
        """
        existing_columns = await self.check_if_column_exists(
            table_name, *column_definitions
        )

        escaped_table_name = table_name.replace('"', '""')
        for column_name, definition in column_definitions.items():
            if existing_columns[column_name]:
                continue

            escaped_column_name = column_name.replace('"', '""')
            await self.execute(
                f'ALTER TABLE "{escaped_table_name}" '
                f'ADD COLUMN "{escaped_column_name}" {definition}'
            )
