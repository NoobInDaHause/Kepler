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
                verification_role INTEGER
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
