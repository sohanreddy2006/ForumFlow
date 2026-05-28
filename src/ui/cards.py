from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Literal
from urllib.parse import urlparse

import discord
from discord.ui import LayoutView

Tone = Literal["brand", "success", "info", "warning", "danger", "neutral"]

BRAND_COLOR = 0x6D7CFF
SUCCESS_COLOR = 0x35C98B
INFO_COLOR = 0x4FA7F5
WARNING_COLOR = 0xF3B64D
DANGER_COLOR = 0xEF6262
NEUTRAL_COLOR = 0x8A96A8

ACCENT_COLORS: dict[Tone, int] = {
    "brand": BRAND_COLOR,
    "success": SUCCESS_COLOR,
    "info": INFO_COLOR,
    "warning": WARNING_COLOR,
    "danger": DANGER_COLOR,
    "neutral": NEUTRAL_COLOR,
}

STATUS_BADGES: dict[Tone, str] = {
    "brand": "Premium",
    "success": "Complete",
    "info": "Info",
    "warning": "Review",
    "danger": "Error",
    "neutral": "ForumFlow",
}

FOOTER_TEXT = "ForumFlow | Knowledge base automation"

ContainerBuilder = discord.ui.Container
SectionBuilder = discord.ui.Section
SeparatorBuilder = discord.ui.Separator
TextDisplayBuilder = discord.ui.TextDisplay
ButtonBuilder = discord.ui.Button
ThumbnailBuilder = discord.ui.Thumbnail
ActionRowBuilder = discord.ui.ActionRow


class ForumFlowCard(LayoutView):
    def __init__(
        self,
        *items: discord.ui.Item[LayoutView],
        tone: Tone = "brand",
        timeout: float | None = None,
    ) -> None:
        super().__init__(timeout=timeout)
        self.add_item(card_container(*items, tone=tone))


def card_container(
    *items: discord.ui.Item[LayoutView],
    tone: Tone = "brand",
) -> discord.ui.Container[LayoutView]:
    return ContainerBuilder(*items, accent_color=ACCENT_COLORS[tone])


def status_card(
    title: str,
    lines: Sequence[str],
    *,
    tone: Tone = "brand",
    badge: str | None = None,
    action_label: str | None = None,
    action_url: str | None = None,
    action_custom_id: str | None = None,
    action_style: discord.ButtonStyle = discord.ButtonStyle.primary,
) -> ForumFlowCard:
    return ForumFlowCard(
        _header(title),
        SectionBuilder(
            _body_lines(lines),
            accessory=_accessory(
                tone=tone,
                badge=badge,
                action_label=action_label,
                action_url=action_url,
                action_custom_id=action_custom_id,
                action_style=action_style,
            ),
        ),
        _separator(),
        TextDisplayBuilder(FOOTER_TEXT),
        tone=tone,
    )


def empty_state_card(
    title: str,
    message: str,
    *,
    action_label: str | None = None,
    action_custom_id: str | None = None,
) -> ForumFlowCard:
    return status_card(
        title,
        [message],
        tone="neutral",
        badge="Empty",
        action_label=action_label,
        action_custom_id=action_custom_id,
        action_style=discord.ButtonStyle.secondary,
    )


def error_card(title: str, message: str) -> ForumFlowCard:
    return status_card(
        title,
        [_escape(message)],
        tone="danger",
        badge="Error",
    )


def setup_failed_card(message: str) -> ForumFlowCard:
    return error_card("Setup failed", message)


def setup_saved_card(
    *,
    channel_mention: str,
    solved_tag: str,
    staff_roles: str,
    auto_close_hours: int,
) -> ForumFlowCard:
    return status_card(
        "ForumFlow setup saved",
        [
            f"**Forum:** {channel_mention}",
            f"**Solved tag:** {solved_tag}",
            f"**Staff roles:** {staff_roles}",
            f"**Auto-close:** `{auto_close_hours}h` after inactivity",
            "",
            "Solved threads will now become reusable knowledge for this forum.",
        ],
        tone="success",
        badge="Live",
    )


def forum_removed_card(channel_mention: str) -> ForumFlowCard:
    return status_card(
        "Forum removed",
        [
            f"Stopped watching {channel_mention}.",
            "Existing knowledge-base rows are left untouched unless you remove them separately.",
        ],
        tone="warning",
        badge="Removed",
    )


def forum_list_card(lines: Sequence[str]) -> ForumFlowCard:
    if not lines:
        return empty_state_card(
            "Watched forums",
            "No forum channels are configured yet. Start with `/forum add`.",
        )

    return ForumFlowCard(
        _header("Watched forums", "Configuration dashboard"),
        TextDisplayBuilder("\n\n".join(lines)),
        _separator(),
        TextDisplayBuilder(FOOTER_TEXT),
        tone="info",
    )


def tags_updated_card(
    *,
    channel_mention: str,
    solved_tag: str,
    unanswered_tag: str,
) -> ForumFlowCard:
    return status_card(
        "Forum tags updated",
        [
            f"**Forum:** {channel_mention}",
            f"**Solved tag:** {solved_tag}",
            f"**Unanswered tag:** {unanswered_tag}",
        ],
        tone="success",
        badge="Saved",
    )


def duplicate_card(thread_title: str, original_thread_url: str) -> ForumFlowCard:
    return status_card(
        "Marked as duplicate",
        [
            f"**{_escape(thread_title)}** now points to the original thread.",
            "Future answer discovery should route members to the canonical discussion.",
        ],
        tone="info",
        badge="Duplicate",
        action_label="Open original",
        action_url=original_thread_url,
    )


def solved_card(
    thread_title: str,
    solver_name: str,
    solver_avatar_url: str,
    solution_snippet: str,
    thread_url: str,
) -> LayoutView:
    thread_id = _thread_id_from_url(thread_url) or "unknown"
    snippet = _snippet(solution_snippet, limit=260)

    return ForumFlowCard(
        SectionBuilder(
            (
                "### Solution accepted\n"
                f"## {_escape(thread_title)}\n"
                f"Solved by **{_escape(solver_name)}**"
            ),
            accessory=ThumbnailBuilder(solver_avatar_url, description=f"{solver_name}'s avatar"),
        ),
        TextDisplayBuilder(f"> {snippet}"),
        SectionBuilder(
            "**Next action**\nOpen the accepted answer or thank the helper.",
            accessory=ButtonBuilder(label="Open answer", url=thread_url),
        ),
        ActionRowBuilder(
            ButtonBuilder(
                label="Mark helpful",
                style=discord.ButtonStyle.primary,
                custom_id=f"helpful:{thread_id}",
            ),
        ),
        _separator(),
        TextDisplayBuilder(FOOTER_TEXT),
        tone="success",
    )


def match_results_card(query: str, matches: list[dict]) -> LayoutView:
    if not matches:
        return empty_state_card(
            "No strong matches",
            (
                "ForumFlow did not find a reusable answer yet. Open a new post so the "
                "knowledge base can learn from it."
            ),
            action_label="Open a new post",
            action_custom_id="new_post",
        )

    items: list[discord.ui.Item[LayoutView]] = [
        _header("Relevant solved threads", "Search results"),
        TextDisplayBuilder(f"**Query**\n`{_escape(query)}`"),
    ]

    for match in matches[:3]:
        items.append(_match_section(match))

    items.extend(
        [
            _separator(),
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

    return ForumFlowCard(*items, tone="info")


def auto_suggest_card(matches: list[dict]) -> LayoutView:
    if not matches:
        return empty_state_card(
            "No saved answer yet",
            (
                "Post your question and ForumFlow will add the final solution to the "
                "knowledge base when it is marked solved."
            ),
        )

    items: list[discord.ui.Item[LayoutView]] = [
        _header("Possible answer before you post", "Suggested matches")
    ]

    for match in matches[:3]:
        items.append(_match_section(match))

    items.extend(
        [
            _separator(),
            ActionRowBuilder(
                ButtonBuilder(
                    label="Solved my issue",
                    style=discord.ButtonStyle.primary,
                    custom_id="auto_solved",
                ),
                ButtonBuilder(
                    label="Post anyway",
                    style=discord.ButtonStyle.secondary,
                    custom_id="auto_dismiss",
                ),
            ),
            TextDisplayBuilder(FOOTER_TEXT),
        ]
    )

    return ForumFlowCard(*items, tone="info")


def weekly_digest_card(guild_name: str, top_helpers: list[dict]) -> LayoutView:
    helper_lines = []
    for index, helper in enumerate(top_helpers[:5], start=1):
        username = _escape(
            str(_first_present(helper, "username", "name", "display_name") or "Unknown")
        )
        solves = int(_first_present(helper, "solves", "solve_count", default=0) or 0)
        helper_lines.append(f"{index}. **{username}** - {solves} solves")

    if not helper_lines:
        helper_lines.append(
            "No solves recorded this week yet. Mark answers as solved to start the digest."
        )

    return ForumFlowCard(
        _header(f"Top helpers in {guild_name}", "Weekly digest"),
        TextDisplayBuilder("\n".join(helper_lines)),
        _separator(),
        TextDisplayBuilder(FOOTER_TEXT),
        tone="success",
    )


def stale_close_card(thread_title: str, hours: int) -> LayoutView:
    thread_id = _numeric_suffix(thread_title) or "unknown"

    return ForumFlowCard(
        _header("Thread auto-closed"),
        TextDisplayBuilder(
            f"**{_escape(thread_title)}** was closed after `{hours}h` of inactivity."
        ),
        ActionRowBuilder(
            ButtonBuilder(
                label="Reopen",
                style=discord.ButtonStyle.primary,
                custom_id=f"reopen:{thread_id}",
            ),
        ),
        _separator(),
        TextDisplayBuilder(FOOTER_TEXT),
        tone="warning",
    )


def _match_section(match: Mapping[str, object]) -> discord.ui.Section[LayoutView]:
    title = _escape(str(_first_present(match, "thread_title", "title", default="Untitled thread")))
    content = _snippet(str(_first_present(match, "content", "snippet", default="")))
    similarity = _similarity_percent(_first_present(match, "similarity", "score"))
    thread_url = str(_first_present(match, "thread_url", "url", "jump_url", default=""))
    confidence = _confidence_label(similarity)

    body = f"**{title}**\n{content}\nConfidence: **{confidence}** ({similarity}%)"
    return SectionBuilder(
        body,
        accessory=ButtonBuilder(
            label="Open thread",
            url=thread_url or "https://discord.com",
            disabled=not bool(thread_url),
        ),
    )


def _header(title: str, eyebrow: str | None = None) -> discord.ui.TextDisplay[LayoutView]:
    if eyebrow is None:
        return TextDisplayBuilder(f"## {_escape(title)}")

    return TextDisplayBuilder(f"### {_escape(eyebrow)}\n## {_escape(title)}")


def _body_lines(lines: Sequence[str]) -> str:
    visible_lines = [line for line in lines if line is not None]
    if not visible_lines:
        return "No details available."

    return "\n".join(visible_lines)


def _accessory(
    *,
    tone: Tone,
    badge: str | None,
    action_label: str | None,
    action_url: str | None,
    action_custom_id: str | None,
    action_style: discord.ButtonStyle,
) -> discord.ui.Button[LayoutView]:
    if action_label and action_url:
        return ButtonBuilder(label=action_label, url=action_url)

    if action_label and action_custom_id:
        return ButtonBuilder(
            label=action_label,
            style=action_style,
            custom_id=action_custom_id,
        )

    return ButtonBuilder(label=badge or STATUS_BADGES[tone], disabled=True)


def _separator() -> discord.ui.Separator[LayoutView]:
    return SeparatorBuilder(spacing=discord.SeparatorSpacing.small)


def _confidence_label(similarity: int) -> str:
    if similarity >= 86:
        return "High"
    if similarity >= 72:
        return "Medium"
    return "Low"


def _snippet(content: str, limit: int = 200) -> str:
    normalized = " ".join(content.split())
    if len(normalized) <= limit:
        return _escape(normalized)
    return f"{_escape(normalized[: limit - 3].rstrip())}..."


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
