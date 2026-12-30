from keplerbot import Kepler

from .economy import Economy


async def setup(bot: Kepler) -> None:
    await bot.add_cog(Economy(bot))
