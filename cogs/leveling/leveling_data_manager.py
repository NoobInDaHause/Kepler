from typing import Dict, Union

import orjson

from utilities.data_manager import DataManager


class LevelingDataBase(DataManager):
    def __init__(self, cog_name: str):
        super().__init__(cog_name)

    async def initialize(self) -> None:
        # again we will convert level_roles into JSON string.
        # {str(level): int(role_id)}
        await self.executescript("""
            CREATE TABLE IF NOT EXISTS members (
                guild_id INTEGER NOT NULL,
                member_id INTEGER NOT NULL,
                exp INTEGER NOT NULL DEFAULT 0,
                level INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (guild_id, member_id)
            );

            CREATE TABLE IF NOT EXISTS guilds (
                guild_id INTEGER NOT NULL PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 0,
                min_exp INTEGER NOT NULL DEFAULT 15,
                max_exp INTEGER NOT NULL DEFAULT 25,
                rate INTEGER NOT NULL DEFAULT 1,
                cooldown INTEGER NOT NULL DEFAULT 30,
                threshold_multiplier FLOAT NOT NULL DEFAULT 1.15,
                level_threshold INTEGER NOT NULL DEFAULT 100,
                levelup_channel INTEGER,
                level_roles TEXT NOT NULL DEFAULT '{}',
                accumulate_level_roles INTEGER NOT NULL DEFAULT 0,
                ignored_channels TEXT NOT NULL DEFAULT '[]',
                ignored_roles TEXT NOT NULL DEFAULT '[]',
                exp_multiplier FLOAT NOT NULL DEFAULT 1.0,
                channel_multipliers TEXT NOT NULL DEFAULT '{}',
                role_multipliers TEXT NOT NULL DEFAULT '{}'
            );
            """)

        existing_guilds = await self.check_if_column_exists(
            "guilds",
            "level_roles",
            "accumulate_level_roles",
            "ignored_channels",
            "ignored_roles",
            "exp_multiplier",
            "channel_multipliers",
            "role_multipliers",
        )

        to_execute = []

        if not existing_guilds["level_roles"]:
            to_execute.append("ADD COLUMN level_roles TEXT NOT NULL DEFAULT '{}'")
        if not existing_guilds["accumulate_level_roles"]:
            to_execute.append(
                "ADD COLUMN accumulate_level_roles INTEGER NOT NULL DEFAULT 0"
            )
        if not existing_guilds["ignored_channels"]:
            to_execute.append("ADD COLUMN ignored_channels TEXT NOT NULL DEFAULT '[]'")
        if not existing_guilds["ignored_roles"]:
            to_execute.append("ADD COLUMN ignored_roles TEXT NOT NULL DEFAULT '[]'")
        if not existing_guilds["exp_multiplier"]:
            to_execute.append("ADD COLUMN exp_multiplier FLOAT NOT NULL DEFAULT 1.0")
        if not existing_guilds["channel_multipliers"]:
            to_execute.append(
                "ADD COLUMN channel_multipliers TEXT NOT NULL DEFAULT '{}'"
            )
        if not existing_guilds["role_multipliers"]:
            to_execute.append("ADD COLUMN role_multipliers TEXT NOT NULL DEFAULT '{}'")

        for alter_statement in to_execute:
            await self.execute(f"ALTER TABLE guilds {alter_statement}")

    async def get_guild_data(
        self, guild_id: int
    ) -> Dict[str, Union[Dict[str, int, float], int, float, None]]:
        if result := await self.execute(
            "SELECT * FROM guilds WHERE guild_id = ?",
            (guild_id,),
            select=True,
        ):
            return {
                "enabled": result[1],
                "min_exp": result[2],
                "max_exp": result[3],
                "rate": result[4],
                "cooldown": result[5],
                "threshold_multiplier": result[6],
                "level_threshold": result[7],
                "levelup_channel": result[8],
                "level_roles": orjson.loads(result[9]),
                "accumulate_level_roles": result[10],
                "ignored_channels": orjson.loads(result[11]),
                "ignored_roles": orjson.loads(result[12]),
                "exp_multiplier": result[13],
                "channel_multipliers": orjson.loads(result[14]),
                "role_multipliers": orjson.loads(result[15]),
            }

        return {
            "enabled": 0,
            "min_exp": 15,
            "max_exp": 25,
            "rate": 1,
            "cooldown": 30,
            "threshold_multiplier": 1.15,
            "level_threshold": 100,
            "levelup_channel": None,
            "level_roles": {},
            "accumulate_level_roles": 0,
            "ignored_channels": [],
            "ignored_roles": [],
            "exp_multiplier": 1.0,
            "channel_multipliers": {},
            "role_multipliers": {},
        }

    async def get_member_data(self, guild_id: int, member_id: int) -> Dict[str, int]:
        if result := await self.execute(
            "SELECT exp, level FROM members WHERE guild_id = ? AND member_id = ?",
            (guild_id, member_id),
            select=True,
        ):
            return {"exp": result[0], "level": result[1]}

        return {"exp": 0, "level": 0}
