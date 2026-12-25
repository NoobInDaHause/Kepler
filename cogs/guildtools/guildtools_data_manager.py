from typing import Dict, List, Union

import orjson

from utilities.data_manager import DataManager


class GuildToolsDB(DataManager):
    def __init__(self, cog_name: str):
        super().__init__(cog_name)

    async def initialize(self) -> None:
        # embeds are stored as json payload string
        # use discord.Embed.from_dict
        await self.executescript("""
            CREATE TABLE IF NOT EXISTS guilds (
                guild_id INTEGER PRIMARY KEY NOT NULL,
                verification_channel INTEGER,
                verification_role INTEGER,
                verification_message_content TEXT,
                verification_embeds TEXT DEFAULT '{}',
                joindm_message TEXT,
                joindm_embeds TEXT DEFAULT '{}',
                joindm_enabled INTEGER DEFAULT 0
            );
            """)

        mapping = {
            "joindm_message": "TEXT",
            "joindm_enabled": "INTEGER DEFAULT 0",
            "joindm_embeds": "TEXT DEFAULT '{}'",
            "verification_message_content": "TEXT",
            "verification_embeds": "TEXT DEFAULT '{}'",
        }

        await self.alter_table("guilds", mapping)

    async def get_verification_settings(
        self, guild_id: int
    ) -> Dict[str, Union[int, str, List[dict]]]:
        if result := await self.execute(
            """
            SELECT verification_channel, verification_role,
                   verification_message_content, verification_embeds
            FROM guilds
            WHERE guild_id = ?
            """,
            (guild_id,),
            select=True,
        ):
            embed_payload: dict = orjson.loads(result[3])
            return {
                "verification_channel": result[0],
                "verification_role": result[1],
                "verification_message_content": result[2],
                "verification_embeds": embed_payload.get("embeds", []),
            }

        return {
            "verification_channel": None,
            "verification_role": None,
            "verification_message_content": None,
            "verification_embeds": [],
        }

    async def get_joindm_settings(self, guild_id: int) -> Dict[str, int]:
        if result := await self.execute(
            """
            SELECT joindm_message, joindm_enabled, joindm_embeds
            FROM guilds WHERE guild_id = ?""",
            (guild_id,),
            select=True,
        ):
            embed_payload: dict = orjson.loads(result[2])
            return {
                "joindm_message": result[0],
                "joindm_enabled": bool(result[1]),
                "joindm_embeds": embed_payload.get("embeds", []),
            }

        return {"joindm_message": None, "joindm_enabled": False, "joindm_embeds": []}
