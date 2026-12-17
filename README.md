# cmux-safe-mcp

An MCP server with only the safe parts of [cmux](https://cmux.com): your agent
can list, open, arrange and label workspaces and tell you when it's done, but
it can never type into your terminals or run a command of its choice. You tick
what it may do in a menu, from organizing workspaces to helper agents in panes
beside it; reading other terminals and the like stays off unless you tick it.

Made for agents you don't want at your keyboard, like an agent in a container
([cbox](https://github.com/bpeterme/claudebox)) or any agent with its
permission prompts turned off.

## Why

cmux can be scripted through its CLI, and existing cmux MCP servers expose all
of it: `send`, `send-key`, `read-screen`, the browser, `respawn-pane`. Any one
of these lets an agent run commands on your Mac, or read what other projects
show in their terminals. None of those servers can switch tools off.

cmux-safe-mcp offers a short, fixed list of actions instead. Every action maps
to one fixed cmux command, and the agent only fills in checked values: a
workspace ref, a title, a color.

## What the agent may do

```sh
csafe setup
```

```
What may the agent do in cmux?
Always on: notify you and show its progress in its own sidebar entry.
   1 [x] See and organize your workspaces
   2 [ ] Show you files and code changes next to it
   3 [ ] Start helper agents in panes beside it
   4 [ ] Close workspaces (never its own)
  Riskier, only if you need them:
   5 [ ] Read any terminal            ⚠ may see passwords and tokens on screen
   6 [ ] Message other agents         ⚠ could talk them into doing things
   7 [ ] Open web pages               ⚠ could send data out in the address
   8 [ ] Read past agent sessions     ⚠ sees other projects' conversations
   9 [ ] See all running programs     ⚠ sees other projects' notifications too

Settings:
  10 Repos the agent may open       github: my-user/*
  11 Folder for repos               ~/Workspace
  12 What a new workspace runs      cbox
  13 What a helper pane runs        cbox
  14 Helper panes at once           4
  15 Width the agent's pane keeps   60 %

Type a number to change it, Enter to save:
```

What is ticked is exactly what is allowed. Enter saves and runs
`csafe check`. Setup also creates the settings file the first time,
and writes through a link (e.g. into your dotfiles): the link stays.

In the settings file the boxes are one line, e.g.
`allow = organize, show, helpers`. The names, in box order: `organize`,
`show`, `helpers`, `close`, `terminals`, `messages`, `web`, `history`,
`programs`. Without an `allow` line: `organize`.

## Tools

| Tool | Box | What it does |
|------|-------|--------------|
| `cmux_notify` | always | Shows you a notification ("tests pass", "needs your input") |
| `cmux_status`, `cmux_progress`, `cmux_log` | always | A short status, a progress bar or a log line in the agent's own sidebar entry |
| `cmux_todo` | always | Adds, starts, checks, unchecks, removes or lists items of the checklist in the agent's own sidebar entry (never clears it: your items are there too) |
| `cmux_flash` | always | Flashes the agent's own pane, or a pane it opened |
| `cmux_help` | always | cmux's own CLI help (`cmux --help`, or `cmux help <topic>`), so the agent knows what cmux can do when you talk about it. Only the help text: it runs none of those commands |
| `cmux_tab_rename` | always | Renames the agent's own tab, or the tab of a pane it opened |
| `cmux_list` | organize | All workspaces: id, title, color, description, folder, pinned, selected; `this_session` marks the agent's own |
| `cmux_open` | organize | Opens a repo in a new workspace named after it, colored, in `~/Workspace/<name>`. Clones it first when missing |
| `cmux_select` | organize | Switches to a workspace |
| `cmux_rename`, `cmux_color`, `cmux_describe`, `cmux_pin`, `cmux_move` | organize | Labels and arranges workspaces; `cmux_move` puts one at a place in the sidebar (not pinned ones: they stay at the top) |
| `cmux_window_list` | organize | Lists cmux windows; `cmux_list` takes a window, `cmux_move` moves a workspace to one, or to a new window (`window = "new"`) |
| `cmux_close` | close | Closes a workspace, never the agent's own; also needs organize |
| `cmux_show` | show | Shows you a markdown file from the agent's own folder, or cmux's diff viewer of its repo (`diff = true`), next to its pane; for a folder of several repos, `repo` picks one inside it. Never a file outside that folder, never a URL; the agent doesn't get the content back |
| `cmux_comments` | show | The review comments you left in cmux's diff viewer for the agent's own repo (or `repo` inside its folder) |
| `cmux_pane_open`, `cmux_pane_list` | helpers | Opens a pane that runs a command you named in `[commands]`: the first right of the agent's own, more stacked in that column (up to 4), then a second column of up to 4. The agent's pane keeps its full height and `lead_width` percent of the width; with two columns, it and each column get a third; lists the panes it opened and the command names |
| `cmux_pane_send`, `cmux_pane_key`, `cmux_pane_read`, `cmux_pane_close` | helpers | Types a line and presses Enter (cmux refuses while an agent there waits on a question), presses a key (Enter, Escape, Tab, Up, Down, Ctrl-C), reads the screen, closes — only in panes this session opened |
| `cmux_pane_swap` | helpers | Swaps the places of two panes this session opened |
| `cmux_pane_focus`, `cmux_pane_resize` | helpers | Puts the keyboard focus on a pane, or makes it wider, narrower, taller or shorter — only panes this session opened; the agent's own pane may give or take the space, no other session's |
| `cmux_screen_read`, `cmux_screenshot` | terminals ⚠ | The last lines of any terminal in a workspace; a picture of the front cmux window |
| `cmux_agent_message`, `cmux_agent_inbox` | messages ⚠ | Sends a message to the agent running in another workspace (with several there, the agent names one); reads the messages sent to this session |
| `cmux_browser_open` | web ⚠ | Opens a web page in cmux's browser, for you to look at (with cmux's browser switched off, nothing opens); no clicking, typing or reading it |
| `cmux_history` | history ⚠ | A search in the prompts and replies of the agent sessions cmux keeps |
| `cmux_activity` | programs ⚠ | The agents running in all workspaces (without their replies), all notifications, or recent cmux events |

**Never offered, whatever you tick:** typing or pasting into any terminal the agent
did not open itself (its own included), running a command of its choice (new
workspaces and panes run only commands from *your* settings), sudo, hooks,
automation, raw socket calls, changing settings, browser automation (scripts,
clicks, cookies), or ssh.

**Not passed on:** cmux's workspace list also holds the latest messages of
agents in each workspace. `cmux_list` leaves them out.

**Cleared when the agent goes:** when the agent's session ends (exit, crash,
killed, container stopped), the server clears what that session showed in its
sidebar entry: its statuses (only while they still show its text), its progress
bar, and the checklist items it added. Your own items and the log stay. If cmux
wasn't running at that moment, the next session that starts clears them.

## Install

macOS with cmux 2.0; `python3` and `git` come with the Command Line Tools.

```sh
brew tap bpeterme/cmux-safe-mcp
brew install bpeterme/cmux-safe-mcp/cmux-safe-mcp
csafe setup        # what the agent may do, and where
csafe check        # from a terminal that is not cmux
claude mcp add cmux -- cmux-safe-mcp
```

Manual install, every setting, letting it reach cmux, and cbox:
[docs/install.md](docs/install.md).

## Tips: when agents use a tool

Some tools come with a tip that tells agents *when* to use them, e.g. that
`cmux_log` is for finished milestones, not chatter. The tip is added to the
tool's description. Tips are habits, not limits: they never let an agent do
more. To change them, add a `[tips]` section to the settings:

```ini
[tips]
# a line replaces the shipped tip
cmux_log    = Log only commits and pushes, e.g. after PR #12.
# empty: no tip for this tool
cmux_notify =
```

Any tool may get a tip; tools you don't list keep the shipped one. `all = off`
(alone in the section) turns every tip off. In `[tips]`, `#` is part of the
tip: put comments on their own line. Agents get the tips in the server's
instructions, which they always see, and at the end of each tool's
description. `csafe check -v` prints the tips agents see.

## Which workspace is "its own"?

cmux sets `CMUX_WORKSPACE_ID` and `CMUX_TUI_TERMINAL_ID` in its terminals. An
agent started from a cmux terminal passes them on; so does cbox, per session,
even when several sessions share a container. The pane tools, `cmux_flash` and
`cmux_tab_rename` need the terminal; the sidebar tools need the workspace. Without it, cmux-safe-mcp takes the one workspace whose folder is the
folder the client started in. If neither works, the agent can still list and
arrange workspaces, but not notify you, set its status or write to its log.

## Is a session's workspace in front?

`csafe focused` (or `cmux-safe-mcp focused`) answers it for other programs on
the Mac, with nothing on stdout: exit 0 when the workspace in
`CMUX_WORKSPACE_ID` is shown and cmux is the app in front, 1 when not, 2 when
it can't tell (the reason goes to stderr). It checks the workspace, not the
pane: cmux reports no pane focus that follows your clicks. It only reads which
workspace is shown; it is not a tool agents can call. cbox uses it to read
replies aloud only in the workspace you look at:

```ini
# cbox warden edit
[say]
type = say
when = cmux-safe-mcp focused
```

## Tests

```sh
bash tests/run.sh
```

The tests use a fake `cmux` and local git repos, so they run anywhere (also on
Linux CI).

## License

MIT
