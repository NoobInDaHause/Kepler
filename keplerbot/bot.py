import asyncio
import contextlib
import importlib
import logging
import sys
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Union, cast

import aiohttp
import discord
import orjson
from discord import app_commands
from discord.ext import commands
from packaging.requirements import InvalidRequirement, Requirement
from packaging.version import Version

from .api_manager import ApiManager
from .help_slash_command import HelpSlashCommand
from .settings import IS_DEV, PROJECT_ROOT, Settings
from .tree import KeplerTree

GITHUB_REPOSITORY = "NoobInDaHause/Kepler"

INTENTS = discord.Intents.default()
INTENTS.message_content = True
INTENTS.presences = True
INTENTS.members = True


class Kepler(commands.AutoShardedBot):
    """
    Kepler Bot.
    """

    __version__ = (PROJECT_ROOT / "version.txt").read_text(encoding="utf-8").strip()
    uptime = datetime.now(timezone.utc)

    def __init__(self, settings: Settings):
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=INTENTS,
            description="A Discord ~~BOT~~ APP written in Python.",
            tree_cls=KeplerTree,
        )
        self.blacklisted_user_ids = settings.blacklisted_user_ids
        self.global_hex_colour = settings.global_hex_colour
        self.custom_info = settings.custom_info
        self.bot_status = settings.bot_status
        self.unloaded_cogs = settings.unloaded_cogs
        self.log = logging.getLogger("Kepler")
        self.exit_code = 0
        self.help_slash_command = HelpSlashCommand(self)
        self.api_manager = ApiManager()
        self.eval_env_values = {
            "bot": self,
            "discord": discord,
            "commands": commands,
            "app_commands": app_commands,
        }

    @property
    def colour(self) -> discord.Colour:
        return discord.Colour.from_str(self.global_hex_colour)

    @property
    def color(self) -> discord.Color:
        return self.colour

    async def on_command_error(
        self, ctx: commands.Context, error: commands.CommandError
    ) -> Optional[commands.CommandError]:
        if isinstance(error, commands.CommandNotFound):
            return
        return await super().on_command_error(ctx, error)

    async def get_updates(self) -> Dict[str, str]:
        """Get the latest GitHub version and compare it with the bot version."""
        releases_url = (
            f"https://api.github.com/repos/{GITHUB_REPOSITORY}/releases/latest"
        )
        latest_version = ""

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(releases_url) as response:
                    if response.status == 200:
                        release = cast(Dict[str, str], await response.json())
                        latest_version = release.get("tag_name", "")
                        release_url = release.get("html_url", releases_url)
                    elif response.status == 404:
                        tags_url = (
                            f"https://api.github.com/repos/{GITHUB_REPOSITORY}/tags"
                        )
                        async with session.get(tags_url) as tags_response:
                            if tags_response.status != 200:
                                return {
                                    "status": "error",
                                    "message": (
                                        "GitHub returned "
                                        f"HTTP {tags_response.status} while checking tags."
                                    ),
                                }
                            tags = cast(
                                List[Dict[str, str]], await tags_response.json()
                            )
                        if tags:
                            latest_tag = tags[0].get("name", "")
                            latest_version = latest_tag
                            release_url = f"https://github.com/{GITHUB_REPOSITORY}/releases/tag/{latest_tag}"
                    else:
                        return {
                            "status": "error",
                            "message": (
                                "GitHub returned "
                                f"HTTP {response.status} while checking updates."
                            ),
                        }
        except aiohttp.ClientError:
            return {
                "status": "error",
                "message": "Unable to connect to GitHub while checking for updates.",
            }

        if not latest_version:
            return {"status": "error", "message": "GitHub did not provide a version."}

        return {
            "status": (
                "update_available"
                if Version(latest_version) > Version(self.__version__)
                else "up_to_date"
            ),
            "current_version": self.__version__,
            "latest_version": latest_version,
            "release_url": release_url,
        }

    async def setup_load_cogs(self):
        cogs_path = Path(__file__).parents[1] / "cogs"
        cog_folders = [
            cog_folder
            for cog_folder in cogs_path.iterdir()
            if cog_folder.is_dir() and (cog_folder / "__init__.py").is_file()
        ]
        existing_cogs = {cog_folder.name.casefold() for cog_folder in cog_folders}
        if stale_cogs := [
            cog for cog in self.unloaded_cogs if cog.casefold() not in existing_cogs
        ]:
            self.unloaded_cogs = [
                cog for cog in self.unloaded_cogs if cog.casefold() in existing_cogs
            ]
            self.log.info(
                "Removing unloaded cog%s no longer present: %s",
                "s" if len(stale_cogs) > 1 else "",
                discord.utils._human_join(stale_cogs, final="and"),
            )
            self.save_settings()

        unloaded_cogs = {cog.casefold() for cog in self.unloaded_cogs}
        for cog_folder in self._order_cog_folders(cog_folders, unloaded_cogs):
            folder_name = cog_folder.name
            if folder_name.casefold() in unloaded_cogs:
                continue
            try:
                self.ensure_cog_dependencies(folder_name)
                await self.ensure_cog_requirements(folder_name)
                await self.load_extension(f"cogs.{folder_name}")
            except (
                commands.ExtensionFailed,
                OSError,
                RuntimeError,
                ValueError,
            ) as e:
                self.log.exception(
                    "Error preparing or loading cog: %s",
                    folder_name,
                    exc_info=(type(e), e, e.__traceback__),
                )
                continue
            last_cog = list(self.cogs.keys())[-1]
            if folder_name.lower() != last_cog.lower():
                self.log.warning(
                    "Cog class name must match folder name case sensitivity does not matter for the folder name. "
                    "Expected: %s, Got: %s",
                    folder_name,
                    last_cog,
                )
                await self.unload_extension(f"cogs.{folder_name}")

        if cog_names := list(self.cogs):
            self.log.info(
                "Loaded cog%s: %s",
                "s" if len(cog_names) > 1 else "",
                discord.utils._human_join(sorted(cog_names), final="and"),
            )
        if self.unloaded_cogs:
            self.log.info(
                "Unloaded cog%s: %s",
                "s" if len(self.unloaded_cogs) > 1 else "",
                discord.utils._human_join(sorted(self.unloaded_cogs), final="and"),
            )

    def _order_cog_folders(
        self, cog_folders: List[Path], unloaded_cogs: Set[str]
    ) -> List[Path]:
        pending = list(cog_folders)
        ordered = []
        available_cogs = {folder.name.casefold() for folder in cog_folders}
        scheduled_cogs = set()

        while pending:
            ready = []
            for folder in pending:
                try:
                    required_cogs = self.get_required_cogs(folder.name)
                except (OSError, ValueError):
                    ready.append(folder)
                    continue

                if all(
                    required.casefold() in scheduled_cogs
                    or required.casefold() in unloaded_cogs
                    or required.casefold() not in available_cogs
                    for required in required_cogs
                ):
                    ready.append(folder)

            if not ready:
                ordered.extend(pending)
                break

            for folder in ready:
                ordered.append(folder)
                pending.remove(folder)
                scheduled_cogs.add(folder.name.casefold())

        return ordered

    def _get_cog_metadata(self, cog_name: str) -> Optional[Dict[str, Any]]:
        info_path = Path(__file__).parents[1] / "cogs" / cog_name / "info.json"
        if not info_path.is_file():
            return None

        info = orjson.loads(info_path.read_bytes())
        if not isinstance(info, dict):
            raise ValueError(f"Invalid cog metadata in {info_path}.")
        return info

    def get_required_cogs(self, cog_name: str) -> List[str]:
        info_path = Path(__file__).parents[1] / "cogs" / cog_name / "info.json"
        info = self._get_cog_metadata(cog_name)
        if info is None:
            return []

        required_cogs = info.get("required_cogs", [])
        if not isinstance(required_cogs, list) or any(
            not isinstance(required_cog, str) or not required_cog.strip()
            for required_cog in required_cogs
        ):
            raise ValueError(f"Invalid required_cogs metadata in {info_path}.")
        return required_cogs

    def ensure_cog_dependencies(self, cog_name: str) -> None:
        loaded_extensions = {extension.casefold() for extension in self.extensions}
        if missing_cogs := [
            required_cog
            for required_cog in self.get_required_cogs(cog_name)
            if f"cogs.{required_cog}".casefold() not in loaded_extensions
        ]:
            missing = discord.utils._human_join(missing_cogs, final="and")
            raise RuntimeError(
                f"Cannot load cog {cog_name}: required cog(s) not loaded: {missing}."
            )

    async def ensure_cog_requirements(self, cog_name: str) -> None:
        info_path = Path(__file__).parents[1] / "cogs" / cog_name / "info.json"
        info = self._get_cog_metadata(cog_name)
        if info is None:
            return

        requirements = info.get("requirements", [])
        if not isinstance(requirements, list) or any(
            not isinstance(requirement, str) for requirement in requirements
        ):
            raise ValueError(f"Invalid requirements metadata in {info_path}.")

        missing = []
        for requirement_text in requirements:
            try:
                requirement = Requirement(requirement_text)
            except InvalidRequirement as error:
                raise ValueError(
                    f"Invalid requirement {requirement_text!r} in {info_path}."
                ) from error

            if requirement.marker and not requirement.marker.evaluate():
                continue

            try:
                installed = distribution(requirement.name)
            except PackageNotFoundError:
                missing.append(requirement_text)
                continue

            if requirement.specifier and installed.version not in requirement.specifier:
                missing.append(requirement_text)

        if not missing:
            return

        self.log.info(
            "Installing missing requirements for %s: %s",
            cog_name,
            ", ".join(missing),
        )
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "pip",
            "install",
            *missing,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            output_bytes, _ = await asyncio.wait_for(process.communicate(), timeout=300)
        except asyncio.TimeoutError as e:
            process.kill()
            await process.communicate()
            raise RuntimeError(
                f"Timed out installing requirements for cog {cog_name}."
            ) from e

        if process.returncode:
            output = output_bytes.decode("utf-8", errors="replace").strip()
            raise RuntimeError(
                f"Failed to install requirements for cog {cog_name} "
                f"(pip exited with code {process.returncode}):\n{output}"
            )

        importlib.invalidate_caches()

    async def setup_status(self):
        act, desc = self.bot_status["activity"], self.bot_status["description"]
        stat = self.bot_status["status"]

        activity = None
        if act and desc:
            activity = discord.Activity(
                type=(
                    discord.ActivityType.playing
                    if act == "playing"
                    else (
                        discord.ActivityType.listening
                        if act == "listening"
                        else (
                            discord.ActivityType.watching
                            if act == "watching"
                            else discord.ActivityType.competing
                        )
                    )
                ),
                name=desc,
            )

        status = (
            discord.Status.online
            if stat == "online"
            else (
                discord.Status.idle
                if stat == "idle"
                else discord.Status.dnd if stat == "dnd" else discord.Status.offline
            )
        )

        await self.change_presence(activity=activity, status=status)

    async def setup_hook(self) -> None:
        app_info = await self.application_info()
        members = app_info.team.members if app_info.team else [app_info.owner]
        self.owner_ids = {member.id for member in members}

        await self.setup_load_cogs()

        await self.tree.sync()

        self.log.info("Logged in as %s (ID: %s).", self.user, self.user.id)
        self.log.info("--------------------------------------------------")

        self.log.info(
            "Running the %s Version of Kepler.%s",
            "Development" if IS_DEV else "Stable",
            " Expect unfinished features and many bugs." if IS_DEV else "",
        )

        update = await self.get_updates()
        self.log.info("Checking for updates.")
        if update["status"] == "error":
            self.log.warning(update["message"])
        elif update["status"] == "update_available":
            self.log.info(
                f"Update detected: `{update['current_version']}` -> `{update['latest_version']}`"
            )
            embed = discord.Embed(
                title="Hey there :wave:. I have detected a newer version of the upstream project on GitHub.",
                description=(
                    f"`{update['current_version']}` -> `{update['latest_version']}`\n"
                    f"[View release]({update['release_url']})"
                ),
                colour=self.colour,
                timestamp=discord.utils.utcnow(),
            )
            await self.send_to_owners(
                embed=embed,
            )
        else:
            self.log.info("Kepler is up to date.")

    async def on_ready(self) -> None:
        await self.setup_status()

    async def on_message(self, message: discord.Message):
        if await self.is_owner(message.author):
            return await super().on_message(message)

    async def get_or_fetch_user(self, user_id: int) -> discord.User:
        return self.get_user(user_id) or await self.fetch_user(user_id)

    async def get_or_fetch_member(
        self, guild: discord.Guild, user_id: int
    ) -> discord.Member:
        return guild.get_member(user_id) or await guild.fetch_member(user_id)

    async def get_or_fetch_guild(self, guild_id: int) -> discord.Guild:
        return self.get_guild(guild_id) or await self.fetch_guild(guild_id)

    async def get_or_fetch_channel(
        self, guild_id: int, channel_id: int
    ) -> discord.TextChannel:
        guild = await self.get_or_fetch_guild(guild_id)
        return guild.get_channel(channel_id) or await guild.fetch_channel(channel_id)

    async def send_to_owners(self, *args, **kwargs) -> None:
        for o_id in self.owner_ids:
            with contextlib.suppress(
                discord.errors.Forbidden,
                discord.errors.NotFound,
                discord.errors.HTTPException,
            ):
                await (await self.get_or_fetch_user(o_id)).send(*args, **kwargs)

    def is_blacklisted(
        self, user_or_user_id: Union[discord.Member, discord.User, int]
    ) -> bool:
        return (
            getattr(user_or_user_id, "id", user_or_user_id) in self.blacklisted_user_ids
        )

    def add_user_to_blacklist(
        self, user_or_user_id: Union[discord.Member, discord.User, int]
    ) -> bool:
        uid = getattr(user_or_user_id, "id", user_or_user_id)
        if uid in self.blacklisted_user_ids:
            return False
        self.blacklisted_user_ids.append(uid)
        return True

    def remove_user_from_blacklist(
        self, user_or_user_id: Union[discord.Member, discord.User, int]
    ) -> bool:
        uid = getattr(user_or_user_id, "id", user_or_user_id)
        if uid not in self.blacklisted_user_ids:
            return False
        self.blacklisted_user_ids.remove(uid)
        return True

    async def close(self, restart: bool = False) -> None:
        if restart:
            self.exit_code = 26

        self.log.info(
            "Cleaning up before %s.", ("restarting" if restart else "shutting down")
        )
        self.save_settings()
        self.log_that_log()
        return await super().close()

    def save_settings(self):
        with open(PROJECT_ROOT / "config.json", "wb") as conf:
            data = {
                "global_hex_colour": self.global_hex_colour,
                "blacklisted_user_ids": self.blacklisted_user_ids,
                "custom_info": self.custom_info,
                "bot_status": self.bot_status,
                "unloaded_cogs": self.unloaded_cogs,
            }
            conf.write(orjson.dumps(data, option=orjson.OPT_INDENT_2))
            self.log.info("Settings successfully saved.")

    def log_that_log(self) -> None:
        logs_path = Path(__file__).parents[1]
        log_file = logs_path / "logs.log"

        if log_file.exists():
            history_path = logs_path / "log_history"
            history_path.mkdir(parents=True, exist_ok=True)
            self.log.info("Successfully logged the log file.")
            root_logger = logging.getLogger()
            for handler in root_logger.handlers[:]:
                if (
                    isinstance(handler, logging.FileHandler)
                    and Path(handler.baseFilename) == log_file.absolute()
                ):
                    root_logger.removeHandler(handler)
                    handler.close()

            timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d, %H-%M-%S")
            log_file.rename(history_path / f"{timestamp}.log")

    def add_eval_env_values(self, name: str, value: Any) -> None:
        if name in self.eval_env_values:
            raise ValueError(f"The name {name!r} already exists remove it first.")

        self.eval_env_values[name] = value

    def remove_eval_env_values(self, name: str) -> None:
        if name not in self.eval_env_values:
            raise KeyError(f"The name {name!r} does not exist.")

        del self.eval_env_values[name]
