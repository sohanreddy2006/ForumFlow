from __future__ import annotations

from collections.abc import Mapping, Sequence
from urllib.parse import urlparse

import discord
from discord.ui import LayoutView

BRAND_COLOR = 0x5865F2
FOOTER_TEXT = "ForumFlow · discord.gg/typeshi"

ContainerBuilder = discord.ui.Container
SectionBuilder = discord.ui.Section
SeparatorBuilder = discord.ui.Separator
TextDisplayBuilder = discord.ui.TextDisplay
ButtonBuilder = discord.ui.Button
ThumbnailBuilder = discord.ui.Thumbnail
ActionRowBuilder = discord.ui.ActionRow


class ForumFlowCard(LayoutView):
    def __init__(self, *items: discord.ui.Item[LayoutView]) -> None:
        super().__init__(timeout=None)
        container = ContainerBuilder(*items, accent_color=BRAND_COLOR)
        self.add_item(container)


def solved_card(
    thread_title: str,
    solver_name: str,
    solver_avatar_url: str,
    solution_snippet: str,
    thread_url: str,
) -> LayoutView:
    thread_id = _thread_id_from_url(thread_url) or "unknown"
    snippet = _snippet(solution_snippet)

    return ForumFlowCard(
        SectionBuilder(
            f"## ✅ Solved\n**{_escape(thread_title)}**\nSolved by **{_escape(solver_name)}**",
            accessory=ThumbnailBuilder(solver_avatar_url, description=f"{solver_name}'s avatar"),
        ),
        TextDisplayBuilder(snippet),
        SectionBuilder(
            "Jump back to the accepted answer or mark it helpful.",
            accessory=ButtonBuilder(label="Jump to answer", url=thread_url),
        ),
        ActionRowBuilder(
            ButtonBuilder(
                label="Helpful?",
                style=discord.ButtonStyle.primary,
                custom_id=f"helpful:{thread_id}",
            ),
        ),
        SeparatorBuilder(),
        TextDisplayBuilder(FOOTER_TEXT),
    )


def match_results_card(query: str, matches: list[dict]) -> LayoutView:
    items: list[discord.ui.Item[LayoutView]] = [
        TextDisplayBuilder(f"## Top matches for: {_escape(query)}")
    ]

    for match in matches[:3]:
        items.append(_match_section(match))

    items.extend(
        [
            SeparatorBuilder(),
            ActionRowBuilder(
                ButtonBuilder(
                    label="Open a new post",
                    style=discord.ButtonStyle.primary,
                    custom_id="new_post",
                ),
            ),
            TextDisplayBuilder(FOOTER_TEXT),
        ]
    )

    return ForumFlowCard(*items)


def auto_suggest_card(matches: list[dict]) -> LayoutView:
    items: list[discord.ui.Item[LayoutView]] = [
        TextDisplayBuilder("## Before you post — did any of these answer your question?")
    ]

    for match in matches[:3]:
        items.append(_match_section(match))

    items.extend(
        [
            SeparatorBuilder(),
            ActionRowBuilder(
                ButtonBuilder(
                    label="This answered it ✅",
                    style=discord.ButtonStyle.primary,
                    custom_id="auto_solved",
                ),
                ButtonBuilder(
                    label="Still need help 🙋",
                    style=discord.ButtonStyle.secondary,
                    custom_id="auto_dismiss",
                ),
            ),
            TextDisplayBuilder(FOOTER_TEXT),
        ]
    )

    return ForumFlowCard(*items)


def weekly_digest_card(guild_name: str, top_helpers: list[dict]) -> LayoutView:
    helper_lines = []
    for index, helper in enumerate(top_helpers[:5], start=1):
        username = _escape(str(_first_present(helper, "username", "name", "display_name") or "Unknown"))
        solves = int(_first_present(helper, "solves", "solve_count", default=0) or 0)
        helper_lines.append(f"{index}. **{username}** — {solves} solves")

    if not helper_lines:
        helper_lines.append("No solves recorded this week yet.")

    return ForumFlowCard(
        TextDisplayBuilder(f"## 🏆 Top helpers this week in {_escape(guild_name)}"),
        TextDisplayBuilder("\n".join(helper_lines)),
        SeparatorBuilder(),
        TextDisplayBuilder(FOOTER_TEXT),
    )


def stale_close_card(thread_title: str, hours: int) -> LayoutView:
    thread_id = _numeric_suffix(thread_title) or "unknown"

    return ForumFlowCard(
        TextDisplayBuilder(
            f"## Thread closed\n**{_escape(thread_title)}** was closed after {hours}h of inactivity."
        ),
        ActionRowBuilder(
            ButtonBuilder(
                label="Reopen",
                style=discord.ButtonStyle.primary,
                custom_id=f"reopen:{thread_id}",
            ),
        ),
        SeparatorBuilder(),
        TextDisplayBuilder(FOOTER_TEXT),
    )


def _match_section(match: Mapping[str, object]) -> discord.ui.Section[LayoutView]:
    title = _escape(str(_first_present(match, "thread_title", "title", default="Untitled thread")))
    content = _snippet(str(_first_present(match, "content", "snippet", default="")))
    similarity = _similarity_percent(_first_present(match, "similarity", "score"))
    thread_url = str(_first_present(match, "thread_url", "url", "jump_url", default=""))

    body = f"**{title}**\n{content}\nSimilarity: **{similarity}%**"
    return SectionBuilder(
        body,
        accessory=ButtonBuilder(
            label="Jump to thread",
            url=thread_url or "https://discord.com",
            disabled=not bool(thread_url),
        ),
    )


def _snippet(content: str, limit: int = 200) -> str:
    normalized = " ".join(content.split())
    if len(normalized) <= limit:
        return _escape(normalized)
    return f"{_escape(normalized[: limit - 1].rstrip())}…"


def _similarity_percent(value: object) -> int:
    if value is None:
        return 0

    try:
        score = float(value)
    except (TypeError, ValueError):
        return 0

    if score <= 1:
        score *= 100

    return max(0, min(100, round(score)))


def _first_present(
    data: Mapping[str, object],
    *keys: str,
    default: object | None = None,
) -> object | None:
    for key in keys:
        value = data.get(key)
        if value is not None:
            return value
    return default


def _thread_id_from_url(url: str) -> str | None:
    path = urlparse(url).path
    parts = [part for part in path.split("/") if part]
    if len(parts) >= 3 and parts[0] == "channels" and parts[2].isdigit():
        return parts[2]
    if len(parts) >= 2 and parts[-1].isdigit():
        return parts[-1]
    return _numeric_suffix(url)


def _numeric_suffix(value: object) -> str | None:
    if isinstance(value, Mapping):
        value = _first_present(value, "thread_id", "id")
    elif isinstance(value, Sequence) and not isinstance(value, str):
        return None

    text = str(value)
    digits = ""
    for character in reversed(text):
        if not character.isdigit():
            break
        digits = character + digits
    return digits or None


def _escape(value: str) -> str:
    return discord.utils.escape_markdown(value)
