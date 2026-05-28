# ForumFlow Premium Roadmap

ForumFlow should feel like a polished support operations layer for Discord forums, not a utility bot that only reacts to commands. The premium direction is: faster answers, cleaner staff workflows, visible community reputation, and Discord-native UI that makes every action feel intentional.

## Next Product Plan

1. Premium Discord UI foundation
   - Build one reusable card system for setup, search, solved, duplicate, errors, digests, and empty states.
   - Use clear status language, consistent accent colors, compact metadata, and action-focused buttons.
   - Keep responses Discord-native with Components v2, because the current codebase already uses containers, sections, thumbnails, and action rows.

2. Admin setup that feels guided
   - Make `/forum add` feel like a short setup wizard: selected forum, solved tag, staff roles, auto-close policy, and what will happen after saving.
   - Add `/forum list` as a readable status dashboard instead of a plain list.
   - Add a future `/forum health` command for missing tags, stale configs, permission issues, and KB coverage.

3. Knowledge-base answer loop
   - Index forum posts and accepted answers into `kb_chunks`.
   - Add semantic match cards before a user posts, with confidence, solved state, and quick actions.
   - Add duplicate detection that suggests likely original threads before staff have to search manually.

4. Staff workflow upgrades
   - Add `/forum stats` for solved rate, average time to solve, unanswered threads, and top helpers.
   - Add weekly digest cards for staff channels.
   - Add scheduled stale-thread nudges before auto-close, not only after inactivity expires.

5. Premium tier features
   - Server-branded card footer and support link.
   - Advanced analytics, CSV export, longer search history, more watched forums, and custom auto-close policies.
   - AI-generated solution summaries for solved threads.
   - Priority support diagnostics via `/forum health`.

6. Production hardening
   - Add unit tests for card rendering helpers, tag parsing, permission checks, and duplicate URL parsing.
   - Add CI for Ruff and Python compile checks.
   - Add migrations for future premium settings instead of editing the initial SQL directly.

## Current Sprint

This sprint should focus on the UI foundation and core command polish:

- Create a reusable premium card design system in `src/ui/cards.py`.
- Upgrade solved, duplicate, error, setup saved, watched forum list, tag update, and remove confirmations.
- Keep the database schema unchanged for now.
- Verify with Ruff and Python compile checks.

## Later Feature Ideas

- `/ask` command that searches solved forum answers and returns source-backed suggestions.
- "Mark helpful" reputation that tracks thanks per solver and per thread.
- Staff-only action cards for reopen, close, duplicate, and assign.
- Per-forum style presets for communities that want a stricter support-desk tone or a softer community tone.
- Public leaderboard cards with weekly, monthly, and all-time filters.
