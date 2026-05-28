from __future__ import annotations

import asyncio
import signal
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands
from loguru import logger

from src.config import Settings, get_settings
from src.db import close_client, get_client
from src.ui.cards import status_card

COGS_PACKAGE = "src.cogs"
COGS_PATH = Path(__file__).parent / "cogs"


class ForumFlowBot(commands.Bot):
    def __init__(self, settings: Settings) -> None:
        intents = discord.Intents.default()
        intents.guilds = True
        intents.message_content = True
        intents.messages = True

        super().__init__(
            command_prefix=commands.when_mentioned_or("ff!"),
            intents=intents,
            application_id=settings.discord_application_id,
        )
        self.settings = settings
        self.shutdown_event = asyncio.Event()

    async def setup_hook(self) -> None:
        await get_client()
        logger.info("Supabase client initialized")

        await self._load_cogs()
        self.tree.add_command(ping_command)

        if self.settings.env.lower() == "dev":
            synced = await self.tree.sync()
            logger.info("Synced application commands", count=len(synced), scope="global")

    async def _load_cogs(self) -> None:
        for cog_file in sorted(COGS_PATH.glob("*.py")):
            if cog_file.name.startswith("_"):
                continue

            extension = f"{COGS_PACKAGE}.{cog_file.stem}"
            try:
                await self.load_extension(extension)
                logger.info("Loaded cog", extension=extension)
            except Exception:
                logger.exception("Failed to load cog", extension=extension)
                raise

    async def on_ready(self) -> None:
        logger.info(
            "ForumFlow connected",
            user=str(self.user),
            user_id=self.user.id if self.user else None,
            guild_count=len(self.guilds),
            latency_ms=round(self.latency * 1000, 2),
        )

    async def close(self) -> None:
        logger.info("Shutting down ForumFlow")
        await close_client()
        await super().close()


@app_commands.command(name="ping", description="Check ForumFlow latency.")
async def ping_command(interaction: discord.Interaction) -> None:
    latency_ms = round(interaction.client.latency * 1000)
    await interaction.response.send_message(
        view=status_card(
            "ForumFlow is online",
            [f"Gateway latency: `{latency_ms}ms`"],
            tone="success" if latency_ms < 250 else "warning",
            badge="Live",
        ),
        ephemeral=True,
    )


def configure_logging(settings: Settings) -> None:
    logger.remove()
    logger.add(
        sink=lambda message: print(message, end=""),
        level=settings.log_level.upper(),
        serialize=settings.env.lower() == "prod",
        backtrace=settings.env.lower() != "prod",
        diagnose=settings.env.lower() != "prod",
    )


def install_signal_handlers(bot: ForumFlowBot) -> None:
    loop = asyncio.get_running_loop()

    async def shutdown(signame: str) -> None:
        logger.info("Received shutdown signal", signal=signame)
        bot.shutdown_event.set()
        await bot.close()

    def schedule_shutdown(signame: str) -> None:
        loop.create_task(shutdown(signame))

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, schedule_shutdown, sig.name)
        except NotImplementedError:
            signal.signal(
                sig,
                lambda signum, _frame: loop.call_soon_threadsafe(
                    schedule_shutdown,
                    signal.Signals(signum).name,
                ),
            )


async def runner() -> None:
    settings = get_settings()
    configure_logging(settings)

    bot = ForumFlowBot(settings)
    install_signal_handlers(bot)

    async with bot:
        await bot.start(settings.discord_token.get_secret_value())


def main() -> None:
    try:
        asyncio.run(runner())
    except KeyboardInterrupt:
        logger.info("ForumFlow stopped")


if __name__ == "__main__":
    main()
