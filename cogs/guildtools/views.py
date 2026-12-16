from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING, List, Optional, Self, Union

import discord

from keplerbot import KeplerInteraction
from utilities.exceptions import BadArgument
from utilities.transformers import ChannelTransformer, RoleTransformer

if TYPE_CHECKING:
    from .guildtools import GuildTools


class VerificationView(discord.ui.View):
    children: List[Union[discord.ui.Button, discord.ui.Select]]

    def __init__(self, cog: GuildTools, interaction: KeplerInteraction):
        super().__init__()
        self.cog = cog
        self.interaction = interaction
        self.message: Optional[discord.Message] = None

    async def get_embed(self) -> discord.Embed:
        verification_settings = await self.cog.db.get_verification_settings(
            self.interaction.guild.id
        )

        if vc := verification_settings.get("verification_channel"):
            if c := self.interaction.guild.get_channel(vc):
                vchan = c.mention
            else:
                vchan = f"Unknown Channel (ID: {vc})"
        else:
            vchan = "Not set."

        if vr := verification_settings.get("verification_role"):
            if r := self.interaction.guild.get_role(vr):
                vrole = r.mention
            else:
                vrole = f"Unknown Role (ID: {vr})"
        else:
            vrole = "Not set."

        return (
            discord.Embed(
                title=f"Verification settings for {self.interaction.guild}",
                colour=self.interaction.client.colour,
            )
            .add_field(
                name="Verification channel:",
                value=vchan,
            )
            .add_field(
                name="Verification role:",
                value=vrole,
            )
        )

    async def start(self) -> None:
        self.message = await self.interaction.response_or_followup(
            embed=await self.get_embed(), view=self
        )

    @discord.ui.button(emoji="✖", style=discord.ButtonStyle.danger)
    async def close_button(
        self, interaction: KeplerInteraction, _button: discord.ui.Button[Self]
    ) -> None:
        await interaction.response.defer()
        self.stop()
        await self.on_timeout()

    @discord.ui.button(label="Verification Channel", style=discord.ButtonStyle.primary)
    async def verification_channel_button(
        self, interaction: KeplerInteraction, _button: discord.ui.Button[Self]
    ) -> None:
        msg = await interaction.response_or_followup(
            content="Input the channel that you want to set as the verification channel."
            " (mention, ID, or name, or type `none` to remove it)",
        )

        try:
            chan = await interaction.client.wait_for(
                "message",
                check=lambda m: m.author.id == interaction.user.id
                and m.channel.id == interaction.channel.id,
                timeout=60.0,
            )
            if chan.content.lower() == "none":
                await self.cog.db.execute(
                    """
                    INSERT INTO guilds (guild_id, verification_channel)
                    VALUES (?, NULL)
                    ON CONFLICT(guild_id) DO UPDATE SET verification_channel = NULL
                    """,
                    (interaction.guild.id,),
                )
            else:
                channel = await ChannelTransformer().transform(
                    interaction, chan.content
                )
                if (
                    not interaction.guild.me
                    or not channel.permissions_for(interaction.guild.me).send_messages
                    or not channel.permissions_for(interaction.guild.me).view_channel
                    or not channel.permissions_for(interaction.guild.me).embed_links
                ):
                    await msg.edit(
                        content="I don't have permission to send/view messages and embed links in that channel."
                    )
                    await msg.delete(delay=5.0)
                    await chan.delete()
                    return

                await self.cog.db.execute(
                    """
                    INSERT INTO guilds (guild_id, verification_channel)
                    VALUES (?, ?)
                    ON CONFLICT(guild_id) DO UPDATE SET verification_channel = excluded.verification_channel
                    """,
                    (channel.guild.id, channel.id),
                )

            await msg.delete()
            await chan.delete()
            await interaction.message.edit(embed=await self.get_embed(), view=self)
        except asyncio.TimeoutError:
            await msg.edit(content="You took too long to respond.")
            await msg.delete(delay=5.0)
        except BadArgument:
            await msg.edit(content="That does not seem to be a valid text channel.")
            await msg.delete(delay=5.0)
            await chan.delete()

    @discord.ui.button(label="Verification Role", style=discord.ButtonStyle.primary)
    async def verification_role_button(
        self, interaction: KeplerInteraction, _button: discord.ui.Button[Self]
    ) -> None:
        msg = await interaction.response_or_followup(
            content="Input the role that you want to set as the verification role."
            " (mention, ID, or name, or type `none` to remove it)",
        )

        try:
            rol = await interaction.client.wait_for(
                "message",
                check=lambda m: m.author.id == interaction.user.id
                and m.channel.id == interaction.channel.id,
                timeout=60.0,
            )
            if rol.content.lower() == "none":
                await self.cog.db.execute(
                    """
                    INSERT INTO guilds (guild_id, verification_role)
                    VALUES (?, NULL)
                    ON CONFLICT(guild_id) DO UPDATE SET verification_role = NULL
                    """,
                    (interaction.guild.id,),
                )
            else:
                role = await RoleTransformer().transform(interaction, rol.content)
                if not role.is_assignable():
                    await msg.edit(
                        content="I can't assign that role. It must be below my highest role and not a bot managed."
                    )
                    await msg.delete(delay=5.0)
                    await rol.delete()
                    return

                await self.cog.db.execute(
                    """
                    INSERT INTO guilds (guild_id, verification_role)
                    VALUES (?, ?)
                    ON CONFLICT(guild_id) DO UPDATE SET verification_role = excluded.verification_role
                    """,
                    (role.guild.id, role.id),
                )

            await msg.delete()
            await rol.delete()
            await interaction.message.edit(embed=await self.get_embed(), view=self)
        except asyncio.TimeoutError:
            await msg.edit(content="You took too long to respond.")
            await msg.delete(delay=5.0)
        except BadArgument:
            await msg.edit(content="That does not seem to be a valid role.")
            await msg.delete(delay=5.0)
            await rol.delete()

    @discord.ui.button(
        label="Send Verification Message", style=discord.ButtonStyle.success
    )
    async def send_verification_message_button(
        self, interaction: KeplerInteraction, _button: discord.ui.Button[Self]
    ) -> None:
        verification_settings = await self.cog.db.get_verification_settings(
            interaction.guild.id
        )

        channel_id = verification_settings.get("verification_channel")
        role_id = verification_settings.get("verification_role")
        if not channel_id or not role_id:
            return await interaction.response_or_followup(
                content="You need to set a verification channel and role first.",
                ephemeral=True,
            )

        channel = interaction.guild.get_channel(channel_id)
        role = interaction.guild.get_role(role_id)

        if not channel:
            return await interaction.response_or_followup(
                content="The verification channel is no longer valid. Please set it again.",
                ephemeral=True,
            )

        if not role:
            return await interaction.response_or_followup(
                content="The verification role is no longer valid. Please set it again.",
                ephemeral=True,
            )

        if not isinstance(channel, discord.TextChannel):
            return await interaction.response_or_followup(
                content="The verification channel is not a text channel. Please set it again.",
                ephemeral=True,
            )

        embed = discord.Embed(
            title="Server Verification",
            description=(
                "Click the button below to verify and gain access to the guild."
            ),
            colour=interaction.client.colour,
        )
        try:
            await channel.send(embed=embed, view=self.cog.view)
        except discord.errors.Forbidden:
            return await interaction.response_or_followup(
                content="I don't have permission to send messages in the verification channel.",
                ephemeral=True,
            )
        except discord.errors.HTTPException:
            return await interaction.response_or_followup(
                content="I couldn't send the verification message. Please try again.",
                ephemeral=True,
            )

        await interaction.response_or_followup(
            content=f"Verification message sent to {channel.mention}.",
            ephemeral=True,
        )

    async def interaction_check(self, interaction: KeplerInteraction) -> bool:
        if not self.interaction.user or not interaction.user:
            await interaction.response_or_followup(
                content="Hmmm no interaction user found... This interaction is now timed out.",
                ephemeral=True,
            )
            self.stop()
            await self.on_timeout()
            return False

        if await interaction.client.is_owner(interaction.user):
            return True

        if interaction.user.id != self.interaction.user.id:
            await interaction.response_or_followup(
                content="Access denied.", ephemeral=True
            )
            return False

        return True

    async def on_timeout(self) -> None:
        for button in self.children:
            button.disabled = True
        if self.message:
            with contextlib.suppress(discord.errors.NotFound):
                await self.message.edit(view=self)


class VerificationMessageView(discord.ui.View):
    def __init__(self, cog: GuildTools):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(
        emoji="✅",
        label="Verify",
        style=discord.ButtonStyle.success,
        custom_id="kepler:verification:verify",
    )
    async def verify_button(
        self,
        interaction: KeplerInteraction,
        _button: discord.ui.Button[Self],
    ) -> None:
        settings = await self.cog.db.get_verification_settings(interaction.guild.id)
        role_id = settings.get("verification_role")
        role = interaction.guild.get_role(role_id) if role_id else None
        if not role:
            return await interaction.response_or_followup(
                content="The verification role is no longer available. Please contact a server moderator.",
                ephemeral=True,
            )

        if role in interaction.user.roles:
            return await interaction.response_or_followup(
                content="You're already verified.", ephemeral=True
            )

        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            await interaction.user.add_roles(
                role, reason="Member completed verification."
            )
        except discord.errors.Forbidden:
            return await interaction.response_or_followup(
                content="I couldn't assign the verification role. Please contact a server moderator.",
                ephemeral=True,
            )
        except discord.errors.HTTPException:
            return await interaction.response_or_followup(
                content="Verification failed while assigning your role. Please try again.",
                ephemeral=True,
            )

        await interaction.response_or_followup(
            content=f"You're verified! The {role.mention} role has been assigned.\n"
            f"Welcome to {interaction.guild}!",
            ephemeral=True,
        )


class JoinDMView(discord.ui.View):
    children: List[Union[discord.ui.Button, discord.ui.Select]]

    def __init__(self, cog: GuildTools, interaction: KeplerInteraction):
        super().__init__(timeout=200.0)
        self.cog = cog
        self.interaction = interaction
        self.message: discord.Message = None

    async def get_embed(self) -> discord.Embed:
        joindm_settings = await self.cog.db.get_joindm_settings(
            self.interaction.guild.id
        )

        return discord.Embed(
            title=f"Join DM settings for {self.interaction.guild}",
            description=joindm_settings.get("joindm_message")
            or "No join dm message set.",
            colour=self.interaction.client.colour,
        ).add_field(
            name="Join DM enabled:",
            value=joindm_settings.get("joindm_enabled"),
        )

    async def update_enable_button(self) -> None:
        joindm_settings = await self.cog.db.get_joindm_settings(
            self.interaction.guild.id
        )
        enabled = joindm_settings.get("joindm_enabled")

        self.joindm_enable_button.label = "Disable" if enabled else "Enable"
        self.joindm_enable_button.style = (
            discord.ButtonStyle.danger if enabled else discord.ButtonStyle.success
        )

    async def start(self) -> None:
        await self.update_enable_button()
        self.message = await self.interaction.response_or_followup(
            embed=await self.get_embed(), view=self
        )

    @discord.ui.button(emoji="✖", style=discord.ButtonStyle.danger)
    async def close_button(
        self, interaction: KeplerInteraction, _button: discord.ui.Button[Self]
    ) -> None:
        await interaction.response.defer()
        self.stop()
        await self.on_timeout()

    @discord.ui.button(label="Join DM Message", style=discord.ButtonStyle.primary)
    async def joindm_message_button(
        self, interaction: KeplerInteraction, _button: discord.ui.Button[Self]
    ) -> None:
        msg = await interaction.response_or_followup(
            content="Input the message that you want to set as the join dm message. (pass `none` to remove it)",
        )

        try:
            ans = await interaction.client.wait_for(
                "message",
                check=lambda m: m.author.id == interaction.user.id
                and m.channel.id == interaction.channel.id,
                timeout=180.0,
            )

            await self.cog.db.execute(
                """
                INSERT INTO guilds (guild_id, joindm_message)
                VALUES (?, ?)
                ON CONFLICT(guild_id) DO UPDATE SET joindm_message = excluded.joindm_message
                """,
                (
                    interaction.guild.id,
                    None if ans.content.lower() == "none" else ans.content,
                ),
            )
            await msg.delete()
            await ans.delete()
            await self.message.edit(embed=await self.get_embed(), view=self)
        except asyncio.TimeoutError:
            await msg.edit(content="You took too long to respond.")
            await msg.delete(delay=5.0)

    @discord.ui.button(label="dummy")
    async def joindm_enable_button(
        self, interaction: KeplerInteraction, button: discord.ui.Button[Self]
    ) -> None:
        joindm_settings = await self.cog.db.get_joindm_settings(interaction.guild.id)
        enabled = joindm_settings.get("joindm_enabled")

        to_set = int(not enabled)

        await self.cog.db.execute(
            """
            INSERT INTO guilds (guild_id, joindm_enabled)
            VALUES (?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET joindm_enabled = excluded.joindm_enabled
            """,
            (interaction.guild.id, to_set),
        )

        button.label = "Disable" if to_set else "Enable"
        button.style = (
            discord.ButtonStyle.danger if to_set else discord.ButtonStyle.success
        )
        await interaction.response.edit_message(embed=await self.get_embed(), view=self)

    async def interaction_check(self, interaction: KeplerInteraction) -> bool:
        if not self.interaction.user or not interaction.user:
            await interaction.response_or_followup(
                content="Hmmm no interaction user found... This interaction is now timed out.",
                ephemeral=True,
            )
            self.stop()
            await self.on_timeout()
            return False

        if await interaction.client.is_owner(interaction.user):
            return True

        if interaction.user.id != self.interaction.user.id:
            await interaction.response_or_followup(
                content="Access denied.", ephemeral=True
            )
            return False

        return True

    async def on_timeout(self) -> None:
        for button in self.children:
            button.disabled = True
        if self.message:
            with contextlib.suppress(discord.errors.NotFound):
                await self.message.edit(view=self)
