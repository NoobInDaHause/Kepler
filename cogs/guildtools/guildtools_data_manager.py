from typing import Dict

from utilities.data_manager import DataManager


class GuildToolsDB(DataManager):
    def __init__(self, cog_name: str):
        super().__init__(cog_name)

    async def initialize(self) -> None:
        await self.executescript("""
            CREATE TABLE IF NOT EXISTS guilds (
                guild_id INTEGER PRIMARY KEY NOT NULL,
                verification_channel INTEGER,
                verification_role INTEGER,
                joindm_message TEXT,
                joindm_enabled INTEGER DEFAULT 0
            );
            """)

    async def get_verification_settings(self, guild_id: int) -> Dict[str, int]:
        if result := await self.execute(
            "SELECT * FROM guilds WHERE guild_id = ?",
            (guild_id,),
            select=True,
        ):
            return {
                "verification_channel": result[1],
                "verification_role": result[2],
            }

        return {
            "verification_channel": None,
            "verification_role": None,
        }

    async def get_joindm_settings(self, guild_id: int) -> Dict[str, int]:
        if result := await self.execute(
            "SELECT * FROM guilds WHERE guild_id = ?",
            (guild_id,),
            select=True,
        ):
            return {
                "joindm_message": result[3],
                "joindm_enabled": bool(result[4]),
            }

        return {
            "joindm_message": None,
            "joindm_enabled": False,
        }
