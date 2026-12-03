# Plan: access levels

Status: built on `dev` (2026-12-03), flags checked against the cmux source;
not yet tried on a Mac. Changes from the plan below:

- `cmux_todo` has no `clear`: it would also wipe the user's items.
- `cmux_pr` runs in the own workspace's folder: cmux asks `gh` about the repo
  there, so only that repo's PRs (or its fork parent's) can be linked.
- `cmux_show` passes no positional to `diff` (cmux downloads URLs given there).
- `rename-window` is not offered: in cmux it renames a workspace.
- Viewers `cmux_show` and `cmux_browser_open` open are not tracked as the
  session's panes: the user closes them.
- `events` has no workspace filter, so it stays in `trust = activity`.

## Goal

Every cmux command that doesn't hand the agent your Mac becomes a tool, and you
choose in one line how far the agent may go:

```ini
[settings]
level = arrange        # signal | arrange | show | team | trust
```

Each level adds to the one before it. Every tool still maps to one fixed cmux
command with checked values, as today.

## The rules behind the levels

Two questions put each cmux command in a level:

1. **Whose thing is it?** The agent's own sidebar entry and tab, any workspace,
   or a pane this session opened.
2. **What does the agent do?** Write a label, show you something, run one of
   your commands, or read content that isn't its own.

## Levels

| Level | Rule | Tools |
|---|---|---|
| 1 `signal` | Writes only to its own entry and own tab. Reads nothing | `cmux_notify`, `cmux_status`, `cmux_progress`, `cmux_log`; new: `cmux_todo`, `cmux_pr`, `cmux_flash`, `cmux_tab_rename`, `cmux_usage` |
| 2 `arrange` (default) | + reads workspace metadata (title, folder, color), never content; labels and arranges any workspace | `cmux_list`, `cmux_open`, `cmux_select`, `cmux_move`, `cmux_rename`, `cmux_color`, `cmux_describe`, `cmux_pin`; new: windows |
| 3 `show` | + shows *you* content from its own folder; reads your review comments in its own repo | new: `cmux_show`, `cmux_comments` |
| 4 `team` | + runs *your* named commands in panes; types into and reads only those | `cmux_pane_*` (today's `allow = panes`); new: swap and move owned panes |
| 5 `trust` | + reads what isn't its own, or reaches beyond cmux, in groups you name | see below |

`allow = close` stays a separate add-on (level 2 or higher): closing a
workspace ends what runs in it, which doesn't fit the scale.

### New tools, levels 1–4

| Tool | cmux command | Limits |
|---|---|---|
| `cmux_tab_rename` | `rename-tab` | own tab; panes this session opened |
| `cmux_todo` | `todo add/check/uncheck/start/rm/list` | own workspace |
| `cmux_pr` | `pr <number>` / `pr clear` | own workspace; a number only, no URL (a URL would let cmux fetch an address the agent picked) |
| `cmux_flash` | `trigger-flash` | own workspace; panes this session opened |
| `cmux_usage` | `top` / `memory` | own workspace; **no** process list (command lines can hold tokens) |
| windows | `list-windows`, `new-window`, `move-workspace-to-window`, `rename-window` | `cmux_open` and `cmux_move` learn a window |
| `cmux_show` | `markdown open`, `diff --source …` | files inside its own workspace folder after resolving symlinks; `--base` must look like a git ref, never start with `-` |
| `cmux_comments` | `comments list`, `review findings` | own repo only |
| pane extras | `swap-pane`, `move-surface`, `reorder-surface` | panes this session opened |

### Level 5: `trust`

`level = trust` alone turns nothing on. You name the groups:

```ini
[settings]
level = trust
trust = screens, messages      # screens | messages | urls | history | activity
```

| Group | Commands | Risk |
|---|---|---|
| `screens` | `read-screen`, `capture-pane` on any terminal; `shot` of the cmux window | secrets on screen (tokens, `env` output), other projects' data |
| `messages` | `agent message`, `agent inbox` | can talk an agent with more rights into doing something |
| `urls` | `browser open <url>` | data leaves your Mac in the URL |
| `history` | `vault`, `sessions`, `recover` | other agents' transcripts |
| `activity` | `top --processes`, `events`, `list-notifications` | process command lines, other projects' text |

`cmux-safe-mcp check` prints each enabled group with its risk line.

## Never, at any level

These let the agent run code or act as you:

- typing into terminals it didn't open: `send`, `paste`, `send-key`,
  `paste-buffer`, `respawn-pane`, `pipe-pane`
- running a command it picks: `sudo`, `rpc`, `set-hook`, `automation`,
  `--command` with its own text
- writing settings: `config`, `cmux.json`, Ghostty config, `bind-key`
- browser automation: `eval`, `type`, `click`, `cookies`, `storage`
- other machines: `ssh`, `mosh`, `vm`, `remotes`

## Moving from `allow`

- No `level` line: `arrange`, as today.
- `allow = panes` without `level`: `team`. `check` suggests the new line. The
  alias goes after 2027-03-31.
- `level` set and `allow = panes`: error, so a config never means two things.
- An unknown level or group: error with the list of known ones, as `allow` does.

## cbox safe mode

cbox doesn't start its MCP relay for safe-mode sessions, so they get no cmux
tools at any level. If that ever changes, the relay must tell the server, and the
server must cap the level at `arrange` and never offer `urls`: it would bypass
safe mode's egress allowlist.

## Order of work

Each step: tests with the fake `cmux`, full suite, commit and push to `dev`, CI.

1. Level mechanism; existing tools move to their level; `allow` alias;
   `check` prints the level; the safety rules in `CLAUDE.md` restated as the
   levels and the never list (user OK for the 5 levels: 2026-12-03)
   (about 2 hours)
2. Levels 1–3 new tools (about 4 hours)
3. Pane extras (about 1 hour)
4. `trust` groups (about 3 hours)
5. README and `docs/cmux-cli-check.md` entries for every new command (about 1 hour)
6. Dev-branch test on a Mac, then release

## To check on a Mac first

- what `todo list`, `comments list` and `review findings` print
- whether `pr <number>` works without a URL, and what cmux fetches for it
- whether `events` can be limited to one workspace (if so, an own-workspace
  version moves to `signal`)
- whether `shot --window` covers only the cmux window
- what a `workspace status` lane is (left out until known)
