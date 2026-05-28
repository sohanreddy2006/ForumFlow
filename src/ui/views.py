from __future__ import annotations

from typing import Any

import discord

from src.ui.cards import status_card


class HelpfulView(discord.ui.View):
    def __init__(self, supabase_client: Any, guild_id: int, user_id: int) -> None:
        super().__init__(timeout=None)
        self.supabase_client = supabase_client
        self.guild_id = guild_id
        self.user_id = user_id

    @discord.ui.button(
        label="Helpful",
        style=discord.ButtonStyle.primary,
        custom_id="helpful",
    )
    async def helpful(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        current = await self._current_thanks_received()
        await (
            self.supabase_client.table("reputation")
            .upsert(
                {
                    "guild_id": self.guild_id,
                    "user_id": self.user_id,
                    "thanks_received": current + 1,
                },
                on_conflict="guild_id,user_id",
            )
            .execute()
        )
        await interaction.response.send_message(
            view=status_card(
                "Helpful vote recorded",
                ["Thanks received was updated for this helper."],
                tone="success",
                badge="Recorded",
            ),
            ephemeral=True,
        )

    async def _current_thanks_received(self) -> int:
        response = await (
            self.supabase_client.table("reputation")
            .select("thanks_received")
            .eq("guild_id", self.guild_id)
            .eq("user_id", self.user_id)
            .limit(1)
            .execute()
        )

        if not response.data:
            return 0

        return int(response.data[0].get("thanks_received") or 0)
