from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import discord
from discord import app_commands
from discord.ext import commands
from loguru import logger

from src.db import get_client
from src.ui.cards import (
    ActionRowBuilder,
    ButtonBuilder,
    FOOTER_TEXT,
    ForumFlowCard,
    SectionBuilder,
    SeparatorBuilder,
    TextDisplayBuilder,
    solved_card,
)

LOCK_AFTER_DAYS = 7


@dataclass(slots=True)
class ThreadContext:
    thread: discord.Thread
    parent: discord.ForumChannel
    config: dict


class DuplicateThreadModal(discord.ui.Modal, title="Mark as duplicate"):
    original = discord.ui.TextInput(
        label="Original thread URL or ID",
        placeholder="https://discord.com/channels/... or 1234567890",
        min_length=5,
        max_length=200,
        required=True,
    )

    def __init__(self, cog: SolveCog, target_message: discord.Message) -> None:
        super().__init__(timeout=180)
        self.cog = cog
        self.target_message = target_message

    async def on_submit(self, interaction: discord.Interaction) -> None:
        context = await self.cog.resolve_context(interaction, self.target_message.channel)
        if context is None:
            return

        if not await self.cog.can_mark_solved(interaction, context):
            return

        original_thread_id = parse_thread_id(str(self.original.value))
        if original_thread_id is None:
            await self.cog.send_error(
                interaction,
                "Invalid duplicate target",
                "Paste a Discord thread URL or a numeric thread ID.",
            )
            return

        if original_thread_id == context.thread.id:
            await self.cog.send_error(
                interaction,
                "Invalid duplicate target",
                "A thread cannot be marked as a duplicate of itself.",
            )
            return

        original_thread = await self.cog.fetch_thread(interaction.client, original_thread_id)
        if original_thread is None or original_thread.guild.id != context.thread.guild.id:
            await self.cog.send_error(
                interaction,
                "Original thread not found",
                "ForumFlow could not access that original thread in this server.",
            )
            return

        await interaction.response.defer(thinking=True)
        await self.cog.mark_duplicate(context.thread, original_thread)

        await interaction.followup.send(
            view=duplicate_card(context.thread, original_thread),
            ephemeral=False,
        )


class SolveCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="solved", description="Mark this forum thread as solved.")
    @app_commands.describe(user="Helper who solved the thread. Defaults to the latest non-author reply.")
    async def solved(
        self,
        interaction: discord.Interaction,
        user: discord.Member | None = None,
    ) -> None:
        context = await self.resolve_context(interaction, interaction.channel)
        if context is None:
            return

        if not await self.can_mark_solved(interaction, context):
            return

        existing = await self.fetch_thread_row(context.thread.id)
        if existing is not None and existing.get("status") == "solved":
            await self.send_error(interaction, "Already solved", "This thread is already marked solved.")
            return

        solution_message = await self.pick_solution_message(context.thread, user)
        solver = user or (solution_message.author if solution_message is not None else None)
        if solver is None:
            await self.send_error(
                interaction,
                "No solver found",
                "Mention a helper, or wait until someone other than the thread author has replied.",
            )
            return

        await interaction.response.defer(thinking=True)
        await self.mark_solved(context, solver, solution_message)
        await interaction.followup.send(
            view=solved_card(
                thread_title=context.thread.name,
                solver_name=display_name(solver),
                solver_avatar_url=solver.display_avatar.url,
                solution_snippet=solution_message.content
                if solution_message is not None and solution_message.content
                else "Marked as solved.",
                thread_url=solution_message.jump_url if solution_message is not None else context.thread.jump_url,
            ),
            ephemeral=False,
        )

    async def mark_as_solution(
        self,
        interaction: discord.Interaction,
        message: discord.Message,
    ) -> None:
        context = await self.resolve_context(interaction, message.channel)
        if context is None:
            return

        if not await self.can_mark_solved(interaction, context):
            return

        existing = await self.fetch_thread_row(context.thread.id)
        if existing is not None and existing.get("status") == "solved":
            await self.send_error(interaction, "Already solved", "This thread is already marked solved.")
            return

        if message.author.bot:
            await self.send_error(interaction, "Invalid solution", "Bot messages cannot be marked as solutions.")
            return

        await interaction.response.defer(thinking=True)
        await self.mark_solved(context, message.author, message)
        await interaction.followup.send(
            view=solved_card(
                thread_title=context.thread.name,
                solver_name=display_name(message.author),
                solver_avatar_url=message.author.display_avatar.url,
                solution_snippet=message.content or "Marked as solved.",
                thread_url=message.jump_url,
            ),
            ephemeral=False,
        )

    async def mark_as_duplicate(
        self,
        interaction: discord.Interaction,
        message: discord.Message,
    ) -> None:
        context = await self.resolve_context(interaction, message.channel)
        if context is None:
            return

        if not await self.can_mark_solved(interaction, context):
            return

        await interaction.response.send_modal(DuplicateThreadModal(self, message))

    async def resolve_context(
        self,
        interaction: discord.Interaction,
        channel: object,
    ) -> ThreadContext | None:
        if interaction.guild is None:
            await self.send_error(interaction, "Server only", "ForumFlow solve actions only work in servers.")
            return None

        if not isinstance(channel, discord.Thread):
            await self.send_error(
                interaction,
                "Wrong channel",
                "Run this inside a forum thread managed by ForumFlow.",
            )
            return None

        parent = channel.parent
        if not isinstance(parent, discord.ForumChannel):
            await self.send_error(
                interaction,
                "Wrong channel",
                "This thread is not inside a forum channel.",
            )
            return None

        client = await get_client()
        response = await (
            client.table("forum_configs")
            .select("channel_id, solved_tag_id, staff_role_ids")
            .eq("guild_id", interaction.guild.id)
            .eq("channel_id", parent.id)
            .limit(1)
            .execute()
        )

        if not response.data:
            await self.send_error(
                interaction,
                "Forum not configured",
                "Run `/forum add` for this forum channel before using solve actions.",
            )
            return None

        return ThreadContext(thread=channel, parent=parent, config=response.data[0])

    async def can_mark_solved(
        self,
        interaction: discord.Interaction,
        context: ThreadContext,
    ) -> bool:
        if not isinstance(interaction.user, discord.Member):
            await self.send_error(interaction, "Missing permissions", "Only server members can use this action.")
            return False

        if interaction.user.id == context.thread.owner_id:
            return True

        staff_role_ids = {int(role_id) for role_id in context.config.get("staff_role_ids") or []}
        member_role_ids = {role.id for role in interaction.user.roles}
        if staff_role_ids & member_role_ids:
            return True

        await self.send_error(
            interaction,
            "Missing permissions",
            "Only the thread author or configured ForumFlow staff roles can mark this thread.",
        )
        return False

    async def pick_solution_message(
        self,
        thread: discord.Thread,
        solver: discord.Member | None,
    ) -> discord.Message | None:
        async for message in thread.history(limit=100, oldest_first=False):
            if message.author.bot:
                continue

            if solver is not None and message.author.id == solver.id:
                return message

            if solver is None and message.author.id != thread.owner_id:
                return message

        return None

    async def mark_solved(
        self,
        context: ThreadContext,
        solver: discord.abc.User,
        solution_message: discord.Message | None,
    ) -> None:
        now = datetime.now(UTC)
        client = await get_client()

        await (
            client.table("threads")
            .upsert(
                {
                    "thread_id": context.thread.id,
                    "guild_id": context.thread.guild.id,
                    "channel_id": context.parent.id,
                    "author_id": context.thread.owner_id,
                    "title": context.thread.name,
                    "status": "solved",
                    "solver_id": solver.id,
                    "solved_at": now.isoformat(),
                    "last_activity_at": now.isoformat(),
                },
                on_conflict="thread_id",
            )
            .execute()
        )

        await self.apply_solved_tag(context)
        await self.increment_reputation(context.thread.guild.id, solver.id, now)

        if solution_message is not None:
            await (
                client.table("kb_chunks")
                .update({"is_solution": True})
                .eq("thread_id", context.thread.id)
                .eq("message_id", solution_message.id)
                .execute()
            )

        await self.lock_if_old(context.thread, now)

    async def mark_duplicate(
        self,
        thread: discord.Thread,
        original_thread: discord.Thread,
    ) -> None:
        now = datetime.now(UTC)
        client = await get_client()

        await self.upsert_thread_row(original_thread, now=now)
        await (
            client.table("threads")
            .upsert(
                {
                    "thread_id": thread.id,
                    "guild_id": thread.guild.id,
                    "channel_id": thread.parent_id,
                    "author_id": thread.owner_id,
                    "title": thread.name,
                    "status": "duplicate",
                    "duplicate_of": original_thread.id,
                    "last_activity_at": now.isoformat(),
                },
                on_conflict="thread_id",
            )
            .execute()
        )

    async def upsert_thread_row(self, thread: discord.Thread, *, now: datetime) -> None:
        client = await get_client()
        await (
            client.table("threads")
            .upsert(
                {
                    "thread_id": thread.id,
                    "guild_id": thread.guild.id,
                    "channel_id": thread.parent_id,
                    "author_id": thread.owner_id,
                    "title": thread.name,
                    "last_activity_at": now.isoformat(),
                },
                on_conflict="thread_id",
            )
            .execute()
        )

    async def fetch_thread_row(self, thread_id: int) -> dict | None:
        client = await get_client()
        response = await (
            client.table("threads")
            .select("thread_id, status")
            .eq("thread_id", thread_id)
            .limit(1)
            .execute()
        )
        return response.data[0] if response.data else None

    async def apply_solved_tag(self, context: ThreadContext) -> None:
        solved_tag_id = context.config.get("solved_tag_id")
        if solved_tag_id is None:
            return

        tag = context.parent.get_tag(int(solved_tag_id))
        if tag is None:
            logger.warning("Configured solved tag no longer exists", tag_id=solved_tag_id)
            return

        applied_tags = list(context.thread.applied_tags)
        if tag.id not in {applied.id for applied in applied_tags}:
            applied_tags.append(tag)

        await context.thread.edit(applied_tags=applied_tags[:5], reason="ForumFlow solved workflow")

    async def increment_reputation(self, guild_id: int, user_id: int, solved_at: datetime) -> None:
        client = await get_client()
        response = await (
            client.table("reputation")
            .select("solves, thanks_received, streak_weeks")
            .eq("guild_id", guild_id)
            .eq("user_id", user_id)
            .limit(1)
            .execute()
        )

        current = response.data[0] if response.data else {}
        await (
            client.table("reputation")
            .upsert(
                {
                    "guild_id": guild_id,
                    "user_id": user_id,
                    "solves": int(current.get("solves") or 0) + 1,
                    "thanks_received": int(current.get("thanks_received") or 0),
                    "streak_weeks": int(current.get("streak_weeks") or 0),
                    "last_solve_at": solved_at.isoformat(),
                },
                on_conflict="guild_id,user_id",
            )
            .execute()
        )

    async def lock_if_old(self, thread: discord.Thread, now: datetime) -> None:
        created_at = thread.created_at or discord.utils.snowflake_time(thread.id)
        if now - created_at < timedelta(days=LOCK_AFTER_DAYS):
            return

        if thread.locked:
            return

        await thread.edit(locked=True, reason="ForumFlow solved thread older than 7 days")

    async def fetch_thread(self, client: discord.Client, thread_id: int) -> discord.Thread | None:
        channel = client.get_channel(thread_id)
        if isinstance(channel, discord.Thread):
            return channel

        try:
            fetched = await client.fetch_channel(thread_id)
        except (discord.Forbidden, discord.HTTPException, discord.NotFound):
            return None

        return fetched if isinstance(fetched, discord.Thread) else None

    async def send_error(
        self,
        interaction: discord.Interaction,
        title: str,
        message: str,
    ) -> None:
        view = error_card(title, message)
        if interaction.response.is_done():
            await interaction.followup.send(view=view, ephemeral=True)
        else:
            await interaction.response.send_message(view=view, ephemeral=True)


def parse_thread_id(value: str) -> int | None:
    value = value.strip().strip("<>")
    parts = [part for part in value.replace("?", "/").split("/") if part]

    if value.isdigit():
        return int(value)

    if "channels" in parts:
        index = parts.index("channels")
        if len(parts) > index + 2 and parts[index + 2].isdigit():
            return int(parts[index + 2])

    numeric_parts = [part for part in parts if part.isdigit()]
    return int(numeric_parts[-1]) if numeric_parts else None


def display_name(user: discord.abc.User) -> str:
    return getattr(user, "display_name", user.name)


def error_card(title: str, message: str) -> ForumFlowCard:
    return ForumFlowCard(
        TextDisplayBuilder(f"## {discord.utils.escape_markdown(title)}"),
        SectionBuilder(
            discord.utils.escape_markdown(message),
            accessory=ButtonBuilder(label="ForumFlow", disabled=True),
        ),
        SeparatorBuilder(),
        TextDisplayBuilder(FOOTER_TEXT),
    )


def duplicate_card(thread: discord.Thread, original_thread: discord.Thread) -> ForumFlowCard:
    return ForumFlowCard(
        TextDisplayBuilder("## Marked as duplicate"),
        SectionBuilder(
            f"**{discord.utils.escape_markdown(thread.name)}** now points to the original thread.",
            accessory=ButtonBuilder(label="Open original", url=original_thread.jump_url),
        ),
        SeparatorBuilder(),
        TextDisplayBuilder(FOOTER_TEXT),
    )


async def setup(bot: commands.Bot) -> None:
    cog = SolveCog(bot)
    await bot.add_cog(cog)
    bot.tree.add_command(
        app_commands.ContextMenu(name="Mark as Solution", callback=cog.mark_as_solution),
        override=True,
    )
    bot.tree.add_command(
        app_commands.ContextMenu(name="Mark as Duplicate", callback=cog.mark_as_duplicate),
        override=True,
    )
    logger.info("Solve cog registered")
