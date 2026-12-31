import ast
import asyncio
import logging
import re
import sys
import traceback
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import BytesIO, StringIO
from pathlib import Path
from typing import List, Literal, Tuple

import amari
import discord
from discord import app_commands
from discord.ext import commands

from keplerbot import Kepler, KeplerInteraction
from utilities.checks import bot_has_permissions, is_owner
from utilities.exceptions import BadArgument
from utilities.formatting import pagify
from utilities.transformers import UserTransformer
from utilities.views import ConfirmationView, PaginatorView

from .views import OwnerView


class Owner(commands.Cog):
    """
    Owner only.

    No peasants allowed.
    """

    def __init__(self, bot: Kepler):
        super().__init__()
        self.bot = bot
        self.log = logging.getLogger(f"Kepler.{self.__class__.__name__}")

    async def cog_load(self):
        self.bot.add_eval_env_values("owner", self)

    async def cog_unload(self):
        self.bot.remove_eval_env_values("owner")

    @staticmethod
    def cog_exists(cog_name: str) -> bool:
        cogs_path = Path(__file__).parents[2] / "cogs"
        return (cogs_path / cog_name).is_dir() and (
            cogs_path / cog_name / "__init__.py"
        ).is_file()

    async def manage_cog(self, action: str, cog_name: str) -> Tuple[bool, str]:
        extension = f"cogs.{cog_name}"
        try:
            existing_cogs = dict(self.bot.cogs)
            if action == "load":
                self.bot.ensure_cog_dependencies(cog_name)
                await self.bot.ensure_cog_requirements(cog_name)
                await self.bot.load_extension(extension)
            elif action == "unload":
                await self.bot.unload_extension(extension)
            else:
                self.bot.ensure_cog_dependencies(cog_name)
                await self.bot.ensure_cog_requirements(cog_name)
                await self.bot.reload_extension(extension)

            if action != "unload":
                cog_class_names = [
                    class_name
                    for class_name, cog in self.bot.cogs.items()
                    if existing_cogs.get(class_name) is not cog
                ]
                if all(
                    class_name.casefold() != cog_name.casefold()
                    for class_name in cog_class_names
                ):
                    await self.bot.unload_extension(extension)
                    actual_names = (
                        discord.utils._human_join(cog_class_names, final="and")
                        or "none"
                    )
                    return (
                        False,
                        f"cog class name must match folder name "
                        f"(expected {cog_name}, got {actual_names})",
                    )
        except commands.ExtensionNotFound:
            return False, "extension not found"
        except commands.ExtensionAlreadyLoaded:
            return False, "already loaded"
        except commands.ExtensionNotLoaded:
            return False, "not loaded"
        except commands.ExtensionFailed as error:
            return False, str(error)
        except (OSError, RuntimeError, ValueError) as error:
            return False, str(error)

        return True, ""

    async def _update_unloaded_cogs(self, action: str, cog_name: str) -> None:
        if action == "unload":
            if cog_name.casefold() not in self.bot.unloaded_cogs:
                self.bot.unloaded_cogs.append(cog_name)
        elif action == "load":
            self.bot.unloaded_cogs = [
                cog
                for cog in self.bot.unloaded_cogs
                if cog.casefold() != cog_name.casefold()
            ]
        else:
            return

        self.bot.save_settings()

    async def _process_cog(self, action: str, cog_name: str) -> Tuple[str, object]:
        if cog_name.casefold() == "owner":
            return "protected", cog_name

        if not self.cog_exists(cog_name):
            return "missing", cog_name

        succeeded, reason = await self.manage_cog(action, cog_name)
        if not succeeded:
            return "failed", (cog_name, reason)

        await self._update_unloaded_cogs(action, cog_name)
        return "successful", cog_name

    @staticmethod
    def _cog_manage_messages(
        action: str,
        successful: List[str],
        failed: List[Tuple[str, str]],
        missing: List[str],
        protected: List[str],
    ) -> List[str]:
        messages = []
        verb = f"{action}ed"

        if successful:
            label = "cog" if len(successful) == 1 else "cogs"
            names = discord.utils._human_join(successful, final="and")
            messages.append(
                f"{verb.capitalize()} {label}: {names}\n-# Don't forget to sync commands from the /owner command."
            )

        if failed:
            label = "cog" if len(failed) == 1 else "cogs"
            details = discord.utils._human_join(
                [f"{name} ({reason})" for name, reason in failed],
                final="and",
            )
            messages.append(f"The following {label} failed to {action}: {details}")

        if missing:
            label = "cog" if len(missing) == 1 else "cogs"
            existence = "does not exist" if len(missing) == 1 else "do not exist"
            names = discord.utils._human_join(missing, final="and")
            messages.append(f"The following {label} {existence}: {names}")

        if protected:
            label = "cog" if len(protected) == 1 else "cogs"
            names = discord.utils._human_join(protected, final="and")
            messages.append(f"The following {label} cannot be {verb}: {names}")

        return messages

    async def manage_cogs(
        self, interaction: KeplerInteraction, action: str, cog_names: List[str]
    ) -> None:
        results = {"successful": [], "failed": [], "missing": [], "protected": []}

        for cog_name in cog_names:
            result, value = await self._process_cog(action, cog_name)
            results[result].append(value)

        messages = self._cog_manage_messages(action, **results)
        await interaction.response_or_followup(content="\n".join(messages))

    async def restart_or_shutdown(
        self, interaction: KeplerInteraction, restart: bool
    ) -> None:
        done_msg = (
            "Restarting... :arrows_counterclockwise:"
            if restart
            else "Shutting down. :wave:"
        )
        confirm_view = ConfirmationView(interaction, done_msg)

        await confirm_view.start(
            content=f"Are you sure you want me to {'restart' if restart else 'shutdown'}?",
            view=confirm_view,
        )
        await confirm_view.wait()

        if confirm_view.value:
            confirm_view.stop()
            await interaction.client.close(restart)

    async def _guilds(self, interaction: KeplerInteraction) -> None:
        guilds: List[discord.Guild] = sorted(
            self.bot.guilds, key=lambda g: g.member_count, reverse=True
        )
        guild_list = "\n".join(
            f"{index}. **{guild.name}** (`{guild.id}`) - {guild.member_count} members"
            for index, guild in enumerate(guilds, start=1)
        )

        pagified_guilds = pagify(guild_list)

        if len(pagified_guilds) == 1:
            guild_len = len(guilds)
            embed = discord.Embed(
                title=f"{self.bot.user.name} is in `{guild_len}` guild{'' if guild_len == 1 else 's'}.",
                description=pagified_guilds[0],
                colour=self.bot.colour,
                timestamp=datetime.now(timezone.utc),
            )
            await interaction.response_or_followup(embed=embed)
        else:
            embeds = [
                discord.Embed(
                    title=f"{self.bot.user.name} is in `{len(guilds)}` guilds.",
                    description=page,
                    colour=self.bot.colour,
                    timestamp=datetime.now(timezone.utc),
                ).set_footer(text=f"Page ({index}/{len(pagified_guilds)})")
                for index, page in enumerate(pagified_guilds, start=1)
            ]

            await PaginatorView(interaction, embeds).start()

    async def _cog_list(self, interaction: KeplerInteraction) -> None:
        cogs_path = Path(__file__).parents[2] / "cogs"
        cog_names = sorted(
            cog_folder.name
            for cog_folder in cogs_path.iterdir()
            if cog_folder.is_dir() and (cog_folder / "__init__.py").is_file()
        )
        loaded_extensions = {extension.casefold() for extension in self.bot.extensions}
        loaded = [
            cog_name
            for cog_name in cog_names
            if f"cogs.{cog_name}".casefold() in loaded_extensions
        ]
        unloaded = [cog_name for cog_name in cog_names if cog_name not in loaded]

        loaded_list = "\n".join(f"- `{l}`" for l in loaded) or "- None"
        unloaded_list = "\n".join(f"- `{ul}`" for ul in unloaded) or "- None"
        markdown = (
            "# Cogs\n\n"
            f"## Loaded ({len(loaded)})\n\n"
            f"{loaded_list}\n\n"
            f"## Unloaded ({len(unloaded)})\n\n"
            f"{unloaded_list}\n"
        )
        cog_file = discord.File(BytesIO(markdown.encode("utf-8")), filename="cogs.md")
        await interaction.response_or_followup(file=cog_file)

    async def console_logs(self, interaction: KeplerInteraction) -> None:
        logs_path = Path(__file__).parents[2] / "logs.log"
        if not logs_path.exists():
            return await interaction.response_or_followup(
                content="No console logs found."
            )

        logs = logs_path.read_text(encoding="utf-8", errors="replace").strip()
        if not logs:
            return await interaction.response_or_followup(
                content="The console log is empty."
            )

        pages = [f"```text\n{page}\n```" for page in pagify(logs, page_length=1900)]

        await PaginatorView(interaction, pages).start()

    async def evaluate(self, interaction: KeplerInteraction) -> None:
        m = await interaction.response_or_followup(
            content="Send the Python code to evaluate in this channel within 2 minutes.",
        )

        environment = {
            "interaction": interaction,
            "guild": interaction.guild,
            "channel": interaction.channel,
            "author": interaction.user,
            "user": interaction.user,
        }
        environment |= self.bot.eval_env_values

        try:
            message = await self.bot.wait_for(
                "message",
                check=lambda message: (
                    message.author.id == interaction.user.id
                    and message.channel == interaction.channel
                ),
                timeout=120,
            )
            await m.delete()
            environment["message"] = message
        except asyncio.TimeoutError:
            await m.edit(content="You took too long to respond.")
            await m.delete(delay=5.0)
            return

        code = message.content.strip()
        if code_fence := re.fullmatch(
            r"```(?:py|python)?[ \t]*\r?\n(.*?)\r?\n?```",
            code,
            flags=re.IGNORECASE | re.DOTALL,
        ):
            code = code_fence[1]

        succeeded = "❌"
        try:
            parsed = ast.parse(code, filename="<eval>", mode="exec")

            function = ast.AsyncFunctionDef(
                name="_evaluate",
                args=ast.arguments(
                    posonlyargs=[],
                    args=[],
                    kwonlyargs=[],
                    kw_defaults=[],
                    defaults=[],
                ),
                body=parsed.body or [ast.Pass()],
                decorator_list=[],
                returns=None,
                type_comment=None,
            )
            ast.fix_missing_locations(function)
            module = ast.Module(body=[function], type_ignores=[])
            ast.fix_missing_locations(module)
            exec(compile(module, "<eval>", "exec"), environment)

            stdout = StringIO()
            with redirect_stdout(stdout):
                result = await environment["_evaluate"]()

            printed = stdout.getvalue().rstrip()
            returned = repr(result) if result is not None else ""
            output = "\n".join(part for part in (printed, returned) if part)
            succeeded = "✅"
        except Exception:
            output = "".join(traceback.format_exc(limit=10)).strip()

        try:
            await message.add_reaction(succeeded)
        except discord.errors.Forbidden:
            await message.reply(
                content=succeeded, allowed_mentions=discord.AllowedMentions.none()
            )

        if not output:
            return

        pages = [f"```py\n{page}\n```" for page in pagify(output, page_length=1900)]

        if len(pages) == 1:
            await message.reply(
                content=pages[0], allowed_mentions=discord.AllowedMentions.none()
            )
        else:
            await PaginatorView(interaction, pages).start()

    async def _colour(self, interaction: KeplerInteraction, colour: str):
        dc = discord.Colour.from_str(colour)
        self.bot.global_hex_colour = str(dc)
        embed = discord.Embed(
            description=f"Successfully changed bot colour to {dc}.",
            colour=self.bot.colour,
        )
        self.bot.save_settings()
        await interaction.response_or_followup(embed=embed)

    async def blacklist_or_unblacklist(
        self, what: str, interaction: KeplerInteraction, users: List[str]
    ):
        verified: List[discord.User] = []
        failed = []
        for u in users:
            try:
                verified.append(await UserTransformer().transform(interaction, u))
            except BadArgument:
                failed.append(f"Unknown User (`{u}`)")
                continue

        added_or_removed = []
        for v in verified:
            if what == "blacklist":
                (
                    added_or_removed.append(f"{v} (`{v.id}`)")
                    if self.bot.add_user_to_blacklist(v)
                    else failed.append(f"{v} (`{v.id}`)")
                )
            else:
                (
                    added_or_removed.append(f"{v} (`{v.id}`)")
                    if self.bot.remove_user_from_blacklist(v)
                    else failed.append(f"{v} (`{v.id}`)")
                )

        if added_or_removed:
            self.bot.save_settings()
            a2_msg = discord.utils._human_join(added_or_removed, final="and")
            await interaction.response_or_followup(
                content=f"{what.title()}ed: {a2_msg}"
            )
        if failed:
            b2_msg = discord.utils._human_join(failed, final="and")
            await interaction.response_or_followup(
                content=f"Users already {what}ed or unknown: {b2_msg}"
            )

    async def naughty_list(self, interaction: KeplerInteraction):
        blacklisted = []

        for x in self.bot.blacklisted_user_ids:
            try:
                user = await self.bot.get_or_fetch_user(x)
            except discord.errors.NotFound:
                user = None

            if user is None:
                blacklisted.append(f"**Unknown User** (`{x}`)")
            else:
                blacklisted.append(f"**{user}** (`{user.id}`)")

        embed = discord.Embed(
            title="List of users in the naughty list.",
            description="\n".join(blacklisted) or "No users in the naughty list.",
            colour=self.bot.colour,
        )
        await interaction.response_or_followup(embed=embed)

    async def update_bot_status(
        self, interaction: KeplerInteraction, arguments: Tuple[str, ...]
    ) -> None:
        if len(arguments) != 3:
            return await interaction.response_or_followup(
                content=(
                    "Invalid arguments. Provide a status, activity type, and status "
                    "name; leave both activity fields blank to keep the current "
                    "activity, or enter none to clear it."
                )
            )

        status = ["online", "idle", "dnd", "offline"]
        activity = ["playing", "listening", "watching", "competing"]
        bot_status_value, activity_value, description = (
            value.strip() for value in arguments
        )

        if bot_status_value not in status:
            return await interaction.response_or_followup(
                content=f"Invalid status. Should only be {discord.utils._human_join(status)}."
            )

        if activity_value.casefold() == "none":
            if description:
                return await interaction.response_or_followup(
                    content="Leave the status name blank when clearing the activity."
                )
            bot_status = {
                **self.bot.bot_status,
                "status": bot_status_value,
                "activity": None,
                "description": None,
            }
        elif not activity_value:
            if description:
                return await interaction.response_or_followup(
                    content="Enter an activity type, or leave both activity fields blank."
                )
            bot_status = {**self.bot.bot_status, "status": bot_status_value}
        elif activity_value not in activity:
            return await interaction.response_or_followup(
                content=f"Invalid activity. Should only be {discord.utils._human_join(activity)}"
            )
        elif not description:
            return await interaction.response_or_followup(
                content="A status name is required when setting an activity."
            )
        else:
            bot_status = {
                "status": bot_status_value,
                "activity": activity_value,
                "description": description,
            }

        self.bot.bot_status = bot_status
        await self.bot.setup_status()
        await interaction.response_or_followup(content="Done.")

    async def handle_apis(
        self,
        interaction: KeplerInteraction,
        action: Literal["addapi", "removeapi", "listapi"],
        arguments: Tuple[str, ...],
    ) -> None:
        try:
            if action == "addapi":
                if len(arguments) != 2:
                    raise ValueError("Provide an API name and API key.")
                name, value = arguments
                if not name or name != name.upper():
                    raise ValueError("API names must be uppercase.")
                if not value.strip():
                    raise ValueError("API keys cannot be empty.")
                interaction.client.api_manager.add_api(name, value)
                response = f"Added API `{name}`."
            elif action == "removeapi":
                if len(arguments) != 1:
                    raise ValueError("Provide an API name.")
                name = arguments[0]
                if not name or name != name.upper():
                    raise ValueError("API names must be uppercase.")
                interaction.client.api_manager.remove_api(name)
                response = f"Removed API `{name}`."
            else:
                api_names = interaction.client.api_manager.get_all_apis().keys()
                await interaction.response_or_followup(
                    embed=discord.Embed(
                        title="Configured APIs",
                        description="\n".join(
                            f"{index}. {v}" for index, v in enumerate(api_names, 1)
                        )
                        or "No APIs are configured.",
                        colour=self.bot.colour,
                    )
                )
                return
        except KeyError as error:
            await interaction.response_or_followup(content=str(error))
            return

        await interaction.response_or_followup(content=response)

    async def install_package(
        self, interaction: KeplerInteraction, package: str
    ) -> None:
        package = package.strip()
        if not package or package.startswith("-"):
            return await interaction.response_or_followup(
                content="Provide a package name or package specifier, such as `discord.py` or `discord.py==2.5.2`."
            )

        try:
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "pip",
                "install",
                package,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
        except OSError as error:
            self.log.exception("Failed to start pip for package %s", package)
            return await interaction.response_or_followup(
                content=f"Could not start pip: {error}"
            )

        try:
            output_bytes, _ = await asyncio.wait_for(process.communicate(), timeout=300)
        except asyncio.TimeoutError:
            process.kill()
            await process.communicate()
            return await interaction.response_or_followup(
                content=f"Timed out installing `{package}` after 5 minutes."
            )

        output = output_bytes.decode("utf-8", errors="replace").strip()
        if process.returncode == 0:
            heading = (
                f"Installed `{package}`. Restart the bot if it was already running."
            )
        else:
            heading = (
                f"Could not install `{package}` (pip exited with code "
                f"{process.returncode})."
            )

        pages = (
            [f"```text\n{page}\n```" for page in pagify(output, page_length=1800)]
            if output
            else []
        )
        pages.insert(0, heading)
        if len(pages) == 1:
            await interaction.response_or_followup(content=pages[0])
        else:
            await PaginatorView(interaction, pages).start()

    async def amarilevel(self, interaction: KeplerInteraction) -> None:
        await interaction.response.defer(thinking=True)

        try:
            api_key = interaction.client.api_manager.get_api("AMARI")
        except KeyError:
            return await interaction.response_or_followup(
                content="The Amari API key hasn't been configured! Join the AmariBot support server "
                "and request an API here: "
                "https://amaribot.com/ and set the name for it as AMARI in owner command."
            )

        try:
            _amari = amari.AmariClient(api_key)
            lb = await _amari.fetch_full_leaderboard(interaction.guild.id)
            memb = await _amari.fetch_user(interaction.guild.id, interaction.user.id)
            rank = lb.get_user(interaction.user.id)
            await interaction.response_or_followup(
                embed=discord.Embed(
                    title="Amari Rank",
                    description=(
                        f"- **Rank**: {rank.position + 1:,}\n"
                        f"- **Level**: {memb.level:,}\n"
                        f"- **EXP**: {memb.exp:,}\n"
                        f"- **Weekly EXP**: {memb.weeklyexp:,}"
                    ),
                    colour=interaction.user.colour,
                    timestamp=discord.utils.utcnow(),
                )
                .set_thumbnail(url=interaction.user.display_avatar.url)
                .set_footer(text=interaction.user, icon_url=interaction.guild.icon)
            )
        except Exception as e:
            self.log.exception(str(e), exc_info=e)
            await interaction.response_or_followup(content="An error has occurred.")
        await _amari.close()

    @app_commands.command(name="owner", description="Owner only commands.")
    @is_owner()
    @bot_has_permissions(attach_files=True, embed_links=True)
    async def owner(self, interaction: KeplerInteraction) -> None:
        """
        No peasants allowed.
        """
        await OwnerView(self, interaction).start()
