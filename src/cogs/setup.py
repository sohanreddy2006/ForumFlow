from __future__ import annotations

from typing import Any

import discord
from discord import app_commands
from discord.ext import commands
from discord.ui import LayoutView
from loguru import logger

from src.db import get_client
from src.ui.cards import (
    FOOTER_TEXT,
    ActionRowBuilder,
    SeparatorBuilder,
    TextDisplayBuilder,
    card_container,
    error_card,
    forum_list_card,
    forum_removed_card,
    setup_failed_card,
    setup_saved_card,
    status_card,
    tags_updated_card,
)

DEFAULT_AUTO_CLOSE_HOURS = 72
MAX_STAFF_ROLES = 5


class AutoCloseHoursModal(discord.ui.Modal, title="Set auto-close hours"):
    hours = discord.ui.TextInput(
        label="Auto-close after how many hours?",
        placeholder="72",
        default=str(DEFAULT_AUTO_CLOSE_HOURS),
        min_length=1,
        max_length=4,
        required=True,
    )

    def __init__(self, setup_view: ForumSetupView) -> None:
        super().__init__(timeout=180)
        self.setup_view = setup_view
        self.hours.default = str(setup_view.auto_close_hours)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            hours = int(str(self.hours.value).strip())
        except ValueError:
            await interaction.response.send_message(
                view=error_card(
                    "Invalid auto-close window",
                    "Auto-close hours must be a whole number.",
                ),
                ephemeral=True,
            )
            return

        if hours < 1 or hours > 8760:
            await interaction.response.send_message(
                view=error_card(
                    "Invalid auto-close window",
                    "Auto-close hours must be between 1 and 8760.",
                ),
                ephemeral=True,
            )
            return

        self.setup_view.auto_close_hours = hours
        await interaction.response.send_message(
            view=status_card(
                "Auto-close updated",
                [f"Auto-close is now `{hours}h`. Click **Save setup** to store it."],
                tone="success",
                badge="Ready",
            ),
            ephemeral=True,
        )


class SolvedTagSelect(discord.ui.Select[LayoutView]):
    def __init__(self, tags: list[discord.ForumTag]) -> None:
        options = [
            discord.SelectOption(
                label="No solved tag",
                value="none",
                description="Do not apply a solved tag yet.",
                default=True,
            )
        ]
        options.extend(
            discord.SelectOption(
                label=tag.name[:100],
                value=str(tag.id),
                description=f"Use #{tag.name} as the solved marker."[:100],
            )
            for tag in tags[:24]
        )

        super().__init__(
            placeholder="Solved tag (optional)",
            min_values=1,
            max_values=1,
            options=options,
            custom_id="forum_setup:solved_tag",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        setup_view = self.view
        if isinstance(setup_view, ForumSetupView):
            value = self.values[0]
            setup_view.solved_tag_id = None if value == "none" else int(value)

        await interaction.response.defer()


class StaffRoleSelect(discord.ui.RoleSelect[LayoutView]):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Staff roles (optional, max 5)",
            min_values=0,
            max_values=MAX_STAFF_ROLES,
            custom_id="forum_setup:staff_roles",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        setup_view = self.view
        if isinstance(setup_view, ForumSetupView):
            setup_view.staff_role_ids = [role.id for role in self.values[:MAX_STAFF_ROLES]]

        await interaction.response.defer()


class AutoCloseButton(discord.ui.Button[LayoutView]):
    def __init__(self) -> None:
        super().__init__(
            label="Set auto-close hours",
            style=discord.ButtonStyle.secondary,
            custom_id="forum_setup:auto_close",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        setup_view = self.view
        if not isinstance(setup_view, ForumSetupView):
            await interaction.response.send_message(
                view=error_card("Setup expired", "Open `/forum add` again to continue."),
                ephemeral=True,
            )
            return

        if not await setup_view.cog.require_manage_guild(interaction):
            return

        await interaction.response.send_modal(AutoCloseHoursModal(setup_view))


class SaveForumConfigButton(discord.ui.Button[LayoutView]):
    def __init__(self) -> None:
        super().__init__(
            label="Save setup",
            style=discord.ButtonStyle.primary,
            custom_id="forum_setup:save",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        setup_view = self.view
        if not isinstance(setup_view, ForumSetupView):
            await interaction.response.send_message(
                view=error_card("Setup expired", "Open `/forum add` again to continue."),
                ephemeral=True,
            )
            return

        if interaction.user.id != setup_view.requester_id:
            await interaction.response.send_message(
                "Only the admin who opened this setup flow can save it.",
                ephemeral=True,
            )
            return

        if not await setup_view.cog.require_manage_guild(interaction):
            return

        await interaction.response.defer()
        await setup_view.save(interaction)


class ForumSetupView(LayoutView):
    def __init__(
        self,
        cog: ForumSetupCog,
        channel: discord.ForumChannel,
        requester_id: int,
    ) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.channel = channel
        self.requester_id = requester_id
        self.solved_tag_id: int | None = None
        self.staff_role_ids: list[int] = []
        self.auto_close_hours = DEFAULT_AUTO_CLOSE_HOURS

        container = card_container(
            TextDisplayBuilder(f"### Setup wizard\n## Configure {channel.mention}"),
            TextDisplayBuilder(
                "Choose how solved threads, staff permissions, and inactive posts should "
                "work for this forum."
            ),
            SeparatorBuilder(spacing=discord.SeparatorSpacing.small),
            ActionRowBuilder(SolvedTagSelect(list(channel.available_tags))),
            ActionRowBuilder(StaffRoleSelect()),
            ActionRowBuilder(AutoCloseButton(), SaveForumConfigButton()),
            SeparatorBuilder(spacing=discord.SeparatorSpacing.small),
            TextDisplayBuilder(FOOTER_TEXT),
            tone="brand",
        )
        self.add_item(container)

    async def save(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.edit_original_response(
                view=setup_failed_card("ForumFlow setup can only run inside a server.")
            )
            return

        await self.cog.upsert_guild(interaction.guild, interaction.user.id)
        await self.cog.upsert_forum_config(
            guild_id=interaction.guild.id,
            channel_id=self.channel.id,
            solved_tag_id=self.solved_tag_id,
            unanswered_tag_id=None,
            staff_role_ids=self.staff_role_ids,
            auto_close_hours=self.auto_close_hours,
        )

        solved_tag = self.cog.tag_name(self.channel, self.solved_tag_id)
        staff_roles = self.cog.role_mentions(interaction.guild, self.staff_role_ids)
        confirmation = setup_saved_card(
            channel_mention=self.channel.mention,
            solved_tag=solved_tag,
            staff_roles=staff_roles,
            auto_close_hours=self.auto_close_hours,
        )
        await interaction.edit_original_response(view=confirmation)


class ForumSetupCog(commands.Cog):
    forum = app_commands.Group(
        name="forum",
        description="Configure ForumFlow forum-channel knowledge bases.",
        default_permissions=discord.Permissions(manage_guild=True),
        guild_only=True,
    )
    tag = app_commands.Group(
        name="tag",
        description="Configure ForumFlow forum tags.",
        parent=forum,
    )

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def require_manage_guild(self, interaction: discord.Interaction) -> bool:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await self.send_ephemeral(interaction, "This command can only be used inside a server.")
            return False

        if not interaction.user.guild_permissions.manage_guild:
            await self.send_ephemeral(
                interaction,
                "You need **Manage Server** to use ForumFlow setup.",
            )
            return False

        return True

    async def send_ephemeral(self, interaction: discord.Interaction, message: str) -> None:
        view = error_card("ForumFlow setup", message)
        if interaction.response.is_done():
            await interaction.followup.send(view=view, ephemeral=True)
        else:
            await interaction.response.send_message(view=view, ephemeral=True)

    async def upsert_guild(self, guild: discord.Guild, added_by: int) -> None:
        client = await get_client()
        await (
            client.table("guilds")
            .upsert(
                {
                    "guild_id": guild.id,
                    "guild_name": guild.name,
                    "added_by": added_by,
                },
                on_conflict="guild_id",
            )
            .execute()
        )

    async def upsert_forum_config(
        self,
        *,
        guild_id: int,
        channel_id: int,
        solved_tag_id: int | None,
        unanswered_tag_id: int | None,
        staff_role_ids: list[int],
        auto_close_hours: int,
    ) -> None:
        client = await get_client()
        await (
            client.table("forum_configs")
            .upsert(
                {
                    "guild_id": guild_id,
                    "channel_id": channel_id,
                    "solved_tag_id": solved_tag_id,
                    "unanswered_tag_id": unanswered_tag_id,
                    "staff_role_ids": staff_role_ids,
                    "auto_close_hours": auto_close_hours,
                },
                on_conflict="guild_id,channel_id",
            )
            .execute()
        )

    @forum.command(name="add", description="Watch a forum channel with ForumFlow.")
    @app_commands.describe(channel="Forum channel to turn into a knowledge base.")
    async def forum_add(
        self,
        interaction: discord.Interaction,
        channel: discord.ForumChannel,
    ) -> None:
        if not await self.require_manage_guild(interaction):
            return

        if not isinstance(channel, discord.ForumChannel):
            await interaction.response.send_message(
                view=error_card("Invalid channel", "Please choose a forum channel."),
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            view=ForumSetupView(self, channel, interaction.user.id),
            ephemeral=True,
        )

    @forum.command(name="remove", description="Stop watching a forum channel.")
    @app_commands.describe(channel="Forum channel to remove from ForumFlow.")
    async def forum_remove(
        self,
        interaction: discord.Interaction,
        channel: discord.ForumChannel,
    ) -> None:
        if not await self.require_manage_guild(interaction):
            return

        client = await get_client()
        await (
            client.table("forum_configs")
            .delete()
            .eq("guild_id", interaction.guild_id)
            .eq("channel_id", channel.id)
            .execute()
        )

        await interaction.response.send_message(
            view=forum_removed_card(channel.mention),
            ephemeral=True,
        )

    @forum.command(name="list", description="List watched forum channels.")
    async def forum_list(self, interaction: discord.Interaction) -> None:
        if not await self.require_manage_guild(interaction):
            return

        client = await get_client()
        response = await (
            client.table("forum_configs")
            .select(
                "channel_id, solved_tag_id, unanswered_tag_id, "
                "staff_role_ids, auto_close_hours"
            )
            .eq("guild_id", interaction.guild_id)
            .order("created_at")
            .execute()
        )

        rows = response.data or []
        if not rows:
            await interaction.response.send_message(
                view=forum_list_card([]),
                ephemeral=True,
            )
            return

        assert interaction.guild is not None
        lines = [self.config_summary(interaction.guild, row) for row in rows[:20]]
        if len(rows) > 20:
            lines.append(f"...and {len(rows) - 20} more.")

        await interaction.response.send_message(
            view=forum_list_card(lines),
            ephemeral=True,
        )

    @tag.command(name="set", description="Set solved and unanswered tags for a watched forum.")
    @app_commands.describe(
        channel="Forum channel to update.",
        solved_tag="Solved tag name, tag ID, or 'none'.",
        unanswered_tag="Unanswered tag name, tag ID, or 'none'.",
    )
    async def forum_tag_set(
        self,
        interaction: discord.Interaction,
        channel: discord.ForumChannel,
        solved_tag: str,
        unanswered_tag: str,
    ) -> None:
        if not await self.require_manage_guild(interaction):
            return

        solved_tag_id = self.resolve_tag_id(channel, solved_tag)
        unanswered_tag_id = self.resolve_tag_id(channel, unanswered_tag)

        if solved_tag_id is False:
            await interaction.response.send_message(
                view=error_card(
                    "Solved tag not found",
                    (
                        f"Could not find `{discord.utils.escape_markdown(solved_tag)}` "
                        f"in {channel.mention}."
                    ),
                ),
                ephemeral=True,
            )
            return

        if unanswered_tag_id is False:
            await interaction.response.send_message(
                view=error_card(
                    "Unanswered tag not found",
                    (
                        f"Could not find `{discord.utils.escape_markdown(unanswered_tag)}` "
                        f"in {channel.mention}."
                    ),
                ),
                ephemeral=True,
            )
            return

        client = await get_client()
        existing = await (
            client.table("forum_configs")
            .select("id")
            .eq("guild_id", interaction.guild_id)
            .eq("channel_id", channel.id)
            .limit(1)
            .execute()
        )

        if not existing.data:
            await interaction.response.send_message(
                view=error_card(
                    "Forum not configured",
                    f"{channel.mention} is not configured yet. Run `/forum add` first.",
                ),
                ephemeral=True,
            )
            return

        await (
            client.table("forum_configs")
            .update(
                {
                    "solved_tag_id": solved_tag_id,
                    "unanswered_tag_id": unanswered_tag_id,
                }
            )
            .eq("guild_id", interaction.guild_id)
            .eq("channel_id", channel.id)
            .execute()
        )

        await interaction.response.send_message(
            view=tags_updated_card(
                channel_mention=channel.mention,
                solved_tag=self.tag_name(channel, solved_tag_id),
                unanswered_tag=self.tag_name(channel, unanswered_tag_id),
            ),
            ephemeral=True,
        )

    def config_summary(self, guild: discord.Guild, row: dict[str, Any]) -> str:
        channel_id = int(row["channel_id"])
        channel = guild.get_channel(channel_id)
        channel_label = channel.mention if channel else f"`{channel_id}`"

        forum_channel = channel if isinstance(channel, discord.ForumChannel) else None
        solved_tag = self.tag_name(forum_channel, row.get("solved_tag_id"))
        unanswered_tag = self.tag_name(forum_channel, row.get("unanswered_tag_id"))
        staff_roles = self.role_mentions(guild, row.get("staff_role_ids") or [])
        auto_close_hours = int(row.get("auto_close_hours") or DEFAULT_AUTO_CLOSE_HOURS)

        return (
            f"**{channel_label}**\n"
            f"**Solved:** {solved_tag}\n"
            f"**Unanswered:** {unanswered_tag}\n"
            f"**Staff:** {staff_roles}\n"
            f"**Auto-close:** `{auto_close_hours}h`"
        )

    def resolve_tag_id(self, channel: discord.ForumChannel, raw: str) -> int | None | bool:
        value = raw.strip()
        if value.lower() in {"none", "clear", "null", "0", "-"}:
            return None

        for tag in channel.available_tags:
            if str(tag.id) == value or tag.name.casefold() == value.casefold():
                return tag.id

        return False

    def tag_name(self, channel: discord.ForumChannel | None, tag_id: object) -> str:
        if tag_id is None:
            return "`None`"

        try:
            wanted = int(tag_id)
        except (TypeError, ValueError):
            return "`None`"

        if channel is not None:
            for tag in channel.available_tags:
                if tag.id == wanted:
                    return f"`{discord.utils.escape_markdown(tag.name)}`"

        return f"`{wanted}`"

    def role_mentions(self, guild: discord.Guild, role_ids: list[int]) -> str:
        if not role_ids:
            return "`None`"

        mentions = []
        for role_id in role_ids[:MAX_STAFF_ROLES]:
            role = guild.get_role(int(role_id))
            mentions.append(role.mention if role else f"`{role_id}`")

        return ", ".join(mentions)

async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ForumSetupCog(bot))
    logger.info("Forum setup cog registered")
