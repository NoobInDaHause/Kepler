from keplerbot import Kepler

from .stockmarket import StockMarket


async def setup(bot: Kepler) -> None:
    await bot.add_cog(StockMarket(bot))
