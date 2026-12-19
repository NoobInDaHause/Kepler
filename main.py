import asyncio
import logging
import os
from pathlib import Path

import discord
from dotenv import load_dotenv

from keplerbot import Kepler, Settings
from keplerbot.interaction import KeplerInteraction


def setup_lopgging():
    logging.basicConfig(
        level=logging.INFO,
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(Path(__file__).parent / "logs.log", "w"),
        ],
        format="[{asctime}] [{levelname}] {name:<20}: {message}",
        datefmt="%Y-%m-%d %H:%M:%S",
        style="{",
    )


def init_dotenv() -> None:
    env_path = Path(__file__).parent / ".env"

    if not env_path.exists():
        raise FileNotFoundError(
            ".env file seems to not exist please make one. See the .env.example from the github."
        )

    load_dotenv(env_path)


async def run_bot() -> int:
    setup_lopgging()
    init_dotenv()

    settings = await Settings.initialize()
    async with Kepler(settings) as bot:
        try:
            await bot.start(token=os.getenv("TOKEN"))
        except discord.errors.LoginFailure as L:
            bot.log.critical(
                "Error logging in. Might have wrong token please double check.",
                exc_info=(type(L), L, L.__traceback__),
            )
        except discord.errors.DiscordServerError as D:
            bot.log.critical(
                "Discord server error. Aborting startup. Retrying in 2 minutes.",
                exc_info=(type(D), D, D.__traceback__),
            )
            await asyncio.sleep(120)
            try:
                await bot.start(token=os.getenv("TOKEN"))
            except discord.errors.LoginFailure as LL:
                bot.log.critical(
                    "Error logging in. Might have wrong token please double check.",
                    exc_info=(type(LL), LL, LL.__traceback__),
                )
            except discord.errors.DiscordServerError as DD:
                bot.log.critical(
                    "Discord server error. Aborting startup. Please try again later.",
                    exc_info=(type(DD), DD, DD.__traceback__),
                )

        return bot.exit_code


if __name__ == "__main__":
    setattr(
        discord.Interaction,
        "response_or_followup",
        KeplerInteraction.response_or_followup,
    )

    try:
        exit_code = asyncio.run(run_bot())
    except KeyboardInterrupt:
        log = logging.getLogger("Kepler")
        log.info("Bot shutdown requested via KeyboardInterrupt. Exiting...")
        exit_code = 0

    delattr(discord.Interaction, "response_or_followup")
    raise SystemExit(exit_code)
