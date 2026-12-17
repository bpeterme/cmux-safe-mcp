# Changelog

What changed for you in each release. Newest first; releases are named by date.

## 2026-12-17

- **cmux 2.0:** cmux-safe-mcp now works with cmux 2.0 only. Workspaces, panes and terminals are named by cmux 2.0's ids (`ws_…`, `pane_…`). Windows, the viewers and the browser need cmux's app socket: set `"automation": {"socketControlMode": "automation"}` in `~/.config/cmux-next/cmux-next.json` (see docs/install.md).
- **Gone with cmux 2.0:** `cmux_pr`, `cmux_usage` and `cmux_window_new` (move a workspace with `cmux_move` and `window = "new"` instead). `cmux_pane_send` always presses Enter; `cmux_show` shows the diff viewer with `diff = true`. `cmux_history` only searches: give it a word.
- **Messages go to agents:** `cmux_agent_message` reaches the agent running in a workspace; with several there, it asks which one.
- **cbox:** pane tools and the own tab need `CMUX_TUI_TERMINAL_ID`, which cbox passes on from its next release.

## 2026-12-07

- **`csafe focused`:** tells other programs whether a session's workspace is the one you look at (exit 0) or not (exit 1). With cbox, replies are then read aloud only when you look at that workspace (`when = cmux-safe-mcp focused` in its `say` resource).
- **`csafe check` notices a missing helpers:** when your settings name pane commands but don't allow helper panes, it tells you how to turn them on.
- **Docs:** the pane commands example shows a second agent, `codex-worker = cbox codex`.

## 2026-12-04

- **Sidebar cleanup:** when a session ends, its status, progress bar and checklist items in cmux's sidebar are cleared. Entries left by a server that was killed are cleared by the next one that starts. The log stays.
- **Clearer help:** `csafe help` is grouped like the other tools' help and links the docs. A mistyped command gets one line instead of the whole help.
- **Docs:** install and setup moved from the README to docs/install.md.
