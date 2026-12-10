# Changelog

What changed for you in each release. Newest first; releases are named by date.

## 2026-12-07

- **`csafe focused`:** tells other programs whether a session's workspace is the one you look at (exit 0) or not (exit 1). With cbox, replies are then read aloud only when you look at that workspace (`when = cmux-safe-mcp focused` in its `say` resource).
- **`csafe check` notices a missing helpers:** when your settings name pane commands but don't allow helper panes, it tells you how to turn them on.
- **Docs:** the pane commands example shows a second agent, `codex-worker = cbox codex`.

## 2026-12-04

- **Sidebar cleanup:** when a session ends, its status, progress bar and checklist items in cmux's sidebar are cleared. Entries left by a server that was killed are cleared by the next one that starts. The log stays.
- **Clearer help:** `csafe help` is grouped like the other tools' help and links the docs. A mistyped command gets one line instead of the whole help.
- **Docs:** install and setup moved from the README to docs/install.md.
