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
| `cmux_pr` | always | Links a pull request in the agent's own sidebar entry, by number. cmux looks it up with your `gh`, in the agent's own folder (or `repo`, a git repo inside it), so only that repo's PRs work |
| `cmux_flash` | always | Flashes the agent's own tab, or a pane it opened |
| `cmux_usage` | always | CPU and memory of the agent's own workspace, per pane, without process lists |
| `cmux_help` | always | cmux's own CLI help (`cmux --help`, or `cmux help <topic>`), so the agent knows what cmux can do when you talk about it. Only the help text: it runs none of those commands |
| `cmux_tab_rename` | always | Renames the agent's own tab, or the tab of a pane it opened |
| `cmux_list` | organize | All workspaces: ref, title, color, description, folder, pinned, selected; `this_session` marks the agent's own |
| `cmux_open` | organize | Opens a repo in a new workspace named after it, colored, in `~/Workspace/<name>`. Clones it first when missing |
| `cmux_select` | organize | Switches to a workspace |
| `cmux_rename`, `cmux_color`, `cmux_describe`, `cmux_pin`, `cmux_move` | organize | Labels and arranges workspaces; `cmux_move` puts one at a place in the sidebar (not pinned ones: they stay at the top) |
| `cmux_window_list`, `cmux_window_new` | organize | Lists cmux windows, opens a new one; `cmux_list` takes a window, `cmux_move` moves a workspace to one |
| `cmux_close` | close | Closes a workspace, never the agent's own; also needs organize |
| `cmux_show` | show | Shows you a markdown file, or a git diff (unstaged, staged or against a branch), from the agent's own folder in a viewer next to its pane; for a folder of several repos, `repo` picks one inside it. Never a file outside that folder, never a URL; the agent doesn't get the content back |
| `cmux_comments` | show | The review comments you left in cmux's diff viewer for the agent's own repo (or `repo` inside its folder) |
| `cmux_pane_open`, `cmux_pane_list` | helpers | Opens a pane that runs a command you named in `[commands]`: the first right of the agent's own, more stacked in that column (up to 4), then a second column of up to 4. The agent's pane keeps its full height and `lead_width` percent of the width; with two columns, it and each column get a third; lists the panes it opened and the command names |
| `cmux_pane_send`, `cmux_pane_key`, `cmux_pane_read`, `cmux_pane_close` | helpers | Types a line, presses a key (Enter, Escape, Tab, Up, Down, Ctrl-C), reads the screen, closes — only in panes this session opened |
| `cmux_pane_swap` | helpers | Swaps the places of two panes this session opened |
| `cmux_pane_focus`, `cmux_pane_resize` | helpers | Puts the keyboard focus on a pane, or makes it wider, narrower, taller or shorter — only panes this session opened; the agent's own pane may give or take the space, no other session's |

| `cmux_screen_read`, `cmux_screenshot` | terminals ⚠ | The last lines of any terminal in a workspace; a picture of the front cmux window |
| `cmux_agent_message`, `cmux_agent_inbox` | messages ⚠ | Sends a message to the agent in another workspace; reads the messages sent to this session |
| `cmux_browser_open` | web ⚠ | Opens a web page in a new browser pane, for you to look at; no clicking, typing or reading it |
| `cmux_history` | history ⚠ | cmux's agent sessions, and a search in them |
| `cmux_activity` | programs ⚠ | All processes, all notifications, or recent cmux events |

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

Needs macOS with cmux, `python3` and `git` (both come with the Command Line
Tools). There are no other dependencies; the server is one file.

### Homebrew (recommended)

```sh
brew tap bpeterme/cmux-safe-mcp
brew install bpeterme/cmux-safe-mcp/cmux-safe-mcp
csafe version
```

`csafe` is the short name Homebrew adds for `cmux-safe-mcp`: use it for
`setup`, `check` and `help`. MCP clients start the full name.

### Manual

```sh
curl -fsSL -o ~/.local/bin/cmux-safe-mcp \
  https://raw.githubusercontent.com/bpeterme/cmux-safe-mcp/main/cmux-safe-mcp
chmod +x ~/.local/bin/cmux-safe-mcp
ln -s cmux-safe-mcp ~/.local/bin/csafe     # the short name
```

With a manual install, use the full path (`/Users/<you>/.local/bin/cmux-safe-mcp`)
as the command in the MCP entries below.

**Switching to Homebrew?** Remove the old file or symlink first, so it doesn't
shadow the Homebrew one: `rm ~/.local/bin/cmux-safe-mcp`. Then set the command
in your MCP entries to plain `cmux-safe-mcp`.

### 1. Settings

Run `csafe setup`: it asks for everything and creates
`~/.config/cmux-safe-mcp/config`. Or write it yourself (see
[`config.example`](config.example)):

```ini
[settings]
folder  = ~/Workspace          # where repos go
command = cbox                 # optional: what each opened workspace runs (cbox, claude, …)

[github]                       # a git host; the first one is tried first
repos   = my-user/*, my-org/app

[gitlab]
repos   = my-group/*           # * also covers subgroups
clone   = git@gitlab.com:{repo}.git
```

`repos` is the list of what the agent may open.

**Helper agents** (box 3): let the agent open panes beside its own, for
example one worker agent per task.

```ini
[settings]
allow     = organize, helpers
max_panes = 4                  # panes open at once on this Mac (1-8, default 4)
lead_width = 60                # the agent's pane keeps this % of the width next to one column (50-90, default 60)

[commands]                     # what a pane may run; the agent picks a name
worker    = cbox
```

A pane runs its command with `exec`: it closes when the command ends. Only the
session that opened a pane can type into it, read it or close it; a session
restarted in the same terminal gets its panes back. The cmux calls behind the
pane tools, and a checklist to try them on your Mac: `docs/cmux-cli-check.md`.

**Choose the commands with care:** the agent types into these panes. A command
like `cbox` gives it another agent in a container. A shell (`zsh`) or a host
`claude` without permission prompts gives it your Mac. A bare name like `app` is
enough when a pattern fixes the owner (`my-user/*` → `my-user/app`). When a
repo is on several hosts, the first host that has it wins. Clones use your own
git and ssh setup.

Keep this file where your agent cannot write it. For cbox, `~/.config` is not
visible in containers.

### 2. Let it reach cmux

By default, cmux only accepts processes started in its own terminals. An MCP
server that runs in the background (cbox's relay, for example) is refused. In
cmux's settings, choose **password mode** and set a password: the cmux CLI
then uses the saved password by itself.

Check from a terminal that is *not* cmux (e.g. Terminal.app):

```sh
csafe check
```

### 3. Add it to your MCP client

- **Claude Code:** `claude mcp add cmux -- cmux-safe-mcp`
- **cbox:** in `~/.config/claudebox/mcp.json`:
  ```json
  { "mcpServers": { "cmux": { "command": "cmux-safe-mcp" } } }
  ```
  cbox starts it on the Mac when the agent connects; the container only gets
  the tools.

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

cmux sets `CMUX_WORKSPACE_ID` and `CMUX_SURFACE_ID` in its terminals. An agent
started from a cmux terminal passes them on; so does cbox, per session, even
when several sessions share a container. Without it, cmux-safe-mcp takes the one workspace whose folder is the
folder the client started in. If neither works, the agent can still list and
arrange workspaces, but not notify you, set its status or write to its log.

## Tests

```sh
bash tests/run.sh
```

The tests use a fake `cmux` and local git repos, so they run anywhere (also on
Linux CI).

## License

MIT
